#!/usr/bin/env python3
"""Detection benchmark on synthetic clips: hit precision/recall/F1 and timing error, rally count,
and match-start error for both detectors. Generates the clips first if missing.
Optionally evaluates ball tracking and crop coverage on synthetic reel scenes.

  python benchmarks/run_eval.py [--tol 0.05] [--reel] [--json results.json]

With --reel, JSON contains separate audio and reel result lists.
"""
import argparse
import json
import os
import sys
import time
from math import isfinite

import numpy as np
from scipy.optimize import linear_sum_assignment

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from opencourtvision.detection.audio import detect_hits, group_rallies, load_audio, loudness  # noqa: E402
from opencourtvision.detection.match_start import estimate_match_start, warmup_cutoff  # noqa: E402
from opencourtvision.synthetic import SCENARIOS, make_clip, scenario  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
HIT_TOLERANCE_S = 0.05


def pair_hits(pred, truth, tol):
    """Maximize one-to-one matches within tolerance, then minimize total timing error."""
    if not tol >= 0:
        return []
    events = sorted(
        [(t, False, i) for i, t in enumerate(pred) if isfinite(t)]
        + [(t, True, i) for i, t in enumerate(truth) if isfinite(t)]
    )
    pairs = []
    start = 0
    for end in range(1, len(events) + 1):
        if end < len(events) and events[end][0] - events[end - 1][0] <= tol:
            continue
        # No pair can connect across a gap greater than the tolerance.
        group = events[start:end]
        start = end
        if len(group) < 2:
            continue
        if len(group) == 2:
            first, second = group
            if first[1] != second[1]:
                pairs.append((second[2], first[2]) if first[1] else (first[2], second[2]))
            continue

        candidates = [(t, i) for t, labeled, i in group if not labeled]
        labels = [(t, i) for t, labeled, i in group if labeled]
        if not candidates or not labels:
            continue
        predicted_times = np.asarray([t for t, _ in candidates])
        reference_times = np.asarray([t for t, _ in labels])
        errors = np.abs(reference_times[:, None] - predicted_times)
        valid = errors <= tol
        # One forbidden edge costs more than the total error of all valid matches.
        penalty = (min(errors.shape) + 1) * tol + 1.0
        label_rows, candidate_cols = linear_sum_assignment(np.where(valid, errors, penalty))
        pairs.extend((candidates[col][1], labels[row][1])
                     for row, col in zip(label_rows, candidate_cols) if valid[row, col])
    return pairs


def match_hits(pred, truth, tol):
    """One-to-one matching within tol seconds; returns tp, fp, fn, abs errors."""
    pred, truth = list(pred), list(truth)
    pairs = pair_hits(pred, truth, tol)
    tp = len(pairs)
    return tp, len(pred) - tp, len(truth) - tp, [abs(pred[i] - truth[j]) for i, j in pairs]


def evaluate(name, data_dir, tol):
    src = os.path.join(data_dir, f"{name}.mp4")
    if not os.path.exists(src):
        make_clip(scenario(name), data_dir)
    gt = json.load(open(os.path.join(data_dir, f"{name}.json")))
    t0 = time.time()
    sr, x = load_audio(src)
    le, bg, _ = loudness(sr, x)
    t, amp = detect_hits(le, bg)
    R = group_rallies(t, amp)
    rt = time.time() - t0
    tp, fp, fn, errs = match_hits(list(t), gt["hits"], tol)
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    res = dict(clip=name, audio_s=round(len(x) / sr, 1), gt_hits=len(gt["hits"]), detected=len(t), tp=tp, fp=fp, fn=fn,
               precision=round(prec, 3), recall=round(rec, 3), f1=round(2 * prec * rec / max(1e-9, prec + rec), 3),
               timing_err_ms_mean=round(1000 * float(np.mean(errs)), 1) if errs else None,
               timing_err_ms_max=round(1000 * float(np.max(errs)), 1) if errs else None,
               gt_rallies=len(gt["rallies"]), detected_rallies=len(R), detect_runtime_s=round(rt, 2))
    if "match_start_s" in gt:
        start, ev = warmup_cutoff(R)
        res["match_start_gt_s"] = gt["match_start_s"]
        res["warmup_cutoff_s"] = round(start, 2)
        res["warmup_cutoff_err_s"] = round(start - gt["match_start_s"], 2)
        res["warmup_cutoff_conf"] = ev.get("confidence")
        rs = estimate_match_start(src)
        est = rs.get("estimate_s")
        res["rhythm_estimate_s"] = None if est is None else round(est, 2)
        res["rhythm_estimate_err_s"] = None if est is None else round(est - gt["match_start_s"], 2)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=os.path.join(HERE, "data"))
    ap.add_argument("--tol", type=float, default=HIT_TOLERANCE_S, help="hit match tolerance (s)")
    ap.add_argument("--json", help="write results JSON here")
    ap.add_argument("--reel", action="store_true", help="also run the synthetic ball-follow reel benchmark (requires OpenCV)")
    A = ap.parse_args(argv)
    rows = [evaluate(n, A.data, A.tol) for n in SCENARIOS]
    cols = ["clip", "gt_hits", "detected", "precision", "recall", "f1", "timing_err_ms_mean", "timing_err_ms_max", "gt_rallies", "detected_rallies", "detect_runtime_s"]
    print(" | ".join(cols))
    for r in rows:
        print(" | ".join(str(r[c]) for c in cols))
    for r in rows:
        if "match_start_gt_s" in r:
            print(f"\nmatch start ({r['clip']}): truth {r['match_start_gt_s']} s | warmup_cutoff {r['warmup_cutoff_s']} s "
                  f"(err {r['warmup_cutoff_err_s']:+} s, conf {r['warmup_cutoff_conf']}) | rhythm estimate {r['rhythm_estimate_s']} s "
                  f"(err {r['rhythm_estimate_err_s']} s)")
    results = rows
    if A.reel:
        from benchmarks.reel_tracking_bench import MATCH_TOLERANCE_PX, run

        reel_rows = run()
        print(f"\nReel ground truth (same-frame detection tolerance: {MATCH_TOLERANCE_PX:g} px)")
        reel_cols = ["clip", "ball_present_frames", "candidate_backed_frames", "estimated_frames", "detection_rate_pct",
                     "mean_matched_error_px", "camera_weak_observations", "true_crop_coverage_pct", "legacy_crop_proxy_pct", "wide",
                     "max_pan_cap_ratio", "pan_cap_pass", "runtime_s"]
        print(" | ".join(reel_cols))
        for r in reel_rows:
            print(" | ".join(str(r[c]) for c in reel_cols))
        results = dict(audio=rows, reel=reel_rows)
    if A.json:
        json.dump(results, open(A.json, "w"), indent=1)
    return results


if __name__ == "__main__":
    main()
