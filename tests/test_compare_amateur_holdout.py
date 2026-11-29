"""Paired holdout comparisons resample physical matches as whole units."""

import hashlib
import json
from copy import deepcopy

import pytest

from benchmarks.compare_amateur_holdout import compare_holdout, main
from benchmarks.eval_amateur_holdout import ANNOTATION_SCHEMA, PREDICTION_SCHEMA


def _example():
    annotations = {"schema": ANNOTATION_SCHEMA, "dataset_revision": "fixture-v1", "windows": []}
    baseline = {"schema": PREDICTION_SCHEMA, "dataset_revision": "fixture-v1", "windows": []}
    candidate = deepcopy(baseline)
    for match, window, frames, winner in (
        ("large", "first", 4, candidate), ("large", "second", 5, candidate),
        ("small", "third", 1, baseline),
    ):
        clock = {"window_id": window, "time_base": [1, 1000], "media_zero_pts": 0}
        predictions = [{"pts": i * 20, "xy_px": [20, 20], "source": "raw"} for i in range(frames)]
        annotations["windows"].append({
            **clock, "match_id": match, "primary": True, "split": "test", "image_size": [1280, 720],
            "ball": [{**pred, "frame": i, "status": "ok", "side": "far", "visibility_reason": "clear"}
                     for i, pred in enumerate(predictions)],
            "events": [{"type": "bounce", "pts": 20, "possible_pts": [20, 20], "side": "near"}],
            "unscored_events": [], "reviewed": {"bounce": [[0, 200]], "contact": []},
        })
        for arm in (baseline, candidate):
            arm["windows"].append({
                **clock, "ball": predictions if arm is winner else [],
                "events": [{"type": "bounce", "pts": 20}] if arm is candidate else [],
            })
    return annotations, baseline, candidate


def test_pooled_and_equal_match_delta_and_paired_interval():
    inputs = _example()
    report = compare_holdout(*inputs, resamples=512, seed=4)
    assert report["matches"] == 2
    assert report["windows"] == 3
    assert report["by_match"]["large"]["candidate"]["ball"]["raw"]["visible"] == 9
    assert report["by_match"]["small"]["baseline"]["ball"]["raw"]["recall"] == 1.0
    recall = report["ball"]["raw"]["recall"]
    assert recall["baseline"] == {"numerator": 1, "denominator": 10, "value": 0.1}
    assert recall["candidate"] == {"numerator": 9, "denominator": 10, "value": 0.9}
    assert recall["delta"] == pytest.approx(0.8)
    assert recall["interval_95"] == [-1.0, 1.0]
    assert recall["equal_match_delta"] == 0.0
    assert recall["equal_match_interval_95"] == [-1.0, 1.0]
    assert recall["resamples_used"] == 512
    assert report["ball"]["raw"]["by_side"]["far"]["recall"] == recall

    for document in inputs:
        document["windows"].reverse()
    assert compare_holdout(*inputs, resamples=512, seed=4) == report

    annotations, baseline, _ = inputs
    identical = compare_holdout(annotations, baseline, baseline, resamples=512, seed=4)
    identical_recall = identical["ball"]["raw"]["recall"]
    assert identical_recall["interval_95"] == identical_recall["equal_match_interval_95"] == [0.0, 0.0]


def test_empty_metric_and_single_match_have_no_interval():
    annotations, baseline, candidate = _example()
    for document in (annotations, baseline, candidate):
        document["windows"].pop()
    report = compare_holdout(annotations, baseline, candidate, resamples=32)
    recall = report["ball"]["raw"]["recall"]
    assert recall["delta"] == 1.0
    assert recall["interval_95"] is None
    assert recall["resamples_used"] == 0
    assert recall["equal_match_delta"] == 1.0
    assert report["ball"]["raw"]["by_side"]["near"]["recall"]["delta"] is None
    assert report["events"]["40"]["bounce"]["precision"]["delta"] is None
    assert report["events"]["80"]["bounce"]["recall"]["delta"] == 1.0


def test_requires_complete_predictions_on_the_same_revision_and_clock():
    annotations, baseline, candidate = _example()
    candidate["windows"].pop()
    with pytest.raises(ValueError, match="candidate:.*every selected window"):
        compare_holdout(annotations, baseline, candidate)


def test_cli_fingerprints_the_three_input_files(tmp_path, capsys):
    files = [tmp_path / f"{i}.json" for i in range(3)]
    for path, document in zip(files, _example(), strict=True):
        path.write_text(json.dumps(document), encoding="utf-8")
    main([*(str(path) for path in files), "--resamples", "32"])
    output = capsys.readouterr().out
    assert not any(str(path) in output for path in files)
    assert json.loads(output)["inputs_sha256"] == {
        key: hashlib.sha256(path.read_bytes()).hexdigest()
        for key, path in zip(("annotations", "baseline", "candidate"), files, strict=True)
    }


def test_match_with_no_labels_can_yield_an_undefined_draw():
    inputs = _example()
    for document in inputs:
        row = deepcopy(document["windows"][0])
        row.update(window_id="no-reviews", ball=[], events=[])
        if "match_id" in row:
            row.update(match_id="unreviewed", reviewed={"bounce": [], "contact": []})
        document["windows"].append(row)
    report = compare_holdout(*inputs, resamples=1024, seed=5)
    raw = report["ball"]["raw"]["recall"]
    assert report["matches"] == 3 and raw["paired_matches_with_denominator"] == 2
    assert 0 < raw["resamples_used"] == raw["equal_match_resamples_used"] < 1024
    assert raw["delta"] == pytest.approx(0.8)
