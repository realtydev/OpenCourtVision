"""Validate the amateur tennis holdout manifest and optional decoded frame index offline."""

import argparse
import json
import re
from bisect import bisect_left
from datetime import date
from math import isfinite
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = "ocv.amateur_tennis_holdout.v1"
INDEX_SCHEMA = "ocv.amateur_tennis_decoded_frames.v1"
SPLITS = ("development", "validation", "test")
EVENT_TYPES = ("bounce", "contact")


def _record(value, path, fields, optional=()):
    required = set(fields.split())
    if not isinstance(value, dict) or required - value.keys() or value.keys() - required - set(optional):
        raise ValueError(f"{path}: expected fields {fields}")


def _text(value, path):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{path}: expected nonempty text")
    return value


def _id(value, path):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", _text(value, path)):
        raise ValueError(f"{path}: invalid ID")
    return value


def _integer(value, path, minimum=None):
    if type(value) is not int or (minimum is not None and value < minimum):
        raise ValueError(f"{path}: invalid integer")
    return value


def _rows(value, path, *, allow_empty=False):
    if not isinstance(value, list) or (not value and not allow_empty):
        raise ValueError(f"{path}: expected {'an' if allow_empty else 'a nonempty'} array")
    return value


def _pair(value, path, minimum=None):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{path}: expected a pair")
    return tuple(_integer(item, path, minimum) for item in value)


def _span(value, path, *, inclusive=False):
    start, end = _pair(value, path)
    if start > end or (start == end and not inclusive):
        raise ValueError(f"{path}: invalid timestamp interval")
    return start, end


def _unique(key, seen, path):
    if key in seen:
        raise ValueError(f"{path}: duplicate ID {key}")
    seen.add(key)


def _source(row, path):
    _record(row, path, "source_id url uploader attribution footage_license license_checked_on label_license sha256")
    for key in row:
        _text(row[key], f"{path}.{key}")
    _id(row["source_id"], f"{path}.source_id")
    url = urlsplit(row["url"])
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
        raise ValueError(f"{path}.url: expected a public source URL")
    if not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]):
        raise ValueError(f"{path}.sha256: expected lowercase SHA-256")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["license_checked_on"]):
        raise ValueError(f"{path}.license_checked_on: expected YYYY-MM-DD")
    try:
        date.fromisoformat(row["license_checked_on"])
    except ValueError as exc:
        raise ValueError(f"{path}.license_checked_on: invalid date") from exc


def _decoded_views(document):
    _record(document, "decoded index", "schema views")
    if document["schema"] != INDEX_SCHEMA:
        raise ValueError(f"decoded index: expected {INDEX_SCHEMA}")
    by_id = {}
    seen = set()
    for row in _rows(document["views"], "decoded index views"):
        _record(row, "decoded view", "view_id sha256 image_size time_base media_zero_pts pts")
        view_id = _id(row["view_id"], "decoded view_id")
        _unique(view_id, seen, "decoded view")
        path = f"decoded view {view_id}"
        _pair(row["image_size"], f"{path}.image_size", 1)
        _pair(row["time_base"], f"{path}.time_base", 1)
        zero = _integer(row["media_zero_pts"], f"{path}.media_zero_pts")
        pts = [_integer(value, f"{path}.pts", zero) for value in _rows(row["pts"], f"{path}.pts")]
        if any(a >= b for a, b in zip(pts, pts[1:])):
            raise ValueError(f"{path}: decoded PTS must be strictly increasing")
        by_id[view_id] = row
    return by_id


def _event_details(event, path):
    if "evidence" in event and event["evidence"] not in ("video", "audio", "both"):
        raise ValueError(f"{path}: invalid evidence")
    if event["kind"] == "contact":
        if "phase" in event and event["phase"] not in ("service", "rally", "unknown"):
            raise ValueError(f"{path}: invalid contact phase")
        if "point_id" in event:
            _id(event["point_id"], f"{path}.point_id")
        if "player_slot" in event and event["player_slot"] not in ("A", "B", "A1", "A2", "B1", "B2"):
            raise ValueError(f"{path}: invalid anonymous player slot")
    elif "court_xy_m" in event or "calibration_id" in event:
        xy = event.get("court_xy_m")
        if (not isinstance(xy, list) or len(xy) != 2
                or any(type(value) not in (float, int) or not isfinite(value) for value in xy)):
            raise ValueError(f"{path}: expected finite court XY metres")
        _id(event.get("calibration_id"), f"{path}.calibration_id")


