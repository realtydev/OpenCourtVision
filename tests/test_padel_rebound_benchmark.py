"""The padel rebound benchmark has deterministic, independently labelled events."""
import numpy as np

from benchmarks.eval_padel_rebounds import TOL_S, fixture, run


def test_fixture_tracks_racket_and_rebound_events_separately():
    hits, rebounds, audio = fixture(0)
    repeated_hits, repeated_rebounds, repeated_audio = fixture(0)
    assert hits == repeated_hits and rebounds == repeated_rebounds
    np.testing.assert_array_equal(audio, repeated_audio)
    assert {kind for _, kind in rebounds} == {"wall", "glass"}
    assert min(abs(t - hit) for t, _ in rebounds for hit in hits) > 2 * TOL_S


def test_report_separates_hit_recall_from_rebound_false_positives():
    result = run([0, 1])
    report = result["summary"]
    assert len(result["clips"]) == 2
    assert report["racket_events"] == report["tp"] + report["fn"] == 80
    assert 0 < report["glass_fp"] + report["wall_fp"] <= report["fp"]
    assert report["precision"] == report["tp"] / (report["tp"] + report["fp"])
    assert report["recall"] == report["tp"] / report["racket_events"]
