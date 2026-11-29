"""Exercise the exact source clock with generated holdout annotations."""

import csv
import json
from pathlib import Path

import pytest

from opencourtvision.cli.label_ball import COLS, reviewed_labels
from opencourtvision.eval.events import load_events
from opencourtvision.labels.export_amateur_holdout import _ball_csv_rows, export_annotations, main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "amateur_tennis_holdout"


@pytest.fixture
def documents():
    manifest, decoded = (json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
                         for name in ("manifest.synthetic.json", "decoded.synthetic.json"))
    with (EXAMPLES / "ball.synthetic.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return manifest, decoded, rows


def test_export_joins_exact_frames_and_keeps_native_event_times(documents, tmp_path):
    manifest, decoded, rows = documents
    exported = export_annotations(manifest, reversed(rows), decoded_index=decoded)
    first, second = (next(window for window in exported["windows"] if window["window_id"] == f"development-main-{i}")
                     for i in (1, 2))
    assert [(row["frame"], row["pts"], row["t"]) for row in first["ball"]] == [(0, 1004, 0.004), (1, 1037, 0.037)]
    assert first["ball"][1]["xy_px"] == (64.5, 81.25)
    assert [row["frame"] for row in second["ball"]] == [2, 3]
    assert all(row["xy_px"] is None for row in second["ball"])
    assert [row["visibility_reason"] for row in second["ball"]] == ["occluded", "out_of_frame"]
    assert first["events"] == [{
        "event_id": "development-main-contact", "type": "contact", "t": 0.038, "pts": 1038,
        "possible_pts": [1037, 1042], "side": "near", "status": "ok", "phase": "service",
        "player_slot": "A", "point_id": "synthetic-point-1", "evidence": "both",
    }]
    bounce = second["events"][0]
    assert (bounce["type"], bounce["pts"], bounce["t"], bounce["court_xy_m"]) == ("bounce", 1094, 0.094, [3.5, 19.2])
    assert second["unscored_events"][0]["t"] is None
    assert second["unscored_events"][0]["possible_pts"] == [1110, 1168]
    assert first["reviewed"]["bounce"] == [[1004, 1090]]
    path = tmp_path / "event.json"
    path.write_text(json.dumps(first), encoding="utf-8")
    assert [(e.type, e.t) for e in load_events(path)] == [("contact", 0.038)]


@pytest.mark.parametrize(("field", "value", "error"), [
    ("pts", "1005", "exact scoring exposure"),
    ("frame", "1", "exact scoring exposure"),
    ("clip", "development-main-2", "exact scoring exposure"),
    ("frame", "0.0", "frame must be an integer"),
    ("t", "0.037", "seconds disagree"),
    ("x", "1280", "outside source image"),
    ("visibility_reason", "occluded", "conflicts with visibility"),
    ("status", "verified", "invalid review status"),
])
def test_rejects_mismatched_or_invalid_ball_labels(documents, field, value, error):
    manifest, decoded, rows = documents
    rows[0][field] = value
    with pytest.raises(ValueError, match=error):
        export_annotations(manifest, rows, decoded_index=decoded)


def test_rejects_duplicate_frame_even_if_one_row_was_unchecked(documents):
    manifest, decoded, rows = documents
    rows.append(dict(rows[0], status="pred"))
    with pytest.raises(ValueError, match="duplicate exposure"):
        export_annotations(manifest, rows, decoded_index=decoded)


def test_requires_matching_decoded_index(documents):
    manifest, decoded, rows = documents
    with pytest.raises(ValueError, match="requires a decoded frame index"):
        export_annotations(manifest, rows, decoded_index=None)
    decoded["views"][0]["pts"][1] += 1
    with pytest.raises(ValueError, match="differs from decoded context"):
        export_annotations(manifest, rows, decoded_index=decoded)


def test_ball_csv_round_trips_through_215_parser(capsys):
    main([str(EXAMPLES / "manifest.synthetic.json"), "--decoded-index", str(EXAMPLES / "decoded.synthetic.json"),
          "--ball-csv", str(EXAMPLES / "ball.synthetic.csv"), "--format", "ball-csv"])
    reader = csv.DictReader(capsys.readouterr().out.splitlines())
    assert reader.fieldnames == COLS
    rows = list(reader)
    assert [row["frame"] for row in rows] == ["0", "1", "0", "1"]
    labels = reviewed_labels(rows)
    assert {key: label.reason for key, label in labels.items()} == {
        ("development-main-1", 0.004): "clear", ("development-main-1", 0.037): "hard_to_see",
        ("development-main-2", 0.09): "occluded", ("development-main-2", 0.11): "out_of_frame",
    }


def test_legacy_csv_detects_rounded_time_collision():
    row = {"frame": 0, "t": 0.10001, "xy_px": None, "status": "ok", "visibility_reason": "occluded"}
    export = {"windows": [{"window_id": "synthetic-window", "first_frame": 0, "ball": [row, dict(row, frame=1, t=0.10002)]}]}
    with pytest.raises(ValueError, match="legacy four-decimal time key"):
        _ball_csv_rows(export)


def test_validates_optional_calibrated_bounce_and_contact_fields(documents):
    manifest, decoded, rows = documents
    windows = manifest["matches"][0]["views"][0]["windows"]
    windows[0]["events"][0]["player_slot"] = "player-name"
    with pytest.raises(ValueError, match="anonymous player slot"):
        export_annotations(manifest, rows, decoded_index=decoded)
    windows[0]["events"][0]["player_slot"] = "A"
    del windows[1]["events"][0]["calibration_id"]
    with pytest.raises(ValueError, match="calibration_id"):
        export_annotations(manifest, rows, decoded_index=decoded)



def test_json_cli_retains_exact_integer_clock_and_empty_windows(capsys):
    main([str(EXAMPLES / "manifest.synthetic.json"), "--decoded-index", str(EXAMPLES / "decoded.synthetic.json"),
          "--ball-csv", str(EXAMPLES / "ball.synthetic.csv")])
    export = json.loads(capsys.readouterr().out)
    assert export["schema"] == "ocv.amateur_tennis_holdout_annotations.v1"
    by_id = {row["window_id"]: row for row in export["windows"]}
    assert by_id["development-main-2"]["time_base"] == [1, 1000]
    assert by_id["development-main-2"]["ball"][0]["pts"] == 1090
    assert by_id["test-main-1"]["ball"] == []
