"""Recover measured, pale ball pixels along short supported flights at analysis resolution."""

import cv2
import numpy as np

from .contact_observations import _gap_centers


def _moving_spots(frames, i, center, neutral=False):
    """A faint streak can share the court's hue but brighten a compact group of pixels briefly."""
    x, y = np.rint(center).astype(int)
    height, width = frames[i].shape[:2]
    radius = 24
    left, top = max(x - radius, 0), max(y - radius, 0)
    right, bottom = min(x + radius + 1, width), min(y + radius + 1, height)
    if left >= right or top >= bottom:
        return
    region = np.s_[top:bottom, left:right]
    now = frames[i][region]
    gray = cv2.cvtColor(now, cv2.COLOR_BGR2GRAY)
    before = cv2.cvtColor(frames[max(0, i - 2)][region], cv2.COLOR_BGR2GRAY)
    after = cv2.cvtColor(frames[min(len(frames) - 1, i + 2)][region], cv2.COLOR_BGR2GRAY)
    change = cv2.min(cv2.subtract(gray, before), cv2.subtract(gray, after))
    lower, upper = ((0, 0, 170), (179, 55, 255)) if neutral else ((22, 23, 115), (52, 255, 255))
    mask = cv2.inRange(cv2.cvtColor(now, cv2.COLOR_BGR2HSV), lower, upper)
    mask[change < 22] = 0
    _, labels, stats, centers = cv2.connectedComponentsWithStats(mask)
    for label, ((u, v, w, h, area), local) in enumerate(zip(stats[1:], centers[1:], strict=True), 1):
        if not (2 <= area <= 90 and min(w, h) >= 2 and max(w, h) <= 17 and area >= .28 * w * h):
            continue
        # Cropping a sleeve or court line at the aperture edge can resemble a compact ball.
        if u == 0 or v == 0 or u + w == right - left or v + h == bottom - top:
            continue
        patch = np.s_[v:v + h, u:u + w]
        point = local + [left, top]
        if np.linalg.norm(point - center) <= radius and change[patch][labels[patch] == label].max() >= 34:
            yield point


def _measurements(frames, positions, known, fps, *, neutral=False, search_near=None):
    centers = [[point] if np.isfinite(point).all() else [] for point in positions]
    for a, b in zip(known[:-1], known[1:], strict=True):
        if b - a <= max(4, round(fps * .4)):
            for i in range(a + 1, b):
                centers[i] = _gap_centers(positions, i, a, b)
    rows = []
    for i, search in enumerate(centers):
        spots = []
        if search_near is not None and not search_near[i]:
            rows.append(np.empty((0, 2)))
            continue
        for center in search:
            for point in _moving_spots(frames, i, center, neutral):
                if not any(np.linalg.norm(point - other) < 2 for other in spots):
                    spots.append(point)
        # Crowded patches cannot establish which speck is the ball. Bound the fit cost as well.
        rows.append(np.asarray(spots if len(spots) <= 12 else []).reshape(-1, 2))
    return rows


def _flight_score(rows, positions, i, point, step, fps):
    """Fit candidate arcs through a pair of later measurements; score their other pixels and detector anchors."""
    span = min(8, i if step < 0 else len(rows) - 1 - i)
    scale = 25 / fps
    velocities, accelerations = [], []
    for u in range(1, min(4, span)):
        first = (rows[i + u * step] - point) / u
        for v in range(u + 1, min(6, span) + 1):
            second = (rows[i + v * step] - point) / v
            acc = 2 * (second[None] - first[:, None]) / (v - u)
            vel = first[:, None] - .5 * u * acc
            speed = np.linalg.norm(vel, axis=2)
            plausible = ((np.abs(acc[..., 0]) < 2.8 * scale**2) & (acc[..., 1] > -1.5 * scale**2)
                         & (acc[..., 1] < 5 * scale**2) & (speed > 1.5 * scale) & (speed < 77 * scale))
            if plausible.any():
                velocities.append(vel[plausible])
                accelerations.append(acc[plausible])
    if not velocities:
        return 0., 0, 0
    velocity, acceleration = np.concatenate(velocities), np.concatenate(accelerations)
    pixels, anchors, precision = np.zeros((3, len(velocity)))
    gaps = np.zeros(len(velocity), int)
    active = np.ones(len(velocity), bool)
    for offset in range(1, span + 1):
        j = i + step * offset
        predicted = point + offset * velocity + .5 * offset**2 * acceleration
        error = np.linalg.norm(predicted[:, None] - rows[j], axis=2).min(axis=1, initial=np.inf)
        measured = error < 3.2
        anchored = np.linalg.norm(predicted - positions[j], axis=1) < 4
        gaps = np.where(measured | anchored, 0, gaps + 1)
        active &= gaps < 2
        pixels += active & measured
        anchors += active & anchored
        precision += active * np.maximum(0, 1 - error / 3.2)
    score = pixels + anchors + .25 * precision
    k = score.argmax()
    return score[k], pixels[k], anchors[k]


