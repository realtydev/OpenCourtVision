"""MatchReport v2: fixtures validate, the schema stays closed, and a user score lock is not rewritten.

    python -m pytest tests/test_match_report_v2.py -q
"""
import copy
import json
import math
from pathlib import Path

import numpy as np
import pytest
from jsonschema import Draft202012Validator

from opencourtvision import api
from opencourtvision.api import match_report
from opencourtvision.api.match_report import (
    FORBIDDEN_KEY,
    SCHEMA_ID,
    SCHEMA_VERSION,
    LockedScoreError,
    apply_model_rescore,
    apply_point_winner_locks,
    bin_bounce_heatmap,
    load_schema,
    make_court_fit,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = ROOT / "examples" / "match_report_v2"
SURFACE = FIXTURE_DIR / "schema_surface.json"
DENYLIST = ROOT / "ci" / "us_build_denylist.txt"
HONEST = {"measured", "unsure", "abstain"}
EU_NAMES = ("tennis_singles.json", "tennis_doubles.json", "padel_doubles.json")


def _token(value):
    return json.dumps(value, sort_keys=True)


def _walk_schema(node, path, acc, defs):
    if isinstance(node, list):
        for item in node:
            _walk_schema(item, path, acc, defs)
        return
    if not isinstance(node, dict):
        return
    if "$ref" in node:
        _walk_schema(defs[node["$ref"].rsplit("/", 1)[-1]], path, acc, defs)
    if "enum" in node:
        acc["enums"].setdefault(path, set()).update(node["enum"])
    if "const" in node:
        acc["consts"].setdefault(path, set()).add(node["const"])
    props = node.get("properties")
    if isinstance(props, dict):
        for key, child in props.items():
            child_path = f"{path}.{key}" if path else key
            acc["props"].add(child_path)
            _walk_schema(child, child_path, acc, defs)
    items = node.get("items")
    if isinstance(items, dict):
        _walk_schema(items, path + "[]", acc, defs)
    elif isinstance(items, list):
        for child in items:
            _walk_schema(child, path + "[]", acc, defs)
    for key in ("allOf", "anyOf", "oneOf"):
        for child in node.get(key, []):
            _walk_schema(child, path, acc, defs)
    for key in ("if", "then", "else", "not"):
        if key in node:
            _walk_schema(node[key], path, acc, defs)


def schema_surface(schema):
    acc = {"props": set(), "enums": {}, "consts": {}}
    _walk_schema(schema, "", acc, schema["$defs"])

    def values(bucket):
        return {path: sorted(vals, key=_token) for path, vals in sorted(bucket.items())}

    return {
        "$schema": schema["$schema"],
        "$id": schema["$id"],
        "required": list(schema["required"]),
        "defs": sorted(schema["$defs"]),
        "properties": sorted(acc["props"]),
        "enums": values(acc["enums"]),
        "consts": values(acc["consts"]),
    }


def _fixture_paths(node, path=""):
    found = set()
    if isinstance(node, dict):
        for key, child in node.items():
            child_path = f"{path}.{key}" if path else key
            found.add(child_path)
            found |= _fixture_paths(child, child_path)
    elif isinstance(node, list):
        for child in node:
            found |= _fixture_paths(child, path + "[]")
    return found


def _scalars(node, found):
    if isinstance(node, dict):
        for child in node.values():
            _scalars(child, found)
    elif isinstance(node, list):
        for child in node:
            _scalars(child, found)
    else:
        found.add(_token(node))


def _states(node, found):
    if isinstance(node, dict):
        if node.get("state") in HONEST:
            found.add(node["state"])
        for child in node.values():
            _states(child, found)
    elif isinstance(node, list):
        for child in node:
            _states(child, found)


def _keys(node, found):
    if isinstance(node, dict):
        found.update(node)
        for child in node.values():
            _keys(child, found)
    elif isinstance(node, list):
        for child in node:
            _keys(child, found)


def _apply(matrix, x_px, y_px):
    x = matrix[0][0] * x_px + matrix[0][1] * y_px + matrix[0][2]
    y = matrix[1][0] * x_px + matrix[1][1] * y_px + matrix[1][2]
    z = matrix[2][0] * x_px + matrix[2][1] * y_px + matrix[2][2]
    return x / z, y / z


@pytest.fixture(scope="module")
def schema():
    return load_schema()


@pytest.fixture(scope="module")
def reports():
    out = {}
    for path in sorted(FIXTURE_DIR.glob("*.json")):
        if path.name == "schema_surface.json":
            continue
        out[path.name] = json.loads(path.read_text())
    return out


@pytest.fixture(scope="module")
def validator(schema):
    return Draft202012Validator(schema)


@pytest.fixture(scope="module")
def heatmap_margin_report(reports):
    report = copy.deepcopy(reports["tennis_singles.json"])
    dimensions = report["court"]["dimensions_m"]
    report["heatmaps"]["bin_m"] = {"x_m": 2.0, "y_m": 2.0}
    report["heatmaps"]["margin_m"] = 0.75
    report["heatmaps"]["cells"] = bin_bounce_heatmap(
        [(-0.25, 0.25), (0.25, 0.25), (0.0, 0.25)],
        bin_x_m=2.0, bin_y_m=2.0, margin_m=0.75,
        court_width_m=dimensions["width_m"], court_length_m=dimensions["length_m"],
        no_bounce_points=[(-0.5, 0.25), (0.5, 0.25), (0.75, 0.25)],
    )
    return report


def test_schema_is_draft_2020_12(schema):
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == "urn:vamos:schema:match_report_v2"
    assert schema["properties"]["schema"]["const"] == SCHEMA_ID
    assert schema["properties"]["schema_version"]["const"] == SCHEMA_VERSION
    assert schema["additionalProperties"] is False


def test_closed_objects_reject_unknown_fields(schema):
    """Complete object definitions are closed, so a z axis or a face field cannot sneak in.

    `if` / `then` fragments are partial constraints and are not definitions.
    """
    open_objects = []
    for node in (schema, *schema["$defs"].values()):
        if isinstance(node, dict) and node.get("type") == "object" and "properties" in node and "required" in node:
            if node.get("additionalProperties") is not False:
                open_objects.append(sorted(node["properties"]))
    assert open_objects == []


def test_schema_surface_snapshot(schema):
    assert schema_surface(schema) == json.loads(SURFACE.read_text())


def test_fixtures_match_the_schema_and_cover_it(schema, reports, validator, heatmap_margin_report):
    assert set(reports) == {*EU_NAMES, "tennis_singles_us.json"}
    props, enums, consts = set(), set(), set()
    surface = schema_surface(schema)
    for name, report in (reports | {"heatmap margin": heatmap_margin_report}).items():
        errors = sorted(validator.iter_errors(report), key=lambda err: list(err.path))
        assert not errors, (name, [(list(err.path), err.message) for err in errors[:8]])
        props |= _fixture_paths(report)
        _scalars(report, enums)
    missing_props = sorted(set(surface["properties"]) - props)
    assert missing_props == []
    for values in surface["enums"].values():
        consts.update(values)
    for values in surface["consts"].values():
        consts.update(values)
    missing_values = sorted(value for value in consts if _token(value) not in enums)
    assert missing_values == []


def test_match_result_v1_is_unchanged():
    assert api.SCHEMA == "vamos.match_result.v1.1"
    loaded = api.MatchResult.from_dict({"schema": "vamos.match_result.v1", "points": [{"id": 1}], "meta": {}})
    assert loaded.schema == api.SCHEMA
    assert loaded.points == [{"id": 1}]


def test_fixtures_are_synthetic_and_anonymous(reports):
    for name, report in reports.items():
        assert report["video"]["synthetic"] is True
        assert report["report_id"].startswith("syn-")
        assert report["video"]["label"].startswith("synthetic-")
        keys = set()
        _keys(report, keys)
        bad = sorted(key for key in keys if FORBIDDEN_KEY.search(key))
        assert bad == [], (name, bad)
        for model in report["models"]:
            assert "/" not in model["name"] and "\\" not in model["name"]
            assert model["version"].startswith("0.0.0-synthetic")


def test_every_full_report_uses_measured_unsure_and_abstain(reports):
    sections = ("court", "points", "rallies", "ball", "shots", "line_calls", "ball_speed", "scoring", "stats", "heatmaps", "highlights")
    for name in EU_NAMES:
        report = reports[name]
        for section in sections:
            found = set()
            _states(report[section], found)
            assert HONEST <= found, (name, section, found)


def test_us_fixture_runs_the_same_sections(reports, validator):
    report = reports["tennis_singles_us.json"]
    assert report["region"] == {"code": "US"}
    assert "features" not in report["region"]
    assert report["line_calls"]["status"] == "enabled"
    assert report["line_calls"]["calls"]
    assert report["ball_speed"]["status"] == "enabled"
    assert report["ball_speed"]["samples"]
    assert report["scoring"]["automatic"]["status"] == "enabled"
    assert report["scoring"]["automatic"]["points"]
    for name in (*EU_NAMES, "tennis_singles_us.json"):
        assert reports[name]["line_calls"]["status"] == "enabled"
        assert reports[name]["ball_speed"]["status"] == "enabled"
        assert reports[name]["scoring"]["automatic"]["status"] == "enabled"
        assert "features" not in reports[name]["region"]
    absent = copy.deepcopy(report)
    del absent["line_calls"]
    assert list(validator.iter_errors(absent))
    locked = next(point for point in report["scoring"]["published"]["points"] if point["winner"]["source"] == "user")
    assert locked["winner"]["locked"] is True


def test_user_score_lock_is_not_rewritten(reports):
    scoring = reports["tennis_singles.json"]["scoring"]
    locked = next(point for point in scoring["published"]["points"] if point["winner"]["source"] == "user")
    assert locked["winner"]["locked"] is True
    before = json.loads(json.dumps(scoring))
    attack_winner = "A" if locked["winner"]["value"] != "A" else "B"
    updated = apply_model_rescore(scoring, {"points": {locked["point_id"]: {
        "winner": {"value": attack_winner, "state": "measured", "confidence": 0.99, "source": "model", "locked": False},
        "before": {"source": "model", "locked": False, "state": "measured", "sets": [9, 9], "games": [0, 0], "points": [0, 0],
                   "call": "0-0", "server_team": "A", "serve_side": "deuce", "tiebreak": False, "deciding_point": None,
                   "deuce_index": 0, "advantage_team": None, "game_point": False, "break_point": False, "set_point": False,
                   "match_point": False, "done": False, "confidence": 0.99, "value": None},
    }}})
    kept = next(point for point in updated["published"]["points"] if point["point_id"] == locked["point_id"])
    assert kept["winner"] == locked["winner"]
    assert kept["before"] == locked["before"]
    assert updated["user_overrides"] == scoring["user_overrides"]
    assert scoring == before
    finals = json.loads(json.dumps(scoring["published"]["final_sets"]))
    attacked = apply_model_rescore(scoring, {"final_sets": {"value": [1, 0], "state": "measured", "confidence": 1, "source": "user", "locked": True}})
    assert attacked["published"]["final_sets"] == finals
    unlocked = next(point for point in scoring["published"]["points"] if point["winner"]["source"] == "model" and point["winner"]["state"] == "measured")
    with pytest.raises(LockedScoreError):
        apply_model_rescore(scoring, {"points": {unlocked["point_id"]: {"winner": {
            "value": "A", "state": "measured", "confidence": 1, "source": "user", "locked": True,
        }}}})


def test_live_point_lock_projects_to_report_and_survives_a_model_rescore(reports, validator):
    report = copy.deepcopy(reports["tennis_singles.json"])
    scoring = report["scoring"]
    before = json.dumps(scoring)
    model_points = [point for point in scoring["published"]["points"] if point["winner"]["source"] == "model"]
    report_id, next_report_id = (point["point_id"] for point in model_points[:2])
    live = api.analyze(None, {"engine": "stub"})
    live_point = live.points[0]
    live_id, first_winner = live_point["id"], live_point["winner"]
    flip = "B" if first_winner == "A" else "A"
    ids = {live_id: report_id}

    confirmed = api.reinfer(live, [{"kind": "point_winner", "point": live_id, "value": first_winner, "source": "confirm"}])
    projected = apply_point_winner_locks(scoring, confirmed.points, point_ids=ids)
    corrected = api.reinfer(confirmed, [{"kind": "point_winner", "point": live_id, "value": flip}])
    corrected_scoring = apply_point_winner_locks(projected, corrected.points, point_ids=ids)

    def winner_cell(scoring_object, point_id):
        return next(point["winner"] for point in scoring_object["published"]["points"] if point["point_id"] == point_id)

    lock = winner_cell(corrected_scoring, report_id)
    override = corrected_scoring["user_overrides"][-1]
    assert lock == {"state": "measured", "confidence": 1.0, "source": "user", "value": flip, "locked": True}
    assert override == {
        "id": projected["user_overrides"][-1]["id"], "scope": "point_winner", "point_id": report_id,
        "value": flip, "source": "user", "locked": True, "model_value_at_lock": first_winner,
    }
    assert len(corrected_scoring["user_overrides"]) == len(scoring["user_overrides"]) + 1
    other_winner = "B" if winner_cell(scoring, next_report_id)["value"] == "A" else "A"
    rescored = apply_model_rescore(corrected_scoring, {"points": {
        report_id: {"winner": {"state": "measured", "confidence": 0.99, "value": first_winner}},
        next_report_id: {"winner": {"state": "measured", "confidence": 0.99, "value": other_winner}},
    }})

    assert json.dumps(winner_cell(rescored, report_id)) == json.dumps(lock)
    assert json.dumps(rescored["user_overrides"]) == json.dumps(corrected_scoring["user_overrides"])
    assert winner_cell(rescored, next_report_id)["value"] == other_winner
    assert json.dumps(scoring) == before
    report["scoring"] = rescored
    validator.validate(json.loads(json.dumps(report, allow_nan=False)))


def test_skipped_live_winner_does_not_create_report_lock(reports):
    scoring = reports["tennis_singles.json"]["scoring"]
    skipped = api.reinfer(api.analyze(None, {"engine": "stub"}), [{"item_id": "pw-1", "value": "skip"}])

    assert apply_point_winner_locks(scoring, skipped.points) == scoring


def test_live_lock_projection_rejects_wrong_or_duplicate_point_ids(reports):
    scoring = reports["tennis_singles.json"]["scoring"]
    before = json.dumps(scoring)
    report_id = scoring["published"]["points"][0]["point_id"]
    points = [{"id": i, "winner_src": "user", "winner": "A"} for i in (1, 2)]

    with pytest.raises(ValueError, match="MatchReport string IDs"):
        apply_point_winner_locks(scoring, points)
    with pytest.raises(KeyError, match="missing"):
        apply_point_winner_locks(scoring, points, point_ids={1: report_id, 2: "missing"})
    with pytest.raises(ValueError, match="more than one live lock"):
        apply_point_winner_locks(scoring, points, point_ids={1: report_id, 2: report_id})
    assert json.dumps(scoring) == before


def test_final_sets_user_lock_survives_model_rescore(reports):
    scoring = copy.deepcopy(reports["tennis_singles.json"]["scoring"])
    locked = scoring["published"]["final_sets"]
    assert locked["source"] == "user"
    assert locked["locked"] is True
    override = next(ov for ov in scoring["user_overrides"] if ov["scope"] == "final_sets")
    assert override["point_id"] is None
    assert override["source"] == "user"
    assert override["locked"] is True

    before = copy.deepcopy(scoring)
    locked_bytes = json.dumps(locked, sort_keys=True)
    attack_value = [1, 0] if locked["value"] != [1, 0] else [0, 1]
    assert attack_value != locked["value"]
    updated = apply_model_rescore(scoring, {"final_sets": {
        "value": attack_value, "state": "measured", "confidence": 0.77, "source": "model", "locked": False,
    }})

    assert updated["published"]["final_sets"] == locked
    assert json.dumps(updated["published"]["final_sets"], sort_keys=True) == locked_bytes
    assert updated["user_overrides"] == before["user_overrides"]
    assert scoring == before


def test_model_cannot_lock_final_sets(reports):
    scoring = copy.deepcopy(reports["tennis_singles.json"]["scoring"])
    scoring["published"]["final_sets"] = copy.deepcopy(scoring["automatic"]["final_sets"])
    scoring["user_overrides"] = [ov for ov in scoring["user_overrides"] if ov["scope"] != "final_sets"]
    current = scoring["published"]["final_sets"]
    assert current["source"] == "model"
    assert current["locked"] is False

    before = copy.deepcopy(scoring)
    attack_value = [2, 1] if current["value"] != [2, 1] else [1, 2]
    assert attack_value != current["value"]
    with pytest.raises(LockedScoreError):
        apply_model_rescore(scoring, {"final_sets": {
            "value": attack_value, "state": "measured", "confidence": 0.91, "source": "model", "locked": True,
        }})
    assert scoring == before


def test_court_plane_matches_the_reported_homography(reports):
    for name, report in reports.items():
        fits = {fit["point_id"]: fit["homography"] for fit in report["court"]["fits"] if fit["state"] == "measured" and fit["homography"]}
        width, height = report["video"]["width_px"], report["video"]["height_px"]
        for bounce in report["ball"]["bounces"]:
            if bounce["state"] != "measured" or bounce["court"] is None:
                continue
            x_m, y_m = _apply(fits[bounce["point_id"]], bounce["image"]["x_px"], bounce["image"]["y_px"])
            assert math.isclose(x_m, bounce["court"]["x_m"], abs_tol=1e-3)
            assert math.isclose(y_m, bounce["court"]["y_m"], abs_tol=1e-3)
            assert 0 <= bounce["image"]["x_px"] < width
            assert 0 <= bounce["image"]["y_px"] < height
        for sample in report["ball"]["samples"]:
            if sample["state"] == "measured" and sample["on_plane"] is False:
                assert sample["court"] is None
            if sample["image"] is not None:
                assert 0 <= sample["image"]["x_px"] < width
                assert 0 <= sample["image"]["y_px"] < height


@pytest.fixture
def court_fit_payload(reports):
    fit = reports["tennis_singles.json"]["court"]["fits"][0]
    return {
        "fit_id": fit["id"],
        "point_id": fit["point_id"],
        "t_s": fit["t_s"],
        "reason": fit["reason"],
        "homography": np.array(fit["homography"]),
        "reprojection_error_px": 4.0,
        "frame_diagonal_px": 1000.0,
        "confidence": fit["confidence"],
        "source": fit["source"],
    }


@pytest.mark.parametrize("reprojection_error_px", [0.0, 4.0, 1000.0])
def test_court_fit_measures_reprojection_error_fraction(reprojection_error_px, court_fit_payload, reports, validator):
    report = copy.deepcopy(reports["tennis_singles.json"])
    expected = report["court"]["fits"][0] | {"reprojection_error_frac": reprojection_error_px / 1000.0}
    fit = make_court_fit(**(court_fit_payload | {"reprojection_error_px": reprojection_error_px}))
    assert fit == expected
    report["court"]["fits"][0] = fit
    validator.validate(json.loads(json.dumps(report, allow_nan=False)))


@pytest.mark.parametrize(("scale", "confidence"), [(8.0, 0.0), (-8.0, 1.0)])
def test_court_fit_accepts_scaled_homographies_and_confidence_endpoints(scale, confidence, court_fit_payload, reports, validator):
    report = copy.deepcopy(reports["tennis_singles.json"])
    matrix = scale * court_fit_payload["homography"]
    fit = make_court_fit(**(court_fit_payload | {"homography": matrix, "confidence": confidence}))

    assert fit["state"] == "measured"
    assert fit["homography"] == matrix.tolist()
    assert fit["confidence"] == confidence
    report["court"]["fits"][0] = fit
    validator.validate(json.loads(json.dumps(report, allow_nan=False)))


@pytest.mark.parametrize("confidence", [-0.1, 1.1, math.nan, math.inf, -math.inf])
def test_court_fit_rejects_invalid_confidence(confidence, court_fit_payload):
    with pytest.raises(ValueError, match="court fit confidence"):
        make_court_fit(**(court_fit_payload | {"confidence": confidence}))


@pytest.mark.parametrize(
    "change",
    [
        {"homography": None},
        {"homography": [[1, 0], [0, 1]]},
        {"homography": [[1, 0], [0, 1, 0], [0, 0, 1]]},
        {"homography": [[float("nan"), 0, 0], [0, 1, 0], [0, 0, 1]]},
        {"homography": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]},
        {"reprojection_error_px": None},
        {"reprojection_error_px": -1},
        {"reprojection_error_px": 1001},
        {"frame_diagonal_px": None},
        {"frame_diagonal_px": 0},
        {"frame_diagonal_px": float("inf")},
        {"t_s": None},
        {"t_s": -0.1},
    ],
)
def test_court_fit_abstains_without_a_usable_projection(change, court_fit_payload, reports, validator):
    report = copy.deepcopy(reports["tennis_singles.json"])
    expected = next(fit for fit in report["court"]["fits"] if fit["state"] == "abstain")
    court_fit_payload.update(fit_id=expected["id"], point_id=expected["point_id"], reason=expected["reason"])
    fit = make_court_fit(**(court_fit_payload | change))
    assert fit == expected
    report["court"]["fits"][-1] = fit
    validator.validate(json.loads(json.dumps(report, allow_nan=False)))


