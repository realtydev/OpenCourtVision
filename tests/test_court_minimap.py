"""Synthetic review geometry and presentation time checks."""

import numpy as np
import pytest

from opencourtvision.ball.physics3d import Camera
from opencourtvision.research.unconstrained.court_calibration import MAX_FIT_AGE_S, CourtPose
from opencourtvision.research.unconstrained.court_minimap import (
    MinimapBall,
    MinimapSample,
    minimap_samples,
    render_court_minimap,
)
from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, ViewCalibration


def test_map_uses_exact_source_times_and_current_calibration():
    camera = Camera.look_at([5.485, -12, 6], [5.485, 12, 0], 900, (1280, 720))
    t0 = 41.0
    times = (t0, t0 + 0.031, t0 + 0.09, t0 + MAX_FIT_AGE_S + 0.1)
    uv = camera.project([4.0, 17.0, 0.0])
    x, y = uv
    boxes = np.array([[x - 10, y - 30, x + 10, y, 0.9], [-30, -20, -10, -5, 0.85]])
    view = CourtView(
        tuple(CourtSample(t, player_boxes_px=boxes) for t in times),
        np.empty((0,)), camera.K, camera.image_size, 8.0,
    )
    pose = CourtPose(camera, t0, 0.1)
    calibration = ViewCalibration((pose, pose, None, pose), (), None)
    ball_at = {times[0]: MinimapBall((1.0, 21.0), True), times[1]: MinimapBall((1.5, 20.0), False)}
    rows = minimap_samples(view, calibration, ball_at=ball_at)

    assert tuple(row.source_t_s for row in rows) == times
    for row in rows[:2]:
        np.testing.assert_allclose(row.players_m, [(4.0, 17.0)])
        assert row.ball == ball_at[row.source_t_s]
    assert rows[2:] == tuple(MinimapSample(t) for t in times[2:])
    with pytest.raises(ValueError, match="source exposure time"):
        minimap_samples(view, calibration, ball_at={times[0] + view.offset_s: ball_at[times[0]]})


def test_panel_preserves_evidence_and_never_bridges_missing_or_distant_samples():
    first = MinimapSample(7.0, ball=MinimapBall((0.0, 22.0), True))
    next_measured = MinimapSample(7.1, ball=MinimapBall((8.0, 22.0), True))
    next_interpolated = MinimapSample(7.1, ball=MinimapBall((8.0, 22.0), False))
    after_gap = MinimapSample(7.4, ball=next_measured.ball)

    solid = render_court_minimap([first, next_measured], 7.1)
    dashed = render_court_minimap([first, next_interpolated], 7.1)
    no_trail = render_court_minimap([next_measured], 7.1)
    assert solid.shape == (360, 280, 3)
    assert not np.array_equal(solid, dashed)
    assert not np.array_equal(solid, no_trail)
    assert not np.array_equal(dashed, no_trail)
    np.testing.assert_array_equal(
        no_trail, render_court_minimap([first, MinimapSample(7.04), next_measured], 7.1),
    )
    np.testing.assert_array_equal(
        render_court_minimap([after_gap], 7.4), render_court_minimap([first, after_gap], 7.4),
    )
    with pytest.raises(ValueError, match="exact source exposure"):
        render_court_minimap([first, next_measured], 7.05)
