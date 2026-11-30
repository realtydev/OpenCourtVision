"""Server and serve side per serve from synthetic player tracks (R09)."""

import pytest

from benchmarks.eval_serve_position import CASES, NEGATIVES, evaluate, scenario
from opencourtvision.detection.serve_position import (
    CENTRE_X,
    COURT_L,
    load_tracks,
    segment_serve_times,
    serve_observation,
    serve_observations,
)
from opencourtvision.scoring.callouts import score_timeline, write_score_csv

EASY = [name for name in CASES if name != "central_receiver"]


@pytest.mark.parametrize("name", EASY)
def test_four_point_game_gives_the_server_and_alternating_sides(name):
    frames, serves, truth = scenario(name)
    got = serve_observations(load_tracks(frames), serves)
    assert [o["server"] for o in got] == [t["server"] for t in truth]
    assert [o["side"] for o in got] == ["deuce", "ad", "deuce", "ad"]
    assert all(o["server_confidence"] > 0.5 and o["side_confidence"] > 0.5 for o in got)


def test_benchmark_meets_the_synthetic_bar_and_never_guesses():
    result = evaluate()
    assert result["overall"]["server_accuracy"] >= 0.95
    assert result["overall"]["side_accuracy"] >= 0.97
    assert all(result[name]["server_accuracy"] >= 0.95 and result[name]["side_accuracy"] >= 0.97 for name in EASY)
    assert all(result[name]["server_wrong"] == 0 and result[name]["side_wrong"] == 0 for name in (*CASES, *NEGATIVES))


@pytest.mark.parametrize("name", NEGATIVES)
def test_missing_or_impossible_tracks_withhold_the_server(name):
    frames, serves, _ = scenario(name)
    assert all(o["server"] is None and o["ends"] is None for o in serve_observations(load_tracks(frames), serves))


@pytest.mark.parametrize(("server_xy", "receiver_xy", "side", "ends"), [
    ((CENTRE_X + 0.8, -0.3), (CENTRE_X - 3.2, COURT_L + 1.0), "deuce", 0),   # near server, image-right
    ((CENTRE_X - 0.8, -0.3), (CENTRE_X + 3.2, COURT_L + 1.0), "ad", 0),
    ((CENTRE_X - 0.8, COURT_L + 0.3), (CENTRE_X + 3.2, -1.0), "deuce", 1),   # far server, image-left
    ((CENTRE_X + 0.8, COURT_L + 0.3), (CENTRE_X - 3.2, -1.0), "ad", 1),
])
def test_deuce_is_each_players_right_facing_the_net(server_xy, receiver_xy, side, ends):
    obs = serve_observation({"A": server_xy, "B": receiver_xy})
    assert (obs["server"], obs["side"], obs["ends"]) == ("A", side, ends)


def test_a_player_inside_the_court_cannot_be_the_server():
    obs = serve_observation({"A": (CENTRE_X + 0.3, 3.0), "B": (CENTRE_X - 3.5, COURT_L + 0.2)})
    assert obs["server"] == "B" and obs["side"] == "deuce"


def test_unknown_server_still_reads_the_side_when_both_players_agree():
    obs = serve_observation({"A": (CENTRE_X + 2.0, -0.2), "B": (CENTRE_X - 2.1, COURT_L + 0.2)})
    assert obs["server"] is None and obs["side"] == "deuce"


def test_window_uses_frames_before_the_serve_not_after():
    frames = [{"t_s": t / 10, "players": {"A": {"court_xy": [CENTRE_X + 0.8, -0.3] if t < 50 else [CENTRE_X - 3, 5]},
                                          "B": {"court_xy": [CENTRE_X - 3.2, COURT_L + 1]}}} for t in range(80)]
    assert serve_observations(load_tracks(frames), [5.0])[0]["server"] == "A"


@pytest.mark.parametrize("frames", [
    {},
    [{"t_s": 1.0, "players": {}}, {"t_s": 1.0, "players": {}}],
    [{"t_s": 0.0, "players": {"C": {"court_xy": [1, 1]}}}],
    [{"t_s": 0.0, "players": {"A": {"court_xy": [1]}}}],
    [{"t_s": 0.0, "players": {"A": "near"}}],
])
def test_invalid_tracks_are_rejected(frames):
    with pytest.raises(ValueError):
        load_tracks(frames)


def _segs():
    return [dict(A=t - 4, B=t + 8, rallies=[dict(t0=t, t1=t + 6, hits=5)], fault_like=False, serve_only=False)
            for t in (10.0, 32.0, 54.0, 76.0)]


def test_score_timeline_is_unchanged_without_serves(tmp_path):
    rows = score_timeline(_segs(), {}, 0.0)
    assert all("server" not in r for r in rows)
    write_score_csv(rows, tmp_path / "t.csv")
    assert (tmp_path / "t.csv").read_text().splitlines()[0].endswith(",flag")


def test_score_timeline_carries_server_and_side_when_given(tmp_path):
    segs = _segs()
    assert segment_serve_times(segs) == [10.0, 32.0, 54.0, 76.0]
    frames, serves, _ = scenario("near_server")
    obs = serve_observations(load_tracks(frames), segment_serve_times(segs))
    rows = score_timeline(segs, {}, 0.0, serves=obs)
    assert [(r["server"], r["side"]) for r in rows] == [("A", "deuce"), ("A", "ad"), ("A", "deuce"), ("A", "ad")]
    write_score_csv(rows, tmp_path / "t.csv")
    lines = (tmp_path / "t.csv").read_text().splitlines()
    assert lines[0].endswith(",server,serve_side,server_confidence,serve_side_confidence")
    assert lines[2].split(",")[-4:-2] == ["A", "ad"]