@pytest.mark.parametrize("sign, verdict", [(1, "in"), (-1, "out")])
@pytest.mark.parametrize("distance_m, band", [
    (0.00, "unsure_band"),
    (0.02, "unsure_band"),
    (0.03, "unsure_band"),
    (math.nextafter(0.03, math.inf), "close"),
    (0.05, "close"),
    (0.10, "close"),
    (math.nextafter(0.10, math.inf), "clear"),
    (0.11, "clear"),
])
def test_signed_line_distance_uses_exact_band_limits(sign, verdict, distance_m, band):
    call, actual_band = match_report.classify_line_distance(sign * distance_m)
    assert call == ("unsure" if band == "unsure_band" else verdict)
    assert actual_band == band


@pytest.mark.parametrize("distance_m", [None, math.nan, math.inf, -math.inf])
def test_line_distance_abstains_without_measurement(distance_m):
    assert match_report.classify_line_distance(distance_m) == ("abstain", "unobserved")


def test_line_calls_use_the_honesty_bands_and_speeds_stay_under_the_caps(reports):
    for name in EU_NAMES:
        report = reports[name]
        for call in report["line_calls"]["calls"]:
            if call["call"] in ("in", "out") and call["band"] == "clear":
                assert abs(call["distance_to_line_m"]) > 0.10
            if call["band"] == "close":
                assert 0.03 < abs(call["distance_to_line_m"]) <= 0.10
            if call["call"] == "unsure":
                assert call["band"] == "unsure_band" and call["state"] == "unsure"
                assert call["distance_to_line_m"] is None or abs(call["distance_to_line_m"]) <= 0.03
            if call["call"] == "abstain":
                assert call["distance_to_line_m"] is None and call["image"] is None
            if call["call"] == "in":
                assert call["distance_to_line_m"] > 0
            if call["call"] == "out":
                assert call["distance_to_line_m"] < 0
        for sample in report["ball_speed"]["samples"]:
            if sample["kmh"]["state"] != "measured":
                assert sample["kmh"]["value"] is None
                continue
            cap = 260 if sample["class"] == "serve" else 200
            assert 0 < sample["kmh"]["value"] <= cap
            assert sample["withheld_reason"] is None
    speeds = reports["tennis_singles.json"]["ball_speed"]["samples"]
    first = [s["kmh"]["value"] for s in speeds if s["stroke"] == "serve" and s["kmh"]["state"] == "measured"]
    second = [s["kmh"]["value"] for s in speeds if s["stroke"] == "second_serve" and s["kmh"]["state"] == "measured"]
    assert first and second and sum(second) / len(second) < sum(first) / len(first)


