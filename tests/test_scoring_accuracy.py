"""Accuracy work (GB-0043): per-point winners, rule-based score replay, serve faults.

All cases use invented hit/rally timelines and invented winner sequences -- no video, no private
fixtures. Every new stat asserted here carries a numeric confidence (0-1).
"""
import pytest

from opencourtvision.api.engine import score_timeline as api_score_timeline
from opencourtvision.scoring.formats import get_format
from opencourtvision.scoring.games import assign_changeovers
from opencourtvision.scoring.replay import (
    cross_check_callouts,
    entries_from_segments,
    final_score,
    replay_points,
)
from opencourtvision.scoring.winner import annotate_points, decide_winner


def _w(winner, conf=0.9):
    return dict(winner=winner, winner_confidence=conf)


def test_replay_game_from_winners_no_final():
    rows = replay_points([_w("A")] * 4 + [_w("B", 0.8)] * 2)
    assert rows[0]["score_before"]["pts"] == [0, 0]
    assert rows[0]["score_after"]["pts"] == [1, 0]
    assert rows[0]["score_confidence"] == pytest.approx(0.9)
    assert rows[3]["score_after"]["games"] == [1, 0]
    assert rows[3]["score_after"]["server"] == "B"
    assert rows[4]["score_before"]["games"] == [1, 0]
    assert rows[5]["score_confidence"] == pytest.approx(0.8)
    assert all(r["verified"] for r in rows)
    fin = final_score([_w("A")] * 4 + [_w("B", 0.8)] * 2)
    assert fin["measured"] is True and fin["games"] == [1, 0] and fin["sets"] == [0, 0]
    assert fin["confidence"] == pytest.approx(0.8)


def test_replay_abstention_withholds_score_and_final():
    rows = replay_points([_w("A"), _w(None), _w("A", 0.85)])
    assert rows[0]["verified"] is True
    assert rows[1]["verified"] is False and rows[1]["note"] == "winner_unknown"
    assert rows[1]["score_confidence"] == 0.0
    assert rows[2]["verified"] is False and rows[2]["score_confidence"] == 0.0
    # the score after the abstained point is unchanged, not estimated
    assert rows[1]["score_after"] == rows[1]["score_before"]
    # later winners must not be applied to a broken chain
    assert rows[2]["score_after"] == rows[1]["score_after"]
    assert rows[2]["note"] == "score_unknown_after_abstention"
    fin = final_score([_w("A"), _w(None), _w("A", 0.85)])
    assert fin["measured"] is False and fin["sets"] is None
    assert "1 of 3" in fin["reason"]


def test_replay_accepts_plain_winner_strings():
    rows = replay_points(["A", "B", "A"])
    assert [r["winner"] for r in rows] == ["A", "B", "A"]
    assert rows[2]["score_after"]["pts"] == [2, 1]
    assert final_score(["A", "B", "A"])["measured"] is True


def test_mismatched_callout_never_overrides_replay():
    rows = replay_points([_w("A"), _w("A")])
    assert rows[1]["score_before"]["call"] == "15-0"
    mismatches = cross_check_callouts(rows, [dict(point=2, text="forty love")])
    assert len(mismatches) == 1 and mismatches[0]["point"] == 2
    assert "40-0" in mismatches[0]["note"]
    # the replayed score is unchanged by the callout, and a matching callout is no mismatch
    assert rows[1]["score_before"]["call"] == "15-0"
    assert cross_check_callouts(rows, [dict(point=2, text="fifteen love")]) == []
    assert cross_check_callouts(rows, [dict(point=2, text="let's go")]) == []


def test_callout_cross_check_only_uses_verified_before_scores():
    rows = replay_points(["A", None, "B"])
    callouts = [
        dict(point=2, text="forty love"),
        dict(point=3, text="thirty love"),
    ]
    mismatches = cross_check_callouts(rows, callouts)
    assert [row["point"] for row in mismatches] == [2]


def test_segment_callout_cross_check_skips_first_serve_fault():
    segs = [
        dict(winner="A"),
        dict(serve_outcome="fault"),
        dict(winner="A"),
        dict(winner="B"),
    ]
    rows = replay_points(entries_from_segments(segs))
    callouts = [
        dict(point=2, text="forty love"),    # First-serve fault has no replay row.
        dict(point=3, text="fifteen love"),  # Correct score before replay point 2.
        dict(point=4, text="forty love"),    # Mismatch before replay point 3.
    ]
    mismatches = cross_check_callouts(rows, callouts, segs=segs)
    assert [row["point"] for row in mismatches] == [3]
    assert "30-0" in mismatches[0]["note"]

