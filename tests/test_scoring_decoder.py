"""Score decoder: exact rules state machine, Viterbi / forward-backward, selective prediction, callout gate (design §3-§5)."""
import itertools
import json
import math
import os
import random
from dataclasses import replace

import pytest

from opencourtvision.scoring.callout_gate import CalloutCandidate, flag_mismatches, gate_callout
from opencourtvision.scoring.callouts import parse_callout
from opencourtvision.scoring.decoder import (
    Anchor,
    Obs,
    PointEvidence,
    ScoreConflict,
    ScoreState,
    add_anchor,
    advance,
    anchor_conflicts,
    attach_anchors,
    canonical_call,
    choice_ll,
    confirm_loop,
    decode,
    independent_guess,
    initial_state,
    parse_anchor,
    replay,
    score_call,
    serve_side,
    state_ll,
)
from opencourtvision.scoring.formats import get_format, play_game, play_pickleball_game

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "sv_17oct_points.json")
TENNIS = get_format("tennis", "advantage")


def _match():
    P = json.load(open(FIX))["points"]
    return P, ["A" if p["winner"] == "host" else "B" for p in P], "A" if P[0]["server"] == "host" else "B"


def test_replay_reproduces_every_sv_score_on_17oct():
    P, W, first = _match()
    S = replay(W, TENNIS, first_server=first)
    for p, s in zip(P, S):
        assert s.server == ("A" if p["server"] == "host" else "B")
        assert s.games == tuple(p["games_before"]) and s.sets == tuple(p["sets_before"])
        assert s.pts == (p["host_pts"], p["guest_pts"])
    assert S[-1].done and S[-1].sets == (2, 0)


@pytest.mark.parametrize("rule", ["advantage", "golden_point", "star_point"])
def test_game_logic_matches_formats_play_game(rule):
    fmt = get_format("padel", {"advantage": "advantage", "golden_point": "golden_point", "star_point": "fip_star_point"}[rule])
    rng = random.Random(7)
    for _ in range(300):
        seq = [rng.choice("SR") for _ in range(30)]
        g = play_game(seq, rule)
        st = initial_state(fmt, "A")
        for w in seq[:g["points_played"]]:
            assert st.games == (0, 0)
            st = advance(st, "A" if w == "S" else "B", fmt)
        assert st.games == ((1, 0) if g["winner"] == "S" else (0, 1))


def test_star_point_and_golden_point_deciding_point_side_is_unobservable():
    fmt = get_format("padel", "fip_star_point")
    st = initial_state(fmt, "A")
    for w in "AAABBB" + "AB" + "AB":           # deuce 1 -> ad 1 -> deuce 2 -> ad 2 -> deuce 3
        st = advance(st, w, fmt)
    assert score_call(st, fmt) == "deuce 3" and serve_side(st, fmt) is None   # the receivers choose the side
    assert advance(st, "B", fmt).games == (0, 1)
    gold = get_format("padel", "golden_point")
    st = initial_state(gold, "A")
    for w in "AAABBB":
        st = advance(st, w, gold)
    assert serve_side(st, gold) is None and advance(st, "A", gold).games == (1, 0)


def test_tiebreak_serve_rotation_and_next_set_server():
    st = ScoreState(games=(6, 5), server="B")
    for _ in range(4):
        st = advance(st, "B", TENNIS)          # B holds: 6-6
    assert st.games == (6, 6) and st.tb == 7 and st.tb_first == "A" and st.server == "A"
    servers = []
    for w in "ABABABABABAA":                   # to 6-6 in the tiebreak, then A wins two
        servers.append(st.server)
        st = advance(st, w, TENNIS)
    assert servers[:7] == ["A", "B", "B", "A", "A", "B", "B"]
    assert st.sets == (1, 0) and st.server == "B"         # the tiebreak's first receiver serves first in the next set


def test_pickleball_side_out_matches_play_pickleball_game():
    fmt = get_format("pickleball", "usap_side_out_doubles")
    rng = random.Random(3)
    for _ in range(50):
        rallies = [rng.choice("AB") for _ in range(80)]
        ref = play_pickleball_game(rallies, fmt, first="A")
        st = initial_state(fmt, "A")
        for i, w in enumerate(rallies[:len(ref["calls"])]):
            assert score_call(st, fmt) == ref["calls"][i]
            st = advance(st, w, fmt)
        assert st.sets == ((1, 0) if ref["winner"] == "A" else (0, 1))


