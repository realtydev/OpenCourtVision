"""Place one imported drop-in by matching its rally to existing point metadata."""

import copy
from math import isfinite
from subprocess import CalledProcessError

from ..detection import audio
from .choose import choose_angles
from .timeline import build_coverage, resolve_source_path, validate_timeline

_SNAP_METHOD = "capture_time+structural_snap"
_EDGE_MARGIN_S = 0.25


def _read_rally(path, duration_s):
    """Return a single, plausibly complete rally and the evidence status."""
    if not path.is_file():
        return None, "audio_unavailable"
    try:
        sample_rate, samples = audio.load_audio(str(path), local_only=True)
        audio_end = min(duration_s, len(samples) / sample_rate)
        if audio_end <= 2 * _EDGE_MARGIN_S:
            return None, "no_usable_rally"
        loudness, background, _ = audio.loudness(sample_rate, samples)
    except (OSError, ValueError, CalledProcessError):
        return None, "audio_unavailable"
    onsets, strengths = audio.detect_hits(loudness, background)
    rallies = audio.group_rallies(onsets, strengths)
    if len(rallies) != 1:
        return None, "no_usable_rally"
    rally = rallies[0]
    if rally["hits"] < 2 or rally["t0"] < _EDGE_MARGIN_S or rally["t1"] > audio_end - _EDGE_MARGIN_S:
        return None, "no_usable_rally"
    return rally, None


def _matching_offsets(points, clip_ids, rally, duration_tolerance_s):
    matches = {}
    for point_id, point in points.items():
        first, last = point.get("first_hit"), point.get("last_hit")
        if point_id not in clip_ids or point.get("hits") != rally["hits"]:
            continue
        if first is None or last is None or not isfinite(first) or not isfinite(last) or last <= first:
            continue
        if abs((last - first) - (rally["t1"] - rally["t0"])) <= duration_tolerance_s:
            matches[point_id] = first - rally["t0"]
    return matches


def align_drop_in(timeline, source_id, points, clips, *, search_s=15.0, duration_tolerance_s=0.25):
    """Align an imported drop-in using its own audio and primary point metadata.

    Pass MatchResult.points (id, first_hit, last_hit, hits) and MatchResult.clips
    (point, a, b) or rows of those shapes. A single rally of at least two hits,
    at least 250 ms inside both clip edges, can match by exact hit count and
    active duration within duration_tolerance_s. Automatic matches also need
    first-hit agreement within search_s of the capture-time placement. A hint
    can identify a point outside that search window. It still needs compatible
    rally evidence to change the offset.

    The result contains a copied, validated timeline and geometric whole/partial
    coverage. State is confident for a unique match, confirmed for a hint,
    or unsure. Snapped indicates whether rally evidence determined the offset.
    Use the returned angle_choices for
    editing. Raw timeline coverage also records approximate placement, and the
    unfiltered chooser cannot distinguish unresolved alignment. An unresolved
    capture-time-only drop-in is excluded from angle_choices.
    """
    validate_timeline(timeline)
    if not isfinite(search_s) or search_s < 0 or not isfinite(duration_tolerance_s) or duration_tolerance_s < 0:
        raise ValueError("alignment tolerances must be finite and nonnegative")
    placed = copy.deepcopy(timeline)
    source = next((row for row in placed["sources"] if row["id"] == source_id), None)
    if source is None or source["role"] != "drop_in":
        raise ValueError(f"source {source_id!r} must identify an imported drop-in")
    method = source["sync"]["method"]
    coarse_offset = source["offset_s"]
    if method == _SNAP_METHOD and source["sync"].get("residual_ms") is not None:
        coarse_offset -= source["sync"]["residual_ms"] / 1000
    elif method != "capture_time":
        raise ValueError("structural alignment requires capture-time placement")

    rows = [row for row in placed["coverage"] if row["source_id"] == source_id]
    if len(rows) != 1 or rows[0]["t0"] != source["offset_s"]:
        raise ValueError("structural alignment needs the drop-in's imported media coverage")
    duration_s = rows[0]["t1"] - rows[0]["t0"]
    points = list(points)
    by_id = {point["id"]: point for point in points}
    if len(by_id) != len(points):
        raise ValueError("point IDs must be distinct")
    clips = list(clips)
    clip_ids = {clip["point"] for clip in clips}
    hinted_id = source.get("user_hint", {}).get("point_id")
    if hinted_id is not None and hinted_id not in by_id:
        raise ValueError(f"drop-in hint names unknown point {hinted_id!r}")

    rally, unavailable = _read_rally(resolve_source_path(source["path"]), duration_s)
    matches = {} if rally is None else _matching_offsets(by_id, clip_ids, rally, duration_tolerance_s)
    nearby = [point_id for point_id, offset in matches.items() if abs(offset - coarse_offset) <= search_s]
    if hinted_id is not None:
        state, reason, point_id = "confirmed", "user_hint", hinted_id
    elif len(nearby) == 1:
        state, reason, point_id = "confident", "unique_rally", nearby[0]
    else:
        state, reason, point_id = "unsure", unavailable or ("ambiguous" if nearby else "no_match"), None

    snap = matches.get(point_id)
    source["offset_s"] = coarse_offset if snap is None else snap
    if snap is not None:
        source["sync"] = {"method": _SNAP_METHOD, "residual_ms": (snap - coarse_offset) * 1000}
    elif method == _SNAP_METHOD:
        source["sync"] = {"method": "capture_time"}
    coverage = build_coverage([source], {source_id: duration_s}, clips)[0]
    placed["coverage"][placed["coverage"].index(rows[0])] = coverage
    validate_timeline(placed)

    whole_ids = [clip["point"] for clip in clips if coverage["t0"] <= clip["a"] and clip["b"] <= coverage["t1"]]
    whole = set(whole_ids)
    partial_ids = [point_id for point_id in coverage["point_ids"] if point_id not in whole]
    unresolved = {row["id"] for row in placed["sources"] if row["role"] == "drop_in" and row["sync"]["method"] == "capture_time"}
    for_chooser = {
        **placed,
        "sources": [row for row in placed["sources"] if row["id"] not in unresolved],
        "coverage": [row for row in placed["coverage"] if row["source_id"] not in unresolved],
    }
    return {
        "timeline": placed,
        "state": state,
        "reason": reason,
        "point_id": point_id,
        "candidate_point_ids": nearby,
        "snapped": snap is not None,
        "whole_point_ids": whole_ids,
        "partial_point_ids": partial_ids,
        "angle_choices": choose_angles(clips, for_chooser),
    }
