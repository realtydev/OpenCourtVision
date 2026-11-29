"""The priority wrapper preserves argv and never needs nice.exe on Windows."""

from types import SimpleNamespace

import pytest

from opencourtvision import ffmpeg
from opencourtvision.app import highlights
from opencourtvision.style import render
from opencourtvision.style.preset import load

WINDOWS_FFMPEG = r"C:\Program Files\FFmpeg\bin\ffmpeg.exe"
WINDOWS_VIDEO = r"C:\Match Clips\input.mp4"


@pytest.mark.parametrize(("platform", "niceness", "prefix"), [
    ("win32", 20, []),
    ("linux", 20, ["nice", "-n", "20"]),
    ("darwin", 10, ["nice", "-n", "10"]),
])
def test_ffmpeg_prefix_preserves_binary_override(monkeypatch, platform, niceness, prefix):
    monkeypatch.setattr(ffmpeg, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setenv("OCV_FFMPEG", WINDOWS_FFMPEG)
    assert ffmpeg.ffmpeg_prefix(niceness) == [*prefix, WINDOWS_FFMPEG]


@pytest.fixture
def windows_commands(monkeypatch):
    monkeypatch.setattr(ffmpeg, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("OCV_FFMPEG", WINDOWS_FFMPEG)
    commands = []

    def run(cmd, **kwargs):
        assert cmd[0] == WINDOWS_FFMPEG
        commands.append((cmd, kwargs))
        return SimpleNamespace(stdout=bytes(range(4)))

    monkeypatch.setattr(highlights, "subprocess", SimpleNamespace(run=run))
    monkeypatch.setattr(render, "subprocess", SimpleNamespace(run=run))
    return commands


@pytest.mark.parametrize("keyframes_only", [False, True])
def test_highlights_decodes_without_nice_on_windows(windows_commands, keyframes_only):
    frames, _ = highlights._decode_gray(WINDOWS_VIDEO, 0, 1, w=2, h=2, keyframes_only=keyframes_only)
    assert frames.shape == (1, 2, 2)
    (cmd, options), = windows_commands
    assert cmd[cmd.index("-i") + 1] == WINDOWS_VIDEO
    assert ("-skip_frame" in cmd) is keyframes_only
    assert options == {"capture_output": True}


def test_windows_exports_run_clip_and_recruiting_ffmpeg_directly(windows_commands, tmp_path):
    preset_name = "vamos_clean_v1"
    preset = load(preset_name)
    render.render_clip(WINDOWS_VIDEO, dict(id=1, a=0, b=1, parts=[(0, 1, 1)]), preset, "16:9", str(tmp_path))
    render.render_broadcast_clip(
        WINDOWS_VIDEO, dict(id=2, framing=[dict(t0=0, t1=1, kind="wide")]), preset, "16:9", str(tmp_path),
    )
    highlights.render_recruiting(
        WINDOWS_VIDEO, dict(fps=30, has_audio=False), [], str(tmp_path), str(tmp_path),
        preset_name, {}, False, {},
    )
    commands = [cmd for cmd, options in windows_commands if options == {"check": True}]
    assert len(commands) == len(windows_commands) == 6
    assert all(cmd[cmd.index("-i") + 1] == WINDOWS_VIDEO for cmd in commands[:2])
    assert "concat" in commands[2] and "concat" in commands[-1]
