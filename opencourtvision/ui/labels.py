"""Label helpers for `ocv ui`: build the initial point-labels doc from an
analysis result, validate + atomically save label docs, and export the
`ocv eval` event schema.

The point-labels doc is ocv.point_labels.v1 (opencourtvision.labels.points).
Engine winners are stored only as suggestions (extra.sugg_winner) — never
as ground truth. Only `kind` and `winner` are ground truth.
"""
import csv
import json
import os
import shutil
import subprocess

from ..ffmpeg import ffprobe_bin
from ..labels.points import SCHEMA, load_point_labels, parse_point_labels

__all__ = ["SCHEMA", "build_initial_labels", "save_labels", "load_labels", "to_event_export", "probe_fps"]


def _segments_from_work(work_dir):
    """Read (start, end) rows from the pipeline's segments.csv, if it exists."""
    path = os.path.join(work_dir, "segments.csv")
    if not os.path.isfile(path):
        return None
    rows = []
    try:
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                rows.append((float(row["start_s"]), float(row["end_s"])))
    except (OSError, ValueError, KeyError):
        return None
    return rows or None


def build_initial_labels(match, result, work_dir):
    """Initial ocv.point_labels.v1 doc for a match: segments unlabeled, engine
    winners kept as suggestions only."""
    points = result.get("points") or []
    by_id = {p.get("id"): p for p in points}
    segments = _segments_from_work(work_dir)
    if segments is None:
        segments = []
        for p in points:
            start = p.get("A", p.get("first_hit"))
            end = p.get("B", p.get("last_hit"))
            if start is None or end is None:
                continue
            segments.append((float(start), float(end)))
    meta = result.get("meta") or {}
    doc_points = []
    for i, (start, end) in enumerate(segments, start=1):
        p = by_id.get(i) or {}
        winner = p.get("winner")
        extra = {}
        if winner in ("A", "B"):
            extra["sugg_winner"] = winner
            extra["sugg_winner_confidence"] = p.get("winner_confidence")
        doc_points.append({
            "idx": i,
            "start": round(start, 3),
            "end": round(end, 3),
            "kind": None,
            "winner": None,
            "winner_src": None,
            "server_override": None,
            "notes": "",
            "server": None,
            "side": None,
            "score_before": None,
            "favorite": bool(p.get("favorite")),
            "fav_seen": False,
            "extra": extra,
        })
    return {
        "schema": SCHEMA,
        "video": {"name": match.get("video_name"), "duration": match.get("duration")},
        "match": {
            "teams": meta.get("teams") or ["Team A", "Team B"],
            "first_server": meta.get("first_server") or "A",
            "preset": meta.get("format_preset") or "advantage",
        },
        "points": doc_points,
        "decoded": {},
        "labeler": {"tool": "ocv ui", "version": "phase1"},
    }


def save_labels(path, obj):
    """Validate with parse_point_labels, then atomic write with .bak backup."""
    labels = parse_point_labels(obj)  # raises ValueError on invalid docs
    if os.path.exists(path):
        shutil.copyfile(path, path[: -len(".labels.json")] + ".labels.bak.json")
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, path)
    return labels


def load_labels(path):
    return load_point_labels(path)


def probe_fps(video_path):
    """Frames-per-second of the first video stream via ffprobe, or None."""
    try:
        out = subprocess.run(
            [ffprobe_bin(), "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=r_frame_rate", "-of", "json", video_path],
            capture_output=True, text=True, timeout=30,
        ).stdout
        rate = (json.loads(out).get("streams") or [{}])[0].get("r_frame_rate") or ""
        num, _, den = rate.partition("/")
        if num and den:
            return float(num) / float(den)
        return float(num) if num else None
    except Exception:  # noqa: BLE001 - fps is best-effort metadata
        return None


def to_event_export(labels_obj, video_name, fps):
    """Convert an ocv.point_labels.v1 doc to the labels/ event schema that
    `ocv eval` reads: point_start / point_end events (contact/bounce shots
    cannot be derived from point labels and are left out)."""
    labels = parse_point_labels(labels_obj)
    events = []
    for s in labels.segments:
        if s.kind != "point":
            continue  # non-points and unlabeled segments are not point events
        events.append({"type": "point_start", "t": round(s.start, 3)})
        events.append({"type": "point_end", "t": round(s.end, 3)})
    return {"video": video_name, "fps": fps, "events": events}
