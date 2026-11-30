"""Issue #272: blind scoring -- serve side as the marker, callouts as belief, set score guaranteed.

Fixtures are synthetic: winner sequences are replayed through the rules machine and each point's
serve side / called score are read off the true state, then individual tests mutate one signal.
"""
import pytest

from opencourtvision.scoring.blind import BlindPoint, blind_score
from opencourtvision.scoring.formats import get_format, with_options
from opencourtvision.scoring.rules import replay, score_call, serve_side

FMT = get_format("tennis")            # advantage scoring, tiebreak at 6-6
NO_AD = get_format("tennis", "no_ad")


def points_from_winners(winners, fmt=FMT, first_server="A", calls=True):
    states = replay(winners, fmt, first_server)
    return [BlindPoint(server=states[i].server, winner=w,
                       serve_side=serve_side(states[i], fmt),
                       called=score_call(states[i], fmt) if calls else None)
            for i, w in enumerate(winners)]


def four_love(game_winners):
    """Winner sequence for a run of 4-0 games."""
    return [g for g in game_winners for _ in range(4)]


SET_6_4 = four_love(["A", "A", "B", "A", "B", "A", "B", "A", "B", "A"])


def test_clean_set_is_exact_and_all_locked():
    res = blind_score(points_from_winners(SET_6_4), FMT)
    assert res.set_score == (6, 4)
    assert res.sets == [(6, 4, True)]
    assert res.guaranteed is True
    assert all(g.determined and g.source == "outcomes" and not g.contested for g in res.games)
    assert all(p.status == "locked" for p in res.points)
    assert res.games[0].winner == "A" and res.games[2].winner == "B"


def test_clean_match_needs_no_callouts():
    res = blind_score(points_from_winners(SET_6_4, calls=False), FMT)
    assert res.set_score == (6, 4) and res.guaranteed is True
    assert all(p.status == "locked" for p in res.points)


def test_two_sets_assemble_in_order():
    winners = four_love(["A"] * 6) + four_love(["B"] * 6)
    res = blind_score(points_from_winners(winners), FMT)
    assert res.sets == [(6, 0, True), (0, 6, True)]
    assert res.set_score == (0, 6) and res.guaranteed is True


def test_abstained_point_recovered_by_verified_callout():
    # game 1: A 4-0. game 2 (B serves): B wins 4-1, but point 2's winner abstains.
    winners = ["A"] * 4 + ["B", "B", "A", "B", "B"]
    pts = points_from_winners(winners)
    pts[5] = BlindPoint(server=pts[5].server, winner=None,
                        serve_side=pts[5].serve_side, called=pts[5].called)
    res = blind_score(pts, FMT)
    assert res.points[5].status == "abstained" and res.points[5].shown_call is None
    assert res.points[6].status == "locked"          # the next honest call re-anchors the game
    g2 = res.games[1]
    assert g2.determined and g2.winner == "B" and g2.source == "callout"
    assert res.guaranteed is True and res.set_score == (1, 1)


def test_abstained_point_without_callout_leaves_game_undetermined():
    winners = ["A"] * 4 + ["B", "B", "A", "B", "B"]
    pts = points_from_winners(winners, calls=False)
    pts[5] = BlindPoint(server=pts[5].server, winner=None, serve_side=pts[5].serve_side)
    res = blind_score(pts, FMT)
    assert res.points[5].status == "abstained"
    assert all(p.status == "held" for p in res.points[6:])
    g2 = res.games[1]
    assert not g2.determined and g2.winner is None
    assert res.guaranteed is False
    assert res.sets == [(1, 0, False)] and res.set_score == (1, 0)   # only the determined game counts


def test_misremembered_call_is_held_not_adopted():
    winners = ["A"] * 4
    pts = points_from_winners(winners)
    # before point 3 the true call is "30-0"; the players call "40-0" (they misremember).
    assert pts[2].called == "30-0"
    pts[2] = BlindPoint(server=pts[2].server, winner="A", serve_side=pts[2].serve_side, called="40-0")
    res = blind_score(pts, FMT)
    assert res.points[2].status == "held" and res.points[2].shown_call == "30-0"
    # point 4's honest call ("40-0" before it, total 3 = serves seen) re-anchors and the game lands.
    assert res.points[3].status == "locked"
    assert res.games[0].determined and res.games[0].source == "callout"


