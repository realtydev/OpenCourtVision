"""Run OpenCourtVision and full-frame TrackNetV3 on a frozen fixed-camera clip set."""

import argparse
import csv
import hashlib
import json
import platform
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter

import cv2
import numpy as np

from benchmarks.anchored_rebounds import recover_anchored_rebounds, recover_projected_rebounds
from benchmarks.background_observations import reject_background_observations
from benchmarks.ball_color import refine_with_ball_color
from benchmarks.bounce_filter import filter_bounces
from benchmarks.budget_crop import recover_from_budget_crop
from benchmarks.coreml_tracknet import CoreMLTrackNet
from benchmarks.crop_recovery import recover_from_center_crop
from benchmarks.fast_crop import recover_from_fast_crop
from benchmarks.flight_observations import recover_flight_observations
from benchmarks.offscreen_lobs import suppress_offscreen_lobs
from benchmarks.peak_consensus import reconcile_peak_choices
from benchmarks.residual_localization import bridge_transient_positions, refine_streak_centers
from benchmarks.run_eval import pair_hits
from benchmarks.tracker_coverage import ball_coverage, compare_coverage, load_external
from benchmarks.trajectory_candidates import reselect_trajectory
from benchmarks.weak_candidates import WeakCandidateTrackNet
from opencourtvision.ball.bounce import clean_bounces, detect_bounces
from opencourtvision.ball.gap_estimate import estimate_short_gaps, support_estimates_with_image
from opencourtvision.ball.live import tracklets
from opencourtvision.ball.tracker import BallEngine
from opencourtvision.ball.tracknet3 import SEQ_LEN, TrackNetV3
from opencourtvision.cli.bench_ball import label_metrics
from opencourtvision.eval.events import prf

DEFAULT_VARIANTS = ("ocv", "ocv_roi_raw", "tracknet_full", "ocv_full", "ocv_full_live")
ESTIMATE_VARIANT = "ocv_hybrid_estimated"
PIXEL_VARIANT = "ocv_hybrid_image_support"
CROP_VARIANT = "ocv_hybrid_image_crop"
FAST_CROP_VARIANT = "ocv_hybrid_fast_crop"
TILE_VARIANT = "ocv_hybrid_budget_crop"
DETAIL_VARIANT = "ocv_hybrid_detail_crop"
WEAK_VARIANT = "ocv_hybrid_weak_crop"
TRAJECTORY_VARIANT = "ocv_hybrid_trajectory_crop"
COLOR_VARIANT = "ocv_hybrid_trajectory_color"
RESIDUAL_VARIANT = "ocv_hybrid_residual"
BOUNDARY_VARIANT = "ocv_hybrid_boundary"
PROJECTED_REBOUND_VARIANT = "ocv_hybrid_projected_rebound"
BOUNDARY_VARIANTS = (BOUNDARY_VARIANT, PROJECTED_REBOUND_VARIANT)
RESIDUAL_VARIANTS = (RESIDUAL_VARIANT, *BOUNDARY_VARIANTS)
COLOR_VARIANTS = (COLOR_VARIANT, *RESIDUAL_VARIANTS)
TRAJECTORY_VARIANTS = (TRAJECTORY_VARIANT, *COLOR_VARIANTS)
LINKED_VARIANTS = (WEAK_VARIANT, *TRAJECTORY_VARIANTS)
DETAIL_VARIANTS = (DETAIL_VARIANT, *LINKED_VARIANTS)
FAST_VARIANTS = (FAST_CROP_VARIANT, TILE_VARIANT, *DETAIL_VARIANTS)
RECOVERY_VARIANTS = (ESTIMATE_VARIANT, PIXEL_VARIANT, CROP_VARIANT, *FAST_VARIANTS)
VARIANTS = (*DEFAULT_VARIANTS, "ocv_hybrid", *RECOVERY_VARIANTS)
DETAIL_SIZE = (384, 216)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def decode(path, size, source_size, expected_frames, fps):
    capture = cv2.VideoCapture(str(path))
    frames = []
    try:
        if not capture.isOpened() or not np.isclose(capture.get(cv2.CAP_PROP_FPS), fps, atol=0.001):
            raise ValueError(f"{path}: cannot open video at {fps:g} fps")
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if frame.shape[1::-1] != source_size:
                raise ValueError(f"{path}: frame size does not match benchmark manifest")
            frames.append(cv2.resize(frame, size, interpolation=cv2.INTER_AREA))
    finally:
        capture.release()
    if len(frames) != expected_frames:
        raise ValueError(f"{path}: expected {expected_frames} frames, decoded {len(frames)}")
    return frames


