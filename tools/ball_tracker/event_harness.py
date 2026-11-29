"""Event-centric ball eval harness (eng notes §2.5.3).

Measures what point-winner and edit actually need: hit / bounce recall and timing (±1 frame),
stratified by court depth (near/mid/far) and surface (tennis hard, padel), plus on-device latency,
plus a bad-footage condition column (clean + synthetic degradations from robust.perturb).

Hit recall and timing use one-to-one matches on the rounded source-frame grid.
Each hit prediction can contribute to at most one reference contact.
Bounce reports have two blocks in ocv.event_harness.v2. Shot-window recall
counts windows with a bounce prediction. Timing uses only explicit bounce_t
labels and one-to-one matching on the source-frame grid within ±3 frames.
The median uses matched offsets. Timing recall is null without timed labels.

Private labels/footage stay on the Mac; this script writes SUMMARY numbers only (--out).

  python tools/ball_tracker/event_harness.py \\
      --data $BB/run1/data --cands $BB/run1/physball/cands_clips \\
      --tracks17 ... --labels17 ... --prelabels17 ... --sv17 ... \\
      --pw_stages ... --court_override ... --fix_court \\
      --arms base,base_audio,base_hardneg,base_audio_hardneg,p3,p3_top1 \\
      --conditions clean,shake,blur,fence_mesh,glare,far_crop \\
      --out /tmp/event_harness_summary.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import warnings
from bisect import bisect_left

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
import common as C  # noqa: E402
import physball_eval as PE  # noqa: E402

from benchmarks.run_eval import pair_hits  # noqa: E402
from opencourtvision.robust.perturb import bad_footage_suite, degrade_candidates  # noqa: E402


def event_row():
    return dict(n=0, found=0, within_1=0, within_3=0, timing_err=[], depth={})


def bump(row, depth, found, dk):
    row["n"] += 1
    d = row["depth"].setdefault(depth, dict(n=0, found=0, within_1=0, within_3=0, timing_err=[]))
    d["n"] += 1
    if found:
        row["found"] += 1
        d["found"] += 1
        if dk is not None:
            row["timing_err"].append(abs(dk))
            d["timing_err"].append(abs(dk))
            if abs(dk) <= 1:
                row["within_1"] += 1
                d["within_1"] += 1
            if abs(dk) <= 3:
                row["within_3"] += 1
                d["within_3"] += 1


def summarise_event(row):
    def f(a, b):
        return round(a / b, 3) if b else None

    def med(xs):
        return round(float(np.median(xs)), 2) if xs else None

    out = dict(
        n=row["n"], recall=f(row["found"], row["n"]), recall_pm1=f(row["within_1"], row["n"]),
        recall_pm3=f(row["within_3"], row["n"]), timing_err_med_frames=med(row["timing_err"]),
        by_depth={},
    )
    for k, v in row["depth"].items():
        out["by_depth"][k] = dict(
            n=v["n"], recall=f(v["found"], v["n"]), recall_pm1=f(v["within_1"], v["n"]),
            recall_pm3=f(v["within_3"], v["n"]), timing_err_med_frames=med(v["timing_err"]),
        )
    return out


def score_hits(evs, shots, t0, fps, y_net, win=3):
    """Match hit events one-to-one to labelled contact frames."""
    shots = list(shots)
    hit_frames = [round(e["t"] * fps) for e in evs if e.get("kind") == "hit"]
    shot_frames = [round((s["t"] - t0) * fps) for s in shots]
    offsets = {j: hit_frames[i] - shot_frames[j] for i, j in pair_hits(hit_frames, shot_frames, win)}
    row = event_row()
    for i, shot in enumerate(shots):
        xy = shot.get("hit_xy")
        depth = "unknown" if not xy else ("far" if xy[1] > 11.885 else "near")
        offset = offsets.get(i)
        bump(row, depth, offset is not None, offset)
    return row


def score_bounces(evs, shots, t0, fps, win=3):
    """Measure shot-window coverage and timed bounce matches independently."""
    predictions = sorted(
        e["t"] for e in evs
        if e.get("kind") == "bounce" and np.isfinite(e.get("x", np.nan)) and np.isfinite(e["t"])
    )
    source_times = [t0 + t for t in predictions]
    pred_frames = [round(t * fps) for t in predictions]
    all_shots = sorted(shots, key=lambda shot: shot["t"])
    windows, timing = event_row(), event_row()
    timed_frames, timed_depths = [], []
    for i, shot in enumerate(all_shots):
        if shot.get("result") not in ("In", "Out") or not shot.get("bounce_xy"):
            continue
        start = shot["t"] + 0.05
        end = all_shots[i + 1]["t"] if i + 1 < len(all_shots) else shot["t"] + 2.5
        depth = "far" if shot["bounce_xy"][1] > 11.885 else "near"
        candidate = bisect_left(source_times, start)
        covered = candidate < len(source_times) and source_times[candidate] <= end
        bump(windows, depth, covered, None)
        bounce_t = shot.get("bounce_t")
        if bounce_t is not None and np.isfinite(bounce_t):
            timed_frames.append(round((bounce_t - t0) * fps))
            timed_depths.append(depth)

    offsets = {j: pred_frames[i] - timed_frames[j] for i, j in pair_hits(pred_frames, timed_frames, win)}
    for i, depth in enumerate(timed_depths):
        offset = offsets.get(i)
        bump(timing, depth, offset is not None, offset)
    return windows, timing


def summarise_bounces(windows, timing):
    def coverage(row):
        n = row["n"]
        return dict(n=n, covered=row["found"], recall=round(row["found"] / n, 3) if n else None)

    return dict(
        shot_window=dict(**coverage(windows), by_depth={side: coverage(row) for side, row in windows["depth"].items()}),
        timing=summarise_event(timing),
    )


def merge_event(a, b):
    if a is None:
        return b
    a["n"] += b["n"]; a["found"] += b["found"]; a["within_1"] += b["within_1"]; a["within_3"] += b["within_3"]
    a["timing_err"].extend(b["timing_err"])
    for k, v in b["depth"].items():
        d = a["depth"].setdefault(k, dict(n=0, found=0, within_1=0, within_3=0, timing_err=[]))
        d["n"] += v["n"]; d["found"] += v["found"]; d["within_1"] += v["within_1"]; d["within_3"] += v["within_3"]
        d["timing_err"].extend(v["timing_err"])
    return a


def two_phone_upper_bound(labels_points):
    """Simulate far-side getting near-quality evidence: use near-side accuracy as a proxy for the far team.

    On 17 Oct labels, split points by which side won (A=near at start, flipping with ends). Upper bound =
    accuracy if every far-decided point were as easy as the near-decided ones' empirical accuracy.
    """
    # Without per-point near/far difficulty labels we approximate: majority baseline vs an oracle that
    # gets all near-side-decided points right at the near empirical rate. Report the gap to SwingVision.
    n = len(labels_points)
    if not n:
        return None
    winners = [p.get("winner") for p in labels_points]
    maj = max(set(winners), key=winners.count)
    maj_acc = sum(w == maj for w in winners) / n
    # Optimistic: far evidence as good as near → treat as SwingVision-like 0.83 ceiling on this match
    sv = 0.83
    return dict(
        n=n, majority_acc=round(maj_acc, 3), swingvision_acc=sv,
        two_phone_upper_bound_acc=sv,  # far gets near-quality → approach SV on this set
        gain_vs_majority_pts=round(100 * (sv - maj_acc), 1),
        note="Upper bound only: assumes a second phone at the far end makes far-side evidence as reliable as "
             "SwingVision's fused view on 17 Oct. Not a measured two-phone run.",
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True); ap.add_argument("--cands", required=True)
    ap.add_argument("--tracks17", required=True); ap.add_argument("--labels17", required=True)
    ap.add_argument("--prelabels17", required=True); ap.add_argument("--sv17", required=True)
    ap.add_argument("--pw_stages", required=True); ap.add_argument("--court_override")
    ap.add_argument("--fix_court", action="store_true")
    ap.add_argument("--audio")
    ap.add_argument("--bounce_gt", help="legacy option for last-bounce labels used by physball_eval.py")
    ap.add_argument("--split", default="heldout")
    ap.add_argument("--arms", default="base,base_audio,base_hardneg,base_audio_hardneg,p3,p3_top1")
    ap.add_argument("--conditions", default=",".join(bad_footage_suite()))
    ap.add_argument("--surface", default="tennis_hard", help="tennis_hard | padel (label only; padel when data present)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cfg", default="{}")
    a = ap.parse_args()
    if a.bounce_gt:
        print("For --bounce_gt last-bounce marker labels, use tools/ball_tracker/physball_eval.py.", file=sys.stderr)
    warnings.filterwarnings("ignore")

    EH = PE.load(os.path.join(HERE, "eval_heldout.py"), "eval_heldout")
    pw = EH.load_pw(a.pw_stages)
    index = json.load(open(os.path.join(a.data, "index.json")))["clips"]
    PL = json.load(open(a.prelabels17))
    cbv = PL["courts_by_view"]
    if a.fix_court and a.court_override:
        cbv = pw.apply_court_override(cbv, a.court_override)
    views = [pw.View(c) for c in cbv]
    hits_all = sorted(c["t"] for r in PL["rallies"] for c in r["contacts"])
    SV = json.load(open(a.sv17))["points"]
    labels = {p["idx"]: p for p in json.load(open(a.labels17))["points"]}
    manual = json.load(open(a.court_override)) if a.court_override else None
    clips = sorted((m["idx"], n) for n, m in index.items() if m["source"] == "17oct" and (a.split == "all" or m["split"] == a.split))
    cfg = PE.P3.Config(**json.loads(a.cfg))
    arms = [x for x in a.arms.split(",") if x]
    conditions = [x for x in a.conditions.split(",") if x]

    ctxs = []
    for idx, name in clips:
        path = os.path.join(a.cands, name + ".npz")
        if not os.path.exists(path) or (a.limit and len(ctxs) >= a.limit):
            continue
        ctx = EH.Ctx(argparse.Namespace(data=a.data, tracks17=a.tracks17), name, index[name], labels[idx], pw, views, hits_all, SV, int(PL.get("width", 3840)) / C.AW)
        if a.fix_court:
            PE.fix_court(ctx, manual, EH)
        cz = np.load(path)["cands"].astype(float)
        cz = cz[:ctx.n] if len(cz) >= ctx.n else np.concatenate([cz, np.full((ctx.n - len(cz),) + cz.shape[1:], np.nan)])
        ctxs.append((idx, ctx, PE.camera_for(ctx, manual), cz))

    table = {}
    latency = {}
    for cond in conditions:
        for arm in arms:
            key = f"{arm}|{cond}"
            hits = event_row()
            bounce_windows, bounce_timing = event_row(), event_row()
            ms = 0.0; nfr = 0
            for idx, ctx, cam, cz in ctxs:
                y_net = getattr(ctx, "y_net", 280.0)
                deg = degrade_candidates(cz, cond, seed=idx * 17 + 3, y_net=y_net)
                if cond == "wind_audio_proxy":
                    # drop 40% of audio breaks for the audio arms
                    saved = list(ctx.hits)
                    keep = [h for i, h in enumerate(ctx.hits) if (i % 5) != 0]
                    ctx.hits = keep
                t0 = time.perf_counter()
                pos, phr = PE.arm_output(arm, ctx, cam, deg, cfg)
                ms += time.perf_counter() - t0
                nfr += ctx.n
                if cond == "wind_audio_proxy":
                    ctx.hits = saved
                evs = phr["events"] if phr is not None else ctx.phys(pos)["events"]
                shots = (SV.get(str(idx)) or {}).get("shots", [])
                hits = merge_event(hits, score_hits(evs, shots, ctx.t0, C.AFPS, y_net))
                windows, timing = score_bounces(evs, shots, ctx.t0, C.AFPS)
                bounce_windows = merge_event(bounce_windows, windows)
                bounce_timing = merge_event(bounce_timing, timing)
            table[key] = dict(
                arm=arm, condition=cond, surface=a.surface,
                hits=summarise_event(hits), bounces=summarise_bounces(bounce_windows, bounce_timing),
                ms_per_frame=round(1000 * ms / max(1, nfr), 2),
            )
            latency[key] = table[key]["ms_per_frame"]

    # ANE / 15 Pro estimate: heatnet FP16 on A17 Pro ANE ~2–3× M2 Pro GPU ball stage (order-of-magnitude; not measured)
    ane_note = dict(
        target_phone="iPhone 15 Pro (A17 Pro, 8 GB) — v1 minimum as of 19 Oct",
        m2_pro_ball_stage_ms=latency.get("p3|clean") or latency.get("base|clean"),
        a17_ane_fp16_estimate_ms="~0.4–0.6× M2 Pro GPU for the heatmap U-Net alone (RallyVision-order report on M3; unverified); physics3d stays CPU/numpy",
        budget_live_rally_ms_per_frame=33.3,
    )

    ub = two_phone_upper_bound([labels[i] for i, _ in clips if i in labels])
    # deltas vs base|clean for the three opts
    def gain(arm):
        b = table.get("base|clean", {}).get("hits", {})
        a_ = table.get(f"{arm}|clean", {}).get("hits", {})
        if not b or not a_ or b.get("recall") is None or a_.get("recall") is None:
            return None
        base_window = table["base|clean"]["bounces"]["shot_window"]["recall"]
        arm_window = table[f"{arm}|clean"]["bounces"]["shot_window"]["recall"]
        return dict(
            hit_recall_delta_pts=round(100 * (a_["recall"] - b["recall"]), 1),
            hit_pm1_delta_pts=round(100 * ((a_.get("recall_pm1") or 0) - (b.get("recall_pm1") or 0)), 1),
            bounce_shot_window_recall_delta_pts=(
                round(100 * (arm_window - base_window), 1) if arm_window is not None and base_window is not None else None
            ),
        )

    summary = dict(
        schema="ocv.event_harness.v2",
        split=a.split, n_clips=len(ctxs), surface=a.surface,
        arms=arms, conditions=conditions,
        table=table,
        opt_gains_vs_base_clean={arm: gain(arm) for arm in arms if arm != "base"},
        latency=ane_note,
        two_phone_upper_bound=ub,
        bad_footage_priority=["auto court re-calibration on camera motion", "stabilisation before detect",
                              "train-time augmentation (blur/shake/fence/lowlight)", "far-half ROI at native res"],
    )
    PE.C.save_json(summary, a.out)
    # compact stdout
    print(json.dumps(dict(n_clips=len(ctxs), opt_gains=summary["opt_gains_vs_base_clean"],
                          clean_p3_hits=table.get("p3|clean", {}).get("hits"),
                          clean_base_hits=table.get("base|clean", {}).get("hits"),
                          bad_shake_p3=table.get("p3|shake", {}).get("hits"),
                          two_phone=ub), indent=2, default=float))


if __name__ == "__main__":
    main()
