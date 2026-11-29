"""Structural evidence beyond audio: serve side, server, and changes of end.

All cases use invented winner sequences and invented observations -- no video, no private
fixtures. Every check asserted here carries a numeric confidence (0-1).
"""
import pytest

from opencourtvision.scoring.formats import get_format
from opencourtvision.scoring.rules import Obs, PointEvidence, replay, serve_side
from opencourtvision.scoring.structural import (
    check_ends,
    check_serve_side,
    check_server,
    observations_from_evidence,
    replay_with_structural_checks,
    structural_final,
)


def _w(winner, conf=0.9):
    return dict(winner=winner, winner_confidence=conf)


def _obs_from_states(states, fmt):
    """Observations that agree with the replayed states (side/server/ends before each point)."""
    return [dict(side=serve_side(st, fmt), server=st.server, ends=st.ends) for st in states]


def test_individual_checks_carry_numeric_confidence():
    fmt = get_format("tennis", "advantage")
    st = replay(["A"], fmt)[0]  # before point 1: A serves from deuce, ends 0
    assert check_serve_side(st, "deuce", fmt)["agrees"] is True
    assert check_serve_side(st, "deuce", fmt)["confidence"] == pytest.approx(0.9)
    assert check_serve_side(st, "ad", fmt)["agrees"] is False
    assert check_serve_side(st, "ad", fmt)["confidence"] == 0.0
    assert check_serve_side(st, None, fmt)["agrees"] is None
    assert check_server(st, "A")["agrees"] is True
    assert check_server(st, "B")["agrees"] is False
    assert check_ends(st, 0)["agrees"] is True
    assert check_ends(st, 1)["agrees"] is False
    assert check_ends(st, 1)["confidence"] == pytest.approx(0.5)  # soft: changeovers are unreliable


def test_deuce_ad_alternation_agrees():
    fmt = get_format("tennis", "advantage")
    winners = [_w("A")] * 4
    states = replay([w["winner"] for w in winners], fmt)[:-1]
    obs = _obs_from_states(states, fmt)
    assert [o["side"] for o in obs] == ["deuce", "ad", "deuce", "ad"]
    rows = replay_with_structural_checks(winners, obs, fmt=fmt)
    assert all(r["verified"] for r in rows)
    assert all(r["structural_confidence"] == 1.0 for r in rows)
    assert all(c["agrees"] for r in rows for c in r["structural"].values())
    assert all(r["score_confidence"] == pytest.approx(0.9) for r in rows)
    assert rows[-1]["score_after"]["games"] == [1, 0]


def test_serve_side_conflict_forces_abstention():
    fmt = get_format("tennis", "advantage")
    winners = [_w("A")] * 4
    states = replay([w["winner"] for w in winners], fmt)[:-1]
    obs = _obs_from_states(states, fmt)
    obs[1]["side"] = "deuce"  # point 2 must be served from ad
    rows = replay_with_structural_checks(winners, obs, fmt=fmt)
    assert rows[0]["verified"] is True
    assert rows[1]["verified"] is False and rows[1]["note"] == "structural_conflict_serve_side"
    assert rows[1]["score_confidence"] == 0.0 and rows[1]["structural_confidence"] == 0.0
    assert rows[1]["structural"]["serve_side"]["confidence"] == 0.0
    assert rows[2]["verified"] is False  # the score stays withheld
    fin = structural_final(rows)
    assert fin["measured"] is False and fin["sets"] is None
    assert "structural conflict at point 2" in fin["reason"]


def test_server_change_per_game():
    fmt = get_format("tennis", "advantage")
    winners = [_w("A")] * 4 + [_w("B")] * 4
    states = replay([w["winner"] for w in winners], fmt)[:-1]
    obs = _obs_from_states(states, fmt)
    assert [o["server"] for o in obs] == ["A"] * 4 + ["B"] * 4
    rows = replay_with_structural_checks(winners, obs, fmt=fmt)
    assert all(r["verified"] for r in rows)
    # the server did not change after game 1: hard conflict, score withheld from there
    obs[4]["server"] = "A"
    rows = replay_with_structural_checks(winners, obs, fmt=fmt)
    assert rows[4]["note"] == "structural_conflict_server" and rows[4]["verified"] is False
    assert rows[4]["structural"]["server"]["confidence"] == 0.0


