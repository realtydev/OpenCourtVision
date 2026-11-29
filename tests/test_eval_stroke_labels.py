"""Serve evaluation counts abstentions and missing predictions as errors."""

import json

import pytest

from benchmarks.eval_stroke_labels import main


def test_benchmark_reports_binary_accuracy_and_coverage(tmp_path, capsys):
    labels = tmp_path / "labels.csv"
    labels.write_text("time,label\n1,serve\n2,serve\n3,forehand\n4,overhead\n5,volley\n")
    hits = tmp_path / "hits.json"
    hits.write_text(json.dumps([
        {"time": 1.0, "label": "serve"},
        {"time": 2.0, "label": "unknown"},
        {"time": 3.0, "label": "backhand"},
        {"time": 4.0, "label": "serve"},
        {"time": 6.0, "label": "overhead"},
    ]))

    main([str(labels), str(hits)])

    result = json.loads(capsys.readouterr().out)
    assert result["total"] == 5
    assert result["serve_accuracy"] == pytest.approx(2 / 5)
    assert result["coverage"] == pytest.approx(3 / 5)
    assert result["serve_recall"] == pytest.approx(1 / 2)
    assert result["non_serve_recall"] == pytest.approx(1 / 3)
    assert result["unmatched_predictions"] == 1
