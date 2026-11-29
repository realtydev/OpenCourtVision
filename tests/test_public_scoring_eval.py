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


@pytest.mark.parametrize(("preset", "options"), [
    ("golden_point", {}),
    ("advantage", {"tiebreak": "super_tiebreak"}),
    ("no_ad_match_tb", {"deuce_rule": "advantage", "tiebreak": "none"}),
])
def test_blind_video_uses_the_verified_scoring_format(labels, tmp_path, monkeypatch, preset, options):
    from benchmarks.eval_public_scoring import analyze_local_video
    from opencourtvision.app import analyze as app

    labels.match.update(preset=preset, format=options)
    video = tmp_path / "invented.mp4"
    video.touch()
    formats = []

    def capture_pipeline(args):
        assert args.final is None
        formats.append(getattr(args, "scoring_format", args.callout_format))
        return {"mode": "match"}

    monkeypatch.setattr(app, "pipeline_run", capture_pipeline)
    monkeypatch.setattr(app.quality, "analyse", lambda _: {})
    _, report = analyze_local_video(video, labels)

    assert report["engine_mode"] == "match"
    selected, = formats
    assert selected == labels.fmt


def test_running_score_withholds_after_unresolved_non_point(labels):
    segments = labels.segments
    segments.insert(1, LabeledSegment(3, 6, 7, kind="non_point"))
    result = evaluate_predictions(labels, [
        {"idx": 2, "winner": "A"},
        {"idx": 4, "winner": "A"},
    ])
    assert result["winner_accuracy"] == 1.0
    assert result["score_after_point"] == {
        "eligible_points": 48,
        "compared_points": 1,
        "correct_points": 1,
        "accuracy": 1.0,
        "coverage": pytest.approx(1 / 48),
        "withheld_from_segment": 3,
        "withheld_reason": "unresolved_decision",
    }


def test_running_score_detects_wrong_intermediate_score_with_same_final(labels):
    # Both scenarios finish 6-1 6-0. The first two games happen in reverse order.
    for segment in labels.segments[:4]:
        segment.winner = "B"
    for segment in labels.segments[48:]:
        segment.kind, segment.winner = "point", "A"
    choices = ["A"] * 4 + ["B"] * 4 + ["A"] * 44
    result = evaluate_predictions(labels, _rows(labels, choices))
    assert result["replay"]["final_score_agrees"] is True
    score = result["score_after_point"]
    assert score["eligible_points"] == score["compared_points"] == 52
    assert score["correct_points"] == 45
    assert score["accuracy"] == pytest.approx(45 / 52)
    assert score["withheld_reason"] is None


def test_running_score_compares_completed_set_tallies(labels):
    for segment in labels.segments[:4]:
        segment.winner = "B"
    for segment in labels.segments[48:]:
        segment.kind, segment.winner = "point", "A"
    result = evaluate_predictions(labels, _rows(labels, ["skip"] * 4 + ["A"] * 48))
    assert result["replay"]["final_score"] == "6-0 6-0"
    assert result["score_after_point"]["coverage"] == 1.0
    # Both enter the second set together, with the same sets-won count. The
    # first completed set differs, so those second-set snapshots still disagree.
    assert result["score_after_point"]["correct_points"] == 0


def test_blind_video_preserves_classified_first_serve_faults(labels, tmp_path, monkeypatch):
    from pathlib import Path

    from benchmarks.eval_public_scoring import analyze_local_video
    from opencourtvision.app import analyze as app

    labels.segments.insert(1, LabeledSegment(3, 6, 7, kind="non_point"))
    video = tmp_path / "invented.mp4"
    video.touch()

    def pipeline_export(args):
        assert args.mode == "match" and args.final is None
        Path(args.work, "segments.csv").write_text(
            "idx,start_s,end_s,first_hit_s,hits,winner,winner_confidence,serve_outcome,serve_outcome_confidence\n"
            "1,4,6,5,1,A,0.9,ace,0.9\n"
            "2,6,7,6.2,1,,0.0,fault,0.7\n"
            "3,8,10,9,1,A,0.8,double_fault,0.8\n"
            "4,12,14,13,1,,0.0,abstain,0.0\n",
            encoding="utf-8",
        )
        return {"mode": "match"}

    monkeypatch.setattr(app, "pipeline_run", pipeline_export)
    monkeypatch.setattr(app.quality, "analyse", lambda _: {})
    rows, diagnostics = analyze_local_video(video, labels)

    assert rows == [
        {"idx": 2, "winner": "A"}, {"idx": 3, "winner": "skip"},
        {"idx": 4, "winner": "A"}, {"idx": 6, "winner": None},
    ]
    report = evaluate_predictions(labels, rows)
    assert diagnostics["matched_segments"] == 4
    assert report["non_points_correctly_skipped"] == 1
    assert report["decided_winners"] == 2
    running = report["score_after_point"]
    assert running["compared_points"] == running["correct_points"] == 2
    assert running["withheld_from_segment"] == 6
