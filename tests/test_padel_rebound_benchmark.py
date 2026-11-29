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


def test_rebound_filter_isolates_the_synthetic_racket_events():
    result = benchmark.run(rebound_filter=True)
    summary = result["summary"]

    assert result["rebound_filter"] is True
    assert summary["precision"] >= .90
    assert summary["recall"] >= .90


def test_rebound_filter_precedes_minimum_peak_distance():
    from opencourtvision.detection.audio import detect_hits, loudness
    from opencourtvision.detection.padel_audio import detect_padel_hits
    from opencourtvision.synthetic import SR, render_audio

    hits = [2.0, 3.2]
    audio = render_audio(hits, 5.0, seed=27, hit_db=(-18, -18))
    onset = 2.21
    t = np.arange(int(.04 * SR)) / SR
    start = round(onset * SR)
    audio[start:start + len(t)] += (.55 * np.sin(2 * np.pi * 850 * t)
                                     + .45 * np.sin(2 * np.pi * 3450 * t)) * np.exp(-t / .012)
    band, background, _ = loudness(SR, audio)
    old, _ = detect_hits(band, background)
    assert np.min(abs(old - onset)) < .02
    assert np.min(abs(old - hits[0])) > benchmark.TOL_S

    filtered, strengths = detect_padel_hits(SR, audio, band, background)
    np.testing.assert_allclose(filtered, hits, atol=.02)
    np.testing.assert_allclose(strengths, (band - background)[np.rint(100 * filtered).astype(int)])


def test_highpass_echo_reuses_contact_truth_and_challenges_rebound_filter():
    dry = benchmark.run([30], rebound_filter=True)["summary"]
    echoed = benchmark.run([30], rebound_filter=True, channel="highpass-echo")

    assert echoed["channel"] == "highpass-echo"
    assert echoed["summary"]["racket_events"] == dry["racket_events"]
    assert echoed["summary"]["rebound_events"] == dry["rebound_events"]
    assert echoed["summary"]["fp"] > dry["fp"]
