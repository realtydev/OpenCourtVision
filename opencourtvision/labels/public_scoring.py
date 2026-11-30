"""Offline validation of the published tennis scoring corpus and its manifest."""

import argparse
import json
import math
import re
from datetime import date
from pathlib import Path

from ..scoring.formats import TIEBREAK_OPTIONS
from .points import SCHEMA as POINT_SCHEMA
from .points import SERVE_VALUES, parse_point_labels

SCHEMA = "ocv.public_scoring.v1"
_LABEL_LICENSE = "CC-BY-NC-4.0"
_SOURCE_LICENSES = ("Creative Commons Attribution", "Creative Commons Attribution license (reuse allowed)")
_HUMAN_SOURCES = ("user", "user_accepted_suggestion")
_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_MANIFEST_FIELDS = {
    "video_id", "source_url", "sport", "discipline", "title", "channel", "source_license",
    "license_checked_on", "label_license", "video_kind", "observed_final_score",
}
_MATCH_FIELDS = {"sport", "preset", "first_server"}
_POINT_FIELDS = {"idx", "start", "end", "kind", "winner", "winner_src", "server", "side", "score_before"}
_SCORE_FIELDS = {"sets", "games", "pts", "call", "tiebreak"}


def _record(value, required, label, optional=()):
    if not isinstance(value, dict) or required - value.keys() or value.keys() - required - set(optional):
        raise ValueError(f"{label} has missing or unexpected fields")


def _read_manifest(path):
    manifest = json.loads(path.read_text(encoding="utf-8"))
    _record(manifest, {"schema", "matches"}, "public scoring manifest")
    rows = manifest["matches"]
    if manifest["schema"] != SCHEMA or not isinstance(rows, list) or not rows:
        raise ValueError(f"expected a nonempty {SCHEMA} manifest")
    by_id = {}
    for row in rows:
        _record(row, _MANIFEST_FIELDS, "manifest match")
        if any(not isinstance(value, str) or not value.strip() for value in row.values()):
            raise ValueError("manifest match fields must be nonempty strings")
        video_id = row["video_id"]
        if not _ID.fullmatch(video_id) or row["source_url"] != f"https://www.youtube.com/watch?v={video_id}":
            raise ValueError("source URL must use the matching YouTube video ID")
        if video_id in by_id:
            raise ValueError(f"duplicate video ID {video_id}")
        if row["sport"] != "tennis" or row["discipline"] not in ("singles", "doubles") or row["video_kind"] != "full_match":
            raise ValueError(f"{video_id}: scoring requires a full singles or doubles tennis match")
        if row["source_license"] not in _SOURCE_LICENSES or row["label_license"] != _LABEL_LICENSE:
            raise ValueError(f"{video_id}: expected the source CC BY label and the separate {_LABEL_LICENSE} label licence")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["license_checked_on"]):
            raise ValueError(f"{video_id}: licence check date must use YYYY-MM-DD")
        try:
            date.fromisoformat(row["license_checked_on"])
        except ValueError as exc:
            raise ValueError(f"{video_id}: invalid licence check date") from exc
        by_id[video_id] = row
    return by_id


