"""Compare the legacy and projected reel trackers on three lossless synthetic scenes.

Run with python -m benchmarks.reel_projected_bench --tracknet-weights /path/to/weights.pt.
The denominator counts only visible ground-truth ball centers. No positions from
the trackers are used to decide whether a frame is eligible for crop scoring.
"""

import argparse
import contextlib
import io
import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from benchmarks.reel_tracking_bench import FPS, HEIGHT, MATCH_TOLERANCE_PX, WIDTH, ball_centers, frames_for_scene, rendered_centers
from opencourtvision.cli import reel
from opencourtvision.ffmpeg import ffmpeg_bin
from opencourtvision.reel import camera

SCENES = ("clean", "near_white", "near_white_occluded")
N = len(ball_centers())


def scene_truth(scene):
    i = np.arange(N)
    visible = ((i < 20) | (i >= 77)) if scene == "near_white_occluded" else np.ones(N, dtype=bool)
    return ball_centers(), visible


def write_source(path):
    command = [
        ffmpeg_bin(), "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pixel_format", "bgr24",
        "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(FPS), "-i", "pipe:0",
        "-f", "lavfi", "-i", "anullsrc=r=48000", "-c:v", "ffv1", "-pix_fmt", "bgr0",
        "-c:a", "pcm_s16le", "-shortest", str(path),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as child:
        for scene in SCENES:
            for frame in frames_for_scene(f"reel_{scene}", ball_centers()):
                child.stdin.write(frame.tobytes())
        child.stdin.close()
        if status := child.wait():
            raise subprocess.CalledProcessError(status, command)


def score_moment(moment, output_size, pan_ratio):
    truth, visible = scene_truth(moment["name"])
    positions = np.array([point if point is not None else (np.nan, np.nan) for point in moment["positions_source_px"]])
    if positions.shape != truth.shape:
        raise ValueError(f"{moment['name']}: expected {len(truth)} tracker frames, got {len(positions)}")
    detected = np.isfinite(positions).all(axis=1)
    errors = np.linalg.norm(truth - positions, axis=1)
    matched = visible & detected & (errors <= MATCH_TOLERANCE_PX)
    if moment["wide"]:
        inside = visible
    else:
        plan = {key: np.asarray(value) for key, value in moment["render_transform"].items()}
        # An integer source sample lies half a pixel inside its cell.
        centers = rendered_centers(truth + 0.5, plan, HEIGHT)
        inside = visible & (centers >= 0).all(axis=1) & (centers < output_size).all(axis=1)
    return dict(scene=moment["name"], visible_frames=int(visible.sum()), inside_frames=int(inside.sum()),
                visible_in_crop_pct=round(100 * inside.sum() / visible.sum(), 2),
                matched_visible_positions=int(matched.sum()), localization_rate_pct=round(100 * matched.sum() / visible.sum(), 2),
                mean_matched_error_px=round(float(errors[matched].mean()), 3) if matched.any() else None,
                positions_on_hidden_frames=int((detected & ~visible).sum()), wide=moment["wide"],
                max_pan_cap_ratio=round(pan_ratio, 6))


def verify_pixels(path, moments, output_size):
    """Find the only bright spot in each encoded frame, allowing the half-pixel resize offset."""
    reader = cv2.VideoCapture(str(path))
    errors = []
    partial = 0
    try:
        for moment in moments:
            if moment["wide"]:
                raise ValueError(f"{moment['name']}: synthetic stress scenes require a dynamic crop")
            truth, visible = scene_truth(moment["name"])
            plan = {key: np.asarray(value) for key, value in moment["render_transform"].items()}
            expected = rendered_centers(truth + 0.5, plan, HEIGHT) - 0.5
            for i, (center, drawn) in enumerate(zip(expected, visible, strict=True)):
                ok, frame = reader.read()
                if not ok or tuple(frame.shape[1::-1]) != tuple(output_size):
                    raise ValueError(f"{moment['name']} frame {i}: missing frame or incorrect render size")
                margin = min(*center, *(output_size - center))
                # The seven-pixel spot can be partly visible near the edge; crop
                # containment is still scored on its true center in score_moment.
                if drawn and abs(margin) < 20:
                    partial += 1
                    continue
                mask = cv2.inRange(frame, (0, 175, 175), (255, 255, 255))
                pixels = cv2.moments(mask, binaryImage=True)
                if (pixels["m00"] > 0) != (drawn and margin >= 0):
                    raise ValueError(f"{moment['name']} frame {i}: encoded ball visibility differs from crop")
                if pixels["m00"]:
                    measured = np.array([pixels["m10"], pixels["m01"]]) / pixels["m00"]
                    error = float(np.linalg.norm(measured - center))
                    if error > 2:
                        raise ValueError(f"{moment['name']} frame {i}: rendered center differs by {error:.2f} pixels")
                    errors.append(error)
        if reader.read()[0]:
            raise ValueError("unexpected frames after the last moment")
    finally:
        reader.release()
    return dict(full_centers_checked=len(errors), near_edge_frames=partial,
                max_center_error_output_px=round(max(errors), 3) if errors else None)


def evaluate(root, cfg, tracker, args):
    ratios = []
    follow_pan = camera.follow_pan
    contain_ball_path = camera.contain_ball_path

    def record_pan(planned, cw, cw_def, fps, fast, punch, config):
        centers = follow_pan(planned, cw, cw_def, fps, fast, punch, config)
        clipped = np.clip(centers, cw / 2, WIDTH - cw / 2)
        ratios.append(camera.cap_report(clipped, cw, fps, fast, config)[0])
        return centers

    def record_containment(center, cw, ball_x, source_width, fps, config, fast, punch, **kwargs):
        corrected = contain_ball_path(center, cw, ball_x, source_width, fps, config, fast, punch, **kwargs)
        ratios[-1] = camera.cap_report(corrected, cw, fps, fast, config)[0]
        return corrected

    work = root / tracker
    opts = ["--ball-tracker", tracker, "--crop-trajectory", "--work", str(work), "--out", str(root / f"{tracker}.mp4")]
    if tracker == "projected":
        for option in ("tracknet_weights", "tracknet_device", "tracknet_coreml_cache"):
            if value := getattr(args, option):
                opts.extend(["--" + option.replace("_", "-"), str(value)])
    with (
        patch.object(camera, "follow_pan", record_pan),
        patch.object(camera, "contain_ball_path", record_containment),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        reel.main([str(cfg), *opts])
    artifact = json.loads((work / "crop_trajectory.json").read_text())
    output_size = np.array(artifact["output_size"])
    moments = artifact["moments"]
    rows = [score_moment(moment, output_size, ratio) for moment, ratio in zip(moments, ratios, strict=True)]
    pixels = verify_pixels(root / f"{tracker}.mp4", moments, output_size) if args.render else None
    return rows, pixels


def run(root, args):
    source = root / "synthetic.mkv"
    write_source(source)
    cfg = root / "moments.json"
    duration = N / FPS
    cfg.write_text(json.dumps(dict(
        source=str(source), output=str(root / "reel.mp4"), source_size=[WIDTH, HEIGHT],
        fps=FPS, hwaccel=None, vcodec="libx264", plan_only=not args.render,
        moments=[dict(name=name, start=i * duration, end=(i + 1) * duration) for i, name in enumerate(SCENES)],
    )))
    rows, rendered = {}, {}
    for mode in ("legacy", "projected"):
        rows[mode], rendered[mode] = evaluate(root, cfg, mode, args)
    pooled = {mode: 100 * sum(r["inside_frames"] for r in result) / sum(r["visible_frames"] for r in result)
              for mode, result in rows.items()}
    gain = pooled["projected"] - pooled["legacy"]
    return dict(scenes=rows, rendered=rendered if args.render else None, pooled_visible_in_crop_pct={k: round(v, 2) for k, v in pooled.items()},
                gain_pp=round(gain, 2), passes=gain >= 10 and all(
                    not r["wide"] and r["max_pan_cap_ratio"] <= 1.000001 for result in rows.values() for r in result))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tracknet-weights", required=True)
    backend = ap.add_mutually_exclusive_group()
    backend.add_argument("--tracknet-coreml-cache")
    backend.add_argument("--tracknet-device")
    ap.add_argument("--render", action="store_true", help="encode both 1080x1920 reels and verify the visible ball in their decoded frames")
    ap.add_argument("--work", type=Path, help="keep generated sources, config and crop trajectories in this directory")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        root = args.work.resolve() if args.work else Path(temp)
        root.mkdir(exist_ok=True, parents=True)
        result = run(root, args)
    report = json.dumps(result, indent=2)
    print(report)
    if args.json:
        args.json.write_text(report + "\n")


if __name__ == "__main__":
    main()
