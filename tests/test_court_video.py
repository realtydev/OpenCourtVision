"""Opt-in stereo inputs preserve source time and calibrated image coordinates."""

import shutil
import subprocess
from dataclasses import replace

import numpy as np
import pytest

from opencourtvision.ffmpeg import ffmpeg_bin
from opencourtvision.research.unconstrained.court_sequence import CourtSample
from opencourtvision.research.unconstrained.court_video import court_view_from_video

cv2 = pytest.importorskip("cv2")
SIZE = (32, 24)


@pytest.fixture(scope="module")
def delayed_video(tmp_path_factory):
    if not shutil.which(ffmpeg_bin()):
        pytest.skip("requires FFmpeg")
    path = tmp_path_factory.mktemp("stereo-pts") / "delayed video.mkv"
    frames = np.stack([
        (np.arange(32 * 24).reshape(24, 32) + i * 37).astype(np.uint8) for i in range(8)
    ])
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error",
        "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono:d=3",
        "-itsoffset", "1.4", "-f", "rawvideo", "-pixel_format", "gray",
        "-video_size", "32x24", "-framerate", "10", "-i", "pipe:0",
        "-map", "1:v", "-map", "0:a", "-vf", "select='not(eq(n,1)+eq(n,4))'",
        "-fps_mode", "passthrough", "-c:v", "ffv1", "-c:a", "pcm_s16le", "-output_ts_offset", "3", str(path),
    ], check=True, input=frames.tobytes())
    return path, frames


def _view(path, **kwargs):
    settings = dict(intrinsics=np.eye(3), image_size=SIZE, window_s=(1.4, 2.01), offset_s=-1.4, motion_size=(16, 12))
    return court_view_from_video(path, **(settings | kwargs))


def test_video_retains_irregular_times_and_matching_pixels(delayed_video):
    path, frames = delayed_video

    def observe(t_s, gray):
        return CourtSample(t_s, ball_px=(4., 5.), paint_frame=gray, net_frame=gray)

    view = _view(path, observe=observe, stride=2)
    assert [s.t_s for s in view.samples] == pytest.approx([1.4, 1.7, 2.])
    assert view.offset_s == -1.4
    assert view.image_size == SIZE
    assert view.motion_frames.shape == (3, 12, 16)
    for sample, proxy, expected in zip(view.samples, view.motion_frames, frames[[0, 3, 6]]):
        assert sample.ball_px == (4., 5.)
        assert sample.paint_frame is sample.net_frame
        np.testing.assert_array_equal(sample.paint_frame, expected)
        np.testing.assert_array_equal(proxy, cv2.resize(expected, (16, 12), interpolation=cv2.INTER_AREA))


def test_window_edges_and_default_retention(delayed_video):
    path, _ = delayed_video
    view = _view(path, window_s=(1.40001, 1.70001), max_samples=2)
    assert [s.t_s for s in view.samples] == pytest.approx([1.6, 1.7])
    assert all(s.paint_frame is None and s.net_frame is None for s in view.samples)
    assert [s.t_s for s in _view(path, window_s=(1.4, 1.7)).samples] == pytest.approx([1.4, 1.6])


def test_video_size_limit_and_clock_checks(delayed_video):
    path, _ = delayed_video
    with pytest.raises(ValueError, match="image size"):
        _view(path, image_size=(24, 32))
    with pytest.raises(ValueError, match="exceeds max_samples"):
        _view(path, max_samples=1)
    with pytest.raises(ValueError, match="contains no presentation samples"):
        _view(path, window_s=(0.1, 0.2))
    with pytest.raises(ValueError, match="decoded presentation timestamp"):
        _view(path, observe=lambda t_s, _: CourtSample(t_s + 0.001))


@pytest.mark.parametrize(("ticks", "pixel_count", "error"), [
    ((1_401_001, 1_401_001), 2, "strictly increasing"),
    ((1_401_002, 1_401_001), 2, "strictly increasing"),
    ((1_401_001, 1_401_002), 1, "must match"),
])
def test_unpaired_or_invalid_presentation_records_fail_closed(monkeypatch, ticks, pixel_count, error):
    prefix = "[Parsed_showinfo_3 @ 0x1] "
    # Both records print the same rounded pts_time. Integer ticks still separate them.
    log = prefix + "config in time_base: 1/1000000, frame_rate: 60/1\n"
    log += "".join(
        f"{prefix}n:{i} pts:{pts} pts_time:1.401 fmt:gray sar:1/1 s:32x24 i:P\n"
        for i, pts in enumerate(ticks)
    )
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(
        args, 0, b"\0" * (pixel_count * 32 * 24), log.encode(),
    ))
    with pytest.raises(ValueError, match=error):
        _view("unused.mkv")