def _brute_force(evidence, fmt, first):
    """Exact posteriors by enumerating every winner sequence (no skips)."""
    tot, pa = 0.0, [0.0] * len(evidence)
    for seq in itertools.product("AB", repeat=len(evidence)):
        st, lp = initial_state(fmt, first), 0.0
        for ev, w in zip(evidence, seq):
            lp += state_ll(st, ev, fmt) + dict(choice_ll(st, ev))[w]
            st = advance(st, w, fmt)
        p = math.exp(lp); tot += p
        for i, w in enumerate(seq):
            pa[i] += p * (w == "A")
    return [x / tot for x in pa]


def test_forward_backward_equals_brute_force():
    rng = random.Random(11)
    ev = [PointEvidence(p_a=rng.uniform(0.2, 0.9), server=Obs(rng.choice("AB"), 0.8), side=Obs(rng.choice(["deuce", "ad"]), 0.7),
                        call=Obs(rng.choice(["15-0", "30-15", "deuce"]), 0.6, 20, p_src=0.7)) for _ in range(9)]
    d = decode(ev, TENNIS, first_server="A", ends0=0)
    for a, b in zip(d.p_a, _brute_force(ev, TENNIS, "A")):
        assert abs(a - b) < 1e-9


def test_perfect_evidence_decodes_the_truth():
    _, W, first = _match()
    d = decode([PointEvidence(p_a=0.99 if w == "A" else 0.01) for w in W], TENNIS, first_server=first)
    assert d.winners == W and min(d.confidence) > 0.98


def test_next_server_fixes_a_wrong_point_guess():
    # A holds to love; the ball evidence wrongly favours B on point 4. B serving next is only possible if the game ended.
    ev = [PointEvidence(p_a=0.9)] * 3 + [PointEvidence(p_a=0.4), PointEvidence(p_a=0.5, server=Obs("B", 0.99))]
    assert independent_guess(ev)[3] == "B"
    d = decode(ev, TENNIS, first_server="A", ends0=0)
    assert d.winners[3] == "A" and d.confidence[3] > 0.9


@pytest.mark.parametrize(("field", "value", "unknown_prior"), [("server", "B", "first_server"), ("ends", 0, "ends0")])
def test_soft_cue_after_third_game_can_flip_a_weak_point(field, value, unknown_prior):
    # Two completed games establish 1-1. A leads the third 40-0, but the ball evidence leans B on game point.
    evidence = [PointEvidence(confirmed=w) for w in "AAAABBBB"] + [PointEvidence(p_a=0.98)] * 3
    evidence += [PointEvidence(p_a=0.45), PointEvidence(p_a=0.30), PointEvidence(p_a=0.20)]
    game_point = 11
    following = game_point + 1
    start = dict(first_server="A", ends0=0)
    before_game_point = ScoreState(games=(1, 1), pts=(3, 0), server="A", ends=1)
    if_b_won = ScoreState(games=(1, 1), pts=(3, 1), server="A", ends=1)
    if_a_won = ScoreState(games=(2, 1), server="B", ends=0)

    no_cue = decode(evidence, TENNIS, **start)
    assert independent_guess(evidence)[game_point] == no_cue.winners[game_point] == "B"
    assert no_cue.p_a[game_point] == pytest.approx(0.45)
    assert no_cue.states[game_point:following + 1] == [before_game_point, if_b_won]

    def with_cue(acc, p_src=1.0):
        case = evidence.copy()
        case[following] = replace(case[following], **{field: Obs(value, acc, p_src=p_src)})
        return case

    neutral = decode(with_cue(0.5), TENNIS, **start)
    assert neutral.winners == no_cue.winners
    assert neutral.p_a == pytest.approx(no_cue.p_a)

    unanchored = decode(with_cue(0.65), TENNIS, **{**start, unknown_prior: None})
    assert unanchored.winners[game_point] == "B"
    assert unanchored.p_a[game_point] == pytest.approx(no_cue.p_a[game_point])

    low_source = decode(with_cue(0.65, p_src=0.05), TENNIS, **start)
    assert low_source.winners[game_point] == "B"
    assert no_cue.p_a[game_point] < low_source.p_a[game_point] < 0.5

    corrected = decode(with_cue(0.65), TENNIS, **start)
    assert corrected.winners == list("AAAABBBBAAAABB")
    assert corrected.p_a[game_point] > 0.55
    assert corrected.states[8] == ScoreState(games=(1, 1), server="A", ends=1)
    assert corrected.states[game_point:following + 2] == [before_game_point, if_a_won, replace(if_a_won, pts=(0, 1))]
    assert corrected.states == replay(corrected.winners, TENNIS, **start)

    locked_evidence = with_cue(0.99)
    locked_evidence[game_point] = replace(locked_evidence[game_point], confirmed="B")
    locked = decode(locked_evidence, TENNIS, **start)
    assert locked.winners[game_point] == "B"
    assert locked.confidence[game_point] == pytest.approx(1.0)
    assert locked.p_a[game_point] == pytest.approx(0.0)
    assert locked.states[game_point:following + 1] == [before_game_point, if_b_won]
    assert locked.states == replay(locked.winners, TENNIS, **start)


