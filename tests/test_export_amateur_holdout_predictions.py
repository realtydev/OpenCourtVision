"""Exercise native tracker exports against the actual holdout scorer."""

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from benchmarks.eval_amateur_holdout import score_holdout
from benchmarks.export_amateur_holdout_predictions import export_predictions, main
from opencourtvision.labels.export_amateur_holdout import export_annotations

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "amateur_tennis_holdout"


@pytest.fixture
def documents():
    return [json.loads((EXAMPLES / name).read_text()) for name in
            ("manifest.synthetic.json", "decoded.synthetic.json", "tracks.synthetic.json")]


def test_export_round_trips_to_the_scorer(documents):
    manifest, decoded, tracks = documents
    result = export_predictions(*documents, split="development")
    first, second = result["windows"]
    assert [(row["pts"], row["source"]) for row in first["ball"]] == [(1004, "raw"), (1004, "inlier"), (1037, "filled")]
    assert first["events"] == [{"type": "contact", "pts": 1038}]
    assert second["events"] == [{"type": "bounce", "pts": 1094}, {"type": "contact", "pts": 1097}]
    assert [(row["pts"], row["source"]) for row in second["ball"]] == [(1110, "raw")]
    with (EXAMPLES / "ball.synthetic.csv").open(newline="", encoding="utf-8") as handle:
        labels = export_annotations(manifest, csv.DictReader(handle), decoded_index=decoded)
    report = score_holdout(labels, result, split="development")["summary"]
    assert all(report["ball"][source]["matched"] == 1 for source in ("raw", "inlier", "filled"))
    assert report["events"]["40"]["bounce"]["tp"] == report["events"]["40"]["contact"]["tp"] == 1
    assert report["events"]["40"]["contact"]["fp"] == 1
    assert tracks["windows"][0]["raw_pos"][1] is None


def test_fractional_frame_and_source_seconds_round_to_the_same_absolute_tick(documents):
    tracks = documents[-1]["windows"][0]
    tracks["events"] = [
        {"kind": "hit", "k": 0.5},  # 1020.5 ticks
        {"type": "contact", "t": 0.0205},
        {"type": "bounce", "pts": 1021},
    ]
    result = export_predictions(*documents, split="development")
    assert result["windows"][0]["events"] == [
        {"type": "contact", "pts": 1020}, {"type": "contact", "pts": 1020}, {"type": "bounce", "pts": 1021},
    ]


def test_native_numpy_missing_positions_do_not_become_detections(documents):
    row = documents[-1]["windows"][0]
    row["raw_pos"] = np.asarray([[60, 80], [np.nan, np.nan], [90, 30], [np.nan, np.nan]])
    row["pos"] = np.asarray([[np.nan, np.nan], [64.5, 81.25], [90, 30], [np.nan, np.nan]])
    row["conf"] = np.asarray([1.0, 0.6, 1.0, 0.0])
    result = export_predictions(*documents, split="development")
    assert [(item["pts"], item["source"]) for item in result["windows"][0]["ball"]] == [(1004, "raw"), (1037, "filled")]


@pytest.mark.parametrize(("field", "value", "error"), [
    ("pts", [1004, 1038, 1090, 1110], "match every native context exposure"),
    ("pts", [1004, 1037, 1090], "match every native context exposure"),
    ("time_base", [1, 90000], "match every native context exposure"),
    ("media_zero_pts", 999, "match every native context exposure"),
    ("sha256", "0" * 64, "asset checksum"),
    ("times_s", [0.004, 0.038, 0.09, 0.11], "seconds differ"),
    ("raw_pos", [], "one row per context exposure"),
    ("raw_pos", [[0, None], None, None, None], "finite source pixels"),
    ("conf", [0, 0.6, 1, 0], "no position at 0"),
    ("events", [{"kind": "hit", "pts": 1040, "k": 1}], "exactly one"),
])
def test_rejects_mismatched_clock_asset_or_tracker_rows(documents, field, value, error):
    documents[-1]["windows"][0][field] = value
    with pytest.raises(ValueError, match=error):
        export_predictions(*documents, split="development")


def test_requires_every_selected_window_and_decoded_index(documents):
    manifest, _, tracks = documents
    with pytest.raises(ValueError, match="requires a decoded frame index"):
        export_predictions(manifest, None, tracks, split="development")
    tracks["windows"].pop()
    with pytest.raises(ValueError, match="every selected window"):
        export_predictions(*documents, split="development")


def test_export_cli(capsys):
    main([str(EXAMPLES / "manifest.synthetic.json"), str(EXAMPLES / "tracks.synthetic.json"),
          "--decoded-index", str(EXAMPLES / "decoded.synthetic.json"), "--split", "development"])
    assert json.loads(capsys.readouterr().out)["windows"][0]["events"] == [{"type": "contact", "pts": 1038}]