def test_ball_detector_uses_same_frames_and_native_variable_timestamps(delayed_video):
    path, originals = delayed_video
    seen = []

    def detect(times, frames):
        seen.append(times)
        assert not frames.flags.writeable
        assert frames.shape == (3, 24, 32, 3)
        for actual, expected in zip(frames, originals[[0, 3, 6]]):
            np.testing.assert_array_equal(actual, cv2.cvtColor(expected, cv2.COLOR_GRAY2BGR))
        return [(4., 7.), None, (8., 9.)]

    view = _view(path, stride=2, detect_balls=detect, auto_initialize=True, support_layout="doubles",
                 observe=lambda t, gray: CourtSample(t, paint_frame=gray))
    assert view.auto_initialize and view.support_layout == "doubles"
    assert seen == [pytest.approx((1.4, 1.7, 2.0))]
    assert [s.ball_px for s in view.samples] == [(4., 7.), None, (8., 9.)]
    for sample, expected in zip(view.samples, originals[[0, 3, 6]]):
        assert sample.paint_frame.flags.owndata
        np.testing.assert_array_equal(sample.paint_frame, expected)


@pytest.mark.parametrize(("positions", "error"), [
    ([(1, 2)], "one row per decoded frame"),
    ([(1, 2), (3,), (4, 5)], "two pixel coordinates"),
])
def test_ball_detector_rejects_misaligned_or_malformed_rows(delayed_video, positions, error):
    path, _ = delayed_video
    with pytest.raises(ValueError, match=error):
        _view(path, stride=2, detect_balls=lambda times, frames: positions)


def test_ball_detector_withholds_invalid_coordinates_and_rejects_conflicting_observations(delayed_video):
    path, _ = delayed_video
    view = _view(path, stride=2, detect_balls=lambda times, frames: [(np.nan, 5), (32, 0), (0, 0)])
    assert [s.ball_px for s in view.samples] == [None, None, (0., 0.)]

    with pytest.raises(ValueError, match="leave observe's ball_px unset"):
        _view(path, detect_balls=lambda times, frames: [None] * len(times),
              observe=lambda t, gray: CourtSample(t, ball_px=(2., 3.)))


def test_ball_engine_temporal_contract_and_confidence_filter():
    from opencourtvision.research.unconstrained.court_ball import ball_engine_positions

    class Engine:
        fps = 30.
        t0 = 1.4

        def run(self, frames):
            assert len(frames) == 4
            return dict(pos=[[1, 2], [3, 4], [np.nan, 6], [7, 8]], conf=[.6, .3, .8, np.nan])

    engine = Engine()
    frames = np.zeros((4, 24, 32, 3), np.uint8)
    assert ball_engine_positions(engine, (1.4, 1.433, 1.467, 1.5), frames) == [(1., 2.), None, None, None]

    def must_not_run(frames):
        pytest.fail("the ball engine must not run on mismatched cadence")

    engine.run = must_not_run
    with pytest.raises(ValueError, match="configured source cadence"):
        ball_engine_positions(engine, (1.4, 1.433, 1.5, 1.533), frames)
    engine.t0 = 0
    with pytest.raises(ValueError, match="configured source cadence"):
        ball_engine_positions(engine, (1.4, 1.433, 1.467, 1.5), frames)


@pytest.mark.parametrize("with_balls", [False, True])
def test_player_detector_uses_native_exposures_and_owns_box_rows(delayed_video, with_balls):
    path, originals = delayed_video
    boxes = np.array([[1, 2, 3, 4, .95], [np.nan, 0, 1, 2, .9], [4, 2, 3, 4, .9]])
    seen = []

    def detect_players(times, frames):
        assert times == pytest.approx((1.4, 1.7, 2.0))
        assert not frames.flags.writeable
        for actual, expected in zip(frames, originals[[0, 3, 6]], strict=True):
            np.testing.assert_array_equal(actual, cv2.cvtColor(expected, cv2.COLOR_GRAY2BGR))
        seen.append(frames)
        return [boxes, None, np.empty((0, 4))]

    def detect_balls(times, frames):
        seen.append(frames)
        return [(4., 7.), None, (8., 9.)]

    view = _view(path, stride=2, detect_players=detect_players, detect_balls=detect_balls if with_balls else None,
                 observe=lambda t, gray: CourtSample(t, paint_frame=gray))
    assert len(seen) == 1 + with_balls
    assert all(frames is seen[0] for frames in seen)
    first, missing, empty = view.samples
    boxes[0] = 0
    np.testing.assert_array_equal(first.player_boxes_px, [[1, 2, 3, 4, .95]])
    assert missing.player_boxes_px is None
    assert empty.player_boxes_px.shape == (0, 4)
    assert [s.ball_px for s in view.samples] == ([(4., 7.), None, (8., 9.)] if with_balls else [None] * 3)
    np.testing.assert_array_equal(first.paint_frame, originals[0])