def test_bounce_heatmap_counts_four_points_in_one_cell(reports, validator):
    report = copy.deepcopy(reports["tennis_singles.json"])
    report["heatmaps"]["bin_m"] = {"x_m": 0.5, "y_m": 2.0}
    points = iter([(0.50, 2.00), (0.75, 2.25), (0.87, 3.50), (0.99, 3.99)])
    cells = bin_bounce_heatmap(points, bin_x_m=0.5, bin_y_m=2.0, confidence=0.9)

    assert cells == [
        {"kind": "bounce", "player_id": None, "ix": 1, "iy": 1, "count": 4,
         "state": "measured", "confidence": 0.9, "source": "physics"}
    ]
    report["heatmaps"]["cells"] = cells
    validator.validate(json.loads(json.dumps(report, allow_nan=False)))


def test_bounce_heatmap_uses_half_open_bins_in_index_order():
    points = [
        (1.0, 1.0), (0.5, 2.0), (0.49, 1.99), (0.5, 1.99), (0.0, 0.0),
        (-0.01, 1.0), (1.0, -0.01), (math.nan, 1.0), (1.0, math.inf),
    ]
    cells = bin_bounce_heatmap(points, bin_x_m=0.5, bin_y_m=2.0)
    assert [(cell["ix"], cell["iy"], cell["count"]) for cell in cells] == [
        (0, 0, 2), (1, 0, 1), (1, 1, 1), (2, 0, 1)
    ]