def test_wrong_call_on_last_point_leaves_game_undetermined():
    winners = ["A"] * 4
    pts = points_from_winners(winners)
    pts[3] = BlindPoint(server=pts[3].server, winner="A", serve_side=pts[3].serve_side, called="15-0")
    res = blind_score(pts, FMT)
    assert res.points[3].status == "held"
    assert not res.games[0].determined and res.guaranteed is False
    assert all(p.shown_call != "15-0" for p in res.points[1:])


def test_serve_side_conflict_holds_the_game():
    winners = ["A"] * 4
    pts = points_from_winners(winners, calls=False)
    wrong = "ad" if pts[1].serve_side == "deuce" else "deuce"
    pts[1] = BlindPoint(server=pts[1].server, winner="A", serve_side=wrong)
    res = blind_score(pts, FMT)
    assert res.points[0].status == "locked"
    assert res.points[1].status == "held" and res.games[0].contested is True
    assert all(p.status == "held" for p in res.points[2:])
    assert not res.games[0].determined and res.guaranteed is False


def test_missed_point_breaks_parity_not_the_score():
    ref = points_from_winners(["A"] * 4, calls=False)
    pts = [ref[0], ref[2], ref[3]]                    # the second serve was never observed
    res = blind_score(pts, FMT)
    assert res.points[0].status == "locked" and res.points[0].shown_call == "15-0"
    assert res.points[1].status == "held"             # its side belongs to a later point count
    assert not res.games[0].determined and res.guaranteed is False


def test_clean_tiebreak_set_is_exact():
    winners = four_love(["A", "B"] * 6) + ["A", "B", "A", "B", "A", "B", "A", "A", "A", "A"]
    res = blind_score(points_from_winners(winners), FMT)
    assert res.sets == [(7, 6, True)] and res.set_score == (7, 6)
    assert res.guaranteed is True and all(p.status == "locked" for p in res.points)
    assert res.games[-1].winner == "A" and res.games[-1].points == 10


def test_no_ad_deciding_point_has_no_side_to_check():
    winners = ["A", "B", "A", "B", "A", "B", "A"]     # 3-3 is the golden point; A takes it
    pts = points_from_winners(winners, fmt=NO_AD)
    assert pts[6].serve_side is None                  # the rules give no side on a deciding point
    res = blind_score(pts, NO_AD)
    assert res.games[0].determined and res.games[0].winner == "A"
    assert all(p.status == "locked" for p in res.points)


def test_empty_and_wrong_system():
    res = blind_score([], FMT)
    assert res.set_score == (0, 0) and res.guaranteed is True and res.points == []
    with pytest.raises(ValueError):
        blind_score(points_from_winners(["A"]), get_format("pickleball"))


def test_callout_contradicting_locked_winners_cannot_reanchor():
    # Alex's case on the #285 review: points 1-2 lock at 15-0, 30-0 for A; point 3's
    # winner abstains; before point 4 the players call "0-40". The call matches the
    # serve count and parity but contradicts both locked winners, so it must not
    # re-anchor the game, award it to B, or mark the set score guaranteed.
    pts = [BlindPoint(server="A", winner="A", serve_side="deuce"),
           BlindPoint(server="A", winner="A", serve_side="ad"),
           BlindPoint(server="A", winner=None, serve_side="deuce"),
           BlindPoint(server="A", winner="B", serve_side="ad", called="0-40")]
    res = blind_score(pts, FMT)
    assert res.points[0].status == "locked" and res.points[1].status == "locked"
    assert res.points[3].status == "held"
    g = res.games[0]
    assert not g.determined and g.winner is None and g.source is None
    assert res.guaranteed is False
    assert res.sets == [(0, 0, False)] and res.set_score == (0, 0)


def test_no_tiebreak_format_set_runs_past_7_6():
    # Alex's second case on the #285 review: padel with tiebreak="none", fully
    # observed. Alternating 4-0 games to 6-6, then A takes two more: the rules
    # replay finishes ONE set 8-6; 7-6 must not be treated as a set win.
    fmt = with_options(get_format("padel"), tiebreak="none")
    winners = four_love(["A", "B"] * 6 + ["A", "A"])
    res = blind_score(points_from_winners(winners, fmt=fmt), fmt)
    assert res.sets == [(8, 6, True)]
    assert res.set_score == (8, 6) and res.guaranteed is True
    assert all(g.determined for g in res.games)
