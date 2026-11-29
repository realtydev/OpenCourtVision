"""Score exported amateur tennis holdout annotations against native-clock predictions."""

import argparse
import json
from collections import Counter
from fractions import Fraction
from math import hypot, isfinite
from pathlib import Path
from statistics import median

from benchmarks.run_eval import pair_hits
from opencourtvision.labels.amateur_holdout import EVENT_TYPES, SPLITS
from opencourtvision.labels.export_amateur_holdout import SCHEMA as ANNOTATION_SCHEMA

PREDICTION_SCHEMA = "ocv.amateur_tennis_holdout_predictions.v1"
SCHEMA = "ocv.amateur_tennis_holdout_scores.v1"
TOLERANCES_MS = (40, 80)
BALL_SOURCES = ("raw", "inlier", "filled")
SIDES = ("near", "far", "unknown")
REASONS = ("clear", "hard_to_see", "occluded", "out_of_frame", "visible_unspecified", "not_visible_unspecified")


def _ratio(n, d):
    return n / d if d else None


def _index(document, schema):
    if not isinstance(document, dict) or document.get("schema") != schema:
        raise ValueError(f"expected {schema}")
    rows = document.get("windows")
    if not isinstance(rows, list):
        raise ValueError(f"{schema}: expected a windows array")
    by_id = {}
    for row in rows:
        name = row.get("window_id") if isinstance(row, dict) else None
        if not isinstance(name, str) or not name or name in by_id:
            raise ValueError(f"{schema}: missing or duplicate window ID")
        by_id[name] = row
    return by_id


def _predictions(window, prediction):
    name = window["window_id"]
    base = prediction.get("time_base")
    zero = prediction.get("media_zero_pts")
    if (not isinstance(base, list) or any(type(value) is not int for value in base)
            or base != window["time_base"] or type(zero) is not int or zero != window["media_zero_pts"]):
        raise ValueError(f"{name}: prediction clock differs from annotation clock")
    if not all(isinstance(prediction.get(key), list) for key in ("ball", "events")):
        raise ValueError(f"{name}: predictions need ball and events arrays")
    ball = {source: {} for source in BALL_SOURCES}
    events = {kind: [] for kind in EVENT_TYPES}
    for row in prediction["ball"]:
        if (not isinstance(row, dict) or row.get("source") not in BALL_SOURCES or type(row.get("pts")) is not int):
            raise ValueError(f"{name}: ball predictions need integer PTS and raw, inlier, or filled source")
        xy = row.get("xy_px")
        if (not isinstance(xy, list) or len(xy) != 2
                or any(type(value) not in (int, float) or not isfinite(value) for value in xy)):
            raise ValueError(f"{name}: predictions need finite source pixel coordinates")
        source, pts = row["source"], row["pts"]
        if pts in ball[source]:
            raise ValueError(f"{name}: duplicate {source} ball prediction at PTS {pts}")
        ball[source][pts] = xy
    for row in prediction["events"]:
        if not isinstance(row, dict) or row.get("type") not in EVENT_TYPES or type(row.get("pts")) is not int:
            raise ValueError(f"{name}: events need bounce/contact type and integer PTS")
        events[row["type"]].append(row["pts"])
    return ball, events


def _ball_observations(window, predictions):
    radius = 8 * window["image_size"][0] / 1280
    observations = []
    for label in window["ball"]:
        if label["status"] != "ok":
            continue
        xy = label["xy_px"]
        predicted = predictions.get(label["pts"])
        matched = xy is not None and predicted is not None and hypot(predicted[0] - xy[0], predicted[1] - xy[1]) <= radius
        reason = label["visibility_reason"] or ("visible_unspecified" if xy is not None else "not_visible_unspecified")
        observations.append((label["frame"], reason, label["side"], xy is not None, predicted is not None, matched))
    return sorted(observations)


def _ball_counts(rows):
    checked = len(rows)
    visible = sum(row[3] for row in rows)
    predicted = sum(row[4] for row in rows)
    matched = sum(row[5] for row in rows)
    wrong = sum(row[3] and row[4] and not row[5] for row in rows)
    return dict(checked=checked, visible=visible, predicted=predicted, matched=matched,
                wrong_localizations=wrong, recall=_ratio(matched, visible))


def _streaks(rows):
    runs = []
    previous = None
    streak = 0
    for frame, _, _, visible, _, matched in rows:
        if streak and (previous + 1 != frame or not visible or matched):
            runs.append(streak)
            streak = 0
        if visible and not matched:
            streak += 1
        previous = frame
    if streak:
        runs.append(streak)
    return runs


def _ball_summary(windows):
    rows = [row for window in windows for row in window]
    streaks = [length for window in windows for length in _streaks(window)]
    reasons = {reason: _ball_counts([row for row in rows if row[1] == reason]) for reason in REASONS}
    out = reasons["out_of_frame"]
    return {
        **_ball_counts(rows),
        "by_visibility": reasons,
        "by_side": {side: _ball_counts([row for row in rows if row[2] == side]) for side in SIDES},
        "out_of_frame_predictions_per_100": _ratio(100 * out["predicted"], out["checked"]),
        "miss_streaks": len(streaks),
        "median_miss_streak_frames": median(streaks) if streaks else None,
        "longest_miss_streak_frames": max(streaks, default=0),
    }


def _continuous_intervals(intervals):
    merged = []
    for start, end in intervals:
        if merged and start == merged[-1][1]:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def _masked_duration(reviewed, masks):
    duration = 0
    masks = sorted(masks)
    for start, end in reviewed:
        covered_until = start
        for lo, hi in masks:
            right = min(end, hi)
            left = max(start, lo, covered_until)
            if left < right:
                duration += right - left
                covered_until = right
    return duration


