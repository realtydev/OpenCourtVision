#!/usr/bin/env python3
"""Scratch experiment. Fit only on seeds 0–5 and report seeds 6–17."""
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.signal import fftconvolve

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.eval_padel_rebounds import TOL_S, fixture  # noqa: E402
from benchmarks.run_eval import match_hits  # noqa: E402
from opencourtvision.detection.audio import detect_hits, loudness  # noqa: E402
from opencourtvision.synthetic import SR  # noqa: E402

TRAIN = range(6)
TEST = range(6, 18)
PROFILES = ("dry", "reflected", "overlapping")


def wave_fixture(seed, profile):
    hits, rebounds, signal = fixture(seed)
    if profile == "dry":
        return hits, signal

    rng = np.random.default_rng(seed + 142)
    if profile == "overlapping":
        # Retain overlap between source families even after adding reflections.
        window = round(0.036 * SR)
        selected = rng.choice(len(rebounds), size=len(rebounds) // 4, replace=False)
        for index in selected:
            onset, _ = rebounds[index]
            start = round(onset * SR)
            contact = round(hits[rng.integers(len(hits))] * SR)
            gain = rng.uniform(0.7, 1.3)
            signal[start:start + window] *= 0.08
            signal[start:start + window] += gain * signal[contact:contact + window]

    # Independent reflections overlap the feature windows and alter peak timing.
    impulse = np.zeros(round(0.09 * SR))
    impulse[0] = 1
    delays = rng.choice(np.arange(round(0.012 * SR), len(impulse)), size=4, replace=False)
    impulse[delays] = rng.uniform(0.15, 0.56, size=len(delays)) * rng.choice([-1, 1], size=len(delays))
    wet = fftconvolve(signal, impulse)[:len(signal)]
    return hits, np.clip(wet, -1, 1)


def features(signal, candidates):
    centre = np.rint(candidates * SR).astype(int)
    offset = np.arange(-round(0.004 * SR), round(0.036 * SR))
    window = signal[np.clip(centre[:, None] + offset, 0, len(signal) - 1)]
    power = window**2
    early, late = np.split(power, [round(0.013 * SR)], axis=1)
    decay = np.log((late.mean(axis=1) + 1e-8) / (early.mean(axis=1) + 1e-8))
    spectrum = abs(np.fft.rfft(window[:, :round(0.023 * SR)]))**2
    frequencies = np.fft.rfftfreq(round(0.023 * SR), 1 / SR)
    spectrum /= np.maximum(spectrum.sum(axis=1, keepdims=True), 1e-8)
    centroid = spectrum @ frequencies / SR
    low = spectrum[:, frequencies < 1500].sum(axis=1)
    peak = spectrum.max(axis=1)
    return np.column_stack((decay, centroid, low, peak))


def collect(seeds, profile):
    rows = []
    for seed in seeds:
        hits, audio = wave_fixture(seed, profile)
        band, background, _ = loudness(SR, audio)
        baseline, _ = detect_hits(band, background)
        candidates, _ = detect_hits(band, background, min_dist=20)
        start = perf_counter()
        x = features(audio, candidates)
        seconds = perf_counter() - start
        positive = np.min(np.abs(candidates[:, None] - np.asarray(hits)), axis=1) <= TOL_S
        rows.append((hits, baseline, candidates, x, positive, seconds))
    return rows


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
    return lambda features: ((features - centre) / scale) @ weights >= midpoint


def outcome(rows, model=None):
    counts = Counter()
    for hits, baseline, candidates, x, _, seconds in rows:
        detections = baseline if model is None else candidates[model(x)]
        tp, fp, fn, _ = match_hits(detections, hits, TOL_S)
        counts.update(tp=tp, fp=fp, fn=fn, candidates=len(candidates), feature_seconds=seconds)
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    return f"{tp=}, {fp=}, {fn=}, precision={tp / (tp + fp):.3f}, recall={tp / (tp + fn):.3f}"


def main():
    training = {profile: collect(TRAIN, profile) for profile in PROFILES}
    dry = fit(training["dry"])
    mixed = fit(training["dry"] + training["reflected"])
    for profile in PROFILES:
        rows = collect(TEST, profile)
        print(profile)
        print(" baseline 300 ms:", outcome(rows))
        print(" candidate 200 ms:", outcome(rows, lambda x: np.ones(len(x), dtype=bool)))
        print(" dry fit:", outcome(rows, dry))
        print(" dry/reflected fit:", outcome(rows, mixed))
        micros = sum(row[-1] for row in rows) * 1e6 / sum(len(row[2]) for row in rows)
        print(f" feature extraction: {micros:.2f} µs per candidate")


if __name__ == "__main__":
    main()
