import numpy as np
import pytest

from benchmarks.reel_projected_bench import FPS, N, scene_truth, score_moment
from benchmarks.reel_tracking_bench import HEIGHT, WIDTH, frames_for_scene


def test_visibility_labels_match_the_rendered_synthetic_source():
    truth, visible = scene_truth("near_white_occluded")
    for i, frame in enumerate(frames_for_scene("reel_near_white_occluded", truth)):
        x, y = truth[i].astype(int)
        expected = (226, 235, 235) if visible[i] else (90, 90, 90)
        assert tuple(frame[y, x]) == expected
    assert FPS == 60 and N == 150 and visible.sum() == 93


def test_visible_crop_coverage_counts_misses_and_excludes_occlusion():
    truth, visible = scene_truth("near_white_occluded")
    positions = [None if shown else center.tolist() for shown, center in zip(visible, truth, strict=True)]
    # Output is the identical source image, with the final crop sliding above
    # the ball on one visible frame. All visible tracker positions are absent.
    offsets = np.zeros(N)
    offsets[0] = truth[0, 1] + 1
    plan = dict(cw0=WIDTH, win_x=np.zeros(N), sw=np.full(N, WIDTH), sh=np.full(N, HEIGHT),
                ox=np.zeros(N), oy=offsets)
    moment = dict(name="near_white_occluded", positions_source_px=positions, render_transform=plan, wide=False)
    result = score_moment(moment, (WIDTH, HEIGHT), 0.5)
    assert result["visible_frames"] == 93
    assert result["inside_frames"] == 92
    assert result["matched_visible_positions"] == 0
    assert result["positions_on_hidden_frames"] == 57
    assert result["mean_matched_error_px"] is None
    moment["positions_source_px"].pop()
    with pytest.raises(ValueError, match="expected 150 tracker frames"):
        score_moment(moment, (WIDTH, HEIGHT), 0.5)