@pytest.mark.parametrize(("rows", "message"), [
    ([None], "one row per decoded frame"),
    ([None, [[1, 2, 3]], None], "four coordinates"),
])
def test_player_detector_rejects_invalid_output(delayed_video, rows, message):
    path, _ = delayed_video
    with pytest.raises(ValueError, match=message):
        _view(path, stride=2, detect_players=lambda times, frames: rows)


def test_player_detector_rejects_conflicting_observations(delayed_video):
    path, _ = delayed_video
    with pytest.raises(ValueError, match="leave observe's player_boxes_px unset"):
        _view(path, detect_players=lambda times, frames: [None] * len(times),
              observe=lambda t, gray: CourtSample(t, player_boxes_px=np.empty((0, 4))))


def test_decoded_player_boxes_reach_format_inference(tmp_path):
    from opencourtvision.research.unconstrained import physics3d
    from opencourtvision.research.unconstrained.court_calibration import COURT_LANDMARKS
    from opencourtvision.research.unconstrained.court_sequence import reconstruct_court

    if not shutil.which(ffmpeg_bin()):
        pytest.skip("requires FFmpeg")
    size = (640, 360)
    camera = physics3d.Camera.look_at([5.485, -25, 14], [5.485, 11.885, 0], 425, size)
    labels = {name: camera.project(xyz) for name, xyz in COURT_LANDMARKS.items()}
    feet = camera.ground_to_image([(3, -1), (7, 24), (-2, 11), (4, 28.5)])
    boxes = np.column_stack((feet[:, 0] - 3, feet[:, 1] - 12, feet[:, 0] + 3, feet[:, 1]))
    gray = np.random.default_rng(112).integers(45, 100, size[::-1], dtype=np.uint8)
    for x1, y1, x2, y2 in boxes.astype(int):
        gray[y1:y2, x1:x2] = 200
    path = tmp_path / "court.mkv"
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error", "-f", "rawvideo", "-pixel_format", "gray",
        "-video_size", "640x360", "-framerate", "2", "-i", "pipe:0", "-c:v", "ffv1", str(path),
    ], input=gray.tobytes() * 5, check=True)

    def detect_players(times, frames):
        rows = []
        for t_s, frame in zip(times, frames, strict=True):
            if not 0.5 <= t_s <= 1.5:
                rows.append(None)
                continue
            stats = cv2.connectedComponentsWithStats((frame[:, :, 0] == 200).astype(np.uint8))[2]
            xywh = stats[1:, :4]
            rows.append(np.column_stack((xywh[:, :2], xywh[:, :2] + xywh[:, 2:])))
        return rows

    def observe(t_s, _):
        return CourtSample(t_s, landmarks=labels if t_s == 0 else None, ball_px=(4., 5.))

    view = court_view_from_video(path, intrinsics=camera.K, image_size=size, window_s=(0, 2.5),
                                 offset_s=0, detect_players=detect_players, observe=observe, player_court_margin_m=3.0)
    assert [sample.player_boxes_px is not None for sample in view.samples] == [False, True, True, True, False]
    assert view.samples[0].ball_px == (4., 5.)
    unmasked = replace(view, player_court_margin_m=None)
    baseline = reconstruct_court(unmasked, unmasked, configured_format="doubles")
    assert baseline.first.observed_format is None
    assert baseline.tennis_format == "doubles"

    result = reconstruct_court(view, view, configured_format="doubles")
    assert result.first.observed_format == result.tennis_format == "singles"


def test_presentation_times_without_raw_pixels_match_delayed_native_decode(delayed_video):
    from opencourtvision.research.unconstrained.court_video import video_presentation_times

    path, _ = delayed_video
    window = (1.40001, 2.01)
    expected = tuple(s.t_s for s in _view(path, window_s=window).samples)
    times = video_presentation_times(path, image_size=SIZE, window_s=window)

    assert times == expected
    assert times == pytest.approx([1.6, 1.7, 1.9, 2.])
    with pytest.raises(ValueError, match="max_samples"):
        video_presentation_times(path, image_size=SIZE, window_s=window, max_samples=3)
    with pytest.raises(ValueError, match="image size"):
        video_presentation_times(path, image_size=SIZE[::-1], window_s=window)