def test_end_changes_after_odd_games():
    fmt = get_format("tennis", "advantage")
    winners = [_w("A")] * 4 + [_w("B")] * 4
    states = replay([w["winner"] for w in winners], fmt)[:-1]
    obs = _obs_from_states(states, fmt)
    assert [o["ends"] for o in obs] == [0] * 4 + [1] * 4  # ends change after game 1 (odd)
    rows = replay_with_structural_checks(winners, obs, fmt=fmt)
    assert all(r["verified"] for r in rows)
    # a missed end change only lowers confidence: changeovers are unreliable, so the
    # replayed score stands, doubted
    obs[5]["ends"] = 0
    rows = replay_with_structural_checks(winners, obs, fmt=fmt)
    assert rows[5]["verified"] is True and rows[5]["note"] == "structural_ends_mismatch"
    assert rows[5]["score_confidence"] == pytest.approx(0.5)
    assert rows[5]["structural_confidence"] == 0.5
    assert rows[6]["score_confidence"] == pytest.approx(0.5)  # the doubt persists
    fin = structural_final(rows)
    assert fin["measured"] is True and fin["confidence"] == pytest.approx(0.5)


def test_tiebreak_end_changes_every_six_points():
    fmt = get_format("tennis", "advantage")
    to_six_all = (["A"] * 4 + ["B"] * 4) * 6
    tb = ["A", "B"] * 5 + ["A", "A"]
    seq = to_six_all + tb
    winners = [_w(w) for w in seq]
    states = replay(seq, fmt)[:-1]
    obs = _obs_from_states(states, fmt)
    tb_states = states[48:]
    assert [s.ends for s in tb_states[:6]] == [tb_states[0].ends] * 6
    assert [s.ends for s in tb_states[6:]] == [1 - tb_states[0].ends] * 6
    assert [o["side"] for o in obs[48:]] == ["deuce", "ad"] * 6  # side still alternates per point
    rows = replay_with_structural_checks(winners, obs, fmt=fmt)
    assert all(r["verified"] for r in rows)
    assert rows[-1]["score_after"]["sets"] == [1, 0]
    # an ends observation that misses the 6-point change only doubts the score
    bad = [dict(o) for o in obs]
    bad[48 + 7]["ends"] = 1 - tb_states[7].ends
    rows = replay_with_structural_checks(winners, bad, fmt=fmt)
    assert rows[48 + 7]["verified"] is True
    assert rows[48 + 7]["note"] == "structural_ends_mismatch"
    assert rows[48 + 7]["score_confidence"] == pytest.approx(0.5)


def test_deciding_point_side_is_not_determined_by_the_score():
    fmt = get_format("tennis", "no_ad")
    winners = [_w("A"), _w("B"), _w("A"), _w("B"), _w("A"), _w("B"), _w("A")]
    states = replay([w["winner"] for w in winners], fmt)[:-1]
    assert serve_side(states[6], fmt) is None  # 3-3 under no-ad: receivers choose the side
    obs = _obs_from_states(states, fmt)
    obs[6]["side"] = "ad"  # the receivers chose ad; the score says nothing about it
    rows = replay_with_structural_checks(winners, obs, fmt=fmt)
    assert rows[6]["verified"] is True
    assert rows[6]["structural"]["serve_side"]["agrees"] is None
    assert rows[6]["score_after"]["games"] == [1, 0]


def test_observations_from_evidence():
    ev = [PointEvidence(server=Obs("A", 0.95), side=Obs("deuce", 0.9), ends=Obs(0, 0.7)),
          PointEvidence(server=Obs("A", 0.95))]
    obs = observations_from_evidence(ev)
    assert obs[0] == {"side": "deuce", "side_confidence": 0.9, "server": "A", "server_confidence": 0.95,
                      "ends": 0, "ends_confidence": 0.7}
    assert obs[1] == {"server": "A", "server_confidence": 0.95}
    assert observations_from_evidence([]) == []
