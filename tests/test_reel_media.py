"""Lifecycle checks for the FFmpeg reel reader and exporters."""

import json
import shutil
import subprocess
import sys
from fractions import Fraction

import numpy as np
import pytest

from opencourtvision.ffmpeg import ffmpeg_bin, ffprobe_bin
from opencourtvision.reel import ball, camera, reel
from opencourtvision.render import cuts
from opencourtvision.style.render import render_reel


@pytest.fixture
def fractional_source(tmp_path):
    if not shutil.which(ffmpeg_bin()) or not shutil.which(ffprobe_bin()):
        pytest.skip("requires FFmpeg and ffprobe")
    source = tmp_path / "synthetic.mp4"
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error",
        "-f", "lavfi", "-i", "color=yellow:size=32x24:rate=30000/1001",
        "-f", "lavfi", "-i", "anullsrc=r=48000",
        "-frames:v", "60", "-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(source),
    ], check=True)
    return source


def test_fractional_decode_keeps_frame_count(fractional_source):
    rate = Fraction(30000, 1001)
    frames = list(ball.decode(fractional_source, 0, float(60 / rate), 32, 24, fps=rate))
    assert len(frames) == 60
    assert all(frame.shape == (24, 32, 3) for frame in frames)


def test_projected_cli_uses_frame_aligned_positions_for_the_crop(tmp_path, monkeypatch):
    from opencourtvision.ball import fixed_camera
    from opencourtvision.cli.reel import main

    decoded = []

    def decode(src, start, end, width, height, fps, hw, *, aligned):
        decoded.append((start, round(end - start, 3), width, height, fps, aligned))
        return iter(np.zeros((height, width, 3), np.uint8) for _ in range(8))

    tracked = np.array([(100.0, 200.0)] * 7 + [(np.nan, np.nan)])

    class Tracker:
        def __init__(self, *, weights, device, coreml_cache):
            assert (weights, device, coreml_cache) == ("local.pt", "cpu", None)

        def track(self, frames, fps):
            assert len(list(frames)) == len(tracked)
            return tracked

    original_path = ball.path

    def path(pos, *args, **kwargs):
        np.testing.assert_allclose(pos, tracked * [1280 / 960, 720 / 540])
        np.testing.assert_array_equal(kwargs["conf"] >= ball.MIN_BALL_CONF, [True] * 7 + [False])
        return original_path(pos, *args, **kwargs)

    monkeypatch.setattr(ball, "decode", decode)
    monkeypatch.setattr(ball, "path", path)
    monkeypatch.setattr(ball, "track", lambda *_: pytest.fail("projected mode must skip legacy tracking"))
    monkeypatch.setattr(fixed_camera, "ProjectedBallTracker", Tracker)
    cfg = dict(source="unused.mp4", output="unused_out.mp4", source_size=[1920, 1080],
               fps=60, plan_only=True, moments=[dict(name="point", start=0.01666, end=0.15)])
    config = tmp_path / "config.json"
    config.write_text(json.dumps(cfg))
    main([str(config), "--work", str(tmp_path), "--ball-tracker", "projected",
          "--tracknet-weights", "local.pt", "--tracknet-device", "cpu"])

    assert decoded == [(0.017, 0.133, 1280, 720, 60, True), (0.017, 0.133, 960, 540, 60, True)]
    result = json.loads((tmp_path / "crop_trajectory.json").read_text())
    assert result["schema"] == "ocv.reel_crop_trajectory.v1"
    assert result["ball_tracker"] == "projected"
    assert result["source_size"] == [1920, 1080]
    assert result["fps"] == 60
    moment, = result["moments"]
    assert moment["source_start_s"] == 0.017
    np.testing.assert_allclose(moment["positions_source_px"][:-1], tracked[:-1] * 2)
    assert moment["positions_source_px"][-1] is None
    for key in ("win_x", "sw", "sh", "ox", "oy"):
        assert len(moment["render_transform"][key]) == len(tracked)

    from opencourtvision.ball._fixed_camera import switch_flights
    from opencourtvision.reel import projected_cache

    baseline_transform = moment["render_transform"]
    def correct(frames, steering):
        assert len(frames) == len(tracked)
        np.testing.assert_array_equal(steering, tracked)
        updated = steering.copy()
        updated[1] = [400., 300.]
        updated[2] = np.nan
        return updated, np.isfinite(updated[:, 0]), np.isnan(updated[:, 0])
    monkeypatch.setattr(switch_flights, "recover_switch_flights", correct)
    src, weights = tmp_path / "fake-media", tmp_path / "fake-weights"
    src.touch()
    weights.touch()
    monkeypatch.setattr(projected_cache, "resolve_weights", lambda _: weights)
    cfg.update(source=str(src), offline_switch_recovery=True, projected_track_cache=str(tmp_path / "cache"))
    config.write_text(json.dumps(cfg))
    for warm in (False, True):
        decoded.clear()
        main([str(config), "--work", str(tmp_path), "--ball-tracker", "projected",
              "--tracknet-weights", "local.pt", "--tracknet-device", "cpu"])
        assert len(decoded) == (1 if warm else 2)
        saved, = json.loads((tmp_path / "crop_trajectory.json").read_text())["moments"]
        assert saved["render_transform"] == baseline_transform
        np.testing.assert_allclose(saved["positions_source_px"][1], [800., 600.])
        assert saved["positions_source_px"][2] is None
        stats = json.loads((tmp_path / "ball_stats.json").read_text())["det"]["point"]
        assert stats["projected_cache_hit"] is warm
        assert (stats["offline_measured"], stats["offline_abstained"]) == (1, 1)