def test_bounce_heatmap_is_empty_without_points():
    assert bin_bounce_heatmap([], bin_x_m=1.0, bin_y_m=1.0) == []


def test_bounce_heatmap_margin_extends_all_four_sides():
    points = iter([
        (0.0, 0.0), (10.0, 20.0),
        (-2.0, 5.0), (12.0, 5.0), (5.0, -2.0), (5.0, 22.0),
        (-2.01, 5.0), (12.01, 5.0), (5.0, -2.01), (5.0, 22.01),
        (math.nan, 5.0), (5.0, math.inf),
    ])
    cells = bin_bounce_heatmap(points, bin_x_m=1.0, bin_y_m=1.0, margin_m=2.0, court_width_m=10.0, court_length_m=20.0)

    assert [(cell["ix"], cell["iy"], cell["in_court"], cell["count"]) for cell in cells] == [
        (0, 7, False, 1), (2, 2, True, 1), (7, 0, False, 1),
        (7, 24, False, 1), (12, 22, True, 1), (14, 7, False, 1),
    ]


def test_bounce_heatmap_keeps_in_out_and_endpoints_separate_in_one_bin(heatmap_margin_report, validator):
    cells = heatmap_margin_report["heatmaps"]["cells"]

    assert [(cell["kind"], cell["in_court"], cell["ix"], cell["iy"], cell["count"]) for cell in cells] == [
        ("bounce", False, 0, 0, 1),
        ("bounce", True, 0, 0, 2),
        ("no_bounce", False, 0, 0, 1),
        ("no_bounce", True, 0, 0, 2),
    ]
    validator.validate(json.loads(json.dumps(heatmap_margin_report, allow_nan=False)))


