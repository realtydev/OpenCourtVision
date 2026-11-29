"""Lifecycle checks for the FFmpeg reel reader and exporters."""

import shutil
import subprocess
import sys
from fractions import Fraction

import numpy as np
import pytest

from opencourtvision.ffmpeg import ffmpeg_bin, ffprobe_bin
from opencourtvision.reel import ball, reel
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
