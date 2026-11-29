"""Score generated native PTS ball observations and reviewed events."""

import csv
import json
from pathlib import Path

import pytest

from benchmarks.eval_amateur_holdout import ANNOTATION_SCHEMA, PREDICTION_SCHEMA, main, score_holdout
from opencourtvision.labels.export_amateur_holdout import export_annotations

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "amateur_tennis_holdout"


@pytest.fixture
def exported():
    manifest, decoded, predictions = (
        json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
        for name in ("manifest.synthetic.json", "decoded.synthetic.json", "predictions.synthetic.json")
    )
    with (EXAMPLES / "ball.synthetic.csv").open(newline="", encoding="utf-8") as handle:
        annotation = export_annotations(manifest, csv.DictReader(handle), decoded_index=decoded)
    return annotation, predictions


def _event(pts, *, kind="bounce", possible=None, side="near"):
    return dict(type=kind, pts=pts, possible_pts=possible or [pts, pts], side=side)


def _single(*, ball=(), truth=(), unscored=(), predictions=(), reviewed=None, time_base=(1, 1000)):
    clock = dict(time_base=list(time_base), media_zero_pts=1000)
    window = dict(window_id="w", match_id="m", split="test", primary=True, image_size=[1280, 720],
                  ball=list(ball), events=list(truth), unscored_events=list(unscored),
                  reviewed=reviewed or {"bounce": [[1000, 1500]], "contact": [[1000, 1500]]}, **clock)
    result = dict(window_id="w", ball=[], events=[dict(type=kind, pts=t) for kind, t in predictions], **clock)
    return (dict(schema=ANNOTATION_SCHEMA, dataset_revision="test", windows=[window]),
            dict(schema=PREDICTION_SCHEMA, dataset_revision="test", windows=[result]))


def test_220_fixture_exact_pts_and_observation_sources(exported):
    report = score_holdout(*exported, split="development")
    assert list(report["by_match"]) == ["fixture-development"]
    assert set(report["by_window"]) == {"development-main-1", "development-main-2"}
    ball = report["summary"]["ball"]
    raw = ball["raw"]
    assert raw["recall"] == 0.5
    assert raw["by_visibility"]["hard_to_see"]["recall"] == 0
    assert raw["by_visibility"]["occluded"]["predicted"] == 0
    assert raw["out_of_frame_predictions_per_100"] == 100
    assert raw["longest_miss_streak_frames"] == 1
    assert ball["filled"]["matched"] == 1 and ball["inlier"]["matched"] == 0
    events = report["summary"]["events"]["40"]
    assert events["contact"]["median_abs_error_ms"] == 40
    assert events["bounce"]["tp"] == 1
    assert events["bounce"]["false_positives_near_other_event"] == 1
    assert events["bounce"]["outside_review"] == events["bounce"]["masked_predictions"] == 1


def test_tolerances_are_inclusive_and_assigned_one_to_one_independently():
    inputs = _single(
        truth=[_event(1100), _event(1170, side="far"), _event(1400, kind="contact")],
        predictions=[("bounce", 1140), ("contact", 1480), ("contact", 1481)],
    )
    events = score_holdout(*inputs)["summary"]["events"]
    assert events["40"]["bounce"]["tp"] == 1 and events["40"]["bounce"]["fn"] == 1
    assert events["40"]["bounce"]["by_side"]["far"]["matched"] == 1
    assert events["40"]["contact"]["tp"] == 0
    assert events["80"]["contact"]["tp"] == 1 and events["80"]["contact"]["fp"] == 1
    assert events["80"]["contact"]["median_abs_error_ms"] == 80


def test_review_gaps_prevent_cross_matching_and_empty_review_counts_false_positives():
    inputs = _single(
        reviewed={"bounce": [[1000, 1100], [1105, 1200]], "contact": [[1000, 1100], [1100, 1200]]},
        truth=[_event(1105), _event(1105, kind="contact")],
        predictions=[("bounce", 1099), ("contact", 1099), ("bounce", 1101), ("bounce", 1200)],
    )
    score = score_holdout(*inputs)["summary"]["events"]["40"]
    assert (score["bounce"]["tp"], score["bounce"]["fp"], score["bounce"]["fn"], score["bounce"]["outside_review"]) == (0, 1, 1, 2)
    assert score["contact"]["tp"] == 1
    empty = score_holdout(*_single(predictions=[("bounce", 1100)]))["summary"]["events"]["40"]["bounce"]
    assert empty["fp"] == 1 and empty["recall"] is None


def test_uncertainty_masks_only_unmatched_predictions_of_its_type_at_each_tolerance():
    inputs = _single(
        truth=[_event(1090, possible=[1065, 1115]), _event(1100)],
        unscored=[_event(None, possible=[1110, 1140]), _event(None, possible=[1130, 1160])],
        predictions=[("bounce", 1090), ("bounce", 1100), ("bounce", 1160), ("contact", 1140)],
    )
    scores = score_holdout(*inputs)["summary"]["events"]
    forty, eighty = scores["40"]["bounce"], scores["80"]["bounce"]
    assert (forty["tp"], forty["fp"], forty["masked_predictions"], forty["excluded_references"]) == (1, 0, 2, 3)
    assert forty["masked_ms"] == 95
    assert (eighty["tp"], eighty["fp"], eighty["masked_predictions"], eighty["excluded_references"]) == (2, 0, 1, 2)
    assert eighty["masked_ms"] == 50
    assert scores["40"]["contact"]["fp"] == 1


def test_fractional_tick_boundary_uses_exact_integer_distances():
    origin = 10**15
    inputs = _single(time_base=(1001, 60000),
                     reviewed={"bounce": [[origin, origin + 10]], "contact": []},
                     truth=[_event(origin + 2)], predictions=[("bounce", origin + 5)])
    scores = score_holdout(*inputs)["summary"]["events"]
    assert scores["40"]["bounce"]["tp"] == 0
    assert scores["80"]["bounce"]["median_abs_error_ms"] == pytest.approx(50.05)


def test_visible_miss_streak_stops_at_missing_review_frame():
    ball = [dict(frame=i, pts=1000 + i, xy_px=[1, 2], status="ok", visibility_reason="clear", side="far")
            for i in (1, 2, 4)]
    raw = score_holdout(*_single(ball=ball))["summary"]["ball"]["raw"]
    assert (raw["miss_streaks"], raw["longest_miss_streak_frames"], raw["median_miss_streak_frames"]) == (2, 2, 1.5)


@pytest.mark.parametrize("problem", ["clock", "duplicate", "unknown", "missing", "revision"])
def test_rejects_ambiguous_or_incomplete_prediction_exports(exported, problem):
    annotations, predictions = exported
    window = predictions["windows"][0]
    if problem == "clock":
        window["media_zero_pts"] += 1
    elif problem == "duplicate":
        window["ball"].append(window["ball"][0])
    elif problem == "unknown":
        window["window_id"] = "does-not-exist"
    elif problem == "missing":
        predictions["windows"].pop()
    else:
        predictions["dataset_revision"] = "different"
    with pytest.raises(ValueError, match="clock differs|duplicate|unknown windows|every selected window|same dataset revision"):
        score_holdout(annotations, predictions, split="development")


def test_cli_scores_export_to_json(exported, tmp_path, capsys):
    labels = tmp_path / "annotations.json"
    labels.write_text(json.dumps(exported[0]), encoding="utf-8")
    main([str(labels), str(EXAMPLES / "predictions.synthetic.json"), "--split", "development"])
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["events"]["40"]["contact"]["recall"] == 1