def _support(rows, positions, i, point, fps):
    forward, backward = (_flight_score(rows, positions, i, point, direction, fps) for direction in (1, -1))
    if max(forward[1], backward[1]) < 3 or max(forward[2], backward[2]) < 2:
        return 0.
    # A racket contact can interrupt either side of a flight. Agreement on both sides is stronger.
    return max(forward[0], backward[0]) + .5 * min(forward[0], backward[0])


def recover_faint_flights(frames, positions, fps):
    """Repair disrupted observations using measured moving components and short local flight hypotheses."""
    out = positions.copy()
    changed = np.zeros(len(out), bool)
    known = np.flatnonzero(np.isfinite(positions).all(axis=1))
    if len(known) < 3:
        return out, changed
    rows = _measurements(frames, positions, known, fps)
    for i, row in enumerate(rows):
        point = positions[i]
        if not len(row) or np.all(np.linalg.norm(row - point, axis=1) <= 4):
            continue
        neighbors = positions[max(0, i - 2):i + 3]
        if len(neighbors) == 5 and np.all(np.linalg.norm(np.diff(neighbors, n=2, axis=0), axis=1) < 4 * 25 / fps):
            continue
        scores = [_support(rows, positions, i, spot, fps) for spot in row]
        best = np.argmax(scores)
        observed = np.isfinite(point).all()
        if scores[best] < (8 if observed else 6):
            continue
        if observed and (np.linalg.norm(row[best] - point) <= 4 or
                         scores[best] < _support(rows, positions, i, point, fps) + 2.5):
            continue
        out[i], changed[i] = row[best], True

    # A fast blur against a player may leave gaps on both sides. A bridge needs independent pixels
    # at both detector endpoints and at least two intermediate exposures along the connecting line.
    for a, b in zip(known[:-1], known[1:], strict=True):
        if not 3 <= b - a <= max(3, round(fps * .32)):
            continue
        velocity = (positions[b] - positions[a]) / (b - a)
        if np.linalg.norm(velocity) < 2:
            continue
        matches = {}
        for j in range(a, b + 1):
            expected = positions[a] + (j - a) * velocity
            close = rows[j][np.linalg.norm(rows[j] - expected, axis=1) < 6]
            if len(close) == 1:
                matches[j] = close[0]
        if a in matches and b in matches and len(matches) >= 4:
            for j, point in matches.items():
                if not np.isfinite(out[j]).all():
                    out[j], changed[j] = point, True
    return out, changed


def _chord_vote(rows, positions, a, b, i, fps):
    """Return the unique spot on this chord if another exposure confirms the flight."""
    velocity = (positions[b] - positions[a]) / (b - a)
    if not 2.2 < np.linalg.norm(velocity) * fps / 25 < 60:
        return None
    expected = positions[a] + (i - a) * velocity
    close = np.flatnonzero(np.linalg.norm(rows[i] - expected, axis=1) < 3.5)
    if len(close) != 1:
        return None
    for t in range(a + 1, b):
        if t != i:
            expected = positions[a] + (t - a) * velocity
            if np.count_nonzero(np.linalg.norm(rows[t] - expected, axis=1) < 5) == 1:
                return close[0]
    return None


def recover_neutral_flights(frames, positions, fps):
    """Fill short gaps where bright, desaturated ball pixels agree with multiple measured flight chords."""
    out = positions.copy()
    changed = np.zeros(len(out), bool)
    known = np.flatnonzero(np.isfinite(positions).all(axis=1))
    span = max(3, round(fps * .4))
    missing = [i for a, b in zip(known[:-1], known[1:], strict=True) if 1 < b - a <= span
               for i in range(a + 1, b)]
    if not missing:
        return out, changed
    search_near = np.zeros(len(out), bool)
    for i in missing:
        search_near[max(0, i - span):i + span + 1] = True
    rows = _measurements(frames, positions, known, fps, neutral=True, search_near=search_near)
    anchors = np.array([i for i in known if np.count_nonzero(np.linalg.norm(rows[i] - positions[i], axis=1) < 4) == 1])
    for i in missing:
        if not len(rows[i]):
            continue
        nearby = anchors[np.abs(anchors - i) < span]
        supported = set()
        # Extend a measured point by one exposure. Confirm the opposite flank persists for
        # three consecutive measured exposures, so scattered jersey or logo pixels cannot vote.
        for step in (-1, 1):
            anchor = i - step
            if anchor not in nearby:
                continue
            opposite = nearby[(nearby - i) * step >= 2][::step]
            previous, previous_spot, run = None, None, 0
            for other in opposite:
                a, b = sorted((anchor, other))
                spot = _chord_vote(rows, positions, a, b, i, fps)
                if spot is not None and spot == previous_spot and other == previous + step:
                    run += 1
                else:
                    run = int(spot is not None)
                if run >= 3:
                    supported.add(spot)
                previous, previous_spot = other, spot
        if len(supported) == 1:
            out[i], changed[i] = rows[i][supported.pop()], True
    return out, changed