def ball_labels(path, size, source_size, n_frames):
    labels = {}
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            frame, visible = int(row["Frame"]), int(row["Visibility"])
            if not 0 <= frame < n_frames or frame in labels or visible not in (0, 1):
                raise ValueError(f"{path}: invalid or duplicate label for frame {frame}")
            if not visible:
                labels[frame] = None
                continue
            x, y = float(row["X"]), float(row["Y"])
            if not (0 <= x < source_size[0] and 0 <= y < source_size[1]):
                raise ValueError(f"{path}: invalid ball centre at frame {frame}")
            labels[frame] = (x * size[0] / source_size[0], y * size[1] / source_size[1])
    return labels


def raw_bounces(positions, fps):
    tracks = tracklets(positions)
    for track in tracks:
        track.live = True
    bounces, _ = clean_bounces(detect_bounces(tracks, fps), fps)
    return bounces


def run_variant(variant, model, frames, fps):
    if variant == "tracknet_full":
        positions = np.full((len(frames), 2), np.nan)
        for start in range(0, len(frames), SEQ_LEN):
            for index, blobs in enumerate(model.detect(frames[start:start + SEQ_LEN]), start):
                if blobs:
                    positions[index] = blobs[0][:2]
        return positions, raw_bounces(positions, fps)
    mode = {"ocv_full": "tracknet_full", "ocv_full_live": "tracknet_full", "ocv_hybrid": "tracknet_hybrid"}.get(variant, "roi")
    engine = BallEngine(tracknet=model, fps=fps, tracking_mode=mode,
                        use_live_filter=variant in ("ocv", "ocv_full_live"))
    result = engine.run(frames)
    bounces = raw_bounces(result["pos"], fps) if variant == "ocv_roi_raw" else result["bounces"]
    return result["pos"], bounces


class _OriginalPeaks:
    """Replay the original blob selection without another model forward."""

    bg = True

    def __init__(self, rows):
        self.rows = iter(rows)

    def detect_with_weak_peaks(self, frames):
        return [next(self.rows) for _ in frames]


def _run_recovery(variant, detector, detail, frames, fps, size):
    sources = {}
    rejected = []
    if variant in LINKED_VARIANTS:
        wrapper = WeakCandidateTrackNet(detector, collect_peaks=variant in TRAJECTORY_VARIANTS)
        linked, _ = run_variant("ocv_hybrid", wrapper, frames, fps)
        observed, bounces = run_variant("ocv_hybrid", _OriginalPeaks(wrapper.original_peaks), frames, fps)
    else:
        linked = None
        observed, bounces = run_variant("ocv_hybrid", detector, frames, fps)
    pos, recovered = estimate_short_gaps(observed, fps, size)
    if variant == ESTIMATE_VARIANT:
        return pos, bounces, observed, {"motion_estimate": recovered}, rejected
    pos, recovered = support_estimates_with_image(frames, observed, pos, recovered)
    sources["image_supported_recovery"] = recovered
    if linked is not None:
        stronger = np.isfinite(linked).all(axis=1) & np.any(linked != observed, axis=1)
        pos[stronger] = linked[stronger]
        sources["motion_linked_heatmap"] = stronger
    if variant == CROP_VARIANT:
        crop, mask, bounces = recover_from_center_crop(detector, frames, observed, bounces, fps)
        pos[mask] = crop[mask]
        sources["center_crop_observation"] = mask
    if variant in FAST_VARIANTS:
        crop, mask, bounces = recover_from_fast_crop(frames, observed, bounces, fps)
        pos[mask] = crop[mask]
        sources["fast_crop_observation"] = mask
        bounces, rejected = filter_bounces(crop, bounces, fps)
    if variant == TILE_VARIANT:
        crop, mask = recover_from_budget_crop(detector, frames, observed, fps)
        pos[mask] = crop[mask]
        sources["native_tile_observation"] = mask
    if variant in DETAIL_VARIANTS:
        crop, mask, _ = recover_from_center_crop(detail, frames, observed, [], fps, crop_size=DETAIL_SIZE, center_y=0.4)
        pos[mask] = crop[mask]
        sources["detail_crop_observation"] = mask
    if variant in TRAJECTORY_VARIANTS:
        pos, trajectory = reselect_trajectory(frames, wrapper.peak_rows, pos, fps, protected=mask)
        sources["trajectory_observation"] = trajectory
        bounces = recover_anchored_rebounds(frames, linked, wrapper.component_rows, bounces, fps)
    if variant in COLOR_VARIANTS:
        pos, measured, removed = refine_with_ball_color(frames, pos, wrapper.peak_rows)
        sources["color_verified_observation"] = measured
        sources["color_rejected_observation"] = removed
    if variant in RESIDUAL_VARIANTS:
        bridged_positions, bridged = bridge_transient_positions(frames, pos, fps)
        pos, flight = recover_flight_observations(frames, pos, wrapper.peak_rows)
        pos[bridged] = bridged_positions[bridged]
        sources["flight_observation"] = flight & ~bridged
        sources["bridged_transient_observation"] = bridged
        pos, recentered = refine_streak_centers(frames, pos, fps)
        sources["streak_center_observation"] = recentered
        pos, removed = reject_background_observations(frames, pos, wrapper.peak_rows)
        sources["background_rejected_observation"] = removed
    if variant in BOUNDARY_VARIANTS:
        pos, reconciled = reconcile_peak_choices(pos, wrapper.peak_rows, size[0], fps, removed)
        sources["reconciled_peak_observation"] = reconciled
        pos, suppressed = suppress_offscreen_lobs(pos, size, fps)
        sources["offscreen_rejected_observation"] = suppressed
    if variant == PROJECTED_REBOUND_VARIANT:
        bounces = recover_projected_rebounds(observed, wrapper.component_rows, bounces, fps)
    return pos, bounces, observed, sources, rejected