def test_spoken_call_fixes_a_wrong_point_guess():
    call = Obs(canonical_call(parse_callout("30-0")), 0.95, 20)
    d = decode([PointEvidence(p_a=0.8), PointEvidence(p_a=0.45), PointEvidence(p_a=0.5, call=call)], TENNIS, first_server="A", ends0=0)
    assert d.winners[:2] == ["A", "A"]


def test_foreign_call_with_low_source_weight_cannot_flip_the_score():
    foreign = Obs("0-30", 0.95, 20, p_src=0.05)
    d = decode([PointEvidence(p_a=0.8), PointEvidence(p_a=0.8), PointEvidence(p_a=0.5, call=foreign)], TENNIS, first_server="A", ends0=0)
    assert d.winners[:2] == ["A", "A"]
    trusted = Obs("0-30", 0.95, 20)
    d = decode([PointEvidence(p_a=0.8), PointEvidence(p_a=0.8), PointEvidence(p_a=0.5, call=trusted)], TENNIS, first_server="A", ends0=0)
    assert d.winners[:2] == ["B", "B"]       # same call treated as ours does move it: the weight is what protects us


def test_let_segment_is_skipped():
    ev = [PointEvidence(p_a=0.9), PointEvidence(p_a=0.5, p_point=0.05), PointEvidence(p_a=0.9, side=Obs("ad", 0.95))]
    d = decode(ev, TENNIS, first_server="A", ends0=0)
    assert d.winners[1] == "skip" and d.p_skip[1] > 0.9
    assert all(0 <= a + s <= 1 + 1e-9 for a, s in zip(d.p_a, d.p_skip))


def test_confirm_loop_reaches_threshold_and_contradictions_raise():
    _, W, first = _match()
    rng = random.Random(5)
    ev = [PointEvidence(p_a=(0.75 if (w == "A") == (rng.random() > 0.2) else 0.25)) for w in W]
    d, asked = confirm_loop(ev, TENNIS, W, 0.999, first_server=first)
    assert d.winners == W and min(d.confidence) >= 0.999 and 0 < len(asked) < len(W)
    with pytest.raises(ValueError):             # 48 confirmed points = 6-0 6-0; a 49th confirmed point is impossible
        decode([PointEvidence(confirmed="A")] * 49, TENNIS, first_server="A", ends0=0)


def test_final_score_constraint_and_canonical_calls():
    assert canonical_call(parse_callout("treinta quince")) == "30-15"
    assert canonical_call(parse_callout("40 iguales")) == "deuce"
    assert canonical_call(parse_callout("ventaja resto")) == "ad out"
    assert canonical_call(parse_callout("30-15")) == "30-15"     # Whisper writes digits
    _, W, first = _match()
    ev = [PointEvidence(p_a=0.6 if w == "A" else 0.4) for w in W]
    assert decode(ev, TENNIS, first_server=first, final=(2, 0)).states[-1].sets == (2, 0)


def test_callout_gate_rules():
    win, live = (10.0, 25.0), [(0.0, 9.0), (26.0, 40.0)]
    ours = CalloutCandidate(t=15, call="30-15", speaker_llr=2.0, distance_llr=0.5, speaker_team="A")
    r = gate_callout(ours, win, live, server_team="A", legal_calls={"30-15", "15-30"})
    assert r.accepted and r.p_src > 0.9 and r.obs.p_src == r.p_src
    assert gate_callout(CalloutCandidate(t=30, call="30-15"), win, live).reasons == ("during_our_live_rally",)
    assert gate_callout(CalloutCandidate(t=5.0, call="30-15"), win, []).reasons == ("outside_between_point_window",)
    far = CalloutCandidate(t=15, call="30-15", speaker_llr=-3.0, distance_llr=-1.0)
    assert gate_callout(far, win, live).reasons == ("source_not_our_players",)
    rcv = gate_callout(CalloutCandidate(t=15, call="30-15", speaker_llr=1.0, speaker_team="B"), win, live, server_team="A")
    assert rcv.accepted and "called_by_receiving_team" in rcv.reasons
    illegal = gate_callout(ours, win, live, server_team="A", legal_calls={"0-0"})
    assert not illegal.accepted and "not_a_legal_score_for_our_match" in illegal.reasons


def test_flag_mismatches_keeps_the_players_call():
    ev = [PointEvidence(p_a=0.97), PointEvidence(p_a=0.97), PointEvidence(p_a=0.5, call=Obs("15-15", 0.3, 20))]
    d = decode(ev, TENNIS, first_server="A", ends0=0)
    assert d.winners[:2] == ["A", "A"] and flag_mismatches(d, ev, TENNIS) == [(2, "15-15", "30-0")]