def _events(window, path, core, event_ids):
    reviewed = window["reviewed"]
    _record(reviewed, f"{path}.reviewed", "bounce contact")
    for kind in EVENT_TYPES:
        end = core[0]
        for value in _rows(reviewed[kind], f"{path}.reviewed.{kind}", allow_empty=True):
            start, following = _span(value, f"{path}.reviewed.{kind}")
            if not end <= start < following <= core[1]:
                raise ValueError(f"{path}.reviewed.{kind}: intervals must be ordered, disjoint, and inside scoring")
            end = following
    for event in _rows(window["events"], f"{path}.events", allow_empty=True):
        details = ("evidence",)
        if isinstance(event, dict):
            if event.get("kind") == "contact":
                details += ("phase", "point_id", "player_slot")
            elif event.get("kind") == "bounce":
                details += ("court_xy_m", "calibration_id")
        _record(event, f"{path}.event", "event_id kind pts possible_pts side status", details)
        event_id = _id(event["event_id"], f"{path}.event_id")
        _unique(event_id, event_ids, f"{path}.events")
        label = f"{path} event {event_id}"
        if event["kind"] not in EVENT_TYPES or event["side"] not in ("near", "far", "unknown") or event["status"] not in ("ok", "skip"):
            raise ValueError(f"{label}: invalid kind, side, or status")
        _event_details(event, label)
        start, end = _span(event["possible_pts"], f"{label}.possible_pts", inclusive=True)
        if not core[0] <= start <= end < core[1]:
            raise ValueError(f"{label}: possible time must be inside scoring")
        if event["pts"] is not None and not start <= _integer(event["pts"], f"{label}.pts") <= end:
            raise ValueError(f"{label}: timestamp must be inside possible time")
        if event["status"] == "ok" and not any(a <= start <= end < b for a, b in reviewed[event["kind"]]):
            raise ValueError(f"{label}: reviewed event requires a reviewed interval")


def _windows(view, decoded, path, window_ids, event_ids):
    zero = view["media_zero_pts"]
    frame_count = view["frame_count"]
    by_frame = {}
    cores = []
    contexts = []
    for window in _rows(view["windows"], f"{path}.windows"):
        _record(window, f"{path}.window", "window_id context_pts scoring_pts exposures reviewed events")
        window_id = _id(window["window_id"], f"{path}.window_id")
        _unique(window_id, window_ids, f"{path}.windows")
        label = f"{path} window {window_id}"
        context = _span(window["context_pts"], f"{label}.context_pts")
        core = _span(window["scoring_pts"], f"{label}.scoring_pts")
        if not zero <= context[0] <= core[0] < core[1] <= context[1]:
            raise ValueError(f"{label}: scoring must be inside context on the source clock")
        cores.append(core)
        exposures = []
        for row in _rows(window["exposures"], f"{label}.exposures"):
            frame, pts = _pair(row, f"{label}.exposure")
            if not (0 <= frame < frame_count and context[0] <= pts < context[1]):
                raise ValueError(f"{label}: exposure outside the asset or context")
            if exposures and (frame != exposures[-1][0] + 1 or pts <= exposures[-1][1]):
                raise ValueError(f"{label}: exposures must have consecutive ordinals and increasing PTS")
            if by_frame.setdefault(frame, pts) != pts:
                raise ValueError(f"{label}: conflicting PTS for source frame {frame}")
            exposures.append((frame, pts))
        if not any(core[0] <= pts < core[1] for _, pts in exposures):
            raise ValueError(f"{label}: scoring interval needs a source exposure")
        if decoded is not None:
            pts = decoded["pts"]
            start, end = (bisect_left(pts, boundary) for boundary in context)
            if exposures != [(i, pts[i]) for i in range(start, end)]:
                raise ValueError(f"{label}: exposure index differs from decoded context")
        contexts.append((context, exposures, label))
        _events(window, label, core, event_ids)
    declared = sorted(by_frame.items())
    ordered_pts = [pts for _, pts in declared]
    if any(a >= b for a, b in zip(ordered_pts, ordered_pts[1:])):
        raise ValueError(f"{path}: source ordinals and PTS disagree across windows")
    for context, exposures, label in contexts:
        start, end = (bisect_left(ordered_pts, boundary) for boundary in context)
        if exposures != declared[start:end]:
            raise ValueError(f"{label}: context omits a source exposure declared in another window")
    cores.sort()
    if any(end > start for (_, end), (start, _) in zip(cores, cores[1:])):
        raise ValueError(f"{path}: scoring windows overlap")
    return len(cores)


