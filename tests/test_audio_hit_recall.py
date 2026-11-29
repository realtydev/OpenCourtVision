"""Synthetic onset detection at a low signal-to-noise ratio."""
import numpy as np
import pytest

from benchmarks.run_eval import match_hits
from opencourtvision.detection.audio import detect_hits, loudness
from opencourtvision.synthetic import SR, render_audio

DISTRACTORS = [(1.8, "thump"), (3.1, "chatter"), (8.6, "thump")]


def _noisy_loudness(hit_times, seed):
    samples = render_audio(hit_times, 11.0, seed=seed, noise_db=-38.0, hit_db=(-20.0, -10.0), distractors=DISTRACTORS)
    pcm = (samples * 32767).astype(np.int16)
    le, bg, _ = loudness(SR, pcm.astype(np.float32) / 32768)
    return le, bg


@pytest.mark.parametrize("seed", [17, 42])
def test_detect_hits_recovers_quiet_pops_in_noise(seed):
    hit_times = [1.2, 2.4, 3.7, 5.2, 7.5, 9.1]
    le, bg = _noisy_loudness(hit_times, seed)

    times, _ = detect_hits(le, bg)
    strict_times, _ = detect_hits(le, bg, th=14.0)

    assert match_hits(times, hit_times, tol=0.05)[:3] == (6, 0, 0)
    assert match_hits(strict_times, hit_times, tol=0.05)[:3] == (4, 0, 2)


def test_detect_hits_rejects_noise_with_only_thumps_and_chatter():
    le, bg = _noisy_loudness([], seed=42)

    times, _ = detect_hits(le, bg)

    assert times.size == 0


def test_detect_hits_still_requires_a_sharp_rise():
    le = np.zeros(100)
    le[40:49] = np.linspace(0.0, 13.0, 9)
    le[49:58] = np.linspace(13.0, 0.0, 9)
    bg = np.zeros_like(le)

    times, _ = detect_hits(le, bg)
    times_without_rise_gate, _ = detect_hits(le, bg, min_rise=0.0)

    assert times.size == 0
    np.testing.assert_array_equal(times_without_rise_gate, [0.48])
