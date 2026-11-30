"""Ground-truth baseline for the 9:16 ball-follow reel.

Scenes use the production detector, tracker, and unverified-contact camera
planner at 1280x720 and 60 fps. The ball is present throughout, including
when its pixels are hidden. Runtime includes detection, tracking and camera
planning, without video decoding or encoding.
"""

import contextlib
import io
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np

from opencourtvision.reel import ball, camera, reel

WIDTH, HEIGHT, FPS = 1280, 720, 60
SCENES = ("reel_clean", "reel_occluded", "reel_low_saturation", "reel_motion_blur", "reel_low_saturation_blur")
MATCH_TOLERANCE_PX = 5.0


def ball_centers():
    """The shared 150-frame synthetic flight in source pixels."""
    i = np.arange(150)
    return np.column_stack((100 + 4 * i, 200 + np.rint(0.009 * (i - 75) ** 2)))


def frames_for_scene(name, truth):
    """Generate frames on demand. A moving player blob gives the camera a fallback."""
    for i, (x, y) in enumerate(truth.astype(int)):
        frame = np.full((HEIGHT, WIDTH, 3), 90, dtype=np.uint8)
        player_x = 780 + i % 30
        frame[330:420, player_x:player_x + 35] = (170, 100, 20)
        degraded = 20 <= i < 77
        if degraded and name in ("reel_occluded", "reel_near_white_occluded"):
            yield frame
            continue
        color = (185, 208, 208) if degraded and name.startswith("reel_low_saturation") else (40, 230, 230)
        if name.startswith("reel_near_white"):
            color = (226, 235, 235)
        if degraded and name.startswith(("reel_motion_blur", "reel_low_saturation_blur")):
            # Synthetic elongated image support and negative controls inside the corridor.
            if name.endswith("_perpendicular"):
                frame[y - 4:y + 5, x - 1:x + 2] = color
            else:
                frame[y - 1:y + 2, x - 4:x + 5] = color
                if name.endswith("_ambiguous"):
                    frame[y + 5:y + 8, x - 4:x + 5] = color
        else:
            frame[y - 3:y + 4, x - 3:x + 4] = color
        yield frame


def rendered_centers(truth, plan, source_height):
    """Map source centers through the fixed window, scale, and output crop."""
    x = (truth[:, 0] - plan["win_x"]) * plan["sw"] / plan["cw0"] - plan["ox"]
    y = truth[:, 1] * plan["sh"] / source_height - plan["oy"]
    return np.column_stack((x, y))


def score_tracking(truth, tracked, observed, output_centers, output_size=(1080, 1920)):
    """Score same-frame matches and crop containment on all ball-present frames.

    A detection is a candidate-backed tracker output within five Euclidean
    source pixels of truth. Inferred locations can guide the crop but do
    not count as detections. Crop coverage uses the true ball center on
    every ball-present frame, regardless of detection.
    """
    present = np.isfinite(truth).all(axis=1)
    error = np.linalg.norm(truth - tracked, axis=1)
    matched = present & observed & (error <= MATCH_TOLERANCE_PX)
    inside = present & (output_centers >= 0).all(axis=1) & (output_centers < output_size).all(axis=1)
    count = int(present.sum())
    return dict(
        ball_present_frames=count,
        candidate_backed_frames=int(observed.sum()),
        estimated_frames=int((np.isfinite(tracked).all(axis=1) & ~observed).sum()),
        matched_frames=int(matched.sum()),
        detection_rate_pct=round(100 * matched.sum() / count, 1) if count else None,
        mean_matched_error_px=round(float(error[matched].mean()), 3) if matched.any() else None,
        true_crop_coverage_pct=round(100 * inside.sum() / count, 1) if count else None,
    )


def evaluate_scene(name):
    """Run production reel planning with only media decoding replaced."""
    truth = ball_centers()
    tracked = observed = plan = pan_cap_ratio = None
    track, crop_render, follow_pan = ball.track, camera.crop_render, camera.follow_pan

    def decode(*args, **kwargs):
        return frames_for_scene(name, truth)

    def record_track(candidates, aw, ah):
        nonlocal tracked, observed
        tracked = track(candidates, aw, ah)
        # The tracker returns the detector's exact centroid for an observation.
        observed = np.array([
            any(tuple(center) == (x, y) for x, y, _ in frame_candidates)
            for center, frame_candidates in zip(tracked, candidates)
        ], dtype=bool)
        return tracked

    def record_pan(planned, cw, cw_def, fps, fast, punch, cfg):
        nonlocal pan_cap_ratio
        centers = follow_pan(planned, cw, cw_def, fps, fast, punch, cfg)
        clipped = np.clip(centers, cw / 2, WIDTH - cw / 2)
        pan_cap_ratio = camera.cap_report(clipped, cw, fps, fast, cfg)[0]
        return centers

    def record_crop(*args):
        nonlocal plan
        plan = crop_render(*args)
        return plan

    start = time.perf_counter()
    with (
        tempfile.TemporaryDirectory() as work,
        patch.object(ball, "decode", decode),
        patch.object(ball, "track", record_track),
        patch.object(camera, "follow_pan", record_pan),
        patch.object(camera, "crop_render", record_crop),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        cfg = dict(
            source=str(Path(work) / "synthetic.mp4"),
            output=str(Path(work) / "unused.mp4"),
            source_size=[WIDTH, HEIGHT],
            fps=FPS,
            plan_only=True,
            hwaccel=None,
            moments=[dict(name=name, start=0.0, end=len(truth) / FPS)],
        )
        stats = reel.build(cfg, work)
    scene_stats = stats[name]
    if scene_stats["planner"] != "follow_pan" or any(item is None for item in (tracked, observed, plan, pan_cap_ratio)):
        raise RuntimeError("Expected the unverified-contact reel planner and its crop plan")
    # Wide mode letterboxes the full source instead of using the dynamic crop.
    if scene_stats["wide"]:
        output_centers, output_size = truth, (WIDTH, HEIGHT)
        pan_cap_ratio = 0.0
    else:
        output_centers, output_size = rendered_centers(truth, plan, HEIGHT), (1080, 1920)
    return dict(
        clip=name,
        **score_tracking(truth, tracked, observed, output_centers, output_size),
        camera_weak_observations=scene_stats["camera_weak_observations"],
        legacy_crop_proxy_pct=stats["pct_ball_frames_in_crop"],
        wide=scene_stats["wide"],
        max_pan_cap_ratio=round(pan_cap_ratio, 6),
        pan_cap_pass=pan_cap_ratio <= 1 + 1e-6,
        runtime_s=round(time.perf_counter() - start, 3),
    )


def run():
    return [evaluate_scene(name) for name in SCENES]
