"""Synthetic inputs for the optional native far-court pass."""

import numpy as np
import pytest

from opencourtvision.ball import physics3d
from opencourtvision.research.unconstrained.court_ball import _native_far_roi, track_native


def _camera():
    return physics3d.Camera.look_at([5.485, -12, 6], [5.485, 12, 0], 900, (1280, 720))


def test_crop_preserves_native_pixels_and_passes_competing_source_candidates_to_the_flight_fit(monkeypatch):
    cam = _camera()
    x, y, w, h = _native_far_roi(cam)
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    following = frame.copy()
    frame[y + 5, x + 3] = (17, 31, 41)
    following[y + 5, x + 3] = (61, 71, 83)
    frames = [frame, following]

    class Tracker:
        def run(self, received, batch):
            assert batch == 8
            if received is frames:
                return [[(x + 3.5, y + 5, 0.8)], []], 0
            assert all(row.shape == (h, w, 3) for row in received)
            assert all(np.shares_memory(src, crop) for src, crop in zip(frames, received))
            assert tuple(received[0][5, 3]) == (17, 31, 41)
            assert tuple(received[1][5, 3]) == (61, 71, 83)
            return [[(3, 5, 0.99), (30, 40, 0.65)], [(31, 41, 0.7)]], 0

    def fit(camera, candidates, config):
        assert camera is cam and config.fps == 30
        return {"candidates": candidates}

    monkeypatch.setattr(physics3d, "track", fit)
    times = [12.5, 12.5 + 1 / 30 + 0.0001]
    tracker = Tracker()
    baseline = track_native(tracker, frames, times, cam, physics3d.Config())
    paired = track_native(tracker, frames, times, cam, physics3d.Config(), far_pass=True, include_raw=True)
    assert "raw_pos" not in baseline
    np.testing.assert_allclose(paired["raw_pos"], [[x + 3.5, y + 5], [x + 31, y + 41]])
    np.testing.assert_array_equal(paired["times_s"], times)
    np.testing.assert_array_equal(baseline["candidates"][:, 0], [
        [x + 3.5, y + 5, 0.8], [np.nan, np.nan, np.nan],
    ])
    np.testing.assert_allclose(paired["candidates"], [
        [[x + 3.5, y + 5, 0.8], [x + 30, y + 40, 0.65]],
        [[x + 31, y + 41, 0.7], [np.nan, np.nan, np.nan]],
    ])


def test_checked_flights_recover_a_far_ball_through_stronger_static_clutter():
    cam = _camera()
    x, y, w, h = _native_far_roi(cam)
    fps = 30
    count = 15
    frames = [np.zeros((720, 1280, 3), dtype=np.uint8)] * count
    times = np.arange(count) / fps
    states, _ = physics3d.simulate(
        np.array([[4.1, 16, 1, 4, 8, 2.2, 0]]), 0, count - 1, fps, physics3d.TENNIS.kd, exact=True,
    )
    ball = cam.project(states[0])
    assert ((ball >= (x, y)) & (ball < (x + w, y + h))).all()

    class Tracker:
        def run(self, received, batch):
            if received is frames:
                return [[(720, 240, 0.97)] for _ in received], 0
            return [[(u - x, v - y, 0.65)] for u, v in ball], 0

    tracker = Tracker()
    config = physics3d.Config(spin=False)
    assert track_native(tracker, frames, times, cam, config)["stats"]["inlier_frames"] == 0
    result = track_native(tracker, frames, times, cam, config, far_pass=True)
    assert result["stats"]["inlier_frames"] == 13
    np.testing.assert_allclose(result["pos"][result["conf"] == 1], ball[result["conf"] == 1], atol=0.1)


def test_timestamp_gap_rejected_before_inference():
    cam = _camera()
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    with pytest.raises(ValueError, match="source cadence"):
        track_native(None, [frame, frame], [0.5, 0.6], cam, physics3d.Config(), far_pass=True)


def test_native_crop_uses_the_camera_end_and_abstains_when_too_small():
    cam = _camera()
    reverse = physics3d.Camera.look_at([5.485, 35.77, 6], [5.485, 11.77, 0], 900, (1280, 720))
    assert _native_far_roi(reverse) == _native_far_roi(cam)
    small = physics3d.Camera.look_at([5.485, -12, 6], [5.485, 12, 0], 90, (128, 72))

    class Tracker:
        def run(self, received, batch):
            assert received is frames
            return [[]], 0

    frames = [np.zeros((72, 128, 3), dtype=np.uint8)]
    assert _native_far_roi(small) is None
    result = track_native(Tracker(), frames, [0], small, physics3d.Config(), far_pass=True)
    assert result["stats"]["candidates"] == 0


def test_metrics_do_not_count_model_fill_and_split_miss_streaks_at_side_changes():
    from benchmarks.eval_far_court_ball import measure

    truth = np.array([(1, 2), (2, 3), (1, 2), (1, 2), (np.nan, np.nan), (3, 4)])
    sides = np.array(["near", "near", "near", "far", "unknown", "far"])
    result = dict(
        pos=np.array([(1, 2), (2, 3), (25, 30), (1, 2), (5, 5), (3, 4)]),
        conf=np.array([1, 0.6, 1, 0, 1, 1]),
        times_s=np.array([5.0, 5.04, 5.081, 5.121, 5.16, 5.2]),
        events=[{"kind": "bounce", "xy": (5, 18), "k": 2.5}],
    )
    report = measure(result, truth, sides, [5.101], 3.0, 0.005)
    assert report["near"]["matched"] == 1
    assert report["near"]["false_positives"] == 1
    assert report["near"]["max_miss_streak_frames"] == 2
    assert report["far"]["max_miss_streak_frames"] == 1
    assert report["unknown"]["false_positives"] == 1
    assert report["far_bounce"] == {"tp": 1, "fp": 0, "fn": 0, "recall": 1.0}


