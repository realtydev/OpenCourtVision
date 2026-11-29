"""Plain-data loader and coverage for the primary recording's match clock."""

import json
import os
from datetime import datetime
from pathlib import Path, PureWindowsPath
from sys import float_info
from urllib.parse import urlsplit

SCHEMA = "vamos.multi_angle.v0"


def _record(value, label, required, optional=()):
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    missing = set(required) - value.keys()
    if missing:
        raise ValueError(f"{label} is missing fields {sorted(missing)}")
    extra = value.keys() - set(required) - set(optional)
    if extra:
        raise ValueError(f"{label} has unexpected fields {sorted(extra, key=str)}")


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a nonempty string")


def _point_id(value):
    if not ((isinstance(value, str) and value.strip()) or type(value) is int):
        raise ValueError("point id must be a nonempty string or an integer")


def _number(value, label):
    if type(value) not in (int, float) or not -float_info.max <= value <= float_info.max:
        raise ValueError(f"{label} must be a finite number")
    return value


def _window(t0, t1, label):
    if _number(t0, f"{label} start") >= _number(t1, f"{label} end"):
        raise ValueError(f"{label} must have positive duration")


def parse_capture_time(value, label="captured_at"):
    """Parse a timezone-aware ISO 8601 capture timestamp."""
    _text(value, label)
    stamp = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(stamp)
    except ValueError:
        raise ValueError(f"{label} must be an ISO 8601 timestamp with a timezone") from None
    if parsed.tzinfo is None:
        raise ValueError(f"{label} must be an ISO 8601 timestamp with a timezone")
    return parsed


def validate_source_path(value):
    """Check a timeline's local path reference before resolving it."""
    _text(value, "source path")
    if PureWindowsPath(value).anchor or value.startswith("~") or urlsplit(value).scheme:
        raise ValueError("source path must be local and relative or use $OCV_DATA")


def resolve_source_path(reference):
    """Resolve a local source relative to the working directory or OCV_DATA."""
    validate_source_path(reference)
    if not reference.startswith("$OCV_DATA/"):
        return Path(reference).resolve()
    root = os.environ.get("OCV_DATA")
    if not root:
        raise ValueError("set OCV_DATA to read a drop-in path under $OCV_DATA")
    data_dir = Path(root).resolve()
    path = (data_dir / reference.removeprefix("$OCV_DATA/").lstrip("/")).resolve()
    if not path.is_relative_to(data_dir):
        raise ValueError("drop-in path must resolve inside $OCV_DATA")
    return path


def _validate_source(source):
    _record(source, "source", ("id", "role", "path", "captured_at", "offset_s", "sync"), ("end", "user_hint"))
    _text(source["id"], "source id")
    validate_source_path(source["path"])
    if source["role"] not in ("primary", "paired", "drop_in"):
        raise ValueError("source role must be primary, paired, or drop_in")
    if source.get("end") not in (None, "near", "far", "court", "sideline"):
        raise ValueError("source end must be near, far, court, sideline, or unset")
    parse_capture_time(source["captured_at"], "source captured_at")
    _number(source["offset_s"], "source offset_s")
    sync = source["sync"]
    _record(sync, "source sync", ("method",), ("residual_ms", "confidence"))
    _text(sync["method"], "sync method")
    if sync.get("residual_ms") is not None:
        _number(sync["residual_ms"], "sync residual_ms")
    if sync.get("confidence") is not None and not 0 <= _number(sync["confidence"], "sync confidence") <= 1:
        raise ValueError("sync confidence must be between zero and one")
    if "user_hint" in source:
        _record(source["user_hint"], "source user_hint", ("point_id",))
        _point_id(source["user_hint"]["point_id"])


def validate_timeline(document):
    """Validate the v0 document and return it unchanged."""
    _record(document, "timeline", ("schema", "match_clock", "sources", "coverage"))
    if document["schema"] != SCHEMA:
        raise ValueError(f"timeline schema must be {SCHEMA}")
    clock = document["match_clock"]
    _record(clock, "match_clock", ("primary_source_id", "epoch"))
    _text(clock["primary_source_id"], "primary_source_id")
    parse_capture_time(clock["epoch"], "match_clock epoch")
    if not isinstance(document["sources"], list):
        raise ValueError("sources must be a list")
    if not isinstance(document["coverage"], list):
        raise ValueError("coverage must be a list")

    source_ids = set()
    primary_ids = []
    for source in document["sources"]:
        _validate_source(source)
        source_id = source["id"]
        if source_id in source_ids:
            raise ValueError(f"duplicate source id: {source_id}")
        source_ids.add(source_id)
        if source["role"] == "primary":
            primary_ids.append(source_id)
            if source["offset_s"] != 0:
                raise ValueError("primary source offset_s must be zero")
    if primary_ids != [clock["primary_source_id"]]:
        raise ValueError("primary_source_id must identify the only primary source")

    for row in document["coverage"]:
        _record(row, "coverage row", ("source_id", "t0", "t1", "point_ids"))
        _text(row["source_id"], "coverage source_id")
        if row["source_id"] not in source_ids:
            raise ValueError(f"unknown coverage source_id: {row['source_id']}")
        _window(row["t0"], row["t1"], "coverage interval")
        if row["point_ids"] is not None:
            if not isinstance(row["point_ids"], list):
                raise ValueError("coverage point_ids must be a list or null")
            for point_id in row["point_ids"]:
                _point_id(point_id)
    return document


def load_timeline(path):
    """Read and validate a v0 timeline JSON document."""
    return validate_timeline(json.loads(Path(path).read_text(encoding="utf-8")))


def to_match_time(media_s, offset_s):
    """Move source media seconds onto the match clock. An offset may be negative."""
    match_s = _number(media_s, "media seconds") + _number(offset_s, "offset_s")
    return _number(match_s, "match seconds")


def build_coverage(sources, durations_s, points=()):
    """Build one match-time coverage row per source using media durations by source id.

    Points have the same point/a/b fields as MatchResult.clips. Drop-ins enumerate
    points with positive overlap, in input order. Whole recordings use null point_ids.
    """
    bounds = []
    for point in points:
        _point_id(point["point"])
        a, b = point["a"], point["b"]
        _window(a, b, "point bounds")
        bounds.append((point["point"], a, b))

    coverage = []
    for source in sources:
        source_id = source["id"]
        if source_id not in durations_s:
            raise ValueError(f"missing media duration for source {source_id}")
        t0 = _number(source["offset_s"], "source offset_s")
        t1 = to_match_time(durations_s[source_id], t0)
        _window(t0, t1, "coverage interval")
        point_ids = None
        if source["role"] == "drop_in":
            point_ids = [point_id for point_id, a, b in bounds if max(t0, a) < min(t1, b)]
        coverage.append({"source_id": source_id, "t0": t0, "t1": t1, "point_ids": point_ids})
    return coverage
