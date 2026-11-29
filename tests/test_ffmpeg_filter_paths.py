"""The FFmpeg graph parser must pass file names intact to its filters."""

import shutil
import subprocess
import sys
from pathlib import PureWindowsPath

import numpy as np
import pytest

from opencourtvision.ffmpeg import ffmpeg_bin, fontfile_opt
from opencourtvision.reel.camera import crop_render, crop_render_cmds, crop_render_head
from opencourtvision.style.preset import font, load


def _render(tmp_path, graph):
    binary = ffmpeg_bin()
    if not shutil.which(binary):
        pytest.skip("requires FFmpeg")
    return subprocess.run(
        [binary, "-nostdin", "-v", "debug", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=0.2",
         "-filter_complex", graph, "-map", "[out]", "-frames:v", "2", "-f", "null", "-"],
        cwd=tmp_path, capture_output=True, text=True,
    )


def _path_with_drive(tmp_path, directory, filename):
    if sys.platform == "win32":
        actual = tmp_path / directory / filename
        argument = actual
    else:
        actual = tmp_path / "C:" / directory / filename
        argument = PureWindowsPath("C:/", directory, filename)
    actual.parent.mkdir(parents=True)
    return actual, argument


def test_broadcast_crop_reads_a_command_file_with_a_drive_and_punctuation(tmp_path):
    commands, path = _path_with_drive(tmp_path, "Review Clips [A], captain's; set", "track.cmd")
    plan = crop_render(np.array([0, 2]), np.zeros(2), np.full(2, 50), np.full(2, 90), 160, 90, 50, 90)
    commands.write_text("\n".join(crop_render_cmds(plan, 10)) + "\n")

    result = _render(tmp_path, crop_render_head(plan, path, 90, 10, 1, 50, 90) + "[out]")

    assert result.returncode == 0, result.stderr
    assert "Processing command" in result.stderr


def test_drawtext_loads_a_font_with_a_drive_and_punctuation(tmp_path):
    binary = ffmpeg_bin()
    if not shutil.which(binary):
        pytest.skip("requires FFmpeg")
    result = subprocess.run([binary, "-hide_banner", "-filters"], capture_output=True, text=True, check=True)
    if " drawtext " not in result.stdout:
        pytest.skip("requires FFmpeg drawtext")
    bundled, path = _path_with_drive(tmp_path, "Fonts [A], captain's; set", "labels.ttf")
    shutil.copyfile(font(load("vamos_clean_v1"), "names"), bundled)

    result = _render(tmp_path, f"[0:v]drawtext={fontfile_opt(path)}text=OCV:fontsize=16[out]")

    assert result.returncode == 0, result.stderr
    assert f"Setting 'fontfile' to value '{path.as_posix()}'" in result.stderr
