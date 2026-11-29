"""The padel rebound benchmark has deterministic, independently labelled events."""
import numpy as np

from benchmarks import eval_padel_rebounds as benchmark


def test_fixture_tracks_racket_and_rebound_events_separately():
    hits, rebounds, audio = benchmark.fixture(0)
    repeated_hits, repeated_rebounds, repeated_audio = benchmark.fixture(0)
    assert hits == repeated_hits and rebounds == repeated_rebounds
    np.testing.assert_array_equal(audio, repeated_audio)
    assert {kind for _, kind in rebounds} == {"wall", "glass"}
    assert min(abs(t - hit) for t, _ in rebounds for hit in hits) > 2 * benchmark.TOL_S


def test_report_separates_hit_recall_from_rebound_false_positives(monkeypatch):
    hits, rebounds, _ = benchmark.fixture(0)
    glass = next(time for time, kind in rebounds if kind == "glass")
    wall = next(time for time, kind in rebounds if kind == "wall")
    predictions = np.asarray(sorted([0.25, *hits[:2], glass, wall]))
    monkeypatch.setattr(benchmark, "detect_hits", lambda *args, **kwargs: (predictions, np.ones_like(predictions)))

    result = benchmark.run([0])
    report = result["summary"]
    assert result["clips"][0]["seed"] == 0
    assert (report["tp"], report["fp"], report["fn"]) == (2, 3, 38)
    assert report["racket_events"] == 40
    assert report["glass_fp"] == report["wall_fp"] == 1
    assert report["precision"] == 2 / 5
    assert report["recall"] == 2 / 40
