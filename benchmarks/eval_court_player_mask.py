"""Evaluate the calibrated player mask on generated tennis detections."""

import json
from statistics import median
from time import perf_counter

import numpy as np

from opencourtvision.framing.check import COURT_L, _proj, players_by_side
from opencourtvision.framing.synth import default_H, warp_matrix


def evaluate():
    rng = np.random.default_rng(228)
    size = (640, 360)
    frames = []
    for _ in range(32):
        H = warp_matrix("rotate", size, 0.2, rng) @ default_H(size)
        xy = np.array([(3, 2), (6, 3), (3, COURT_L + 2), (7, COURT_L - 1),
                       (3, COURT_L + 4.5), (7, COURT_L + 5.5)])
        feet, _ = _proj(H, xy + rng.uniform(-0.25, 0.25, size=xy.shape))
        assert ((0 <= feet) & (feet < size)).all()
        x, y = feet.T
        frames.append((H, np.column_stack((x - 4, y - 15, x + 4, y))))
    results = {}
    for name, options in (("default", None), ("margin_3m", {"PLAYER_COURT_MARGIN_M": 3})):
        times = []
        for _ in range(11):
            start = perf_counter()
            counts = [players_by_side(H, boxes, options) for H, boxes in frames]
            times.append(1000 * (perf_counter() - start) / len(frames))
        results[name] = {
            "correct_count_frames": sum(row == {"near": 2, "far": 2} for row in counts),
            "missed_players": sum(max(0, 2 - value) for row in counts for value in row.values()),
            "extra_people_counted": sum(max(0, value - 2) for row in counts for value in row.values()),
            "median_ms_per_frame": round(median(times), 4),
        }
    return {"frames": len(frames), "players_per_frame": 4, "spectators_per_frame": 2, **results}


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