def test_api_score_timeline_carries_winner_and_score_confidence():
    points = [
        dict(id=1, kind="point", first_hit=10.0, winner="A", winner_confidence=0.9),
        dict(id=2, kind="point", first_hit=40.0, winner=None),
        dict(id=3, kind="point", first_hit=70.0, winner="B", winner_confidence=0.8),
    ]
    tl, _ = api_score_timeline(points, {"sport": "tennis"})
    assert tl[0]["winner_confidence"] == pytest.approx(0.9)
    assert tl[0]["score_confidence"] == pytest.approx(0.9) and tl[0]["verified"] is True
    assert tl[1]["winner_confidence"] == 0.0 and tl[1]["score_confidence"] == 0.0
    assert tl[1]["verified"] is False and tl[1]["note"] == "winner_unknown"
    assert tl[2]["score_confidence"] == 0.0 and tl[2]["verified"] is False


def test_assign_changeovers_without_final_is_empty():
    from opencourtvision.utils import hms

    assert assign_changeovers([], None, hms) == dict(n_games=0, changeover_after_games=[],
                                                     changeover_gaps=[])


# ---------------------------------------------------------------- serve faults

def _seg(t0, t1, hits):
    return dict(t0=float(t0), t1=float(t1), hits=hits)


@pytest.mark.parametrize("seg,nxt,prev,outcome", [
    # first-serve fault: another serve follows quickly
    (_seg(100, 101, 1), _seg(112, 113, 1), None, "fault"),
    # first-serve fault: second serve follows quickly and a rally ensues
    (_seg(100, 101, 1), _seg(110, 118, 5), None, "fault"),
    # double fault: second serve-only segment after a fault, then a normal gap
    (_seg(112, 113, 1), _seg(150, 158, 4), _seg(100, 101, 1), "double_fault"),
    # unreturned serve: one hit, then a long reset before the next point
    (_seg(100, 101, 1), _seg(140, 148, 5), None, "unreturned"),
    # ball track says the serve missed, however slow the next serve
    (dict(_seg(100, 101, 1), serve_in=False), _seg(145, 153, 5), None, "fault"),
    # ball track says the serve landed in and no return was made: ace
    (dict(_seg(100, 101, 1), serve_in=True, return_made=False), _seg(140, 148, 5), None, "ace"),
])
def test_classify_serve_outcomes(seg, nxt, prev, outcome):
    from opencourtvision.scoring.serve import classify_serve

    res = classify_serve(seg, nxt, prev)
    assert res["outcome"] == outcome
    assert 0.0 < res["confidence"] <= 1.0


@pytest.mark.parametrize("seg,nxt,prev", [
    # gap in the ambiguous middle (fault + slow second serve vs ace + next point)
    (_seg(100, 101, 1), _seg(120, 128, 5), None),
    (_seg(100, 101, 1), _seg(128, 129, 1), None),
    # serve-only with no landing evidence and no next segment
    (_seg(100, 101, 1), None, None),
])
def test_classify_serve_abstains_when_ambiguous(seg, nxt, prev):
    from opencourtvision.scoring.serve import classify_serve

    res = classify_serve(seg, nxt, prev)
    assert res["outcome"] == "abstain"
    assert res["confidence"] == 0.0
    assert res["reasons"]


def test_classify_serves_attaches_confidence_to_every_segment():
    from opencourtvision.scoring.serve import classify_serves

    segs = [_seg(100, 101, 1), _seg(112, 113, 1), _seg(150, 158, 4), _seg(200, 210, 6)]
    out = classify_serves(segs)
    assert out[0]["serve_outcome"] == "fault" and 0.0 < out[0]["serve_outcome_confidence"] <= 1.0
    assert out[1]["serve_outcome"] == "double_fault"
    assert out[2]["serve_outcome"] is None and out[2]["serve_outcome_confidence"] == 0.0
    assert out[3]["serve_outcome"] is None


# ---------------------------------------------------------------- per-point winners

