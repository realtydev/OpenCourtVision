import json

import numpy as np
import pytest

from opencourtvision.cli import bench_ball, label_ball
from opencourtvision.detection import audio
from opencourtvision.reel import ball


@pytest.fixture
def benchmark(tmp_path, monkeypatch):
    frames = np.zeros((12, 20, 20, 3), dtype=np.uint8)
    positions = np.full((12, 2), np.nan)
    positions[:2] = [(1, 1), (8, 8)]
    monkeypatch.setattr(ball, "decode", lambda *args: iter(frames))
    monkeypatch.setattr(audio, "load_audio", lambda *args: (0, None))
    monkeypatch.setattr(audio, "loudness", lambda *args: (None, None, None))
    monkeypatch.setattr(audio, "detect_hits", lambda *args: ([], None))
    monkeypatch.setattr(bench_ball, "_variant_runs", lambda *args: {"engine_hsv": (positions, 1.0, {})})
    labels = tmp_path / "review.csv"
    label_ball.write(labels, [
        dict(clip=0, frame=0, t=0, visibility=0, status="ok"),
        dict(clip=0, frame=1, t=0.1, x=8, y=8, visibility=1, status="ok"),
        dict(clip=0, frame=2, t=0.2, x=8, y=8, visibility=1, status="pred"),
        dict(clip=1, frame=1, t=2.1, x=8, y=8, visibility=1, status="ok"),
    ])
    directory = tmp_path / "external"
    directory.mkdir()
    (directory / "clip_0.csv").write_text("t,x,y\n0,1,1\n0.1,8,8\n")
    out = tmp_path / "report"
    args = ["--video", "fixture.mp4", "--segments", "0", "1.2", "2", "3.2", "--variants", "engine_hsv",
            "--baseline", f"external={directory}", "--out", str(out), "--size", "20x20", "--fps", "10",
            "--overlays", "0,0,5,5", "--labels", str(labels), "--strict-labels"]
    return args, directory, out


def test_strict_benchmark_scores_same_frames_and_mask(benchmark):
    args, directory, out = benchmark
    (directory / "clip_1.csv").write_text("t,x,y\n2,1,1\n2.1,8,8\n")
    (directory / "timing.json").write_text('{"0": 0.25}')
    assert bench_ball.main(args) == 0
    summary = json.loads((out / "bench.json").read_text())["summary"]
    expected = {"tp": 2, "fp": 0, "fn": 0, "precision": 1.0, "recall": 1.0, "f1": 1.0, "clips": [0, 1], "frames": 3}
    assert summary["external"]["labels"] == summary["engine_hsv"]["labels"] == expected
    assert summary["external"]["fps"] is None
    assert summary["engine_hsv"]["fps"] == 12
    assert "Reviewed ball positions" in (out / "bench.md").read_text()


def test_missing_baseline_fails_and_empty_track_counts_as_miss(benchmark, capsys):
    args, directory, out = benchmark
    with pytest.raises(SystemExit) as exc:
        bench_ball.main(args)
    assert exc.value.code == 2
    assert "missing baseline 'external' for clip 1" in capsys.readouterr().err
    (directory / "clip_1.csv").write_text("t,x,y\n")
    assert bench_ball.main(args) == 0
    summary = json.loads((out / "bench.json").read_text())["summary"]
    assert summary["external"]["labels"]["fn"] == 1
    assert summary["external"]["labels"]["frames"] == 3


def test_strict_benchmark_requires_in_range_reviewed_labels(benchmark, capsys):
    args, directory, _ = benchmark
    (directory / "clip_1.csv").write_text("t,x,y\n")
    labels = label_ball.read(args[args.index("--labels") + 1])
    labels[-1]["t"] = "10"
    label_ball.write(args[args.index("--labels") + 1], labels)
    with pytest.raises(SystemExit) as exc:
        bench_ball.main(args)
    assert exc.value.code == 2
    assert "clip 1 requires reviewed labels" in capsys.readouterr().err


def test_strict_benchmark_rejects_misaligned_external_track(benchmark, capsys):
    args, directory, _ = benchmark
    (directory / "clip_1.csv").write_text("t,x,y\n0.1,8,8\n")
    with pytest.raises(SystemExit) as exc:
        bench_ball.main(args)
    assert exc.value.code == 2
    assert "clip_1.csv: line 2: invalid or duplicate track sample" in capsys.readouterr().err


def test_import_tracknet_keeps_frame_numbers_and_events(tmp_path):
    source = tmp_path / "Label.csv"
    source.write_text("file name,visibility,x-coordinate,y-coordinate,status\n"
                      "0000.jpg,0,,,0\n0003.jpg,2,100,120,1\n0004.jpg,3,102,124,2\n")
    out = tmp_path / "tracknet.csv"
    events = tmp_path / "events.json"
    args = ["import-tracknet", "--input", str(source), "--out", str(out), "--events-out", str(events),
            "--start", "3", "--clip", "7", "--size", "640x360"]
    assert label_ball.main(args) == 0
    assert label_ball.ground_truth(label_ball.read(out)) == {("7", 3.0): None, ("7", 3.1): (50.0, 60.0)}
    recorded = json.loads(events.read_text())["events"]
    assert [(e["type"], e["t"]) for e in recorded] == [("contact", 3.1), ("bounce", 3.1333)]
    assert recorded[1]["attrs"]["visibility_class"] == 3
    assert label_ball.main([*args, "--include-occluded"]) == 0
    assert label_ball.ground_truth(label_ball.read(out))[("7", 3.1333)] == (51.0, 62.0)


def test_import_tracknet_rejects_bad_coordinates(tmp_path):
    source = tmp_path / "Label.csv"
    source.write_text("Frame Name,Visibility Class,X,Y,Trajectory Pattern\n0000.jpg,1,nan,120,0\n")
    out = tmp_path / "tracknet.csv"
    with pytest.raises(SystemExit, match="line 2"):
        label_ball.main(["import-tracknet", "--input", str(source), "--out", str(out)])
    assert not out.exists()