def _event_observations(window, predictions, tolerance_ms):
    ms_per_tick = 1000 * Fraction(*window["time_base"])
    max_ticks = int(tolerance_ms // ms_per_tick)
    eligible = {kind: [] for kind in EVENT_TYPES}
    masks = {kind: [] for kind in EVENT_TYPES}
    for row in window["events"]:
        kind = row["type"]
        lo, hi = row["possible_pts"]
        if hi - lo <= max_ticks:
            eligible[kind].append(row)
        else:
            masks[kind].append((lo, hi))
    for row in window["unscored_events"]:
        masks[row["type"]].append(tuple(row["possible_pts"]))

    output = {}
    for kind, other in (("bounce", "contact"), ("contact", "bounce")):
        reviewed = _continuous_intervals(window["reviewed"][kind])
        excluded = masks[kind]
        submitted = predictions[kind]
        counts = Counter(outside_review=len(submitted), excluded_references=len(excluded))
        groups = Counter()
        errors = []
        for start, end in reviewed:
            gt = [row for row in eligible[kind] if start <= row["pts"] < end]
            pred = [pts for pts in submitted if start <= pts < end]
            counts["outside_review"] -= len(pred)
            pairs = pair_hits([pts - start for pts in pred], [row["pts"] - start for row in gt], max_ticks)
            counts.update(tp=len(pairs), fn=len(gt) - len(pairs))
            for row in gt:
                groups[row["side"], "reference"] += 1
            for i, j in pairs:
                groups[gt[j]["side"], "matched"] += 1
                errors.append(float(abs(pred[i] - gt[j]["pts"]) * ms_per_tick))
            used = {i for i, _ in pairs}
            for i, pts in enumerate(pred):
                if i in used:
                    continue
                if any(lo <= pts <= hi for lo, hi in excluded):
                    counts["masked_predictions"] += 1
                else:
                    counts["fp"] += 1
                    if any(abs(pts - row["pts"]) <= max_ticks for row in eligible[other]):
                        counts["false_positives_near_other_event"] += 1
        counts["reviewed_ms"] = float(sum(end - start for start, end in reviewed) * ms_per_tick)
        counts["masked_ms"] = float(_masked_duration(reviewed, excluded) * ms_per_tick)
        output[kind] = (counts, groups, errors)
    return output


def _event_summary(windows):
    counts = Counter()
    by_side = Counter()
    errors = []
    for window_counts, window_sides, window_errors in windows:
        counts.update(window_counts)
        by_side.update(window_sides)
        errors.extend(window_errors)
    tp, fp, fn = (counts[key] for key in ("tp", "fp", "fn"))
    keys = ("tp", "fp", "fn", "outside_review", "excluded_references", "masked_predictions",
            "false_positives_near_other_event", "reviewed_ms", "masked_ms")
    return {
        **{key: counts[key] for key in keys},
        "precision": _ratio(tp, tp + fp), "recall": _ratio(tp, tp + fn), "f1": _ratio(2 * tp, 2 * tp + fp + fn),
        "median_abs_error_ms": median(errors) if errors else None,
        "by_side": {side: {"reference": by_side[side, "reference"], "matched": by_side[side, "matched"],
                          "recall": _ratio(by_side[side, "matched"], by_side[side, "reference"])} for side in SIDES},
    }


def _summarise(rows):
    return {
        "ball": {source: _ball_summary([row[0][source] for row in rows]) for source in BALL_SOURCES},
        "events": {str(ms): {kind: _event_summary([row[1][ms][kind] for row in rows])
                            for kind in EVENT_TYPES} for ms in TOLERANCES_MS},
    }


def score_holdout(annotations, predictions, *, split="test", include_secondary=False):
    """Score one split, preserving native PTS and excluding unreviewed denominators."""
    windows = _index(annotations, ANNOTATION_SCHEMA)
    predicted = _index(predictions, PREDICTION_SCHEMA)
    revision = annotations.get("dataset_revision")
    if not isinstance(revision, str) or not revision or predictions.get("dataset_revision") != revision:
        raise ValueError("predictions must name the same dataset revision")
    if split not in SPLITS:
        raise ValueError("unknown split")
    if predicted.keys() - windows.keys():
        raise ValueError("predictions refer to unknown windows")
    selected = {key: window for key, window in windows.items()
                if window["split"] == split and (include_secondary or window["primary"])}
    if not selected:
        raise ValueError("no windows in the selected split and view scope")
    if selected.keys() - predicted.keys():
        raise ValueError("predictions must include every selected window, using empty arrays when appropriate")

    rows = {}
    matches = {}
    for key, window in selected.items():
        ball, events = _predictions(window, predicted[key])
        result = (
            {source: _ball_observations(window, ball[source]) for source in BALL_SOURCES},
            {ms: _event_observations(window, events, ms) for ms in TOLERANCES_MS},
        )
        rows[key] = result
        matches.setdefault(window["match_id"], []).append(result)
    return {
        "schema": SCHEMA, "dataset_revision": revision, "split": split, "include_secondary": include_secondary,
        "summary": _summarise(list(rows.values())),
        "by_match": {match_id: _summarise(items) for match_id, items in matches.items()},
        "by_window": {key: _summarise([row]) for key, row in rows.items()},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path, help="#220 JSON export")
    parser.add_argument("predictions", type=Path)
    parser.add_argument("--split", choices=SPLITS, default="test")
    parser.add_argument("--include-secondary", action="store_true")
    args = parser.parse_args(argv)
    try:
        annotations = json.loads(args.annotations.read_text(encoding="utf-8"))
        predictions = json.loads(args.predictions.read_text(encoding="utf-8"))
        scores = score_holdout(annotations, predictions, split=args.split, include_secondary=args.include_secondary)
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        parser.error(str(exc))
    print(json.dumps(scores, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
