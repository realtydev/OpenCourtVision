import os
import pickle
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest

from opencourtvision import ffmpeg
from opencourtvision.reel import ball, reel
from opencourtvision.reel.ball import detect, path, recover_weak_observations, track, zoom_at


def _frames(n=120, w=1280, h=720, *, weak_range=range(0)):
    """Grey court with a yellow ball moving left->right along a parabola."""
    for i in range(n):
        f = np.full((h, w, 3), 90, np.uint8)
        x = 100 + i * 9
        y = int(200 + 0.02 * (i - 60) ** 2)
        f[y - 3:y + 4, x - 3:x + 4] = (185, 208, 208) if i in weak_range else (40, 230, 230)
        yield f


def test_detect_and_track_synthetic_ball():
    cands, act, _, _ = detect(_frames())
    pos = track(cands)
    ok = ~np.isnan(pos[:, 0])
    assert ok.mean() > 0.9
    i = np.where(ok)[0][-1]
    assert abs(pos[i, 0] - (100 + i * 9)) < 3


def test_path_bounded_and_smooth():
    n = 300
    pos = np.column_stack([np.linspace(100, 1200, n), np.full(n, 300.0)])
    pos[100:140] = np.nan
    cx, bx = path(pos, np.full(n, np.nan), 1920.0, 3.0)
    assert np.isfinite(cx).all()
    assert np.abs(np.diff(cx)).max() <= 20.0 + 1e-6  # velocity limit
    assert cx[-1] > cx[0]


def _weak_gap(start=30, stop=74):
    i = np.arange(150)
    truth = np.column_stack((115 + 2.85 * i + .009 * i**2, 272 + 40 * np.sin(i / 42)))
    pos = truth.copy()
    pos[start:stop] = np.nan
    conf = np.full(len(pos), 0.6)
    conf[start:stop] = 0.0
    candidates = [[] for _ in pos]
    for j in range(start, stop):
        candidates[j] = [(truth[j, 0] + 1.25, truth[j, 1] - 0.25, 30)]
    return pos, conf, candidates


def test_weak_recovery_returns_measured_centroids_on_a_changing_speed_arc():
    pos, conf, candidates = _weak_gap()
    raw = pos.copy()

    recovered = recover_weak_observations(pos, conf, candidates, 60, (1280, 720))

    assert np.flatnonzero(np.isfinite(recovered).all(axis=1)).tolist() == list(range(30, 74))
    np.testing.assert_array_equal(recovered[30:74], [frame[0][:2] for frame in candidates[30:74]])
    np.testing.assert_array_equal(pos, raw)


@pytest.mark.parametrize("axis", [(1., 0.), (-1., 0.), (0., 1.)])
def test_weak_streak_axis_follows_the_bracketed_motion(axis):
    pos, conf, candidates = _weak_gap()
    for i in range(30, 74):
        candidates[i][0] += axis

    recovered = recover_weak_observations(pos, conf, candidates, 60, (1280, 720))

    if axis[0]:
        np.testing.assert_array_equal(recovered[30:74], [frame[0][:2] for frame in candidates[30:74]])
    else:
        assert np.isnan(recovered).all()


@pytest.mark.parametrize(("start", "stop"), [(0, 30), (110, 150), (25, 87)])
def test_weak_recovery_requires_a_short_two_sided_bracket(start, stop):
    pos, conf, candidates = _weak_gap(start, stop)
    assert np.isnan(recover_weak_observations(pos, conf, candidates, 60, (1280, 720))).all()


@pytest.mark.parametrize("flank", ["low_confidence", "noisy", "reversal", "displaced"])
def test_weak_recovery_abstains_with_incompatible_flanks(flank):
    pos, conf, candidates = _weak_gap()
    if flank == "low_confidence":
        conf[76] = 0.3
    elif flank == "noisy":
        pos[27, 1] += 20
    elif flank == "reversal":
        pos[74:, 0] = pos[74, 0] - 4 * np.arange(len(pos) - 74)
    else:
        pos[74:, 0] += 80

    assert np.isnan(recover_weak_observations(pos, conf, candidates, 60, (1280, 720))).all()


@pytest.mark.parametrize("distractor", ["missing_frame", "crossing", "ambiguous", "discontinuous"])
def test_weak_recovery_requires_one_continuous_observed_candidate_in_each_frame(distractor):
    pos, conf, candidates = _weak_gap()
    if distractor == "missing_frame":
        candidates[60] = []
    elif distractor == "crossing":
        for i in range(30, 74):
            x, y, area = candidates[i][0]
            candidates[i] = [(x, y + 3 * (i - 51), area)]
    else:
        x, y, area = candidates[60][0]
        other = (x - 5, y, area)
        candidates[60] = [other, (x, y, area)] if distractor == "ambiguous" else [other]

    assert np.isnan(recover_weak_observations(pos, conf, candidates, 60, (1280, 720))).all()


@pytest.fixture
def reel_config(monkeypatch, tmp_path):
    monkeypatch.setattr(ball, "decode", lambda *args: _frames(n=100, weak_range=range(30, 57)))
    return dict(
        source=str(tmp_path / "synthetic.mp4"),
        output=str(tmp_path / "unused.mp4"),
        source_size=[1280, 720],
        fps=60,
        plan_only=True,
        hwaccel=None,
        moments=[dict(name="cached", start=0.0, end=100 / 60)],
    )