def test_bounce_heatmap_accepts_endpoints_without_margin_or_bounces(reports, validator):
    cells = bin_bounce_heatmap([], bin_x_m=1.0, bin_y_m=1.0, no_bounce_points=iter([(4.1, 5.2), (4.5, 5.1)]))

    assert cells == [
        {"kind": "no_bounce", "player_id": None, "ix": 4, "iy": 5, "count": 2,
         "state": "measured", "confidence": 1.0, "source": "physics"}
    ]
    report = copy.deepcopy(reports["tennis_singles.json"])
    report["heatmaps"]["bin_m"] = {"x_m": 1.0, "y_m": 1.0}
    report["heatmaps"]["cells"] = cells
    validator.validate(report)


def test_bounce_heatmap_can_explicitly_use_zero_margin():
    cells = bin_bounce_heatmap(
        [(-0.25, 0.5), (10.07, 5.0), (10.0, 20.0)],
        bin_x_m=1.0, bin_y_m=1.0, margin_m=0.0, court_width_m=10.0, court_length_m=20.0,
    )

    assert [(cell["ix"], cell["iy"], cell["in_court"]) for cell in cells] == [(10, 20, True)]


@pytest.mark.parametrize("margin", [-1.0, math.inf, math.nan])
def test_bounce_heatmap_rejects_invalid_margin(margin):
    with pytest.raises(ValueError, match="margin must be nonnegative and finite"):
        bin_bounce_heatmap([], bin_x_m=1.0, bin_y_m=1.0, margin_m=margin, court_width_m=10.0, court_length_m=20.0)