@pytest.mark.parametrize("evidence,winner,method", [
    # ball out / net off a known last hitter: the other team wins
    ({"last_hitter": "A", "ball_end": "out", "ball_end_confidence": 0.9}, "B", "ball_out_or_net"),
    ({"last_hitter": "B", "ball_end": "net", "ball_end_confidence": 0.8}, "A", "ball_out_or_net"),
    # double bounce on a known side: the other team wins
    ({"last_hitter": "A", "ball_end": "double_bounce", "bounce_side": "B",
      "ball_end_confidence": 0.9}, "A", "double_bounce"),
    # ball ended in off a known last hitter: the last hitter wins (a winner)
    ({"last_hitter": "A", "ball_end": "in", "ball_end_confidence": 0.9}, "A", "winner_ball_in"),
    ({"last_hitter": "B", "ball_end": "in", "ball_end_confidence": 0.8}, "B", "winner_ball_in"),
    # last shot's own outcome: a win wins the point for the last hitter, an error loses it
    ({"last_hitter": "A", "last_shot_outcome": "win"}, "A", "last_shot_outcome"),
    ({"last_hitter": "B", "last_shot_outcome": "error"}, "A", "last_shot_outcome"),
    # ace / unreturned serve: serve in, no return made
    ({"server": "A", "hits": 1, "serve_in": True, "return_made": False}, "A", "ace_unreturned"),
    # calibrated model probability above / below the emit floor
    ({"p_a": 0.82}, "A", "model_p_a"),
    ({"p_a": 0.15}, "B", "model_p_a"),
    # user-confirmed winner beats everything
    ({"user_winner": "B", "last_hitter": "A", "ball_end": "out"}, "B", "user"),
])
def test_decide_winner_emits(evidence, winner, method):
    res = decide_winner(evidence)
    assert res["winner"] == winner
    assert res["method"] == method
    assert 0.0 < res["confidence"] <= 1.0


@pytest.mark.parametrize("evidence", [
    # last hitter alone decides nothing: "last hitter lost" is not a rule
    {"last_hitter": "A"},
    {"last_hitter": "B", "hits": 6},
    # ball out with no known hitter
    {"ball_end": "out", "ball_end_confidence": 0.9},
    # double bounce with no known side
    {"ball_end": "double_bounce", "ball_end_confidence": 0.9},
    # ball in / last-shot outcome with no known hitter
    {"ball_end": "in", "ball_end_confidence": 0.9},
    {"last_shot_outcome": "win"},
    {"last_shot_outcome": "error", "hits": 6},
    # serve-only point with no landing evidence: fault, ace and unreturned are all possible
    {"server": "A", "hits": 1},
    {"server": "A", "hits": 1, "serve_in": True},
    {"server": "A", "hits": 1, "serve_in": False},
    # model probability too close to 0.5
    {"p_a": 0.55},
    {"p_a": 0.5},
    # nothing at all
    {},
    {"hits": 4},
])
def test_decide_winner_abstains(evidence):
    res = decide_winner(evidence)
    assert res["winner"] is None
    assert res["confidence"] == 0.0
    assert res["method"] == "abstain"
    assert res["reasons"]


def test_decide_winner_ball_end_confidence_scales():
    weak = decide_winner({"last_hitter": "A", "ball_end": "out", "ball_end_confidence": 0.1})
    strong = decide_winner({"last_hitter": "A", "ball_end": "out", "ball_end_confidence": 1.0})
    assert weak["winner"] == strong["winner"] == "B"
    assert weak["confidence"] < strong["confidence"]


def test_decide_winner_ball_in_confidence_scales():
    weak = decide_winner({"last_hitter": "A", "ball_end": "in", "ball_end_confidence": 0.1})
    strong = decide_winner({"last_hitter": "A", "ball_end": "in", "ball_end_confidence": 1.0})
    assert weak["winner"] == strong["winner"] == "A"
    assert weak["confidence"] < strong["confidence"]


def test_annotate_points_uses_last_shot_outcome_and_ball_in():
    out = annotate_points([{"id": 1, "last_hitter": "B", "last_shot_outcome": "win"},
                           {"id": 2, "last_hitter": "B", "ball_end": "in", "ball_end_confidence": 0.8}])
    assert out[0]["winner"] == "B" and out[0]["winner_method"] == "last_shot_outcome"
    assert out[1]["winner"] == "B" and out[1]["winner_method"] == "winner_ball_in"


