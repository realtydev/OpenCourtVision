"""Export reviewed amateur holdout annotations using the manifest's exact source clock."""

import argparse
import csv
import json
import re
import sys
from fractions import Fraction
from pathlib import Path

from ..cli.label_ball import COLS, checked_label
from .amateur_holdout import validate_manifest

SCHEMA = "ocv.amateur_tennis_holdout_annotations.v1"
BALL_INPUT_REQUIRED = {"clip", "frame", "pts", "x", "y", "visibility", "status"}


def _csv_rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        if BALL_INPUT_REQUIRED - set(headers) or len(headers) != len(set(headers)):
            raise ValueError("ball CSV needs unique #215 fields plus integer source pts")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"ball CSV line {reader.line_num}: wrong field count")
            yield row


def _decimal_integer(row, key, path):
    value = row.get(key)
    if not isinstance(value, str) or not re.fullmatch(r"-?[0-9]+", value):
        raise ValueError(f"{path}: {key} must be an integer")
    return int(value)


def _seconds(pts, view):
    return float((pts - view["media_zero_pts"]) * Fraction(*view["time_base"]))


def _context(manifest):
    """Index scoring exposures by window and initialize per-window output."""
    by_window = {}
    for match in manifest["matches"]:
        for view in match["views"]:
            for window in view["windows"]:
                start, end = window["scoring_pts"]
                window_id = window["window_id"]
                exposures = {frame: pts for frame, pts in window["exposures"] if start <= pts < end}
                output = {
                    "window_id": window_id, "match_id": match["match_id"], "view_id": view["view_id"],
                    "split": match["split"], "primary": view["primary"], "time_base": view["time_base"],
                    "media_zero_pts": view["media_zero_pts"], "image_size": view["image_size"],
                    "scoring_pts": window["scoring_pts"], "first_frame": min(exposures), "reviewed": window["reviewed"],
                    "ball": [], "events": [], "unscored_events": [],
                }
                for event in window["events"]:
                    pts = event["pts"]
                    record = {"type": event["kind"], "t": None if pts is None else _seconds(pts, view),
                              **{key: value for key, value in event.items() if key != "kind"}}
                    key = "events" if event["status"] == "ok" and pts is not None else "unscored_events"
                    output[key].append(record)
                output["events"].sort(key=lambda event: (event["pts"], event["event_id"]))
                output["unscored_events"].sort(key=lambda event: (event["possible_pts"], event["event_id"]))
                by_window[window_id] = (view, exposures, output)
    return by_window


def export_annotations(manifest, ball_rows, *, decoded_index):
    """Join reviewed ball rows to native exposures and carry reviewed event ticks forward."""
    if decoded_index is None:
        raise ValueError("an exact export requires a decoded frame index")
    validate_manifest(manifest, decoded_index)
    windows = _context(manifest)
    seen = set()
    for row_number, row in enumerate(ball_rows, 2):
        path = f"ball CSV line {row_number}"
        window_id = row.get("clip")
        if window_id not in windows:
            raise ValueError(f"{path}: unknown scoring window {window_id!r}")
        view, exposures, output = windows[window_id]
        frame = _decimal_integer(row, "frame", path)
        pts = _decimal_integer(row, "pts", path)
        if exposures.get(frame) != pts:
            raise ValueError(f"{path}: frame and PTS must identify an exact scoring exposure")
        key = (window_id, frame)
        if key in seen:
            raise ValueError(f"{path}: duplicate exposure in window {window_id}")
        seen.add(key)
        t = _seconds(pts, view)
        if row.get("t") and round(float(row["t"]), 4) != round(t, 4):
            raise ValueError(f"{path}: supplied seconds disagree with source PTS")
        status = row.get("status")
        if status in ("", "pred", "skip"):
            continue
        if status != "ok":
            raise ValueError(f"{path}: invalid review status")
        try:
            label = checked_label(row)
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
        width, height = view["image_size"]
        if label.xy is not None:
            x, y = label.xy
            if not (0 <= x < width and 0 <= y < height):
                raise ValueError(f"{path}: ball centre outside source image")
        elif row.get("x") or row.get("y"):
            raise ValueError(f"{path}: hidden ball coordinates must be empty")
        side = row.get("side") or "unknown"
        if side not in ("near", "far", "unknown"):
            raise ValueError(f"{path}: invalid camera side")
        output["ball"].append({
            "frame": frame, "pts": pts, "t": t, "xy_px": label.xy, "side": side,
            "status": status, "visibility_reason": row.get("visibility_reason") or "",
        })

    outputs = [entry[2] for _, entry in sorted(windows.items())]
    for window in outputs:
        window["ball"].sort(key=lambda row: row["frame"])
    return {"schema": SCHEMA, "dataset_revision": manifest["dataset_revision"], "windows": outputs}


def _ball_csv_rows(export):
    """Project onto the #215 CSV without collapsing its rounded time keys."""
    rows = []
    for window in export["windows"]:
        times = set()
        for row in window["ball"]:
            rounded = round(row["t"], 4)
            if rounded in times:
                raise ValueError(f"{window['window_id']}: exposures collide in the legacy four-decimal time key; use JSON")
            times.add(rounded)
            xy = row["xy_px"]
            x, y = ("", "") if xy is None else xy
            rows.append(dict(clip=window["window_id"], frame=row["frame"] - window["first_frame"], t=row["t"], x=x, y=y,
                             visibility=int(xy is not None), status=row["status"], visibility_reason=row["visibility_reason"]))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--decoded-index", type=Path, required=True)
    parser.add_argument("--ball-csv", type=Path, required=True, help="native source frame and PTS labels")
    parser.add_argument("--format", choices=("json", "ball-csv"), default="json")
    args = parser.parse_args(argv)
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        decoded = json.loads(args.decoded_index.read_text(encoding="utf-8"))
        export = export_annotations(manifest, _csv_rows(args.ball_csv), decoded_index=decoded)
        if args.format == "ball-csv":
            rows = _ball_csv_rows(export)
            writer = csv.DictWriter(sys.stdout, COLS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        else:
            print(json.dumps(export, indent=2, allow_nan=False))
    except (OSError, OverflowError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