@pytest.mark.parametrize(("width", "length"), [(None, 20.0), (10.0, None), (0.0, 20.0), (10.0, math.inf)])
def test_bounce_heatmap_margin_requires_court_dimensions(width, length):
    with pytest.raises(ValueError, match="requires positive finite court width and length"):
        bin_bounce_heatmap([], bin_x_m=1.0, bin_y_m=1.0, margin_m=2.0, court_width_m=width, court_length_m=length)


@pytest.mark.parametrize("bin_x_m,bin_y_m", [(0.0, 1.0), (1.0, -1.0), (math.inf, 1.0), (1.0, math.nan)])
def test_bounce_heatmap_rejects_invalid_bin_widths(bin_x_m, bin_y_m):
    with pytest.raises(ValueError, match="bin widths"):
        bin_bounce_heatmap([], bin_x_m=bin_x_m, bin_y_m=bin_y_m)


def test_bounce_heatmap_rejects_invalid_confidence():
    with pytest.raises(ValueError, match="confidence"):
        bin_bounce_heatmap([(0.0, 0.0)], bin_x_m=1.0, bin_y_m=1.0, confidence=math.nan)


def test_make_shot_preserves_measured_forehand_when_direction_abstains(reports, validator):
    report = copy.deepcopy(reports["tennis_singles.json"])
    existing = report["shots"]["items"][0]
    stroke = existing["stroke"] | {"value": "forehand"}
    shot = match_report.make_shot(
        shot_id=existing["id"],
        point_id=existing["point_id"],
        hit_id=existing["hit_id"],
        player_id=existing["player_id"],
        stroke=stroke,
        side=existing["side"],
        image=existing["image"],
        court=existing["court"],
    )

    assert shot == existing | {
        "stroke": stroke,
        "direction": {"value": None, "state": "abstain", "confidence": 0.0, "source": "model"},
    }
    assert shot["stroke"] is not stroke
    for key in ("side", "image", "court"):
        assert shot[key] is not existing[key]
    report["shots"]["items"][0] = shot
    validator.validate(json.loads(json.dumps(report, allow_nan=False)))


