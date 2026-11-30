"""Check server and serve-side reading on generated singles games (synthetic player tracks only).

Each case is one 4-point game: the server walks to the baseline next to the centre mark and sets, the
receiver sets wide on the diagonal, and both move off after the serve. Sides alternate deuce, ad, deuce, ad.
Tracks have jitter and missed frames, and some cases report the serve time late (the audio of a far serve
starts late). The negative cases must abstain, never guess.

  python benchmarks/eval_serve_position.py
"""

import json
import random

from opencourtvision.detection.serve_position import (
    CENTRE_X,
    COURT_L,
    load_tracks,
    serve_observations,
)

FPS = 10
SPACING_S = 22.0
WIDE_RECEIVER = (2.6, 3.8)       # receiver offset from the centre (m), the usual stance
# name: (server, server_end, late_s, jitter_m, miss, receiver offset range)
CASES = {
    "near_server": ("A", "near", 0.0, 0.08, 0.1, WIDE_RECEIVER),
    "far_server": ("B", "far", 0.0, 0.08, 0.1, WIDE_RECEIVER),
    "after_change_of_ends": ("A", "far", 0.0, 0.08, 0.1, WIDE_RECEIVER),
    "late_far_serve_audio": ("B", "far", 0.8, 0.08, 0.1, WIDE_RECEIVER),
    "noisy_tracks": ("A", "near", 0.3, 0.25, 0.3, WIDE_RECEIVER),
    "central_receiver": ("B", "near", 0.0, 0.08, 0.1, (1.2, 2.2)),   # hard: small gap, may abstain
}
NEGATIVES = ("receiver_unseen", "same_end_tracks")


def _place(end, deuce_offset, depth):
    """Court metres from a player's own view: offset to their right of the centre, depth behind the baseline."""
    if end == "near":
        return CENTRE_X + deuce_offset, -depth
    return CENTRE_X - deuce_offset, COURT_L + depth


def _point(rng, t, server_end, side, receiver_offset=WIDE_RECEIVER):
    """Set positions for server and receiver at serve time t, plus where they come from and go to."""
    sign = 1 if side == "deuce" else -1
    receiver_end = "far" if server_end == "near" else "near"
    server_set = _place(server_end, sign * rng.uniform(0.5, 1.3), rng.uniform(0.1, 0.6))
    receiver_set = _place(receiver_end, sign * rng.uniform(*receiver_offset), rng.uniform(-0.3, 2.5))
    server_from = _place(server_end, rng.uniform(-3, 3), rng.uniform(-6, 2))
    receiver_from = _place(receiver_end, rng.uniform(-3, 3), rng.uniform(-6, 2))
    server_to = _place(server_end, rng.uniform(-2, 2), -4.0)          # runs into the court after contact
    receiver_to = _place(receiver_end, -sign * 1.0, -1.0)
    return (server_from, server_set, server_to), (receiver_from, receiver_set, receiver_to)


def _lerp(a, b, f):
    return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f


def _position(path, dt):
    """Walk in until 3 s before contact, set until contact, move off over 1.5 s after."""
    start, set_xy, end = path
    if dt < -6:
        return start
    if dt < -3:
        return _lerp(start, set_xy, (dt + 6) / 3)
    if dt < 0:
        return set_xy
    return _lerp(set_xy, end, min(1.0, dt / 1.5))


def game(server, server_end, late_s=0.0, jitter=0.08, miss=0.1, receiver_offset=WIDE_RECEIVER, *, seed=0, points=4,
         drop=None, same_end=False):
    """Return (track frames JSON, reported serve times, truth rows) for one synthetic game."""
    rng = random.Random(seed)
    receiver = "B" if server == "A" else "A"
    serves, truth, paths = [], [], []
    for k in range(points):
        t = 10.0 + k * SPACING_S
        side = ("deuce", "ad")[k % 2]
        s_path, r_path = _point(rng, t, server_end, side, receiver_offset)
        if same_end:
            r_path = tuple((x, COURT_L - y) for x, y in r_path)
        paths.append((t, {server: s_path, receiver: r_path}))
        serves.append(round(t + late_s, 3))
        truth.append(dict(server=server, side=side))
    frames = []
    n = int((paths[-1][0] + 6) * FPS)
    for i in range(n):
        ft = round(i / FPS, 3)
        t, by_team = min(paths, key=lambda p: abs(p[0] - ft))
        players = {}
        for team, path in by_team.items():
            if team == drop or rng.random() < miss:
                continue
            x, y = _position(path, ft - t)
            players[team] = {"court_xy": [round(x + rng.gauss(0, jitter), 3), round(y + rng.gauss(0, jitter), 3)]}
        frames.append({"t_s": ft, "players": players})
    return frames, serves, truth


def scenario(name, seed=0):
    if name in CASES:
        return game(*CASES[name], seed=seed)
    if name == "receiver_unseen":
        return game("A", "near", drop="B", seed=seed)
    return game("A", "near", same_end=True, seed=seed)


def _score(name, seeds):
    n = server_ok = server_wrong = side_ok = side_wrong = 0
    for seed in seeds:
        frames, serves, truth = scenario(name, seed)
        for obs, want in zip(serve_observations(load_tracks(frames), serves), truth):
            n += 1
            server_ok += obs["server"] == want["server"]
            server_wrong += obs["server"] not in (None, want["server"])
            side_ok += obs["side"] == want["side"]
            side_wrong += obs["side"] not in (None, want["side"])
    return dict(serves=n, server_accuracy=round(server_ok / n, 3), server_wrong=server_wrong,
                side_accuracy=round(side_ok / n, 3), side_wrong=side_wrong)


def evaluate(seeds=range(20)):
    result = {name: _score(name, seeds) for name in CASES}
    for name in NEGATIVES:
        r = _score(name, seeds)
        result[name] = dict(serves=r["serves"], server_wrong=r["server_wrong"], side_wrong=r["side_wrong"])
    positives = [result[name] for name in CASES]
    total = sum(r["serves"] for r in positives)
    result["overall"] = dict(
        serves=total,
        server_accuracy=round(sum(r["server_accuracy"] * r["serves"] for r in positives) / total, 3),
        side_accuracy=round(sum(r["side_accuracy"] * r["serves"] for r in positives) / total, 3))
    return result


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
