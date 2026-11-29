#!/usr/bin/env python3
"""Score hit candidates against invented padel racket and rebound timings.

This synthetic stress test uses overlapping source amplitudes and uncertain
rebound delays. Its resonances and decay ranges are design inputs. The results
measure this fixture and need validation against annotated padel recordings.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy import signal

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.run_eval import match_hits  # noqa: E402
from opencourtvision.detection.audio import FRAME_RATE, detect_hits, loudness  # noqa: E402
from opencourtvision.detection.padel_audio import detect_padel_hits  # noqa: E402
from opencourtvision.synthetic import SR, render_audio  # noqa: E402

TOL_S = 0.05
DEFAULT_SEEDS = tuple(range(6))
CHANNELS = ("dry", "highpass-echo")


def fixture(seed):
    rng = np.random.default_rng(seed)
    hits = [2.0]
    for i in range(1, 40):
        gap = rng.uniform(5, 7) if i % 8 == 0 else rng.uniform(0.94, 1.32)
        hits.append(hits[-1] + gap)
    rebounds = [(hit + rng.uniform(0.18, 0.56), "glass" if i % 3 else "wall")
                for i, hit in enumerate(hits) if i % 5 != 0]
    audio = render_audio(hits, hits[-1] + 3, seed=seed, noise_db=-44, hit_db=(-18, -7))
    event_time = np.arange(int(0.075 * SR)) / SR
    for onset, kind in rebounds:
        if kind == "glass":
            low, high = rng.uniform(500, 1400), rng.uniform(2200, 4600)
            decay = rng.uniform(0.009, 0.025)
        else:
            low, high = rng.uniform(350, 2100), rng.uniform(1750, 4200)
            decay = rng.uniform(0.004, 0.017)
        gain = 10 ** (rng.uniform(-18, -7) / 20)
        phases = rng.uniform(0, 2 * np.pi, 2)
        signal = (0.55 * np.sin(2 * np.pi * low * event_time + phases[0])
                  + 0.45 * np.sin(2 * np.pi * high * event_time + phases[1])) * np.exp(-event_time / decay)
        start = round(onset * SR)
        audio[start:start + len(signal)] += gain * signal
    return hits, rebounds, np.clip(audio, -1, 1)


def evaluate(seed, min_distance_frames=30, *, rebound_filter=False, channel="dry"):
    hits, rebounds, audio = fixture(seed)
    if channel == "highpass-echo":
        # Apply the same channel to every contact without moving its onset.
        highpass = signal.butter(3, 1400, fs=SR, btype="highpass", output="sos")
        audio = signal.sosfiltfilt(highpass, audio)
        delay = round(.029 * SR)
        audio[delay:] += .30 * audio[:-delay]
    elif channel != "dry":
        raise ValueError("unknown synthetic audio channel")
    started = perf_counter()
    band, background, _ = loudness(SR, audio)
    if rebound_filter:
        detected, _ = detect_padel_hits(SR, audio, band, background, min_dist=min_distance_frames)
    else:
        detected, _ = detect_hits(band, background, min_dist=min_distance_frames)
    elapsed = perf_counter() - started
    tp, fp, fn, _ = match_hits(detected, hits, TOL_S)
    # Fixture events are separated by more than two match windows. Attribute
    # only detections outside the racket windows to a labelled rebound.
    false_hits = [prediction for prediction in detected if all(abs(prediction - hit) > TOL_S for hit in hits)]
    attribution = Counter(kind for prediction in false_hits for onset, kind in rebounds if abs(prediction - onset) <= TOL_S)
    return {
        "seed": seed, "racket_events": len(hits), "rebound_events": len(rebounds),
        "tp": tp, "fp": fp, "fn": fn, "glass_fp": attribution["glass"], "wall_fp": attribution["wall"],
        "audio_s": len(audio) / SR, "detector_s": elapsed,
    }


def run(seeds=DEFAULT_SEEDS, min_distance_frames=30, *, rebound_filter=False, channel="dry"):
    rows = [evaluate(seed, min_distance_frames, rebound_filter=rebound_filter, channel=channel) for seed in seeds]
    summary = {
        key: sum(row[key] for row in rows)
        for key in ("racket_events", "rebound_events", "tp", "fp", "fn", "glass_fp", "wall_fp", "audio_s", "detector_s")
    }
    tp = summary["tp"]
    summary["precision"] = tp / max(1, tp + summary["fp"])
    summary["recall"] = tp / max(1, tp + summary["fn"])
    return {
        "tolerance_s": TOL_S, "candidate_min_distance_s": min_distance_frames / FRAME_RATE,
        "rebound_filter": rebound_filter, "channel": channel, "clips": rows, "summary": summary,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", nargs="+", type=int, default=DEFAULT_SEEDS)
    parser.add_argument("--min-distance-frames", type=int, default=30, help="minimum separation in 10 ms detector frames")
    parser.add_argument("--rebound-filter", action="store_true", help="evaluate the experimental padel candidate filter")
    parser.add_argument("--channel", choices=CHANNELS, default="dry",
                        help="apply a simulated microphone high-pass and a short echo")
    options = parser.parse_args(argv)
    if options.min_distance_frames < 1 or any(seed < 0 for seed in options.seeds):
        parser.error("seeds must be nonnegative and minimum distance must be positive")
    result = run(options.seeds, options.min_distance_frames,
                 rebound_filter=options.rebound_filter, channel=options.channel)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
