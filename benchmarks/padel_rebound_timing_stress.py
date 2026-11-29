#!/usr/bin/env python3
"""Check a soft timing penalty against a rapid-exchange stress fixture."""
import sys
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.padel_rebound_feature_stress import TEST, TRAIN, features, wave_fixture  # noqa: E402
from benchmarks.run_eval import match_hits  # noqa: E402
from opencourtvision.detection.audio import detect_hits, loudness  # noqa: E402
from opencourtvision.synthetic import SR, render_audio  # noqa: E402


def rapid_fixture(seed):
    rng = np.random.default_rng(seed + 913)
    hits = [2.0]
    for i in range(1, 40):
        gap = (rng.uniform(4, 7) if i % 8 == 0 else
               rng.uniform(0.26, 0.58) if i % 3 else rng.uniform(0.82, 1.35))
        hits.append(hits[-1] + gap)
    signal = render_audio(hits, hits[-1] + 3, seed=seed, noise_db=-44, hit_db=(-18, -7))
    window = round(0.036 * SR)
    mode = np.arange(window) / SR
    for hit in hits[1:]:
        t = hit + rng.uniform(0.15, 0.49)
        if rng.random() < 0.2 or min(abs(other - t) for other in hits) < 0.12:
            continue
        start = round(t * SR)
        if rng.random() < 0.25:
            contact = round(hits[rng.integers(len(hits))] * SR)
            signal[start:start + window] += rng.uniform(0.7, 1.3) * signal[contact:contact + window]
        else:
            low, high = rng.uniform(450, 1700), rng.uniform(2300, 4650)
            waveform = (0.55 * np.sin(2 * np.pi * low * mode) + 0.45 * np.sin(2 * np.pi * high * mode))
            signal[start:start + window] += rng.uniform(0.13, 0.4) * waveform * np.exp(-mode / rng.uniform(0.006, 0.02))
    impulse = np.zeros(round(0.09 * SR))
    impulse[0] = 1
    idx = rng.choice(np.arange(round(0.012 * SR), len(impulse)), size=4, replace=False)
    impulse[idx] = rng.uniform(0.15, 0.56, size=len(idx)) * rng.choice([-1, 1], size=len(idx))
    return hits, np.clip(fftconvolve(signal, impulse)[:len(signal)], -1, 1)


def rows_for(make, seeds):
    for seed in seeds:
        hits, audio = make(seed)
        band, background, _ = loudness(SR, audio)
        baseline, _ = detect_hits(band, background)
        candidates, _ = detect_hits(band, background, min_dist=20)
        x = features(audio, candidates)
        y = np.min(np.abs(candidates[:, None] - np.asarray(hits)), axis=1) <= 0.05
        yield hits, baseline, candidates, x, y


def fit(rows):
    x = np.vstack([row[3] for row in rows])
    y = np.concatenate([row[4] for row in rows])
    centre, scale = x.mean(axis=0), x.std(axis=0) + 1e-8
    z = (x - centre) / scale
    classes = z[y], z[~y]
    means = [group.mean(axis=0) for group in classes]
    covariance = (np.cov(classes[0], rowvar=False) + np.cov(classes[1], rowvar=False)) / 2
    weights = np.linalg.solve(covariance + 0.15 * np.eye(z.shape[1]), means[0] - means[1])
    midpoint = (means[0] + means[1]) @ weights / 2
    norm = np.linalg.norm(weights)
    return lambda features: (((features - centre) / scale) @ weights - midpoint) / norm


def timing_select(times, margin, strength):
    """Weighted candidates with a smooth penalty for close consecutive contacts."""
    n = len(times)
    best = np.zeros(n)
    previous = np.full(n, -1)
    for i in range(n):
        interval = times[i] - times[:i]
        penalty = strength * np.maximum(0, (0.65 - interval) / 0.45)**2
        choices = best[:i] - penalty
        j = np.argmax(choices) if i else -1
        if j >= 0 and choices[j] > 0:
            previous[i] = j
            best[i] = margin[i] + choices[j]
        else:
            best[i] = margin[i]
    selected = []
    i = int(np.argmax(best)) if n and best.max() > 0 else -1
    while i >= 0:
        selected.append(times[i])
        i = previous[i]
    return selected


def main():
    model = fit(list(rows_for(lambda seed: wave_fixture(seed, "dry"), TRAIN)))
    fixtures = {
        "overlapping": lambda seed: wave_fixture(seed, "overlapping"),
        "rapid": rapid_fixture,
    }
    for name, make in fixtures.items():
        rows = list(rows_for(make, TEST))
        for strength in (None, 0, 0.5, 1.0, 2.0):
            counts = np.zeros(3, dtype=int)
            for hits, baseline, candidates, x, _ in rows:
                picked = baseline if strength is None else timing_select(candidates, model(x), strength)
                counts += match_hits(picked, hits, 0.05)[:3]
            tp, fp, fn = counts
            print(f"{name}, strength={strength}, {tp=}, {fp=}, {fn=}, precision={tp/(tp+fp):.3f}, recall={tp/(tp+fn):.3f}")


if __name__ == "__main__":
    main()
