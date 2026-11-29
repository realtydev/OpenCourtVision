"""Check hit scoring on invented contact times with a known source origin."""

from tools.ball_tracker.event_harness import score_hits, summarise_event


def test_one_prediction_does_not_cover_two_overlapping_hit_windows():
    events = [{"kind": "hit", "t": 1.0}]
    shots = [{"t": 10 + frame / 30} for frame in (29, 31)]

    summary = summarise_event(score_hits(events, shots, t0=10, fps=30, y_net=280))

    assert summary["n"] == 2
    assert summary["recall"] == summary["recall_pm1"] == summary["recall_pm3"] == 0.5


def test_hit_matching_maximizes_matches_before_minimizing_offset():
    events = [
        {"kind": "hit", "t": 101 / 30},
        {"kind": "bounce", "t": 103 / 30},
        {"kind": "hit", "t": 96 / 30},
    ]
    shots = [
        {"t": 10 + 103 / 30, "hit_xy": [2., 20.]},
        {"t": 10 + 100 / 30, "hit_xy": [2., 5.]},
    ]

    summary = summarise_event(score_hits(iter(events), iter(shots), t0=10, fps=30, y_net=280, win=4))

    assert summary["recall"] == 1
    assert summary["recall_pm1"] == 0
    assert summary["recall_pm3"] == 0.5
    assert summary["by_depth"]["far"]["timing_err_med_frames"] == 2
    assert summary["by_depth"]["near"]["timing_err_med_frames"] == 4