def _validate_labels(document, row):
    video_id = row["video_id"]
    _record(document, {"schema", "video", "match", "points"}, "published point label file")
    if document["schema"] != POINT_SCHEMA or document["video"] != {"id": video_id}:
        raise ValueError(f"{video_id}: expected {POINT_SCHEMA} labels with the matching video ID")
    match = document["match"]
    _record(match, _MATCH_FIELDS, "published match settings", {"format"})
    if match["sport"] != "tennis" or match["first_server"] not in ("A", "B"):
        raise ValueError(f"{video_id}: use tennis rules and an A/B first server")
    if match["preset"] not in ("advantage", "no_ad", "no_ad_match_tb", "golden_point"):
        raise ValueError(f"{video_id}: unsupported tennis preset")
    if "format" in match:
        _record(match["format"], set(), "public match format", {"deuce_rule", "tiebreak"})
        options = match["format"]
        if options.get("deuce_rule") not in (None, "advantage", "golden_point"):
            raise ValueError(f"{video_id}: invalid tennis deuce rule")
        if options.get("tiebreak") not in (None, *TIEBREAK_OPTIONS):
            raise ValueError(f"{video_id}: invalid tennis tiebreak option")

    points = document["points"]
    if not isinstance(points, list) or not points:
        raise ValueError(f"{video_id}: published labels need match segments")
    seen = set()
    for point in points:
        _record(point, _POINT_FIELDS, "published segment", {"server_override", "serve"})
        idx, start, end = (point[key] for key in ("idx", "start", "end"))
        if point.get("serve") is not None and point["serve"] not in SERVE_VALUES:
            raise ValueError(f"{video_id}: segment {idx} has a bad serve value {point['serve']!r}")
        if type(idx) is not int or idx < 1 or idx in seen:
            raise ValueError(f"{video_id}: segment IDs must be unique positive integers")
        seen.add(idx)
        if any(type(t) not in (int, float) or not math.isfinite(t) for t in (start, end)) or not 0 <= start < end:
            raise ValueError(f"{video_id}: segment {idx} must have a valid time interval")
        if point["winner_src"] not in _HUMAN_SOURCES:
            raise ValueError(f"{video_id}: segment {idx} needs a human-confirmed label")
        kind, winner = point["kind"], point["winner"]
        if not ((kind == "point" and winner in ("A", "B")) or (kind == "non_point" and winner is None)):
            raise ValueError(f"{video_id}: segment {idx} needs an A/B winner or a confirmed non-point")
        if point["server"] not in ("A", "B") or point.get("server_override") not in (None, "A", "B"):
            raise ValueError(f"{video_id}: use only A/B server slots")
        _record(point["score_before"], _SCORE_FIELDS, "published score snapshot")
        for pair in ("sets", "games", "pts"):
            units = point["score_before"][pair]
            if not isinstance(units, list) or len(units) != 2 or any(type(n) is not int or n < 0 for n in units):
                raise ValueError(f"{video_id}: segment {idx} needs nonnegative integer score pairs")

    labels = parse_point_labels(document)
    states = labels.states()
    if not labels.complete or labels.verify() or any(
        type(point["score_before"]["tiebreak"]) is not bool or point["score_before"]["tiebreak"] != bool(state.tb)
        for point, state in zip(points, states)
    ):
        raise ValueError(f"{video_id}: stored score or server does not match the rules replay")
    if not states[-1].done or any(segment.kind == "point" and state.done for segment, state in zip(labels.segments, states)):
        raise ValueError(f"{video_id}: replay must finish the match without points after the end")
    if labels.final_score() != row["observed_final_score"]:
        raise ValueError(f"{video_id}: replayed final score does not match the independently observed manifest score")
    return labels


def load_public_matches(manifest_path):
    """Read and verify committed matches with no video or network access."""
    path = Path(manifest_path)
    return {
        video_id: _validate_labels(json.loads(path.with_name(f"{video_id}.json").read_text(encoding="utf-8")), row)
        for video_id, row in _read_manifest(path).items()
    }


def prepare_public_labels(manifest_path, video_id, export):
    """Project a reviewed local labeler export onto the public schema."""
    row = _read_manifest(Path(manifest_path))[video_id]
    if export.get("schema") != POINT_SCHEMA or export.get("verified") is False:
        raise ValueError("provide reviewed point labels, not a machine pre-label file")

    def fields(record, allowed):
        return {key: value for key, value in record.items() if key in allowed}

    match = fields(export["match"], _MATCH_FIELDS)
    if export["match"].get("format") is not None:
        match["format"] = fields(export["match"]["format"], {"deuce_rule", "tiebreak"})
    points = []
    for point in export["points"]:
        clean = fields(point, _POINT_FIELDS | {"server_override", "serve"})
        clean["score_before"] = fields(point.get("score_before") or {}, _SCORE_FIELDS)
        points.append(clean)
    document = {"schema": POINT_SCHEMA, "video": {"id": video_id}, "match": match, "points": points}
    _validate_labels(document, row)
    return document


def main():
    parser = argparse.ArgumentParser(description="Prepare a reviewed local export for the public scoring corpus")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("video_id")
    parser.add_argument("labeler_export", type=Path)
    args = parser.parse_args()
    try:
        export = json.loads(args.labeler_export.read_text(encoding="utf-8"))
        output = prepare_public_labels(args.manifest, args.video_id, export)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