@pytest.mark.parametrize("legacy_version", [1, 2])
def test_weak_cache_can_be_reused_when_switching_from_wide_to_auto(reel_config, tmp_path, monkeypatch, legacy_version):
    cache_dir = tmp_path / "cache"
    reel_config["det_cache"] = str(cache_dir)
    reel_config["moments"][0]["mode"] = "wide"
    wide = reel.build(reel_config, str(tmp_path))
    assert wide["cached"]["camera_weak_observations"] == 0

    reel_config["moments"][0]["mode"] = "auto"
    monkeypatch.setattr(ball, "decode", lambda *args: pytest.fail("reused detection cache expected"))
    reused = reel.build(reel_config, str(tmp_path))
    with monkeypatch.context() as uncached:
        uncached.setattr(ball, "decode", lambda *args: _frames(n=100, weak_range=range(30, 57)))
        uncached.delitem(reel_config, "det_cache")
        fresh = reel.build(reel_config, str(tmp_path))
    assert reused["cached"]["camera_weak_observations"] == fresh["cached"]["camera_weak_observations"] == 27
    assert reused["cached"]["player_fallback"] == fresh["cached"]["player_fallback"] == 0
    assert reused["ball_frames"] == fresh["ball_frames"]

    cache_file, = cache_dir.glob("*.pkl")
    hsv, tracknet, activity, debug, boxes = pickle.loads(cache_file.read_bytes())
    assert len(hsv) == len(tracknet) == len(activity) == len(boxes) == 100
    assert isinstance(debug, dict)

    with monkeypatch.context() as verified:
        verified.setattr(reel, "verified_contacts", lambda *args: [1.0])
        with_contacts = reel.build(reel_config, str(tmp_path))
    assert with_contacts["cached"]["camera_weak_observations"] == 0

    # The old cache remains usable offline even though richer evidence needs the video.
    legacy_sidecar = cache_file.with_name(cache_file.name + f".weak-v{legacy_version}")
    weak_sidecar = cache_file.with_name(cache_file.name + ".weak-v3")
    weak_sidecar.rename(legacy_sidecar)
    with monkeypatch.context() as offline:
        def failed_decode(*args):
            if legacy_version == 2:
                raise subprocess.CalledProcessError(1, ["ffmpeg"])
            return ()
        offline.setattr(ball, "decode", failed_decode)
        legacy_evidence = reel.build(reel_config, str(tmp_path))
    assert legacy_evidence["cached"]["camera_weak_observations"] == 27
    assert not weak_sidecar.exists()

    # Refresh the evidence once without replacing the old raw cache or running the tracker again.
    raw_bytes = cache_file.read_bytes()
    raw_mtime = cache_file.stat().st_mtime_ns
    decodes = []

    def decode(*args):
        decodes.append(args)
        return _frames(n=100, weak_range=range(30, 57))

    with monkeypatch.context() as legacy:
        legacy.setattr(ball, "decode", decode)
        legacy.setattr(ball, "track", lambda *args: pytest.fail("raw detections should remain cached"))
        upgraded = reel.build(reel_config, str(tmp_path))
    assert len(decodes) == 1
    assert weak_sidecar.exists()
    assert cache_file.read_bytes() == raw_bytes and cache_file.stat().st_mtime_ns == raw_mtime
    assert upgraded["cached"]["camera_weak_observations"] == 27
    assert reel.build(reel_config, str(tmp_path))["cached"]["camera_weak_observations"] == 27

    # Sidecars tied to an older generation are ignored when the video is unavailable.
    stat = cache_file.stat()
    os.utime(cache_file, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    with monkeypatch.context() as offline:
        def failed_decode(*args):
            if legacy_version == 2:
                raise subprocess.CalledProcessError(1, ["ffmpeg"])
            return ()
        offline.setattr(ball, "decode", failed_decode)
        stale_sidecar = reel.build(reel_config, str(tmp_path))
    assert stale_sidecar["cached"]["camera_weak_observations"] == 0
    assert stale_sidecar["ball_frames"] == fresh["ball_frames"]


def test_moment_name_can_match_the_weak_observation_field(reel_config, tmp_path):
    reel_config["moments"] = [
        dict(name="camera_weak_observations", start=0.0, end=100 / 60),
        dict(name="next", start=2.0, end=2 + 100 / 60),
    ]
    stats = reel.build(reel_config, str(tmp_path))
    assert stats["camera_weak_observations"]["camera_weak_observations"] == 27
    assert stats["next"]["camera_weak_observations"] == 27


def test_reel_renders_segments_and_concat_without_nice_on_windows(reel_config, tmp_path, monkeypatch):
    monkeypatch.setattr(ffmpeg, "sys", SimpleNamespace(platform="win32"))
    executable = r"C:\Program Files\FFmpeg\ffmpeg.exe"
    monkeypatch.setenv("OCV_FFMPEG", executable)
    commands = []
    monkeypatch.setattr(reel, "subprocess", SimpleNamespace(run=lambda cmd, **kw: commands.append((cmd, kw))))
    reel_config["plan_only"] = False
    reel.build(reel_config, str(tmp_path))
    first, concat = [cmd for cmd, options in commands if options == {"check": True, "cwd": str(tmp_path)}]
    assert first[0] == concat[0] == executable
    assert first[first.index("-i") + 1] == reel_config["source"]
    assert concat[concat.index("-i") + 1] == "concat.txt"


def test_zoom_ramps():
    ts = np.arange(0, 3, 1 / 60)
    z = zoom_at(ts, [1.5], False)
    assert z.max() == np.float64(1.08) and z[0] == 1.0
    assert (zoom_at(ts, [], True) == 1.08).all()
