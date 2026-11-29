"""Tests for opencourtvision.ui.labels (initial labels, save/load, export)."""
import json
import os
import shutil
import subprocess

import pytest

from opencourtvision.labels.points import load_point_labels
from opencourtvision.ui.labels import (
    build_initial_labels,
    probe_fps,
    save_labels,
    to_event_export,
)


def make_video(path, seconds=1.0):
    ff = os.environ.get("OCV_FFMPEG") or shutil.which("ffmpeg")
    if not ff:
        pytest.skip("ffmpeg not available")
    subprocess.run([ff, "-y", "-f", "lavfi", "-i",
                    f"testsrc=duration={seconds}:size=64x64:rate=10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
                   check=True, capture_output=True)


def fake_result(n=3):
    points = []
    for i in range(n):
        points.append({"id": i + 1, "A": 30.0 + i * 10, "B": 38.0 + i * 10,
                       "hits": 5 + i, "winner": "A" if i % 2 == 0 else "B",
                       "winner_confidence": 0.9, "winner_src": "model"})
    return {"points": points, "score_timeline": [], "meta": {"teams": ["A", "B"]}}


def test_build_initial_labels_keeps_engine_winner_as_suggestion():
    match = {"video_name": "match.mp4"}
    doc = build_initial_labels(match, fake_result(), "/nonexistent-work")
    assert doc["schema"] == "ocv.point_labels.v1"
    assert doc["video"]["name"] == "match.mp4"
    assert len(doc["points"]) == 3
    seg = doc["points"][0]
    assert seg["kind"] is None and seg["winner"] is None  # no ground truth yet
    assert seg["extra"]["sugg_winner"] == "A"
    assert seg["extra"]["sugg_winner_confidence"] == 0.9
    assert seg["start"] == 30.0 and seg["end"] == 38.0


def test_build_initial_labels_prefers_segments_csv(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "segments.csv").write_text(
        "start_s,end_s,kind\n1.0,5.0,point\n6.0,9.5,point\n")
    doc = build_initial_labels({"video_name": "m.mp4"}, fake_result(), str(work))
    assert [s["start"] for s in doc["points"]] == [1.0, 6.0]
    assert [s["end"] for s in doc["points"]] == [5.0, 9.5]


def test_save_load_roundtrip_and_backup(tmp_path):
    path = str(tmp_path / "match.labels.json")
    doc = build_initial_labels({"video_name": "match.mp4"}, fake_result(), "/nonexistent")
    doc["points"][0]["kind"] = "point"
    doc["points"][0]["winner"] = "A"
    doc["points"][0]["winner_src"] = "user"
    save_labels(path, doc)
    loaded = load_point_labels(path)
    assert loaded.winners() == ["A", None, None]
    # second save keeps a backup of the first
    doc["points"][1]["kind"] = "point"
    doc["points"][1]["winner"] = "B"
    doc["points"][1]["winner_src"] = "user"
    save_labels(path, doc)
    assert os.path.isfile(str(tmp_path / "match.labels.bak.json"))
    with open(tmp_path / "match.labels.bak.json") as f:
        assert json.load(f)["points"][1]["winner"] is None


def test_save_rejects_invalid(tmp_path):
    path = str(tmp_path / "match.labels.json")
    bad = {"schema": "ocv.point_labels.v1", "video": "m.mp4",
           "points": [{"idx": 0, "start": 0.0, "end": 1.0, "kind": "point", "winner": None}]}
    with pytest.raises(ValueError):
        save_labels(path, bad)
    with pytest.raises(ValueError):
        save_labels(path, {"schema": "wrong", "points": []})


def test_to_event_export(tmp_path):
    doc = build_initial_labels({"video_name": "m.mp4"}, fake_result(), "/nonexistent")
    doc["points"][0]["kind"] = "point"
    doc["points"][0]["winner"] = "A"
    doc["points"][1]["kind"] = "non_point"
    export = to_event_export(doc, "m.mp4", fps=10.0)
    assert export["video"] == "m.mp4"
    assert export["fps"] == 10.0
    kinds = [(e["type"], e["t"]) for e in export["events"]]
    assert kinds == [("point_start", 30.0), ("point_end", 38.0)]


def test_probe_fps(tmp_path):
    video = tmp_path / "m.mp4"
    make_video(video)
    assert probe_fps(str(video)) == 10.0