def validate_manifest(manifest, decoded_index=None):
    """Return deterministic counts after checking identities, splits and source timestamps."""
    _record(manifest, "manifest", "schema dataset_revision sampling_rule matches")
    if manifest["schema"] != SCHEMA:
        raise ValueError(f"manifest: expected {SCHEMA}")
    _id(manifest["dataset_revision"], "dataset_revision")
    _text(manifest["sampling_rule"], "sampling_rule")
    decoded = None if decoded_index is None else _decoded_views(decoded_index)
    identities = {}
    match_ids, view_ids, window_ids, event_ids = set(), set(), set(), set()
    counts = {split: dict(matches=0, views=0, windows=0) for split in SPLITS}
    for match in _rows(manifest["matches"], "matches"):
        _record(match, "match", "match_id venue_id split discipline views")
        match_id = _id(match["match_id"], "match_id")
        _unique(match_id, match_ids, "matches")
        _id(match["venue_id"], f"{match_id}.venue_id")
        split = match["split"]
        if split not in SPLITS or match["discipline"] not in ("singles", "doubles"):
            raise ValueError(f"{match_id}: invalid split or discipline")
        counts[split]["matches"] += 1
        primary = 0
        for view in _rows(match["views"], f"{match_id}.views"):
            _record(view, "view", "view_id recording_group_id primary source image_size rotation_deg time_base media_zero_pts frame_count windows")
            view_id = _id(view["view_id"], "view_id")
            path = f"view {view_id}"
            _unique(view_id, view_ids, "views")
            group = _id(view["recording_group_id"], f"{path}.recording_group_id")
            source = view["source"]
            _source(source, f"{path}.source")
            for kind, value in (("recording group", group), ("source ID", source["source_id"]),
                                ("source URL", source["url"]), ("asset checksum", source["sha256"])):
                if identities.setdefault((kind, value), split) != split:
                    raise ValueError(f"{path}: {kind} crosses splits")
            if type(view["primary"]) is not bool or type(view["rotation_deg"]) is not int or view["rotation_deg"] not in (0, 90, 180, 270):
                raise ValueError(f"{path}: invalid primary flag or rotation")
            primary += view["primary"]
            _pair(view["image_size"], f"{path}.image_size", 1)
            _pair(view["time_base"], f"{path}.time_base", 1)
            _integer(view["media_zero_pts"], f"{path}.media_zero_pts")
            frame_count = _integer(view["frame_count"], f"{path}.frame_count", 1)
            index = None
            if decoded is not None:
                index = decoded.get(view_id)
                if (index is None or index["sha256"] != source["sha256"] or len(index["pts"]) != frame_count
                        or any(index[key] != view[key] for key in ("image_size", "time_base", "media_zero_pts"))):
                    raise ValueError(f"{path}: decoded identity, frame count, or clock metadata differs")
            counts[split]["views"] += 1
            counts[split]["windows"] += _windows(view, index, path, window_ids, event_ids)
        if primary != 1:
            raise ValueError(f"{match_id}: expected exactly one primary view")
    if decoded is not None and decoded.keys() != view_ids:
        raise ValueError("decoded index has unknown views")
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--decoded-index", type=Path, help="complete local frame index for each view")
    args = parser.parse_args(argv)
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        decoded = None if args.decoded_index is None else json.loads(args.decoded_index.read_text(encoding="utf-8"))
        if args.decoded_index is not None and decoded is None:
            raise ValueError(f"decoded index: expected {INDEX_SCHEMA}")
        counts = validate_manifest(manifest, decoded)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({"decoded_index_checked": decoded is not None, "splits": counts}, indent=2))


if __name__ == "__main__":
    main()