def test_make_shot_preserves_explicit_unsure_direction_and_defaults_missing_side(reports, validator):
    report = copy.deepcopy(reports["tennis_singles.json"])
    existing = report["shots"]["items"][0]
    direction = {"value": None, "state": "unsure", "confidence": 0.25, "source": "model"}
    shot = match_report.make_shot(shot_id=existing["id"], point_id=existing["point_id"], stroke=existing["stroke"], direction=direction)

    assert shot["direction"] == direction
    assert shot["direction"] is not direction
    assert shot["side"] == {"value": None, "state": "abstain", "confidence": 0.0, "source": "model"}
    assert all(shot[key] is None for key in ("hit_id", "player_id", "image", "court"))
    report["shots"]["items"][0] = shot
    validator.validate(report)


@pytest.mark.parametrize("stroke_name", ["bandeja", "vibora", "wall_exit"])
def test_make_shot_leaves_sport_vocabulary_to_report_schema(stroke_name, reports, validator):
    tennis = copy.deepcopy(reports["tennis_singles.json"])
    padel = copy.deepcopy(reports["padel_doubles.json"])
    for report in (tennis, padel):
        existing = report["shots"]["items"][0]
        stroke = existing["stroke"] | {"value": stroke_name}
        report["shots"]["items"][0] = match_report.make_shot(shot_id=existing["id"], point_id=existing["point_id"], stroke=stroke)

    errors = list(validator.iter_errors(tennis))
    assert [list(error.absolute_path) for error in errors] == [["shots", "items", 0, "stroke", "value"]]
    roundtrip = json.loads(json.dumps(padel, allow_nan=False))
    validator.validate(roundtrip)
    assert roundtrip["shots"]["items"][0]["stroke"]["value"] == stroke_name