def test_render_crop_commands_use_the_same_fractional_frames_as_analysis(tmp_path):
    if not shutil.which(ffmpeg_bin()):
        pytest.skip("requires FFmpeg")
    source = tmp_path / "asymmetric.mkv"
    width, height = 160, 90
    # Colors differ across both halves and across time so a one-frame seek or crop error is visible.
    source_frames = np.zeros((20, height, width, 3), dtype=np.uint8)
    source_frames[:, :, :width // 2, 0] = np.arange(20)[:, None, None] * 10
    source_frames[:, :, width // 2:, 2] = np.arange(20)[:, None, None] * 10
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{width}x{height}", "-r", "30000/1001", "-i", "-", "-c:v", "ffv1", str(source),
    ], input=source_frames.tobytes(), check=True)

    rate, start, duration = Fraction(60000, 1001), 0.071, 0.4
    analysis = np.stack(list(ball.decode(source, start, start + duration, width, height, rate, aligned=True)))
    n = len(analysis)
    assert n > 20
    crop_w = 50
    x = np.arange(n) % 2 * (width - crop_w)
    plan = camera.crop_render(x, np.zeros(n), np.full(n, crop_w), np.full(n, height), width, height, crop_w, height)
    commands = tmp_path / "crop.txt"
    commands.write_text("\n".join(camera.crop_render_cmds(plan, rate, aligned=True)) + "\n")
    head = camera.crop_render_head(plan, commands.name, height, rate, 1, crop_w, height, aligned=True)
    run = subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(source),
        "-filter_complex", head + f"[crop];[crop]trim=end={duration:.3f}[out]", "-map", "[out]",
        "-fps_mode", "passthrough", "-f", "rawvideo",
        "-pix_fmt", "bgr24", "-",
    ], cwd=tmp_path, capture_output=True, check=True)
    rendered = np.frombuffer(run.stdout, np.uint8).reshape(-1, height, crop_w, 3)
    np.testing.assert_array_equal(rendered[:, 40, 25], analysis[np.arange(n), 40, x + 25])


@pytest.mark.parametrize("returncode", [0, 7])
def test_decoder_cannot_end_successfully_with_partial_output(monkeypatch, returncode):
    popen = subprocess.Popen
    # A child process emits one complete 2x2 BGR frame and half of the next.
    def partial_process(command, **kwargs):
        return popen([
            sys.executable, "-c",
            f"import sys; sys.stdout.buffer.write(bytes(18)); sys.exit({returncode})",
        ], **kwargs)

    monkeypatch.setattr(ball.subprocess, "Popen", partial_process)
    frames = ball.decode("synthetic.mp4", 0, 1, 2, 2)
    assert np.array_equal(next(frames), np.zeros((2, 2, 3), dtype=np.uint8))
    if returncode:
        with pytest.raises(subprocess.CalledProcessError) as exc:
            next(frames)
        assert exc.value.returncode == returncode
    else:
        with pytest.raises(OSError, match="partial raw video frame"):
            next(frames)


@pytest.mark.parametrize("alias", ["direct", "symlink", "hardlink"])
def test_reel_exporters_reject_source_alias_before_writing(fractional_source, tmp_path, alias):
    source = fractional_source
    output = source
    if alias != "direct":
        output = tmp_path / "alias.mp4"
        if alias == "symlink":
            output.symlink_to(source)
        else:
            output.hardlink_to(source)
    original = source.read_bytes()
    work = tmp_path / "work"
    with pytest.raises(ValueError, match="output must differ"):
        reel.build({"source": source, "output": output}, work)
    with pytest.raises(ValueError, match="output must differ"):
        render_reel(source, {}, {}, output, work)
    with pytest.raises(ValueError, match="output must differ"):
        cuts.cut_segment(source, {}, output)
    assert source.read_bytes() == original
    assert not work.exists()


def test_reel_propagates_final_output_open_failure(fractional_source, tmp_path, monkeypatch):
    # The intermediate render has already succeeded. Run the real FFmpeg final
    # muxer on that clip, pointing the writer at an absent parent directory.
    output = tmp_path / "absent" / "out.mp4"
    work = tmp_path / "work"
    real_run = subprocess.run
    commands = []

    def run(command, *, check, cwd):
        commands.append(command)
        if command[-1] == str(output):
            return real_run(command, check=check, cwd=cwd, capture_output=True)
        shutil.copyfile(fractional_source, work / command[-1])

    monkeypatch.setattr(ball, "decode", lambda *args: (np.zeros((720, 1280, 3), dtype=np.uint8) for _ in range(30)))
    monkeypatch.setattr(reel.subprocess, "run", run)
    cfg = dict(source=fractional_source, output=output, source_size=[1280, 720],
               moments=[dict(name="test", start=0.0, end=0.5)], hwaccel=None)
    with pytest.raises(subprocess.CalledProcessError) as exc:
        reel.build(cfg, work)
    assert b"No such file or directory" in exc.value.stderr
    assert len(commands) == 2
    assert not output.exists()
    assert not (work / "ball_stats.json").exists()


def test_invalid_decoder_input_raises_instead_of_yielding_an_empty_track(fractional_source):
    missing = fractional_source.with_name("missing.mp4")
    with pytest.raises(subprocess.CalledProcessError):
        list(ball.decode(missing, 0, 1, 32, 24))