def test_winner_vs_error_replay_after_decided_points():
    # Each point's ending is known from ball-end / last-shot evidence; the winners replay
    # through the rules (deuce/ad here) and the final is measured, not overridden.
    evidence = [
        {"last_hitter": "A", "ball_end": "in", "ball_end_confidence": 0.9},    # winner A
        {"last_hitter": "A", "ball_end": "out", "ball_end_confidence": 0.9},   # error A -> B
        {"last_hitter": "B", "last_shot_outcome": "win"},                       # winner B
        {"last_hitter": "B", "last_shot_outcome": "error"},                     # error B -> A
        {"last_hitter": "A", "ball_end": "in", "ball_end_confidence": 0.9},    # winner A
        {"last_hitter": "A", "ball_end": "out", "ball_end_confidence": 0.9},   # error A -> B
        {"last_hitter": "A", "ball_end": "in", "ball_end_confidence": 0.9},    # winner A: deuce
        {"last_hitter": "A", "ball_end": "in", "ball_end_confidence": 0.9},    # winner A: ad in, game
    ]
    winners = [decide_winner(ev) for ev in evidence]
    assert [w["winner"] for w in winners] == ["A", "B", "B", "A", "A", "B", "A", "A"]
    assert all(w["winner"] is not None and 0.0 < w["confidence"] <= 1.0 for w in winners)
    rows = replay_points(winners)
    assert rows[5]["score_after"]["call"] == "deuce"
    assert rows[6]["score_after"]["call"] == "ad in"
    assert rows[7]["score_after"]["games"] == [1, 0]
    fin = final_score(winners)
    assert fin["measured"] is True and fin["games"] == [1, 0]


def test_replay_withholds_final_when_an_ending_is_unknown():
    # The 3rd point's ending is unknown: last hitter known, ball end unknown -> abstain.
    # The replayed score is withheld even though every other point is decided.
    evidence = [
        {"last_hitter": "A", "ball_end": "in", "ball_end_confidence": 0.9},
        {"last_hitter": "A", "ball_end": "out", "ball_end_confidence": 0.9},
        {"last_hitter": "B", "hits": 6},  # unknown ending: abstain, never "last hitter lost"
        {"last_hitter": "A", "ball_end": "in", "ball_end_confidence": 0.9},
    ]
    winners = [decide_winner(ev) for ev in evidence]
    assert [w["winner"] for w in winners] == ["A", "B", None, "A"]
    assert winners[2]["confidence"] == 0.0
    rows = replay_points(winners)
    assert rows[2]["verified"] is False and rows[3]["verified"] is False
    fin = final_score(winners)
    assert fin["measured"] is False and fin["sets"] is None


def test_annotate_points_sets_confidence_on_every_point():
    points = [
        {"id": 1, "first_hit": 10.0, "last_hitter": "A", "ball_end": "out", "ball_end_confidence": 0.9},
        {"id": 2, "first_hit": 40.0, "hits": 5},
        {"id": 3, "first_hit": 70.0, "winner": "A", "winner_src": "user"},
    ]
    out = annotate_points(points)
    assert out[0]["winner"] == "B" and 0.0 < out[0]["winner_confidence"] <= 1.0
    assert out[0]["winner_src"] == "model"
    assert out[1]["winner"] is None and out[1]["winner_confidence"] == 0.0
    assert out[2]["winner"] == "A" and out[2]["winner_confidence"] == 1.0
    assert out[2]["winner_src"] == "user"


# ---------------------------------------------------------------- tennis rules through replay


def test_replay_deuce_and_advantage():
    # 40-40 (deuce), then A takes advantage and the game
    rows = replay_points(["A", "B", "A", "B", "A", "B", "A", "A"])
    assert rows[5]["score_after"]["call"] == "deuce" and rows[5]["score_after"]["pts"] == [3, 3]
    assert rows[6]["score_before"]["call"] == "deuce"
    assert rows[7]["score_before"]["call"] == "ad in" and rows[7]["score_before"]["pts"] == [4, 3]
    assert rows[7]["score_after"]["games"] == [1, 0]
    assert rows[7]["score_after"]["pts"] == [0, 0]


