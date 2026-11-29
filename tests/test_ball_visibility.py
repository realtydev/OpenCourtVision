"""Exercise checked visibility categories through scoring and CSV round trips."""

import numpy as np
import pytest

from opencourtvision.cli import label_ball
from opencourtvision.cli.bench_ball import visibility_metrics


def row(frame, visibility, reason="", x="", y="", status="ok"):
    return dict(clip="0", frame=frame, t=str(frame / 30), x=x, y=y, visibility=visibility,
                visibility_reason=reason, status=status)


def test_checked_visibility_round_trips_and_preserves_legacy_ground_truth(tmp_path):
    legacy = tmp_path / "legacy.csv"
    legacy.write_text(
        "clip,frame,t,x,y,visibility,status\n0,0,0,12,14,1,ok\n0,1,0.0333,,,0,ok\n", encoding="utf-8",
    )
    assert label_ball.main(["check", "--labels", str(legacy)]) == 0
    assert {label.reason for label in label_ball.reviewed_labels(label_ball.read(legacy)).values()} == {
        "visible_unspecified", "not_visible_unspecified",
    }
    file = tmp_path / "reviewed.csv"
    rows = [
        row(0, "1", "clear", "12", "14"),
        row(1, "1", "hard_to_see", "11", "13"),
        row(2, "0", "occluded"),
        row(3, "0", "out_of_frame"),
        row(4, "1", "clear", "11", "13", status="pred"),
    ]
    label_ball.write(file, rows)
    checked = label_ball.read(file)
    assert len(label_ball.reviewed_labels(checked)) == 4
    assert label_ball.ground_truth(checked) == {
        ("0", 0.): (12., 14.), ("0", .0333): (11., 13.), ("0", .0667): None, ("0", .1): None,
    }
    assert [r["visibility_reason"] for r in checked] == [r["visibility_reason"] for r in rows]


@pytest.mark.parametrize("invalid", [
    row(0, "1", "out_of_frame", "12", "14"),
    row(0, "0", "hard_to_see"),
    row(0, "1", "hard_to_see", "NaN", "14"),
    row(0, "1", "clear"),
    row(0, "0", "made_up"),
])
def test_malformed_checked_visibility_is_rejected(invalid):
    with pytest.raises(ValueError, match="visibility|coordinates"):
        label_ball.reviewed_labels([invalid])


def test_masks_and_hard_frames_have_distinct_denominators():
    rows = [row(0, "1", "clear", "12", "14"), row(1, "1", "hard_to_see", "16", "22"),
            row(2, "0", "occluded"), row(3, "0", "out_of_frame"),
            row(4, "0", "out_of_frame"), row(5, "0", "out_of_frame")]
    labels = dict(enumerate(label_ball.reviewed_labels(rows).values()))
    positions = np.array([[12, 14], [5, 5], [5, 5], [np.nan, np.nan], [21, 13]], dtype=float)

    result = visibility_metrics(positions, labels, tol_px=4)
    assert (result["tp"], result["fp"], result["fn"]) == (1, 3, 1)
    assert result["by_visibility"]["clear"]["localization_recall"] == 1
    assert result["by_visibility"]["hard_to_see"]["localization_recall"] == 0
    assert result["by_visibility"]["occluded"] == {
        "checked_frames": 1, "predictions": 1, "prediction_rate": 1, "localization_recall": None,
    }
    assert result["by_visibility"]["out_of_frame"] == {
        "checked_frames": 2, "predictions": 1, "prediction_rate": .5, "localization_recall": None,
    }


def test_benchmark_cli_reports_reviewed_visibility(tmp_path, monkeypatch):
    import json

    from opencourtvision.cli import bench_ball
    from opencourtvision.detection import audio
    from opencourtvision.reel import ball

    clip = tmp_path / "labels.csv"
    output = tmp_path / "report"
    label_ball.write(clip, [row(0, "1", "hard_to_see", "12", "14"),
                            row(1, "0", "out_of_frame"), row(2, "0", "occluded", status="pred")])
    monkeypatch.setattr(audio, "load_audio", lambda _: (16000, np.zeros(16000)))
    monkeypatch.setattr(ball, "decode", lambda *args: iter(np.zeros((10, 32, 48, 3), dtype=np.uint8)))
    positions = np.full((10, 2), np.nan)
    positions[0] = (12., 14.)
    monkeypatch.setattr(bench_ball, "_variant_runs", lambda *args: {"fixture": (positions, .01, {})})

    assert bench_ball.main([
        "--video", "generated.mp4", "--segments", "0", "1", "--size", "48x32",
        "--overlays", "none", "--variants", "fixture", "--labels", str(clip), "--out", str(output),
    ]) == 0
    report = json.loads((output / "bench.json").read_text())
    groups = report["per_clip"][0]["variants"]["fixture"]["labels"]["by_visibility"]
    assert groups["hard_to_see"]["localization_recall"] == 1
    assert groups["out_of_frame"]["prediction_rate"] == 0
    assert "occluded" not in groups
