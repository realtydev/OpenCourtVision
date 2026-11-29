"""Prepare a native far-court annotation manifest using generated footage."""

import json
import shutil
import subprocess

import pytest

from benchmarks import eval_far_court_ball, prepare_far_court_labels
from opencourtvision.ball import physics3d
from opencourtvision.ffmpeg import ffmpeg_bin
from opencourtvision.research.unconstrained.court_video import court_view_from_video


def test_template_uses_exact_ntsc_exposures_and_requires_bounce_review(tmp_path, capsys):
    if not shutil.which(ffmpeg_bin()):
        pytest.skip("requires FFmpeg")
    video = tmp_path / "generated.mp4"
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=1280x720:r=30000/1001",
        "-frames:v", "10", "-c:v", "mpeg4", str(video),
    ], check=True)
    camera = physics3d.Camera.look_at([5.485, -12, 6], [5.485, 12, 0], 900, (1280, 720))
    calibration = tmp_path / "camera.json"
    calibration.write_text(json.dumps({"K": camera.K.tolist(), "R": camera.R.tolist(), "t": camera.t.tolist(),
                                       "image_size": camera.image_size}), encoding="utf-8")
    prepare_far_court_labels.main([str(video), str(calibration), "--fps", "30000/1001", "--start", ".01", "--end", ".3"])
    manifest = json.loads(capsys.readouterr().out)
    samples = court_view_from_video(
        video, intrinsics=camera.K, image_size=camera.image_size, window_s=(.01, .3), offset_s=0,
        motion_size=(2, 2), detect_balls=lambda times, frames: [None] * len(times),
    ).samples
    assert len(manifest["frames"]) == len(samples) == 8
    assert manifest["frames"] == [
        {"t_s": sample.t_s, "side": "unknown", "xy_px": None, "visibility_reason": "unreviewed"} for sample in samples
    ]
    assert manifest["far_bounces_s"] is None
    assert manifest["fps"] == pytest.approx(30000 / 1001)
    assert str(video) not in json.dumps(manifest)

    with pytest.raises(ValueError, match="source cadence"):
        prepare_far_court_labels.build_template(video, manifest["camera"], fps=24, window_s=(.01, .3), max_samples=30)

    with pytest.raises(ValueError, match="far bounce times"):
        eval_far_court_ball.evaluate_clip(
            video, object(), manifest, repeats=1, radius_px=8, bounce_tolerance_s=.08,
        )
