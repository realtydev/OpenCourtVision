"""Timing-only fixture for match A (schema ocv.point_labels.v1).

Built from the private human-labelled review file by stripping everything
except per-segment timing and the point winner: no notes, file names, paths,
dates, places, names or review metadata. Points carry point_no, start, end
(wall-clock seconds, video-relative, 1 decimal) and winner (A/B); non-point
intervals carry start/end only.
"""

import json
from pathlib import Path

from opencourtvision.labels.points import SCHEMA, load_point_labels

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "match_a_timing.json"

TOP_KEYS = {"schema", "match_id", "match_start_s", "points"}
POINT_KEYS = {"idx", "point_no", "start", "end", "kind", "winner"}
NON_POINT_KEYS = {"idx", "point_no", "start", "end", "kind"}


def test_fixture_loads_with_repo_parser():
    doc = load_point_labels(FIXTURE)
    assert doc.segments
    assert len([s for s in doc.segments if s.kind == "point"]) == 120


def test_fixture_shape_and_content():
    raw = json.loads(FIXTURE.read_text())
    assert set(raw) == TOP_KEYS
    assert raw["schema"] == SCHEMA
    assert raw["match_id"] == "match_a"
    assert isinstance(raw["match_start_s"], (int, float))
    assert raw["match_start_s"] > 0

    points = [p for p in raw["points"] if p["kind"] == "point"]
    non_points = [p for p in raw["points"] if p["kind"] == "non_point"]
    assert len(points) == 120
    assert len(non_points) == 43
    assert len(raw["points"]) == 163

    starts = [p["start"] for p in raw["points"]]
    assert starts == sorted(starts), "segments must be in start order"
    for p in raw["points"]:
        assert p["end"] > p["start"]
        assert p["start"] == round(p["start"], 1)
        assert p["end"] == round(p["end"], 1)
    for p in points:
        assert set(p) == POINT_KEYS
        assert p["winner"] in ("A", "B")
        assert isinstance(p["point_no"], int)
    for p in non_points:
        assert set(p) == NON_POINT_KEYS
        assert "winner" not in p
    # point_no is the labeller's numbering, not time order (a few points were
    # re-ordered in review), so only uniqueness is asserted here; segment
    # start order is checked above.
    assert len({p["point_no"] for p in points}) == 120


def test_fixture_first_point_matches_match_start():
    raw = json.loads(FIXTURE.read_text())
    first = raw["points"][0]
    assert first["kind"] == "point"
    assert first["point_no"] == 1
    assert first["start"] <= raw["match_start_s"]
    assert first["end"] > raw["match_start_s"]
