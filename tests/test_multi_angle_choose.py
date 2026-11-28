"""Whole-point angle selection on synthetic match-clock spans."""

import copy
import math

import pytest

from opencourtvision.multi_angle.choose import choose_angles


def span(source_id, t0, t1, point_ids=None):
    return {"source_id": source_id, "t0": t0, "t1": t1, "point_ids": point_ids}


@pytest.fixture
def timeline():
    return {
        "schema": "vamos.multi_angle.v0",
        "match_clock": {"primary_source_id": "primary"},
        "sources": [
            {"id": "primary", "role": "primary", "end": "near"},
            {"id": "far-fence", "role": "paired", "end": "far"},
            {"id": "court-tripod", "role": "paired", "end": "court"},
            {"id": "near-fence", "role": "paired", "end": "near"},
            {"id": "sideline-a", "role": "drop_in", "sync": {"confidence": 0.8}},
            {"id": "sideline-b", "role": "drop_in", "sync": {"confidence": 0.7}},
        ],
        "coverage": [
            span("far-fence", 0.0, 25.0),
            span("court-tripod", 0.0, 25.0),
            span("near-fence", 0.0, 25.0),
        ],
    }


@pytest.fixture
def point():
    return {"point": "p-2", "a": 10.0, "b": 20.0, "serving_end": "far"}


def test_user_can_choose_a_court_level_angle_before_the_automatic_rules(timeline, point):
    timeline["coverage"].append(span("sideline-a", 10.0, 20.0, ["p-2"]))
    assert choose_angles([point], timeline, user_picks={"p-2": "court-tripod"}) == {"p-2": "court-tripod"}


@pytest.mark.parametrize(
    ("confidence_a", "confidence_b", "expected"),
    [(0.8, 0.9, "sideline-b"), (0.8, 0.8, "sideline-a"), (None, 0.1, "sideline-b"), (None, 0.0, "sideline-a")],
)
def test_full_drop_ins_precede_paired_sources_and_rank_by_confidence_then_import(timeline, point, confidence_a, confidence_b, expected):
    timeline["sources"][-2]["sync"] = {"confidence": confidence_a} if confidence_a is not None else {}
    timeline["sources"][-1]["sync"]["confidence"] = confidence_b
    timeline["coverage"].extend([span("sideline-b", 10.0, 20.0), span("sideline-a", 10.0, 20.0)])
    assert choose_angles([point], timeline) == {"p-2": expected}


@pytest.mark.parametrize(("t0", "t1"), [(10.25, 20.0), (10.0, 19.75), (0.0, 10.0), (20.0, 30.0)])
def test_drop_in_needs_the_whole_point_with_preroll_and_postroll(timeline, point, t0, t1):
    timeline["coverage"].append(span("sideline-a", t0, t1, ["p-2"]))
    assert choose_angles([point], timeline) == {"p-2": "far-fence"}


@pytest.mark.parametrize(
    ("serving_end", "expected"),
    [("near", "near-fence"), ("far", "far-fence"), ("court", "primary"), (None, "primary")],
)
def test_paired_source_matches_a_known_serving_end(timeline, point, serving_end, expected):
    point["serving_end"] = serving_end
    assert choose_angles([point], timeline) == {"p-2": expected}


def test_partial_paired_source_does_not_win(timeline, point):
    timeline["coverage"][0]["t1"] = 19.0
    assert choose_angles([point], timeline) == {"p-2": "primary"}


@pytest.mark.parametrize(("second_start", "expected"), [(15.0, "sideline-a"), (15.25, "far-fence")])
def test_same_source_can_cover_a_point_across_touching_spans(timeline, point, second_start, expected):
    timeline["coverage"].extend([span("sideline-a", second_start, 20.0), span("sideline-a", 10.0, 15.0)])
    assert choose_angles([point], timeline) == {"p-2": expected}


@pytest.mark.parametrize(
    ("picks", "error"),
    [
        ({"p-2": "missing"}, "unknown source"),
        ({"p-2": None}, "unknown source"),
        ({"p-2": "sideline-a"}, "does not cover the whole point"),
        ({"p-2": "sideline-b"}, "does not cover the whole point"),
        ({"p-9": "court-tripod"}, "unknown point"),
    ],
)
def test_invalid_user_pick_raises(timeline, point, picks, error):
    timeline["coverage"].append(span("sideline-a", 11.0, 20.0, ["p-2"]))
    with pytest.raises(ValueError, match=error):
        choose_angles([point], timeline, user_picks=picks)


def test_primary_can_be_used_with_no_coverage_rows(timeline, point):
    timeline["sources"] = timeline["sources"][:1]
    timeline["coverage"] = []
    del point["serving_end"]
    assert choose_angles([point], timeline) == {"p-2": "primary"}


def test_primary_requires_full_coverage_if_its_recorded_span_is_known(timeline, point):
    timeline["coverage"].append(span("primary", 0.0, 19.0))
    del point["serving_end"]
    with pytest.raises(ValueError, match="source primary does not cover the whole point p-2"):
        choose_angles([point], timeline)


@pytest.mark.parametrize(("a", "b"), [(20.0, 20.0), (20.0, 10.0), (math.nan, 20.0), (10.0, math.inf)])
def test_invalid_clip_bounds_raise(timeline, point, a, b):
    with pytest.raises(ValueError, match="finite bounds and positive duration"):
        choose_angles([point | {"a": a, "b": b}], timeline)


def test_multiple_points_are_independent_and_inputs_are_preserved(timeline, point):
    points = [{"point": 1, "a": 1.0, "b": 8.0}, point]
    picks = {1: "court-tripod"}
    original_points, original_timeline, original_picks = copy.deepcopy((points, timeline, picks))

    expected = {1: "court-tripod", "p-2": "far-fence"}
    assert choose_angles(points, timeline, user_picks=picks) == expected
    assert choose_angles(reversed(points), timeline, user_picks=picks) == expected
    assert points == original_points
    assert timeline == original_timeline
    assert picks == original_picks
