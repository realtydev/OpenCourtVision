"""Localize an optically yellow tennis ball where a racket or bounce disrupts its track."""

import cv2
import numpy as np


def _moving_ball(frames, i, center, radius):
    """Return the closest compact yellow component that moves in both adjacent images."""
    x, y = np.rint(center).astype(int)
    h, w = frames[i].shape[:2]
    left, right = max(0, x - radius), min(w, x + radius + 1)
    top, bottom = max(0, y - radius), min(h, y + radius + 1)
    if left >= right or top >= bottom:
        return None
    roi = frames[i][top:bottom, left:right]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (24, 95, 95), (48, 255, 255))
    _, components, stats, centers = cv2.connectedComponentsWithStats(mask)
    best, best_distance = None, float(radius)
    for label, ((u, v, width, height, area), local) in enumerate(zip(stats[1:], centers[1:], strict=True), 1):
        if not (3 <= area <= 70 and min(width, height) >= 2 and max(width, height) <= 14
                and area >= .32 * width * height):
            continue
        point = local + [left, top]
        distance = np.linalg.norm(point - center)
        if distance > best_distance:
            continue
        pixels = components[v:v + height, u:u + width] == label
        patch = np.s_[top + v:top + v + height, left + u:left + u + width]
        color = frames[i][patch][pixels].astype(np.int16)
        if all(np.median(np.abs(color - frames[j][patch][pixels])) >= 18 for j in (i - 1, i + 1)):
            best, best_distance = point, distance
    return (best_distance, best) if best is not None else None


def _gap_centers(positions, i, before, after):
    """Straight bridge and independent flanking flights; a contact can reverse either flight."""
    yield positions[before] + (positions[after] - positions[before]) * ((i - before) / (after - before))
    for anchor, step in ((before, -1), (after, 1)):
        if not 0 <= anchor + 2 * step < len(positions):
            continue
        last, middle, first = positions[[anchor, anchor + step, anchor + 2 * step]]
        velocity = (last - first) / 2
        speed = np.linalg.norm(velocity)
        if speed < 70 and np.linalg.norm(last - 2 * middle + first) < max(6, .35 * speed):
            yield last + velocity * abs(i - anchor)


def recover_contact_observations(frames, positions, fps):
    """Refine nearby detections and short bracketed gaps using measured moving pixels at analysis resolution."""
    out = positions.copy()
    changed = np.zeros(len(out), dtype=bool)
    known = np.flatnonzero(np.isfinite(positions).all(axis=1))
    if len(known) < 3:
        return out, changed
    # Only use this cue on clips where detected positions repeatedly agree with the yellow ball.
    correct = 0
    candidates = {}
    for i in known[(known > 0) & (known < len(out) - 1)]:
        result = _moving_ball(frames, i, positions[i], 17)
        if result is not None:
            distance, point = result
            if distance < 5:
                correct += 1
            else:
                candidates[i] = point
    if correct < 3:
        return out, changed
    for before, after in zip(known[:-1], known[1:], strict=True):
        if after - before > max(3, round(fps * .28)):
            continue
        for i in range(before + 1, after):
            proposals = (_moving_ball(frames, i, center, 22) for center in _gap_centers(positions, i, before, after))
            best = min((p for p in proposals if p is not None), key=lambda p: p[0], default=None)
            if best is not None:
                candidates[i] = best[1]
    for i, point in candidates.items():
        out[i], changed[i] = point, True
    return out, changed