def attribute_roi_losses(baseline, trace, labels, tolerance_px):
    """Track true accepts, losses and recoveries frame by frame on the same visible references."""
    counts = Counter(dict(baseline_correct=0, baseline_kept=0, raw_correct=0, live_correct=0,
                          tracknet_not_run=0, window_top_incorrect=0, window_top_not_selected=0,
                          wrong_hsv_on_baseline_lost_before_filter=0, absent_at_fusion=0,
                          baseline_correct_removed_by_live_filter=0, all_raw_correct_removed_by_live_filter=0,
                          raw_gains_over_baseline=0, live_gains_over_baseline=0))
    removed = {int(frame): tr.reasons or ["segment_rejected"] for tr in trace["tracklets"] for frame in tr.idx}
    filter_reasons = Counter()
    for frame, gt in labels.items():
        if gt is None:
            continue
        base_ok, raw_ok, live_ok, top_ok = (
            bool(np.linalg.norm(track[frame] - gt) <= tolerance_px)
            for track in (baseline, trace["raw"], trace["pos"], trace["tracknet_top"])
        )
        counts.update(baseline_correct=base_ok, raw_correct=raw_ok, live_correct=live_ok,
                      baseline_kept=base_ok and live_ok, raw_gains_over_baseline=raw_ok and not base_ok,
                      live_gains_over_baseline=live_ok and not base_ok)
        if raw_ok and not live_ok:
            counts["all_raw_correct_removed_by_live_filter"] += 1
            counts["baseline_correct_removed_by_live_filter"] += base_ok
            filter_reasons.update(removed[frame])
        if base_ok and not raw_ok:
            if not trace["tracknet_sampled"][frame]:
                counts["tracknet_not_run"] += 1
            elif not top_ok:
                counts["window_top_incorrect"] += 1
            else:
                counts["window_top_not_selected"] += 1
            counts["wrong_hsv_on_baseline_lost_before_filter"] += bool(
                np.isfinite(trace["hsv"][frame]).all() and not np.isfinite(trace["tracknet"][frame]).all()
            )
            counts["absent_at_fusion"] += not np.isfinite(trace["raw"][frame]).all()
    return dict(counts=counts, live_filter_reasons=filter_reasons)


