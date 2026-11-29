"""Exercise public score evaluation with invented tennis labels and no media."""

import json
import sys
from types import ModuleType

import pytest

from benchmarks.eval_public_scoring import evaluate_predictions, main
from opencourtvision.labels.points import LabeledSegment, PointLabels


@pytest.fixture
def labels():
    # Two straight sets, followed by four explicitly marked non-points.
    segments = [
        LabeledSegment(i * 2, i * 4, i * 4 + 2, kind="point" if i <= 48 else "non_point",
                       winner="A" if i <= 48 else None)
        for i in range(1, 53)
    ]
    return PointLabels({}, {"sport": "tennis", "preset": "advantage", "first_server": "B"}, segments, {}, {})


def _rows(labels, choices):
    return [{"idx": segment.idx, "winner": winner} for segment, winner in zip(labels.segments, choices, strict=True)]


def test_abstentions_and_explicit_non_points_do_not_dilute_winner_accuracy(labels):
    result = evaluate_predictions(labels, [
        {"idx": 2, "winner": "A"}, {"idx": 4, "winner": "B"}, {"idx": 6, "winner": "skip"},
        {"idx": 8, "winner": None}, {"idx": 10}, {"idx": 98, "winner": "A"}, {"idx": 100, "winner": "skip"},
    ])
    assert result["eligible_points"] == 48
    assert result["decided_winners"] == 2 and result["correct_winners"] == 1
    assert result["winner_accuracy"] == 0.5
    assert result["winner_coverage"] == pytest.approx(2 / 48)
    assert result["skipped_points"] == 1
    assert result["non_points_marked_as_points"] == result["non_points_correctly_skipped"] == 1
    assert 6 not in result["abstained_indices"] and {8, 10, 12} <= set(result["abstained_indices"])
    assert result["abstentions"] == 47
    assert result["replay"]["status"] == "insufficient_decisions"
    assert result["replay"]["legal"] is None
    assert result["replay"]["final_score_agrees"] is None


@pytest.mark.parametrize(("choices", "score", "agrees"), [
    (["A"] * 48 + ["skip"] * 4, "6-0 6-0", True),
    (["B"] * 4 + ["A"] * 48, "6-1 6-0", False),
])
def test_final_score_agreement_compares_ordered_set_scores(labels, choices, score, agrees):
    result = evaluate_predictions(labels, _rows(labels, choices))
    assert result["replay"] == {
        "legal": True,
        "status": "complete",
        "extra_played_indices": [],
        "final_score": score,
        "final_score_agrees": agrees,
    }


def test_replay_distinguishes_incomplete_score_from_illegal_extra_points(labels):
    incomplete = _rows(labels, ["A"] * 47 + ["skip"] * 5)
    incomplete_report = evaluate_predictions(labels, incomplete)["replay"]
    assert incomplete_report["status"] == "incomplete_match"
    assert incomplete_report["legal"] is True
    assert incomplete_report["final_score_agrees"] is None

    illegal = _rows(labels, ["A"] * 49 + ["skip"] * 3)
    illegal_report = evaluate_predictions(labels, illegal)["replay"]
    assert illegal_report["status"] == "points_after_match_end"
    assert illegal_report["legal"] is False
    assert illegal_report["extra_played_indices"] == [98]
    assert illegal_report["final_score_agrees"] is None


@pytest.mark.parametrize(("predictions", "error"), [
    ({"idx": 2, "winner": "A"}, "JSON list"),
    ([{"idx": True}], "integer idx"),
    ([{"idx": 2, "winer": "A"}], "optional winner"),
    ([{"idx": 999, "winner": None}], "unknown prediction idx"),
    ([{"idx": 2}, {"idx": 2, "winner": "skip"}], "duplicate prediction idx"),
    ([{"idx": 2, "winner": "?"}], "winner must be A, B, skip, or null"),
])
def test_prediction_validation(labels, predictions, error):
    with pytest.raises(ValueError, match=error):
        evaluate_predictions(labels, predictions)


def test_cli_verifies_offline_and_accepts_predictions_for_one_selected_video(labels, tmp_path, monkeypatch, capsys):
    def load_manifest(path):
        assert path == tmp_path / "manifest.json"
        return {"invented-one": labels, "invented-two": labels}

    loader = ModuleType("opencourtvision.labels.public_scoring")
    loader.load_public_matches = load_manifest
    monkeypatch.setitem(sys.modules, loader.__name__, loader)
    manifest = str(tmp_path / "manifest.json")

    main([manifest])
    report = json.loads(capsys.readouterr().out)
    assert set(report["videos"]) == {"invented-one", "invented-two"}
    assert report["videos"]["invented-one"] == {
        "labels_verified": True, "segments": 52, "labeled_points": 48, "labeled_non_points": 4, "reference_final_score": "6-0 6-0",
    }

    predictions = tmp_path / "predictions.json"
    predictions.write_text(json.dumps(_rows(labels, labels.winners())), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main([manifest, "--predictions", str(predictions)])
    assert exc.value.code == 2
    assert "requires --video-id" in capsys.readouterr().err
    main([manifest, "--video-id", "invented-two", "--predictions", str(predictions)])
    report = json.loads(capsys.readouterr().out)
    assert set(report["videos"]) == {"invented-two"}
    assert report["videos"]["invented-two"]["evaluation"]["replay"]["final_score_agrees"]
