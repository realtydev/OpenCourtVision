"""Check hit and bounce scoring with invented events and source origins."""

import pytest

from tools.ball_tracker.event_harness import merge_event, score_bounces, score_hits, summarise_bounces, summarise_event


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



def _bounce(t):
    return {"kind": "bounce", "t": t, "x": 100.0}


def _shot(t, *, bounce_t=None, y=19):
    return {"t": t, "result": "In", "bounce_xy": (3, y), "bounce_t": bounce_t}


def test_bounce_timing_rounds_after_converting_from_source_seconds():
    rows = score_bounces([_bounce(0.5)], [_shot(10.0, bounce_t=10.5), {"t": 11.0}], t0=10, fps=30)
    summary = summarise_bounces(*rows)
    assert summary["shot_window"]["recall"] == 1
    assert summary["timing"]["recall_pm1"] == summary["timing"]["recall_pm3"] == 1
    assert summary["timing"]["timing_err_med_frames"] == 0


@pytest.mark.parametrize("time", [0.525, 0.2])
def test_untimed_bounce_contributes_to_window_coverage_only(time):
    rows = score_bounces([_bounce(time)], [_shot(10.0), {"t": 11.0}], t0=10, fps=30)
    summary = summarise_bounces(*rows)
    assert summary["shot_window"]["recall"] == 1
    assert summary["timing"]["n"] == 0
    assert summary["timing"]["recall_pm1"] is None
    assert summary["timing"]["recall_pm3"] is None
    assert summary["timing"]["timing_err_med_frames"] is None


def test_timed_denominator_excludes_untimed_windows_across_clips():
    first = score_bounces(
        [_bounce(0.5), _bounce(1.5)],
        [_shot(10, bounce_t=10.5, y=4), _shot(11, y=4)],
        t0=10, fps=30,
    )
    second = score_bounces([_bounce(1.2)], [_shot(21, bounce_t=21.5, y=4)], t0=20, fps=30)
    summary = summarise_bounces(*(merge_event(a, b) for a, b in zip(first, second)))
    assert summary["shot_window"]["by_depth"]["near"] == {"n": 3, "covered": 3, "recall": 1}
    timing = summary["timing"]
    assert timing["n"] == timing["by_depth"]["near"]["n"] == 2
    assert timing["recall_pm1"] == timing["recall_pm3"] == timing["by_depth"]["near"]["recall_pm3"] == 0.5
    assert timing["timing_err_med_frames"] == 0


def test_timed_bounce_matching_uses_one_prediction_once_across_shot_windows():
    signals = [_bounce(1.0), {"kind": "hit", "t": 1.05, "x": 100}]
    shots = [_shot(10.0, bounce_t=10 + 29 / 30), _shot(11.0, bounce_t=11 + 2 / 30, y=4)]
    summary = summarise_bounces(*score_bounces(iter(signals), iter(shots), t0=10, fps=30))
    assert summary["shot_window"]["recall"] == 0.5
    assert summary["timing"]["recall_pm1"] == summary["timing"]["recall_pm3"] == 0.5
    assert summary["timing"]["by_depth"]["far"]["timing_err_med_frames"] == 1
    assert summary["timing"]["by_depth"]["near"]["timing_err_med_frames"] is None
