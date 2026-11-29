"""Compare full-frame HeatNet with a native far-court pass on a local labelled clip.

Run with python -m benchmarks.eval_far_court_ball --help. Input media,
weights and labels remain local. Output contains aggregate metrics only.
"""

import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np

from benchmarks.run_eval import match_hits
from opencourtvision.ball import physics3d
from opencourtvision.ball.own.heatnet import HeatNetTracker
from opencourtvision.research.unconstrained.court_ball import _native_far_roi, track_native
from opencourtvision.research.unconstrained.court_video import court_view_from_video


def _visibility(rows, visible):
    reasons = []
    for i, (row, has_position) in enumerate(zip(rows, visible, strict=True)):
        reason = row.get("visibility_reason")
        if reason is None:
            reason = "visible_unspecified" if has_position else "not_visible_unspecified"
        elif reason not in (("clear", "hard_to_see") if has_position else ("occluded", "out_of_frame", "unreviewed")):
            raise ValueError(f"frame {i}: visibility reason conflicts with the annotated ball position")
        reasons.append(reason)
    return np.asarray(reasons)


def measure(result, truth_px, sides, true_far_bounces_s, radius_px, bounce_tolerance_s, *,
            far_y_high=True, visibility=None):
    """Score checked inliers. Model-filled frames do not count as detections."""
    visible = np.isfinite(truth_px).all(axis=1)
    if visibility is None:
        visibility = np.where(visible, "visible_unspecified", "not_visible_unspecified")
    reviewed = visibility != "unreviewed"
    detected = reviewed & (result["conf"] == 1.0) & np.isfinite(result["pos"]).all(axis=1)
    matched = visible & detected & (np.linalg.norm(result["pos"] - truth_px, axis=1) <= radius_px)
    false_positive = detected & ~matched & (visibility != "occluded")
    report = {"unreviewed_frames": int((~reviewed).sum())}
    for side in ("near", "far", "unknown"):
        mask = sides == side
        total = int((visible & mask).sum())
        hits = int((matched & mask).sum())
        missed = mask & visible & ~matched
        changes = np.flatnonzero(np.diff(np.r_[False, missed, False]))
        lengths = changes[1::2] - changes[::2]
        report[side] = {
            "visible": total, "matched": hits, "recall": hits / total if total else None,
            "checked_frames": int((mask & reviewed).sum()),
            "false_positives": int((mask & false_positive).sum()),
            "miss_streaks": len(lengths), "max_miss_streak_frames": int(lengths.max(initial=0)),
        }
    groups = {}
    for reason in np.unique(visibility[reviewed]):
        mask = visibility == reason
        checked = int(mask.sum())
        predictions = int((mask & detected).sum())
        positions = int((mask & visible).sum())
        groups[reason] = {
            "checked_frames": checked, "predictions": predictions, "prediction_rate": predictions / checked,
            "localization_recall": int((mask & matched).sum()) / positions if positions else None,
        }
    report["by_visibility"] = groups
    times = result["times_s"]
    sample_index = np.arange(len(times))
    far_events = [np.interp(event["k"], sample_index, times) for event in result["events"]
                  if event["kind"] == "bounce" and (event["xy"][1] >= physics3d.NET_Y) == far_y_high
                  and 0 <= event["k"] <= sample_index[-1]]
    tp, fp, fn, _ = match_hits(far_events, true_far_bounces_s, bounce_tolerance_s)
    report["far_bounce"] = {"tp": tp, "fp": fp, "fn": fn, "recall": tp / (tp + fn) if tp + fn else None}
    return report


def evaluate_clip(video, tracker, metadata, *, repeats, radius_px, bounce_tolerance_s):
    camera = physics3d.Camera(**metadata["camera"])
    if _native_far_roi(camera) is None:
        raise ValueError("calibrated view has no usable far-court crop")
    config = physics3d.Config(fps=float(metadata["fps"]))
    rows = metadata["frames"]
    times = np.asarray([row["t_s"] for row in rows], dtype=float)
    sides = np.asarray([row["side"] for row in rows])
    truth = np.asarray([row["xy_px"] if row["xy_px"] is not None else [np.nan, np.nan] for row in rows], dtype=float)
    if (not len(rows) or truth.shape != (len(rows), 2) or not np.isin(sides, ["near", "far", "unknown"]).all()
            or any(row["xy_px"] is not None and not camera.in_image(uv) for row, uv in zip(rows, truth))):
        raise ValueError("each frame needs a side and either visible source pixels or an explicit null")
    visibility = _visibility(rows, np.isfinite(truth).all(axis=1))
    true_bounces = np.asarray(metadata["far_bounces_s"], dtype=float)
    if true_bounces.ndim != 1 or not ((times[0] <= true_bounces) & (true_bounces <= times[-1])).all():
        raise ValueError("far bounce times must be on the labelled source interval")
    results = {}
    elapsed = {False: [], True: []}

    def run(far_pass):
        def detect(exposures, frames):
            if len(exposures) != len(times) or not np.allclose(exposures, times, rtol=0, atol=1e-6):
                raise ValueError("annotated source times must match all decoded exposures in the window")
            results[far_pass] = track_native(tracker, frames, exposures, camera, config, far_pass=far_pass)
            return [None] * len(exposures)

        start = perf_counter()
        court_view_from_video(
            video, intrinsics=camera.K, image_size=camera.image_size, window_s=metadata["window_s"], offset_s=0,
            motion_size=(2, 2), max_samples=len(times), detect_balls=detect,
        )
        return 1000 * (perf_counter() - start) / len(times)

    # Warm both paths and alternate timing order.
    run(False)
    run(True)
    for i in range(repeats):
        for enabled in (bool(i % 2), not bool(i % 2)):
            elapsed[enabled].append(run(enabled))

    report = {}
    for key, enabled in (("full", False), ("full_and_far", True)):
        report[key] = measure(
            results[enabled], truth, sides, true_bounces, radius_px, bounce_tolerance_s,
            far_y_high=camera.centre[1] <= physics3d.NET_Y, visibility=visibility,
        )
        report[key]["decode_and_track_median_ms_per_frame"] = median(elapsed[enabled])
    return {"frames": len(times), "radius_px": radius_px, "bounce_tolerance_s": bounce_tolerance_s, **report}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, help="fixed-camera undistorted source video")
    parser.add_argument("labels", type=Path, help="JSON with camera, window, FPS, exposure and bounce annotations")
    parser.add_argument("--weights", type=Path, required=True, help="local HeatNet weights")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--radius-px", type=float, default=8)
    parser.add_argument("--bounce-tolerance-s", type=float, default=0.08)
    args = parser.parse_args(argv)
    if args.repeats < 1 or not 0 < args.radius_px < np.inf or not 0 <= args.bounce_tolerance_s < np.inf:
        parser.error("provide positive repeats and radius, and a nonnegative finite event tolerance")
    labels = json.loads(args.labels.read_text(encoding="utf-8"))
    result = evaluate_clip(args.video, HeatNetTracker(args.weights), labels, repeats=args.repeats,
                           radius_px=args.radius_px, bounce_tolerance_s=args.bounce_tolerance_s)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