def measure_bounces(predictions, clip, tolerance_s):
    fps = clip["fps"]
    truth = clip["bounce_frames"]
    windows = clip["bounce_review_windows"]
    if not windows or any(not 0 <= start <= end < clip["frames"] for start, end in windows):
        raise ValueError(f"{clip['id']}: invalid bounce review windows")
    if any(previous[1] >= current[0] for previous, current in zip(windows, windows[1:])):
        raise ValueError(f"{clip['id']}: bounce review windows must be disjoint and in frame order")
    if len(truth) != len(set(truth)) or any(not any(start <= frame <= end for start, end in windows) for frame in truth):
        raise ValueError(f"{clip['id']}: repeated or out-of-window bounce reference")
    predicted = [p["frame"] for p in predictions if any(start <= p["frame"] <= end for start, end in windows)]
    matches = []
    for start, end in windows:
        preds = [frame for frame in predicted if start <= frame <= end]
        refs = [frame for frame in truth if start <= frame <= end]
        pairs = pair_hits(preds, refs, tolerance_s * fps)
        matches.extend(dict(reference_frame=refs[j], predicted_frame=preds[i], offset_ms=(preds[i] - refs[j]) * 1000 / fps)
                       for i, j in pairs)
    matched = len(matches)
    matched_ref = {match["reference_frame"] for match in matches}
    matched_pred = {match["predicted_frame"] for match in matches}
    observations = []
    for event in predictions:
        xy = np.array([event.get("x", np.nan), event.get("y", np.nan)], dtype=float)
        observations.append(dict(frame=int(event["frame"]), xy=xy.tolist() if np.isfinite(xy).all() else None,
                                 source=event.get("source")))
    return dict(prf(matched, len(predicted) - matched, len(truth) - matched),
                offsets_ms=[match["offset_ms"] for match in matches], matches=matches,
                missed_frames=[frame for frame in truth if frame not in matched_ref],
                false_positive_frames=[frame for frame in predicted if frame not in matched_pred],
                predicted_frames=predicted, all_predictions=[p["frame"] for p in predictions], observations=observations)


def pool(rows):
    ball = prf(*(sum(r["ball"][key] for r in rows) for key in ("tp", "fp", "fn")))
    bounce_rows = [row for row in rows if row["bounce"] is not None]
    bounce = prf(*(sum(r["bounce"][key] for r in bounce_rows) for key in ("tp", "fp", "fn")))
    offsets = [abs(offset) for r in bounce_rows for offset in r["bounce"]["offsets_ms"]]
    errors = [error for r in rows for error in r["localization_errors_px"]]
    timing = sum(median(r["tracking_s"]) for r in rows) if all(r["tracking_s"] for r in rows) else None
    coverage = Counter()
    for row in rows:
        coverage.update(row.get("coverage", {}).get("counts", {}))
    result = dict(
        clips=len(rows),
        ball=dict(ball, reviewed_frames=sum(r["label_frames"] for r in rows),
                  visible_frames=sum(r["visible_frames"] for r in rows),
                  outcomes=dict(coverage),
                  paired_error_p50_px=round(median(errors), 2) if errors else None,
                  paired_error_p90_px=round(float(np.percentile(errors, 90)), 2) if errors else None),
        bounce=dict(bounce, matched_mae_ms=round(sum(offsets) / len(offsets), 2) if offsets else None,
                    scored_clips=len(bounce_rows),
                    reviewed_seconds=round(sum(r["bounce_review_seconds"] for r in bounce_rows), 2)) if bounce_rows else None,
        fps=round(sum(r["frames"] for r in rows) / timing, 2) if timing else None,
        tracknet_windows=sum(r["tracknet_windows"] for r in rows) if timing else None,
    )
    if all("tracknet_ball" in row for row in rows):
        result["tracknet_ball"] = prf(*(sum(row["tracknet_ball"][key] for row in rows) for key in ("tp", "fp", "fn")))
        result["recovered_reviewed_frames"] = sum(row["recovered_reviewed_frames"] for row in rows)
    return result