@pytest.mark.parametrize(("klass", "kmh", "reason"), [
    ("serve", 270, "above_cap"),
    ("serve", math.nextafter(260, math.inf), "above_cap"),
    ("serve", 260, None),
    ("rally", 180, None),
    ("rally", 200, None),
    ("rally", math.nextafter(200, math.inf), "above_cap"),
    ("rally", None, "unobserved"),
    ("rally", math.nan, "unobserved"),
    ("rally", math.inf, "unobserved"),
    ("rally", 0, "unobserved"),
])
def test_speed_sample_abstains_above_cap_and_validates_across_regions(klass, kmh, reason, reports, validator):
    for name in ("tennis_singles.json", "tennis_singles_us.json"):
        report = copy.deepcopy(reports[name])
        samples = report["ball_speed"]["samples"]
        existing = samples[0]
        sample = match_report.make_ball_speed_sample(
            sample_id=existing["id"], hit_id=existing["hit_id"], player_id=existing["player_id"],
            stroke="serve" if klass == "serve" else "forehand", speed_class=klass, kmh=kmh, confidence=0.8,
        )

        assert sample["withheld_reason"] == reason
        assert sample["kmh"] == {
            "state": "measured" if reason is None else "abstain", "confidence": 0.8 if reason is None else 0.0,
            "source": "physics", "value": kmh if reason is None else None,
        }
        if reason is None:
            assert (sample["hit_id"], sample["player_id"]) == (existing["hit_id"], existing["player_id"])
        else:
            assert all(sample[key] is None for key in ("hit_id", "player_id", "stroke"))
        samples[0] = sample
        validator.validate(json.loads(json.dumps(report, allow_nan=False)))


@pytest.mark.parametrize(("kmh", "state", "reason"), [
    (None, "unsure", "unsure_band"),
    (180, "unsure", "unsure_band"),
    (220, "abstain", "above_cap"),
])
def test_speed_sample_never_publishes_unsure_readings(kmh, state, reason):
    sample = match_report.make_ball_speed_sample(
        sample_id="speed-01", hit_id="hit-01", player_id="A", stroke="forehand",
        speed_class="rally", kmh=kmh, confidence=0.4, unsure=True,
    )
    assert sample["kmh"] == {"state": state, "confidence": 0.4 if state == "unsure" else 0.0,
                             "source": "physics", "value": None}
    assert sample["withheld_reason"] == reason


def test_schema_rejects_drift(reports, validator):
    def rejects(report):
        assert sorted(validator.iter_errors(report), key=lambda err: list(err.path))

    broken = copy.deepcopy(reports["tennis_singles.json"])
    broken["ball"]["samples"][0]["z_m"] = 1.2
    rejects(broken)
    broken = copy.deepcopy(reports["tennis_singles.json"])
    broken["players"][0]["face_embedding"] = [0.1]
    rejects(broken)
    broken = copy.deepcopy(reports["tennis_singles.json"])
    del broken["schema_version"]
    rejects(broken)
    broken = copy.deepcopy(reports["tennis_singles.json"])
    sample = next(s for s in broken["ball_speed"]["samples"] if s["class"] == "rally" and s["kmh"]["state"] == "measured")
    sample["kmh"]["value"] = 250
    rejects(broken)
    us = copy.deepcopy(reports["tennis_singles_us.json"])
    us["line_calls"] = {"status": "disabled", "reason": "region_default_off"}
    rejects(us)
    us = copy.deepcopy(reports["tennis_singles_us.json"])
    us["scoring"]["published"]["points"][0]["winner"] = {
        "value": "A", "state": "measured", "confidence": 0.99, "source": "model", "locked": False,
    }
    assert not list(validator.iter_errors(us))


def test_packaged_contract_has_no_us_build_denylist_symbols():
    symbols = [line.strip() for line in DENYLIST.read_text().splitlines() if line.strip() and not line.lstrip().startswith("#")]
    packaged = [
        ROOT / "opencourtvision/api/match_report.py",
        ROOT / "opencourtvision/api/schemas/match_report_v2.schema.json",
    ]
    hits = []
    for path in packaged:
        text = path.read_text()
        hits += [(path.name, symbol) for symbol in symbols if symbol in text]
    assert hits == []
