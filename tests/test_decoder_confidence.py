"""Score the existing decoder on held-out, invented winner labels."""

import json

import pytest

from benchmarks import eval_point_labels
from benchmarks.decoder_confidence import DecoderCase, case_from_labels, evaluate, reliability, synthetic_cases
from opencourtvision.labels.points import parse_point_labels
from opencourtvision.scoring.decoder import Anchor, decode
from opencourtvision.scoring.formats import get_format
from opencourtvision.scoring.rules import PointEvidence

TENNIS = get_format("tennis", "advantage")


def test_reliability_uses_weighted_equal_width_bins_and_handles_empty_input():
    report = reliability([(0.0, False), (0.2, True), (0.6, True), (1.0, False)], 5)
    assert report["ece"] == pytest.approx(0.55)
    assert [row["count"] for row in report["bins"]] == [2, 0, 1, 0, 1]
    assert report["bins"][0]["mean_confidence"] == pytest.approx(0.1)
    assert report["bins"][0]["observed_fraction"] == 0.5
    assert report["bins"][1]["observed_fraction"] is None
    assert reliability([], 5)["ece"] is None


def test_map_winner_can_have_less_probability_than_its_marginal_competitor():
    evidence = [PointEvidence(p_a=p) for p in (0.55, 0.54, 0.53)]
    constraints = dict(first_server="A", ends0=0, anchors={3: Anchor(t=0, pts=(1, 2))})
    result = decode(evidence, TENNIS, **constraints)
    assert result.winners == ["A", "B", "B"]
    assert result.confidence[0] == pytest.approx(result.p_a[0])
    assert result.confidence[0] < 0.5

    report = evaluate([DecoderCase(TENNIS, evidence, ["A", "B", "B"], constraints)], threshold=0.5)
    assert report["map_winner"]["lower_than_marginal_max"] == 1
    assert report["map_winner"]["winner_accuracy"] == 1.0
    assert report["map_winner"]["bins"][1]["mean_confidence"] == pytest.approx(result.p_a[0])
    assert report["selective"]["coverage"] == pytest.approx(2 / 3)
    assert report["selective"]["low_confidence"] == 1


def test_skip_and_low_confidence_are_distinct_and_locks_do_not_score():
    evidence = [
        PointEvidence(p_a=0.9, p_point=0.2),  # MAP skip on a labelled point
        PointEvidence(p_a=0.99, confirmed="B"),
        PointEvidence(p_a=0.1, p_point=0.6),   # joint P(B)=0.54, conditional P(B | point)=0.9
        PointEvidence(p_a=0.8),
        PointEvidence(p_point=0.05),
    ]
    report = evaluate([DecoderCase(TENNIS, evidence, ["A", "B", "B", None, "skip"])], threshold=0.6)

    assert report["scored_points"] == 2
    assert report["excluded"] == {"confirmed_points": 1, "unlabelled": 1, "non_points": 1}
    assert report["map_winner"]["winner_accuracy"] == 1.0
    assert report["map_winner"]["correct_over_eligible"] == 0.5
    assert report["map_winner"]["coverage"] == 0.5
    assert report["map_winner"]["count"] == 1
    assert report["map_winner"]["ece"] == pytest.approx(0.46)
    assert report["selective"] == dict(threshold=0.6, predicted=0, map_skip=1, low_confidence=1,
                                        coverage=0.0, abstain_rate=1.0, accuracy=None)
    assert evidence[1].confirmed == "B"


def test_optional_point_labels_use_independent_scores_without_truth_locks(tmp_path, monkeypatch, capsys):
    raw_labels = {
        "schema": "ocv.point_labels.v1",
        "match": {"first_server": "A"},
        "points": [{"idx": 9, "start": 0.0, "end": 1.0, "kind": "point", "winner": "A"}],
    }
    rows = [{"idx": 9, "p_a": 0.1}]
    labels = parse_point_labels(raw_labels)
    case = case_from_labels(labels, rows)
    assert labels.to_evidence()[0].confirmed == "A"
    assert case.evidence[0].confirmed is None
    with pytest.raises(ValueError, match="idx"):
        case_from_labels(labels, [{"idx": 3, "p_a": 0.1}])
    duplicate = dict(raw_labels, points=[*raw_labels["points"], {**raw_labels["points"][0], "start": 1.0, "end": 2.0}])
    with pytest.raises(ValueError, match="duplicate evidence idx"):
        case_from_labels(parse_point_labels(duplicate), rows * 2)

    labels_file, evidence_file = tmp_path / "labels.json", tmp_path / "evidence.json"
    labels_file.write_text(json.dumps(raw_labels))
    evidence_file.write_text(json.dumps(rows))
    monkeypatch.setattr("sys.argv", ["eval_point_labels.py", "--decoder-confidence", str(labels_file), "--evidence", str(evidence_file)])
    eval_point_labels.main()
    report = json.loads(capsys.readouterr().out)
    assert report["dataset"] == "point_labels_with_external_evidence"
    assert report["scored_points"] == 1 and report["map_winner"]["winner_accuracy"] == 0.0
    assert report["map_winner"]["ece"] == pytest.approx(0.9)


def test_synthetic_fixture_reports_before_and_after_thresholding():
    report = evaluate(synthetic_cases())
    assert report["cases"] == 8
    assert report["scored_points"] == report["input_p_a"]["count"] == 88
    selective = report["selective"]
    assert selective["predicted"] + selective["map_skip"] + selective["low_confidence"] == report["scored_points"]
    assert 0 < selective["coverage"] < 1