# ---------------------------------------------------------------- score anchors (MD v0.6)

def test_parse_anchor_us_them_with_serving_toggle():
    a = parse_anchor("Us 5 – Them 4, 30-15, we serve", 120.0)
    assert (a.games, a.pts, a.server, a.t) == ((5, 4), ("30", "15"), "us", 120.0)
    b = parse_anchor("sets 1-0, Us 2 - Them 1, deuce, serving: them", 5.0)
    assert (b.sets, b.games, b.pts, b.server) == ((1, 0), (2, 1), "deuce", "them")
    assert parse_anchor("ad us", 1.0).pts == "ad us" and parse_anchor("hello", 1.0) is None


def test_anchor_is_a_hard_constraint_both_ways():
    # weak, wrong evidence everywhere; one anchor "Us 1 - Them 0, 0-0, they serve" before point 5 forces A to win game 1
    ev = [PointEvidence(p_a=0.3)] * 8
    free = decode(ev, TENNIS, first_server="A", ends0=0)
    assert free.winners[:4] == ["B"] * 4
    d = decode(ev, TENNIS, first_server="A", ends0=0, anchors={4: Anchor(t=0, sets=(0, 0), games=(1, 0), pts=("0", "0"), server="them")})
    assert d.winners[:4] == ["A"] * 4 and d.states[4].games == (1, 0)    # backwards from the anchor
    assert d.winners[4:] == ["B"] * 4                                  # forwards: evidence still decides after it


def test_partial_anchor_and_final_set_scores():
    _, W, first = _match()
    ev = [PointEvidence(p_a=0.55 if w == "A" else 0.45, server=Obs(s.server, 0.98)) for w, s in zip(W, replay(W, TENNIS, first_server=first))]
    d = decode(ev, TENNIS, final=(2, 0), set_scores=[(6, 1), (6, 2)])
    games_end_set1 = [s.games for s, n in zip(d.states, d.states[1:]) if n.sets == (1, 0) and s.sets == (0, 0)]
    assert d.states[-1].sets == (2, 0) and games_end_set1 and games_end_set1[0] in ((5, 1),)
    part = decode(ev, TENNIS, anchors={50: Anchor(t=0, sets=(1, 0))})                # "second set" only
    assert part.states[50].sets == (1, 0)


def test_conflicting_anchors_are_reported_not_resolved():
    ev = [PointEvidence(p_a=0.5)] * 10
    anchors = {2: Anchor(t=2, games=(0, 0), pts=("30", "0")), 4: Anchor(t=4, games=(0, 0), pts=("0", "15"))}   # can't go 30-0 -> 0-15
    with pytest.raises(ScoreConflict):
        decode(ev, TENNIS, first_server="A", ends0=0, anchors=anchors)
    conf = anchor_conflicts(ev, TENNIS, anchors, first_server="A", ends0=0)
    assert conf and conf[0][0] == "anchor_anchor"
    with pytest.raises(ScoreConflict):
        attach_anchors([Anchor(t=10, games=(1, 0)), Anchor(t=10.2, games=(0, 1))], [0.0, 10.0, 20.0])


def test_anchor_vs_callout_conflict_is_shown():
    heard = Obs("0-30", 0.95, 20)                         # players called 0-30 (server first), the user anchored 30-0 for A
    ev = [PointEvidence(p_a=0.5), PointEvidence(p_a=0.5), PointEvidence(p_a=0.5, call=heard), PointEvidence(p_a=0.5)]
    anchors = {2: Anchor(t=2, games=(0, 0), pts=("30", "0"))}
    conf = anchor_conflicts(ev, TENNIS, anchors, first_server="A", ends0=0)
    assert ("anchor_call", anchors[2], 2, "0-30", "30-0") in conf


def test_add_anchor_reports_changes_and_next_check():
    _, W, first = _match()
    rng = random.Random(9)
    ev = [PointEvidence(p_a=(0.7 if (w == "A") == (rng.random() > 0.25) else 0.3)) for w in W[:24]]
    S = replay(W, TENNIS, first_server=first)
    st = S[12]
    new = Anchor(t=12.0, sets=st.sets, games=st.games, pts=tuple(["0", "15", "30", "40"][x] for x in st.pts), server="us" if st.server == "A" else "them")
    r = add_anchor(ev, TENNIS, {}, new, [float(i) for i in range(24)], first_server=first)
    assert not r["conflicts"] and r["decoded"].states[12].games == st.games
    assert r["summary"].startswith("Updated") and r["next_check"] is not None and ev[r["next_check"]].confirmed is None
