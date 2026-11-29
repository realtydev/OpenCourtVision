"""Opt-in stereo inputs preserve source time and calibrated image coordinates."""

import shutil
import subprocess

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