def test_replay_tiebreak_and_set():
    # Hold and break to 6-0, no tiebreak needed: 24 straight points for A is 6 games
    rows = replay_points(["A"] * 24)
    assert rows[-1]["score_after"]["sets"] == [1, 0]
    assert rows[-1]["score_after"]["games"] == [0, 0]
    # A 6-6 set then a 7-5 tiebreak (12 points, A wins)
    # Each game is 4 points. 6-6 is 12 games = 48 points, alternating games: AAAA BBBB * 6
    to_six_all = (["A"] * 4 + ["B"] * 4) * 6
    tb = ["A", "B"] * 5 + ["A", "A"]  # 6-5 then A closes 7-5
    rows = replay_points(to_six_all + tb)
    last = rows[-1]["score_after"]
    assert last["sets"] == [1, 0] and last["games"] == [0, 0]
    assert last["tiebreak"] == 0 and last["done"] is False
    # the last point of the tiebreak was played with tb set
    assert rows[-1]["score_before"]["tiebreak"] == 7 and rows[-1]["score_before"]["pts"] == [6, 5]


def test_replay_no_ad_deciding_point():
    fmt = get_format("tennis", "no_ad")
    # 40-40 (3-3), one more point wins the game
    rows = replay_points(["A", "B", "A", "B", "A", "B", "A"], fmt=fmt)
    assert rows[5]["score_after"]["pts"] == [3, 3]
    assert rows[6]["score_after"]["games"] == [1, 0]
    assert rows[6]["score_after"]["pts"] == [0, 0]


# ---------------------------------------------------------------- serve outcomes wired into score replay


def test_classify_serve_ball_track_miss_without_next_is_fault():
    from opencourtvision.scoring.serve import classify_serve

    res = classify_serve(dict(t0=100, t1=101, hits=1, serve_in=False), None, None)
    assert res["outcome"] == "fault" and res["confidence"] > 0
    df = classify_serve(dict(t0=112, t1=113, hits=1, serve_in=False), None, dict(t0=100, t1=101, hits=1))
    assert df["outcome"] == "double_fault"


def test_entries_from_segments_skips_faults_and_awards_serve_points():
    segs = [
        dict(hits=1, serve_outcome="fault", serve_outcome_confidence=0.7, fault_like=True),
        dict(hits=1, serve_outcome="double_fault", serve_outcome_confidence=0.6, fault_like=False, winner=None),
        dict(hits=5, winner="A", winner_confidence=0.9, fault_like=False),
        dict(hits=1, serve_outcome="ace", serve_outcome_confidence=0.9, fault_like=False, winner=None),
    ]
    entries = entries_from_segments(segs, first_server="A")
    assert len(entries) == 3
    # double fault: receiver (B) wins; then A wins a rally; then B is serving? After one point (B won),
    # server is still A until the game... actually first point of the match, A served a double fault,
    # B wins the point, still A's game, A still serves. Then A wins rally (30-15), A still serves, ace for A.
    assert entries[0]["winner"] == "B"
    assert entries[1]["winner"] == "A"
    assert entries[2]["winner"] == "A"
    assert segs[1]["winner"] == "B"  # stamped
    assert segs[3]["winner"] == "A"
    fin = final_score(entries)
    assert fin["measured"] is True
    assert fin["pts"] == [2, 1]


@pytest.mark.parametrize(("outcome", "expected"), [("ace", "B"), ("unreturned", "B"), ("double_fault", "A")])
def test_serve_winner_waits_for_unresolved_game_point(outcome, expected):
    game_point = _w(None, 0.0)
    serve = dict(serve_outcome=outcome, serve_outcome_confidence=0.95)
    confirmed = dict(_w("A", 1.0), winner_src="user", serve_outcome="ace")
    segs = [_w("A") for _ in range(3)] + [game_point, serve, confirmed]

    assert entries_from_segments(segs)[-2:] == [_w(None, 0.0), _w("A", 1.0)]
    assert "winner" not in serve

    game_point.update(_w("A"))
    assert entries_from_segments(segs)[-2] == _w(expected, 0.95)
    assert serve["winner"] == expected

    # Replaying a saved segment must recompute its derived winner after an earlier edit.
    game_point.update(_w("B"))
    other = "A" if expected == "B" else "B"
    assert entries_from_segments(segs, stamp=False)[-2] == _w(other, 0.95)
    assert serve["winner"] == expected
    assert entries_from_segments(segs)[-2] == _w(other, 0.95)
    assert serve["winner"] == other

    game_point.update(_w(None, 0.0))
    assert entries_from_segments(segs)[-2] == _w(None, 0.0)
    assert serve["winner"] is None
    assert serve["winner_confidence"] == 0.0
    assert confirmed["winner"] == "A"
