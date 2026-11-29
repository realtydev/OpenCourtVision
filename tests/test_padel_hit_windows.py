"""Score public-format hit windows using generated media and annotations."""

import json

import numpy as np
import pytest
from scipy.io.wavfile import write

from benchmarks import eval_padel_hit_windows as benchmark
from opencourtvision.synthetic import SR, render_audio


def test_overlapping_coverage_requires_distinct_onsets_and_leaves_ends_exclusive():
    windows = [(1., 3.), (1.5, 2.), (6., 7.), (8., 9.)]
    result = benchmark.evaluate([8., 2.5, 1.7, 9., 5.], windows)

    assert result["hit_windows"] == 4
    assert result["covered_windows"] == 3
    assert result["window_coverage"] == .75
    assert result["unmatched_candidates"] == 2
    assert benchmark.evaluate([1.7], windows)["covered_windows"] == 1


def test_csv_checks_selected_clip_and_supports_overlapping_rows(tmp_path):
    labels = tmp_path / "hits.csv"
    labels.write_text(
        "filename,start,end,class,class_id\n"
        "other.mp4,not a time,5,hit,0\n"
        "rally.mp4,2,3,hit,0\n"
        "rally.mp4,1.5,2.5,hit,0\n",
        encoding="utf-8",
    )
    assert benchmark.load_hit_windows(labels, "rally.mp4") == [(2., 3.), (1.5, 2.5)]
    with pytest.raises(ValueError, match="no hit windows"):
        benchmark.load_hit_windows(labels, "missing.mp4")
    with pytest.raises(ValueError, match="finite nonnegative"):
        benchmark.load_hit_windows(labels, "other.mp4")


def test_cli_compares_same_generated_clip_windows(tmp_path, capsys):
    media = tmp_path / "rally.wav"
    labels = tmp_path / "hits.csv"
    samples = render_audio([1.2, 2.5, 4.0], 6, seed=10, noise_db=-60)
    write(media, SR, np.rint(samples * 32767).astype(np.int16))
    labels.write_text(
        "filename,start,end,class,class_id\n"
        "rally.wav,1.15,1.25,hit,0\n"
        "rally.wav,2.45,2.55,hit,0\n"
        "rally.wav,3.45,3.55,hit,0\n",
        encoding="utf-8",
    )

    benchmark.main([str(media), str(labels)])
    report = json.loads(capsys.readouterr().out)
    assert report["baseline"]["covered_windows"] == report["rebound_filter"]["covered_windows"] == 2
    assert report["baseline"]["unmatched_candidates"] == 1
    assert report["baseline"]["median_window_s"] == pytest.approx(.1)
    assert report["audio_s"] == 6.