def test_paired_benchmark_runs_both_arms_on_native_decode(tmp_path):
    import json
    import shutil
    import subprocess

    from benchmarks.eval_far_court_ball import evaluate_clip
    from opencourtvision.ffmpeg import ffmpeg_bin

    if not shutil.which(ffmpeg_bin()):
        pytest.skip("requires FFmpeg")
    video = tmp_path / "synthetic.mp4"
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error", "-f", "lavfi",
        "-i", "color=black:size=1280x720:rate=30", "-frames:v", "15", "-c:v", "mpeg4", str(video),
    ], check=True)
    cam = _camera()
    x, y, _, _ = _native_far_roi(cam)
    states, _ = physics3d.simulate(
        np.array([[4.1, 16, 1, 4, 8, 2.2, 0]]), 0, 14, 30, physics3d.TENNIS.kd, exact=True,
    )
    ball = cam.project(states[0])

    class Tracker:
        def run(self, received, batch):
            if received[0].shape == (720, 1280, 3):
                return [[(720, 240, 0.97)] for _ in received], 0
            return [[(u - x, v - y, 0.65)] for u, v in ball], 0

    metadata = {
        "camera": {"K": cam.K, "R": cam.R, "t": cam.t, "image_size": cam.image_size},
        "fps": 30, "window_s": [0, 0.5], "far_bounces_s": [],
        "frames": [{"t_s": i / 30, "side": "far", "xy_px": uv} for i, uv in enumerate(ball)],
    }
    report = evaluate_clip(video, Tracker(), metadata, repeats=2, radius_px=3, bounce_tolerance_s=0.08)
    print(json.dumps(report, indent=2, allow_nan=False))
    assert report["full"]["far"]["max_miss_streak_frames"] == 15
    assert report["full_and_far"]["far"]["matched"] >= 10
    assert all(report[arm]["decode_and_track_median_ms_per_frame"] > 0 for arm in ("full", "full_and_far"))

    for i in range(1, 14, 2):
        metadata["frames"][i].update(xy_px=None, visibility_reason="unreviewed")
    sparse = evaluate_clip(video, Tracker(), metadata, repeats=1, radius_px=3, bounce_tolerance_s=0.08)
    assert sparse["frames"] == report["frames"]
    assert sparse["full"]["unreviewed_frames"] == 7
    assert sparse["full"]["far"]["checked_frames"] == 8
    assert sparse["full"]["far"]["max_miss_streak_frames"] == 1
    assert sparse["full_and_far"]["far"]["false_positives"] == 0
    assert sparse["full_and_far"]["by_visibility"]["visible_unspecified"]["checked_frames"] == 8


def test_native_metrics_exclude_unreviewed_and_occluded_predictions_from_false_positives():
    from benchmarks.eval_far_court_ball import measure

    visibility = np.array(["clear", "hard_to_see", "unreviewed", "occluded", "out_of_frame", "hard_to_see"])
    sides = np.full(len(visibility), "far")
    truth = np.array([[4, 5], [4, 5], [np.nan, np.nan], [np.nan, np.nan], [np.nan, np.nan], [4, 5]])
    result = {
        "pos": np.array([[4, 5], [40, 50], [4, 5], [4, 5], [4, 5], [4, 5]]),
        "conf": np.array([1., 1., 1., 1., 1., .6]),
        "times_s": np.arange(len(visibility)) / 30, "events": [],
    }
    report = measure(result, truth, sides, [], 2., .08, visibility=visibility)

    assert report["unreviewed_frames"] == 1
    assert report["far"]["visible"] == 3
    assert report["far"]["false_positives"] == 2
    assert report["far"]["max_miss_streak_frames"] == 1
    assert report["by_visibility"]["clear"]["localization_recall"] == 1
    assert report["by_visibility"]["hard_to_see"]["localization_recall"] == 0
    assert report["by_visibility"]["occluded"]["predictions"] == 1
    assert report["by_visibility"]["occluded"]["localization_recall"] is None
    assert report["by_visibility"]["out_of_frame"]["predictions"] == 1
    assert "unreviewed" not in report["by_visibility"]


@pytest.mark.parametrize(("xy", "reason"), [
    ([500, 300], "unreviewed"), (None, "clear"), (None, "unknown_value"), ([500, 300], "occluded"),
])
def test_native_benchmark_validates_visibility_against_pixels_before_inference(xy, reason):
    from benchmarks.eval_far_court_ball import evaluate_clip

    cam = _camera()
    metadata = {
        "camera": {"K": cam.K, "R": cam.R, "t": cam.t, "image_size": cam.image_size},
        "fps": 30, "window_s": [0, .5], "far_bounces_s": [],
        "frames": [{"t_s": 0, "side": "far", "xy_px": xy, "visibility_reason": reason}],
    }
    with pytest.raises(ValueError, match="visibility reason"):
        evaluate_clip(None, None, metadata, repeats=1, radius_px=2., bounce_tolerance_s=.08)