def run(manifest, data, weights, device, repeats, variants=DEFAULT_VARIANTS, *, external=None, reference=None, coreml_cache=None):
    clips = manifest["clips"]
    if {clip["format"] for clip in clips} != {"singles", "doubles"} or len({clip["id"] for clip in clips}) != len(clips):
        raise ValueError("benchmark requires unique clip IDs and both match formats")
    size = tuple(manifest["size"])
    tolerance_px = manifest["ball_tolerance_px"]
    tolerance_s = manifest["bounce_tolerance_ms"] / 1000
    external = external or {}
    names = (*variants, *external)
    if not names or len(set(names)) != len(names):
        raise ValueError("at least one distinct tracker is required")
    reference = reference or ("tracknet_full" if "tracknet_full" in names else names[0])
    if reference not in names:
        raise ValueError(f"unknown coverage reference: {reference}")
    model = TrackNetV3(weights=str(weights), device=device) if variants else None
    fast_model = model
    if set(FAST_VARIANTS).intersection(variants) and model.device == "mps":
        fast_model = TrackNetV3(weights=str(weights), device=model.device, fast_mps=True)
    detail = None
    detail_base = fast_model
    detail_variants = [variant for variant in variants if variant in DETAIL_VARIANTS]
    if detail_variants:
        if coreml_cache is None:
            detail = TrackNetV3(weights=str(weights), device=model.device, fast_mps=True, input_size=DETAIL_SIZE)
        else:
            detail_base = CoreMLTrackNet(str(weights), coreml_cache, model.input_size)
            detail = CoreMLTrackNet(str(weights), coreml_cache, DETAIL_SIZE)
    per_clip, stage_attribution, comparisons = [], {}, {}
    for clip in clips:
        folder = data / clip["id"]
        video, annotations = folder / "clip.mp4", folder / "ball.csv"
        for path, key in ((video, "video_sha256"), (annotations, "ball_sha256")):
            if sha256(path) != clip[key]:
                raise ValueError(f"{path}: SHA-256 does not match benchmark manifest")
        fps, n_frames = clip["fps"], clip["frames"]
        labels = ball_labels(annotations, size, manifest["source_size"], n_frames)
        if not labels:
            raise ValueError(f"{annotations}: no ball labels")
        measurements = {variant: [] for variant in names}
        results = {}
        decode_s = background_s = None
        if model is not None:
            start = perf_counter()
            frames = decode(video, size, tuple(manifest["source_size"]), n_frames, fps)
            decode_s = perf_counter() - start
            start = perf_counter()
            model.set_background(frames[::max(1, len(frames) // 24)])
            if fast_model is not model:
                fast_model.bg = model.bg
            if detail_base is not fast_model:
                detail_base.bg = model.bg
            background_s = perf_counter() - start
            model.detect(frames[:SEQ_LEN])
            if fast_model is not model:
                fast_model.detect(frames[:SEQ_LEN])
            if detail_base is not fast_model:
                detail_base.detect(frames[:SEQ_LEN])
            if detail is not None:
                width, height = DETAIL_SIZE
                warmup = [frame[:height, :width] for frame in frames[:SEQ_LEN]]
                detail.set_background(warmup)
                detail.detect(warmup)
            for repeat in range(repeats):
                offset = repeat % len(variants)
                order = variants[offset:] + variants[:offset]
                for variant in order:
                    detector = detail_base if variant in DETAIL_VARIANTS else fast_model if variant in FAST_VARIANTS else model
                    detail_start = detail.windows_run if detail is not None else 0
                    windows = detector.windows_run
                    start = perf_counter()
                    observed = None
                    recovery_sources = {}
                    rejected_bounces = []
                    if variant in RECOVERY_VARIANTS:
                        pos, bounces, observed, recovery_sources, rejected_bounces = _run_recovery(
                            variant, detector, detail, frames, fps, size
                        )
                    else:
                        pos, bounces = run_variant(variant, detector, frames, fps)
                    measurements[variant].append(perf_counter() - start)
                    detail_windows = detail.windows_run - detail_start if variant in DETAIL_VARIANTS else 0
                    results[variant] = (pos, bounces, detector.windows_run - windows + detail_windows,
                                        observed, recovery_sources, rejected_bounces)
        for variant, (folder, rallyvision) in external.items():
            pos, bounces = load_external(folder / clip["id"], clip, size, manifest["source_size"], rallyvision)
            results[variant] = pos, bounces, None, None, {}, []
        clip_rows = {}
        for variant, (pos, bounces, windows, observed, recovery_sources, rejected_bounces) in results.items():
            coverage = ball_coverage(pos, labels, tolerance_px)
            errors = [row["error_px"] for row in coverage["reviewed"] if row["error_px"] is not None]
            clip_rows[variant] = dict(
                clip=clip["id"], format=clip["format"], variant=variant, frames=n_frames, tracking_s=measurements[variant],
                decode_s=None if variant in external else decode_s,
                background_s=None if variant in external else background_s, tracknet_windows=windows,
                label_frames=len(labels), visible_frames=sum(gt is not None for gt in labels.values()),
                ball=label_metrics(pos, labels, tolerance_px), localization_errors_px=errors, coverage=coverage,
                bounce=measure_bounces(bounces, clip, tolerance_s) if bounces is not None else None,
                bounce_review_seconds=sum(end - start + 1 for start, end in clip["bounce_review_windows"]) / fps,
            )
            if recovery_sources:
                for source, recovered in recovery_sources.items():
                    for row in coverage["reviewed"]:
                        if recovered[row["frame"]]:
                            row["position_source"] = source
                clip_rows[variant]["tracknet_ball"] = label_metrics(observed, labels, tolerance_px)
                clip_rows[variant]["recovered_reviewed_frames"] = sum(
                    "position_source" in row and row["detection_xy"] is not None for row in coverage["reviewed"]
                )
            if variant in FAST_VARIANTS:
                clip_rows[variant]["rejected_bounces"] = rejected_bounces
        per_clip.extend(clip_rows.values())
        comparisons[clip["id"]] = {
            variant: compare_coverage(clip_rows[reference], row) for variant, row in clip_rows.items() if variant != reference
        }
        if {"ocv", "tracknet_full"}.issubset(variants):
            trace = BallEngine(tracknet=model, fps=fps).run(frames, diagnostics=True)
            stage_attribution[clip["id"]] = attribute_roi_losses(results["tracknet_full"][0], trace, labels, tolerance_px)
        print(f"Measured {clip['id']} ({clip['format']}, {n_frames} frames)", flush=True)
    summary = {
        cohort: {variant: pool([r for r in per_clip if r["variant"] == variant and (cohort == "all" or r["format"] == cohort)])
                 for variant in names}
        for cohort in ("all", "singles", "doubles")
    }
    stage_summary = {}
    for cohort in summary if stage_attribution else ():
        counts, reasons = Counter(), Counter()
        for clip in clips:
            if cohort == "all" or clip["format"] == cohort:
                attribution = stage_attribution[clip["id"]]
                counts.update(attribution["counts"])
                reasons.update(attribution["live_filter_reasons"])
        stage_summary[cohort] = dict(counts=counts, live_filter_reasons=reasons)
    return dict(
        protocol=dict(size=size, ball_tolerance_px=tolerance_px, bounce_tolerance_ms=manifest["bounce_tolerance_ms"],
                      device=model.device if model is not None else None,
                      torch=model.torch.__version__ if model is not None else None, system=platform.platform(),
                      checkpoint_sha256=sha256(weights) if model is not None else None,
                      fast_mps_variants=[v for v in variants if v in FAST_VARIANTS
                                         and (v not in DETAIL_VARIANTS or coreml_cache is None)] if fast_model is not model else [],
                      coreml_neural_engine_variants=detail_variants if coreml_cache is not None else [],
                      repeats=repeats if model is not None else 0, audio=False, court_gate=False),
        summary=summary, per_clip=per_clip, roi_attribution=stage_summary, roi_attribution_by_clip=stage_attribution,
        coverage_reference=reference, coverage_vs_reference_by_clip=comparisons,
        external_trackers={name: "rallyvision" if rallyvision else "frame_csv" for name, (_, rallyvision) in external.items()},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--weights", type=Path, help="TrackNetV3 weights for built-in variants")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--device")
    parser.add_argument("--coreml-cache", type=Path, help="Opt into Core ML for detail crop variants on Apple Silicon")
    parser.add_argument("--variants", nargs="+", choices=VARIANTS)
    parser.add_argument("--external", action="append", default=[], metavar="NAME=DIR",
                        help="Import per-clip track.csv and optional bounces.json from an external tracker")
    parser.add_argument("--rallyvision", type=Path, metavar="DIR",
                        help="Import RallyVision's per-clip analysis.npz and bounces.json")
    parser.add_argument("--reference", help="Tracker used for coverage gains and losses (default: tracknet_full if present)")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    external = {}
    for spec in args.external:
        name, sep, path = spec.partition("=")
        if not sep or not name or not path or name in external:
            parser.error("--external requires a distinct NAME=DIR")
        external[name] = Path(path), False
    if args.rallyvision is not None:
        if "rallyvision" in external:
            parser.error("rallyvision cannot be supplied by both --external and --rallyvision")
        external["rallyvision"] = args.rallyvision, True
    variants = tuple(args.variants) if args.variants else DEFAULT_VARIANTS if args.weights or not external else ()
    if len(variants) != len(set(variants)):
        parser.error("--variants must be distinct")
    if variants and args.weights is None:
        parser.error("--weights is required for built-in variants")
    try:
        manifest = json.loads(args.manifest.read_text())
        report = run(manifest, args.data, args.weights, args.device, args.repeats, variants,
                     external=external, reference=args.reference, coreml_cache=args.coreml_cache)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
