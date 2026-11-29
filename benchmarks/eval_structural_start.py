"""Check structural start detection on generated opening-game observations."""

import json

from opencourtvision.detection.structural_start import structural_match_start

CASES = {"fast_opening": (84, 18), "slow_opening": (165, 30), "long_warmup": (1200, 23)}


def opening(observed_start, spacing, *, points=4):
    lead_in = [
        {"t_s": t, "server": "A", "side": "deuce", "ends": 0}
        for t in range(0, int(observed_start) - 10, 6)
    ]
    game = [
        {"t_s": observed_start + i * spacing, "server": "B", "side": ("deuce", "ad")[i % 2], "ends": 0}
        for i in range(points)
    ]
    return [*lead_in, *game, {"t_s": game[-1]["t_s"] + spacing, "server": "A", "side": "deuce", "ends": 1}]


def evaluate():
    result = {}
    for name, (truth, spacing) in CASES.items():
        predicted = structural_match_start(opening(truth, spacing))
        start = predicted["start_s"] if predicted else None
        result[name] = {"truth_s": truth, "predicted_s": start,
                        "absolute_error_s": None if start is None else abs(start - truth)}
    return result


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
