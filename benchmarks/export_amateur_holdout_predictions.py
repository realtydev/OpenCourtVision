"""Convert native tracker results to the amateur tennis holdout scorer format."""

import argparse
import json
from fractions import Fraction
from math import isfinite, isnan, ulp
from numbers import Real
from pathlib import Path

from benchmarks.eval_amateur_holdout import PREDICTION_SCHEMA
from opencourtvision.labels.amateur_holdout import SPLITS, validate_manifest

TRACKS_SCHEMA = "ocv.amateur_tennis_holdout_tracks.v1"


def _finite(value):
    return isinstance(value, Real) and not isinstance(value, bool) and isfinite(value)


def _position(value, context):
    if value is None:
        return None
    try:
        x, y = value
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{context}: expected a source pixel pair") from exc
    if all(isinstance(v, Real) and isnan(v) for v in (x, y)):
        return None
    if not all(_finite(v) for v in (x, y)):
        raise ValueError(f"{context}: expected finite source pixels or a missing position")
    return [float(x), float(y)]


def _event_tick(event, pts, time_base, origin, context):
    clocks = [key for key in ("pts", "k", "t") if key in event]
    if len(clocks) != 1:
        raise ValueError(f"{context}: each event needs exactly one of pts, k, or t")
    key, = clocks
    value = event[key]
    if key == "pts":
        if type(value) is not int:
            raise ValueError(f"{context}: event PTS must be an integer")
        return value
    if not _finite(value):
        raise ValueError(f"{context}: event {key} must be finite")
    value = Fraction(str(value))
    if key == "t":
        return round(origin + value / time_base)
    if not 0 <= value <= len(pts) - 1:
        return None
    lo = int(value)
    if value == lo:
        return pts[lo]
    return round(pts[lo] + (value - lo) * (pts[lo + 1] - pts[lo]))


def _window_predictions(view, window, tracks):
    window_id = window["window_id"]
    context = f"window {window_id}"
    pts = [tick for _, tick in window["exposures"]]
    base, origin = view["time_base"], view["media_zero_pts"]
    supplied_pts = tracks.get("pts")
    supplied_base, supplied_origin = tracks.get("time_base"), tracks.get("media_zero_pts")
    if (not isinstance(supplied_base, list) or any(type(value) is not int for value in supplied_base)
            or supplied_base != base or type(supplied_origin) is not int or supplied_origin != origin
            or not isinstance(supplied_pts, list) or any(type(tick) is not int for tick in supplied_pts) or supplied_pts != pts):
        raise ValueError(f"{context}: tracker clock and PTS must match every native context exposure")
    if tracks.get("sha256") != view["source"]["sha256"]:
        raise ValueError(f"{context}: tracker asset checksum differs from the manifest")
    time_base = Fraction(*base)
    if "times_s" in tracks:
        expected = [float((tick - origin) * time_base) for tick in pts]

        def agrees(actual, wanted):
            return _finite(actual) and abs(actual - wanted) <= min(float(time_base) / 4, 4 * ulp(wanted))

        if len(tracks["times_s"]) != len(pts) or not all(map(agrees, tracks["times_s"], expected)):
            raise ValueError(f"{context}: tracker seconds differ from native exposure PTS")

    positions = [tracks.get(key) for key in ("raw_pos", "pos", "conf")]
    if any(rows is None or len(rows) != len(pts) for rows in positions):
        raise ValueError(f"{context}: raw_pos, pos, and conf need one row per context exposure")
    start, end = window["scoring_pts"]
    ball = []
    for tick, raw, fit, confidence in zip(pts, *positions, strict=True):
        raw = _position(raw, context)
        fit = _position(fit, context)
        if not _finite(confidence) or confidence not in (0, 0.6, 1) or (confidence == 0 and fit is not None):
            raise ValueError(f"{context}: expected tracker confidence 0, 0.6, or 1, with no position at 0")
        if start <= tick < end:
            if raw is not None:
                ball.append({"pts": tick, "xy_px": raw, "source": "raw"})
            if fit is not None:
                ball.append({"pts": tick, "xy_px": fit, "source": "inlier" if confidence == 1 else "filled"})

    events = []
    if not isinstance(tracks.get("events"), list):
        raise ValueError(f"{context}: expected an events array")
    for event in tracks["events"]:
        if not isinstance(event, dict):
            raise ValueError(f"{context}: expected an event object")
        kind = event.get("kind", event.get("type"))
        if kind == "break":
            continue
        if kind not in ("bounce", "hit", "contact"):
            raise ValueError(f"{context}: expected bounce, hit, contact, or break event")
        tick = _event_tick(event, pts, time_base, origin, context)
        if tick is not None and start <= tick < end:
            events.append({"type": "contact" if kind == "hit" else kind, "pts": tick})

    events.sort(key=lambda event: (event["pts"], event["type"]))
    return {"window_id": window_id, "time_base": base, "media_zero_pts": origin, "ball": ball, "events": events}


def export_predictions(manifest, decoded_index, tracks, *, split="test", include_secondary=False):
    """Export predictions on the manifest's scoring windows without deriving predictions from the reference annotations."""
    if decoded_index is None:
        raise ValueError("prediction export requires a decoded frame index")
    validate_manifest(manifest, decoded_index)
    revision = manifest["dataset_revision"]
    if not isinstance(tracks, dict) or tracks.get("schema") != TRACKS_SCHEMA:
        raise ValueError(f"expected {TRACKS_SCHEMA}")
    if tracks.get("dataset_revision") != revision:
        raise ValueError("tracker results must name the same dataset revision")
    if not isinstance(tracks.get("windows"), list):
        raise ValueError("tracker results need a windows array")
    if split not in SPLITS:
        raise ValueError("unknown split")
    selected = {}
    for match in manifest["matches"]:
        if match["split"] == split:
            for view in match["views"]:
                if include_secondary or view["primary"]:
                    selected.update((window["window_id"], (view, window)) for window in view["windows"])
    if not selected:
        raise ValueError("no windows in the selected split and view scope")

    predictions = {}
    for row in tracks["windows"]:
        window_id = row.get("window_id") if isinstance(row, dict) else None
        if not isinstance(window_id, str) or window_id not in selected or window_id in predictions:
            raise ValueError("tracker results contain a duplicate or out-of-scope window")
        predictions[window_id] = _window_predictions(*selected[window_id], row)
    if predictions.keys() != selected.keys():
        raise ValueError("tracker results must include every selected window")
    return {"schema": PREDICTION_SCHEMA, "dataset_revision": revision,
            "windows": [predictions[key] for key in sorted(predictions)]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("tracks", type=Path)
    parser.add_argument("--decoded-index", type=Path, required=True)
    parser.add_argument("--split", choices=SPLITS, default="test")
    parser.add_argument("--include-secondary", action="store_true")
    args = parser.parse_args(argv)
    try:
        manifest, decoded, tracks = (json.loads(path.read_text(encoding="utf-8"))
                                     for path in (args.manifest, args.decoded_index, args.tracks))
        results = export_predictions(manifest, decoded, tracks, split=args.split, include_secondary=args.include_secondary)
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        parser.error(str(exc))
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
