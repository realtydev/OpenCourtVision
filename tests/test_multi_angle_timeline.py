"""Validate and rebuild the multi-angle example without opening media files."""

import json
import math
from pathlib import Path

import pytest

from opencourtvision.multi_angle.timeline import build_coverage, load_timeline, to_match_time, validate_timeline
from opencourtvision.style.plan import whole_bounds

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "multi_angle" / "match.v0.json"


@pytest.fixture
def document():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def test_load_four_source_timeline_and_rebuild_coverage(document):
    loaded = load_timeline(EXAMPLE)
    assert loaded == document
    assert [(source["role"], source["end"]) for source in loaded["sources"]] == [
        ("primary", "near"),
        ("paired", "far"),
        ("paired", "court"),
        ("drop_in", "sideline"),
    ]
    assert loaded["sources"][-1]["user_hint"] == {"point_id": "p-2"}

    hits = [("p-1", 10.0, 15.0), ("p-2", 24.0, 29.0), ("p-3", 40.0, 44.0)]
    clips = []
    for point_id, first_hit, last_hit in hits:
        a, b = whole_bounds({"first_hit": first_hit, "last_hit": last_hit})
        clips.append({"point": point_id, "a": a, "b": b})
    durations = {"fence-near": 52.0, "fence-far": 55.0, "net-tripod": 48.0, "sideline-1": 19.0}
    coverage = build_coverage(loaded["sources"], durations, clips)
    assert coverage == loaded["coverage"]
    assert coverage[-1]["point_ids"] == ["p-2"]  # Both neighbouring clips touch an endpoint only.
    assert all(row["point_ids"] is None for row in coverage[:-1])


def test_load_primary_only_with_end_unset(document, tmp_path):
    document["sources"] = document["sources"][:1]
    del document["sources"][0]["end"]
    document["coverage"] = document["coverage"][:1]
    path = tmp_path / "one-source.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    assert load_timeline(path) == document
    assert build_coverage(document["sources"], {"fence-near": 52.0}) == document["coverage"]


@pytest.mark.parametrize(("media_s", "offset_s", "match_s"), [(0.0, -2.0, -2.0), (8.0, 1.25, 9.25), (3.0, 0.0, 3.0)])
def test_media_seconds_to_match_clock(media_s, offset_s, match_s):
    assert to_match_time(media_s, offset_s) == match_s


def test_partial_coverage_uses_whole_point_preroll_and_keeps_integer_ids(document):
    source = document["sources"][-1] | {"offset_s": 19.0}
    a, b = whole_bounds({"first_hit": 24.0, "last_hit": 29.0})
    coverage = build_coverage([source], {source["id"]: 3.0}, [{"point": 2, "a": a, "b": b}])
    assert coverage == [{"source_id": source["id"], "t0": 19.0, "t1": 22.0, "point_ids": [2]}]
    document["sources"][-1] = source
    document["coverage"][-1] = coverage[0]
    assert validate_timeline(document) == document


def test_load_rejects_missing_schema(document, tmp_path):
    del document["schema"]
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="missing fields.*schema"):
        load_timeline(path)


@pytest.mark.parametrize(
    ("path", "value", "error"),
    [
        (("match_clock", "primary_source_id"), "net-tripod", "only primary"),
        (("sources", 0, "offset_s"), 1.0, "primary source offset_s"),
        (("sources", 1, "role"), "primary", "primary source offset_s"),
        (("sources", 1, "id"), "fence-near", "duplicate source id"),
        (("sources", 1, "role"), "secondary", "source role"),
        (("sources", 2, "end"), "middle", "source end"),
        (("sources", 1, "offset_s"), math.inf, "finite number"),
        (("sources", 1, "captured_at"), "unknown", "ISO 8601"),
        (("sources", 2, "sync", "residual_ms"), math.nan, "finite number"),
        (("sources", 3, "sync", "confidence"), 1.1, "zero and one"),
        (("sources", 3, "tracks"), [], "unexpected fields.*tracks"),
        (("sources", 3, "user_hint", "visibility"), {}, "unexpected fields.*visibility"),
        (("coverage", 3, "source_id"), "missing", "unknown coverage source_id"),
        (("coverage", 3, "t1"), 17.5, "positive duration"),
        (("coverage", 3, "t1"), -1.0, "positive duration"),
        (("coverage", 3, "point_ids"), [True], "point id"),
    ],
)
def test_timeline_rejects_invalid_data(document, path, value, error):
    record = document
    for key in path[:-1]:
        record = record[key]
    record[path[-1]] = value
    with pytest.raises(ValueError, match=error):
        validate_timeline(document)


def test_reject_multiple_primary_sources_with_zero_offsets(document):
    document["sources"][1].update(role="primary", offset_s=0.0)
    with pytest.raises(ValueError, match="only primary"):
        validate_timeline(document)


@pytest.mark.parametrize("duration", [-0.1, 0.0, math.nan, math.inf])
def test_coverage_rejects_invalid_media_duration(document, duration):
    source = document["sources"][0]
    with pytest.raises(ValueError, match="duration|finite number"):
        build_coverage([source], {source["id"]: duration})
