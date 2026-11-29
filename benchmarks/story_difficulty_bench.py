"""Synthetic top-5 precision for editorial difficult-shot ranking.

Run from the source checkout with python -m benchmarks.story_difficulty_bench.
Fixtures control timing and audio contrast. They do not measure real matches.
"""

import argparse
import json

import numpy as np

from opencourtvision.events import Event
from opencourtvision.story.ranking import build


def make_case(seed=None):
    """Return mixed rallies, preassigned hard contacts, and 10 ms broadband dB."""
    fixtures = (
        ("net exchange", [0, 0.44, 0.89, 1.37, 1.82, 2.27, 2.77, 3.39], ()),
        ("isolated reflex", [0, 0.95, 1.42, 2.57, 3.6], (2,)),
        ("defensive reply", [0, 1.01, 2.03, 3.08, 4.15, 5.31], (3,)),
        ("defensive reply", [0, 1.14, 2.14, 3.49, 4.52, 5.5], (3,)),
        ("steady baseline", [0, 1.01, 2.1, 3.28, 4.29, 5.37], ()),
        ("isolated reflex", [0, 0.93, 1.46, 2.54, 3.7], (2,)),
        ("steady baseline", [0, 1.14, 2.32, 3.41, 4.52, 5.64], ()),
        ("fault", [0, 0.92, 1.32, 2.50, 3.62], ()),
    )
    segments, truth = [], set()
    rng = np.random.default_rng(seed) if seed is not None else None
    loudness = np.full(13000, -68.0)
    if rng is not None:
        loudness += rng.uniform(-1.25, 1.25, len(loudness))
    for point, (scenario, offsets, targets) in enumerate(fixtures, 1):
        first = 5 + (point - 1) * 15
        times = [round(first + offset, 2) for offset in offsets]
        peaks = np.full(len(times), -52.0)
        if scenario == "defensive reply":
            peaks[2:4] = [-36.0, -45.0]
        if scenario == "isolated reflex":
            peaks[2] = -43.0
        for t, peak in zip(times, peaks):
            frame = round(t * 100)
            loudness[frame - 1:frame + 2] = peak
        if rng is not None:
            shift = rng.uniform(-10, 10)
            loudness[(first - 1) * 100:(first + 8) * 100] += shift
        rally = dict(t0=times[0], t1=times[-1], times=times, hits=len(times), amax=20)
        segments.append(dict(A=first - 1, B=times[-1] + 2, rallies=[rally], hits=len(times), fault_like=scenario == "fault"))
        truth.update((point, times[hit]) for hit in targets)

    if rng is not None:
        # Sustained noise near a routine contact should not count as a sharp reply.
        lo = round(segments[4]["rallies"][0]["times"][2] * 100)
        loudness[lo - 14:lo + 15] = -35.0
    return segments, truth, loudness


def evaluate(seed=None):
    segments, truth, loudness = make_case(seed)
    top = build(segments, loudness, 0.0)["difficult_shots"][:5]
    selected = {(row["point"], row["t"]) for row in top}
    correct = len(selected & truth)
    return dict(seed=seed, correct=correct, precision_at_5=correct / 5, top=top)


def evaluate_movement(seed=None):
    segments, truth, loudness = make_case(seed)
    times = [120.0, 121.0, 122.0, 123.0]
    rally = dict(t0=times[0], t1=times[-1], times=times, hits=4, amax=16)
    segments.append(dict(A=119.0, B=125.0, rallies=[rally], hits=4))
    truth.add((len(segments), times[2]))
    events = [
        Event("contact", times[1], "near", verified=True, attrs={"precontact_displacement_m": 0.4}),
        Event("contact", times[2], "far", verified=True, attrs={"precontact_displacement_m": 2.4}),
    ]

    def precision(pose_events):
        top = build(segments, loudness, 0.0, pose_events=pose_events)["difficult_shots"][:5]
        return sum((row["point"], row["t"]) in truth for row in top) / 5

    return dict(seed=seed, audio_precision_at_5=precision(()), movement_precision_at_5=precision(events))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--movement", action="store_true", help="include a controlled pose movement case")
    evaluate_case = evaluate_movement if parser.parse_args().movement else evaluate
    print(json.dumps([evaluate_case(seed) for seed in (None, 17, 41)], indent=2))
