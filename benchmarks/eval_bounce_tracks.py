#!/usr/bin/env python3
"""Compare the same tennis bounce fitter on labelled and predicted ball tracks.

Run with python -m benchmarks.eval_bounce_tracks. By default, use generated
rallies. Use --manifest for locally annotated held-out clips.
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from benchmarks.run_eval import pair_hits
from opencourtvision.ball import physics3d, physics3d_synth

ARMS = ("labelled", "predicted")
SIDES = ("near", "far")


def _side(xy):
    return "far" if xy[1] >= physics3d.NET_Y else "near"


def _ratio(num, den):
    return num / den if den else None


def score_events(predictions, bounces, contacts_s, tolerance_s):
    """Pair independently annotated bounce events before scoring racket confusions.

    Bounces and predictions are (source seconds, court x metres, court y metres).
    """
    pred_times = [row[0] for row in predictions]
    pairs = pair_hits(pred_times, [row[0] for row in bounces], tolerance_s)
    matched_pred = {pred_i for pred_i, _ in pairs}
    false_events = [(t, x, y) for i, (t, x, y) in enumerate(predictions) if i not in matched_pred]
    contact_pairs = pair_hits([row[0] for row in false_events], contacts_s, tolerance_s)
    tp = len(pairs)
    result = {
        "tp": tp, "fp": len(false_events), "fn": len(bounces) - tp,
        "precision": _ratio(tp, len(predictions)), "recall": _ratio(tp, len(bounces)),
        "f1": _ratio(2 * tp, len(predictions) + len(bounces)),
        "racket_contacts": len(contacts_s), "racket_contacts_with_false_bounce": len(contact_pairs),
        "false_bounces_near_racket": sum(
            any(abs(t - hit) <= tolerance_s for hit in contacts_s) for t, _, _ in false_events
        ),
        "by_side": {},
    }
    for side in SIDES:
        side_truth = sum(_side(row[1:]) == side for row in bounces)
        side_pairs = [(predictions[i], bounces[j]) for i, j in pairs if _side(bounces[j][1:]) == side]
        time_ms = [1000 * abs(pred[0] - truth[0]) for pred, truth in side_pairs]
        ground_cm = [100 * np.hypot(pred[1] - truth[1], pred[2] - truth[2]) for pred, truth in side_pairs]
        result["by_side"][side] = {
            "bounces": side_truth, "matched": len(side_pairs), "recall": _ratio(len(side_pairs), side_truth),
            "false_bounces": sum(_side(row[1:]) == side for row in false_events),
            "wrong_side": sum(_side(pred[1:]) != side for pred, _ in side_pairs),
            "time_mae_ms": float(np.mean(time_ms)) if time_ms else None,
            "ground_mae_cm": float(np.mean(ground_cm)) if ground_cm else None,
        }
    return result


def _positions(rows, camera):
    if not isinstance(rows, list) or not rows:
        raise ValueError("a track needs one position or null per source frame")
    positions = np.asarray([row if row is not None else [np.nan, np.nan] for row in rows], dtype=float)
    if positions.shape != (len(rows), 2):
        raise ValueError("positions must be two source pixels")
    for row, uv in zip(rows, positions):
        if row is not None and (not np.isfinite(uv).all() or not camera.in_image(uv)):
            raise ValueError("labelled and predicted pixels must be finite and within the source image")
    return positions


def evaluate_clip(clip, tolerances_s):
    """Use the same fixed camera and native cadence in both arms."""
    camera = physics3d.Camera(**clip["camera"])
    fps, t0 = float(clip["fps"]), float(clip["source_start_s"])
    if not np.isfinite([fps, t0]).all() or fps <= 0 or t0 < 0:
        raise ValueError("source start and positive FPS must be finite")
    labelled, predicted = (_positions(clip[arm], camera) for arm in ARMS)
    if len(labelled) != len(predicted):
        raise ValueError("labelled and predicted tracks must cover the same source frames")
    end = t0 + len(labelled) / fps
    bounces = [tuple(map(float, item)) for item in clip["bounces"]]
    contacts = list(map(float, clip["contacts_s"]))
    if (not all(len(item) == 3 and np.isfinite(item).all() and t0 <= item[0] < end for item in bounces)
            or not all(t0 <= t < end for t in contacts)):
        raise ValueError("bounce and contact labels must be finite and inside the source interval")
    config = physics3d.Config(fps=fps)
    output = {}
    for arm, pos in zip(ARMS, (labelled, predicted)):
        start = perf_counter()
        fitted = physics3d.track(camera, pos, config, bounce_refine=False)
        elapsed = perf_counter() - start
        events = [(t0 + event["k"] / fps, *event["xy"])
                  for event in fitted["events"] if event["kind"] == "bounce"]
        output[arm] = {
            "frames_with_position": int(np.isfinite(pos[:, 0]).sum()),
            "fit_ms_per_frame": 1000 * elapsed / len(pos),
            "scores": [
                dict(tolerance_s=tol, **score_events(events, bounces, contacts, tol)) for tol in tolerances_s
            ],
        }
    return {"frames": len(labelled), **output}


def synthetic_clip(seed):
    rng = np.random.default_rng(seed)
    camera = physics3d.Camera.look_at([5.3, -5.9, 2.75], [5.5, 13, 0], 830, (1280, 720))
    rally = physics3d_synth.rally(rng, n_shots=2)
    candidates, labelled = physics3d_synth.detections(rng, camera, rally["X"])
    predicted = candidates[:, 0, :2]
    predicted = np.where(camera.in_image(predicted)[:, None], predicted, np.nan)
    t0 = 11.2

    def rows(track):
        return [row.tolist() if np.isfinite(row).all() else None for row in track]

    return {
        "camera": {"K": camera.K.tolist(), "R": camera.R.tolist(), "t": camera.t.tolist(),
                   "image_size": list(camera.image_size)},
        "fps": rally["fps"], "source_start_s": t0,
        "bounces": [(t0 + t, x, y) for t, x, y in rally["bounces"]],
        "contacts_s": [t0 + t for kind, t, _ in rally["events"] if kind == "hit"
                       and t < len(labelled) / rally["fps"]],
        "labelled": rows(labelled), "predicted": rows(predicted),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="local JSON with a clips array")
    parser.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3], help="synthetic rally seeds")
    parser.add_argument("--tolerance-s", nargs="+", type=float, default=[0.04, 0.08])
    args = parser.parse_args(argv)
    if not all(0 <= value < np.inf for value in args.tolerance_s):
        parser.error("event tolerances must be finite and nonnegative")
    clips = (json.loads(args.manifest.read_text(encoding="utf-8"))["clips"] if args.manifest is not None
             else [synthetic_clip(seed) for seed in args.seeds])
    if not clips:
        parser.error("provide at least one clip")
    report = {"input": "local" if args.manifest is not None else "synthetic",
              "clips": [evaluate_clip(clip, args.tolerance_s) for clip in clips]}
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
