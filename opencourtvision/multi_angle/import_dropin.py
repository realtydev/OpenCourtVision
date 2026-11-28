"""Import a local clip on the primary clock using capture metadata."""

import copy
import json
import os
import subprocess
from pathlib import Path

from ..ffmpeg import ffprobe_bin
from .sync import compute_sync_offset
from .timeline import build_coverage, parse_capture_time, validate_source_path, validate_timeline


def _container_metadata(source_path):
    if source_path.startswith("$OCV_DATA/"):
        root = os.environ.get("OCV_DATA")
        if not root:
            raise ValueError("set OCV_DATA to probe a drop-in path under $OCV_DATA")
        data_dir = Path(root).resolve()
        path = (data_dir / source_path.removeprefix("$OCV_DATA/").lstrip("/")).resolve()
        if not path.is_relative_to(data_dir):
            raise ValueError("drop-in path must resolve inside $OCV_DATA")
    else:
        path = Path(source_path).resolve()
    if not path.is_file():
        raise ValueError(f"drop-in metadata requires an existing local file: {path}")

    try:
        result = subprocess.run(
            [
                ffprobe_bin(), "-v", "error", "-protocol_whitelist", "file",
                "-show_entries", "format=duration:format_tags=creation_time", "-of", "json", "-i", str(path),
            ],
            capture_output=True, check=True, text=True,
        )
        return json.loads(result.stdout).get("format", {})
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as error:
        raise ValueError(f"could not read container metadata for drop-in: {path}") from error


def import_drop_in(timeline, source_path, *, captured_at=None, duration_s=None, point_id=None):
    """Return a copied v0 timeline with a coarsely placed drop-in and its coverage.

    Supply a timezone-aware ISO 8601 captured_at and a duration in seconds from
    a sidecar to skip ffprobe. When metadata is missing, probe the local file.
    Relative paths resolve from the caller's working directory. Paths beginning
    with $OCV_DATA/ resolve under that environment directory for probing.
    Coverage records the clip's time span with point IDs left unenumerated.
    An optional point_id is stored as a user hint.
    """
    validate_timeline(timeline)
    source_path = os.fspath(source_path)
    validate_source_path(source_path)
    if captured_at is None or duration_s is None:
        metadata = _container_metadata(source_path)
        if captured_at is None:
            captured_at = metadata.get("tags", {}).get("creation_time")
        if captured_at is None:
            raise ValueError("drop-in captured_at is missing; supply a sidecar timestamp or container creation_time")
        if duration_s is None:
            try:
                duration_s = float(metadata.get("duration", ""))
            except (TypeError, ValueError):
                raise ValueError("drop-in duration_s is missing or invalid in the container metadata") from None

    primary = next(source for source in timeline["sources"] if source["role"] == "primary")
    offset = compute_sync_offset(parse_capture_time(primary["captured_at"]), parse_capture_time(captured_at, "drop-in captured_at"))
    source_ids = {source["id"] for source in timeline["sources"]}
    index = 1
    while f"drop-in-{index}" in source_ids:
        index += 1
    source_id = f"drop-in-{index}"
    source = {
        "id": source_id,
        "role": "drop_in",
        "path": source_path,
        "captured_at": captured_at,
        "offset_s": offset.offset_s,
        "sync": {"method": "capture_time"},
    }
    if point_id is not None:
        source["user_hint"] = {"point_id": point_id}

    result = copy.deepcopy(timeline)
    result["sources"].append(source)
    coverage = build_coverage([source], {source_id: duration_s})[0]
    coverage["point_ids"] = None
    result["coverage"].append(coverage)
    return validate_timeline(result)
