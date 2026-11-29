#!/usr/bin/env python3
"""Score serve versus non-serve from local human labels and audio-aligned stroke predictions."""

import argparse
import csv
import json
import sys
from math import isfinite
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opencourtvision.detection.strokes import STROKE_LABELS  # noqa: E402


def _by_time(rows, allowed):
    result = {}
    for row in rows:
        if not isinstance(row, dict) or "time" not in row or "label" not in row:
            raise ValueError("every row must have a time and label")
        time, label = row["time"], row["label"]
        if not isinstance(time, (str, int, float)) or isinstance(time, bool) or not isinstance(label, str):
            raise ValueError(f"invalid time/label: {row!r}")
        time = float(time)
        if not isfinite(time) or time < 0 or time in result or label not in allowed:
            raise ValueError(f"invalid or duplicate time/label: {row!r}")
        result[time] = label
    return result


def evaluate(labels, predictions):
    """Score exact audio anchors. Missing and unknown labels count as errors."""
    truth = _by_time(labels, STROKE_LABELS - {"unknown"})
    predicted = _by_time(predictions, STROKE_LABELS)
    serves = sum(label == "serve" for label in truth.values())
    non_serves = len(truth) - serves
    if not serves or not non_serves:
        raise ValueError("evaluation needs both serve and non-serve labels")

    correct_serves = correct_other = covered = 0
    for time, label in truth.items():
        prediction = predicted.get(time, "unknown")
        if prediction == "unknown":
            continue
        covered += 1
        correct_serves += prediction == label == "serve"
        correct_other += label != "serve" and prediction != "serve"

    return {
        "total": len(truth), "serves": serves, "non_serves": non_serves,
        "serve_accuracy": (correct_serves + correct_other) / len(truth),
        "coverage": covered / len(truth),
        "serve_recall": correct_serves / serves,
        "non_serve_recall": correct_other / non_serves,
        "unmatched_predictions": len(predicted.keys() - truth.keys()),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path, help="local human-labelled time,label CSV")
    parser.add_argument("predictions", type=Path, help="audio-aligned hits.json")
    args = parser.parse_args(argv)
    with args.labels.open(encoding="utf-8", newline="") as source:
        print(json.dumps(evaluate(csv.DictReader(source), json.loads(args.predictions.read_text(encoding="utf-8"))), indent=2))


if __name__ == "__main__":
    main()
