"""Compare clothing identity under generated lighting and detection errors."""

import json
from statistics import median
from time import perf_counter

import numpy as np

from opencourtvision.players.cues import colour_hist
from opencourtvision.players.tracker import IDTracker

OUTFITS = ((245, 245, 245), (40, 50, 225), (225, 75, 30), (55, 190, 65))
SLOTS = ("A1", "A2", "B1", "B2")


def _histogram(outfit, lighting):
    colour = np.asarray(outfit)
    crop = np.empty((60, 36, 3), dtype=np.uint8)
    crop[:] = np.clip(colour * lighting, 0, 255).astype(np.uint8)
    return colour_hist(crop)


def clip(point, end, per_side, start=0, *, corrupt=True):
    people = (0, 2) if per_side == 1 else (0, 1, 2, 3)
    replacements = (2, 3, 0, 1) if per_side == 1 else (1, 0, 3, 2)
    frames = []
    for f in range(12):
        dets = []
        for i in people:
            clean = not corrupt or f in (2, 3, 4)
            colour = OUTFITS[i if clean else replacements[i]]
            side = int(i >= 2) ^ end
            dets.append({
                "side": side, "xy": [2 + 6 * (i % 2), 1 + 21 * side],
                "colour_box": _histogram(colour, (0.76, 0.90, 1.13)[f % 3]), "_true": SLOTS[i],
            })
        # The expected starting side is deliberately held constant. Test
        # tracking derives the swap from appearance, independently of rules.
        frames.append({"t": start + f / 10, "point": point, "near_team": "A", "serve": f == 5, "dets": dets})
    return frames


def setup(per_side):
    frame = clip(0, 0, per_side)[3]
    for detection in frame["dets"]:
        detection["colour_box"] = _histogram(OUTFITS[SLOTS.index(detection["_true"])], 1.0)
    return frame


def correct_count(frames, mapping):
    return sum(slot == frame["dets"][i]["_true"]
               for frame, predictions in zip(frames, mapping, strict=True) for i, slot in predictions.items())



def evaluate():
    per_side = 2
    seed = setup(per_side)
    results = {}
    for name, corrupt in (("lighting_only", False), ("lighting_and_outliers", True)):
        frames = [frame for p in range(20) for frame in clip(p + 1, p % 2, per_side, p * 10, corrupt=corrupt)]
        results[name] = {}
        for enabled in (False, True):
            times = []
            for _ in range(7):
                tracker = IDTracker(cues=("motion", "colour_box"), pre_serve_clothing=enabled)
                if enabled:
                    tracker.init_from_tap(seed, 0)
                else:
                    tracker.init(seed, {i: row["_true"] for i, row in enumerate(seed["dets"])})
                start = perf_counter()
                predictions = tracker.run(frames)
                times.append(1000 * (perf_counter() - start) / len(frames))
            results[name]["pre_serve" if enabled else "default"] = {
                "correct": correct_count(frames, predictions),
                "expected": len(frames) * per_side * 2,
                "median_ms_per_frame": round(median(times), 4),
            }
    return results


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
