"""Follow measured pixels across a track switch or a lob crossing the top of a fixed camera."""

from functools import lru_cache
from itertools import product

import cv2
import numpy as np


def _spots(frames, i, x, y, radius, *, border=False):
    """Compact bright components relative to the same patch two exposures before and after."""
    h, w = frames[i].shape[:2]
    left, top = max(0, x - radius), max(0, y - radius)
    right, bottom = min(w, x + radius + 1), min(h, y + radius + 1)
    if left >= right or top >= bottom:
        return []
    patch = np.s_[top:bottom, left:right]
    before, now, after = [cv2.cvtColor(frames[t][patch], cv2.COLOR_BGR2GRAY)
                          for t in (max(0, i - 2), i, min(len(frames) - 1, i + 2))]
    delta = cv2.min(cv2.subtract(now, before), cv2.subtract(now, after))
    mask = delta > 12 if border else delta >= 26
    _, labels, stats, centers = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    result = []
    for label, ((u, v, width, height, area), center) in enumerate(zip(stats[1:], centers[1:], strict=True), 1):
        if border:
            if not (3 <= area <= 80 and max(width, height) <= 16):
                continue
        elif not (2 <= area <= 100 and min(width, height) >= 2 and max(width, height) <= 21
                  and area >= .25 * width * height and u > 0 and v > 0
                  and u + width < right - left and v + height < bottom - top):
            continue
        region = np.s_[v:v + height, u:u + width]
        peak = int(delta[region][labels[region] == label].max())
        if peak >= (27 if border else 44):
            result.append((center + [left, top], peak))
    if border:
        return result
    # A ball overlapping a moving court line may be embedded in a larger component.
    response = cv2.GaussianBlur(delta, (3, 3), .7).astype(float)
    response -= .6 * cv2.GaussianBlur(response, (0, 0), 2.)
    peaks = (response >= 14) & (response == cv2.dilate(response, np.ones((5, 5), np.uint8)))
    for v, u in zip(*np.where(peaks), strict=True):
        if 0 < u < right - left - 1 and 0 < v < bottom - top - 1:
            point = np.array([left + u, top + v])
            if not any(np.linalg.norm(point - other) < 3 for other, _ in result):
                result.append((point, min(160., 2 * response[v, u])))
    return result


def _velocity(positions, i, direction, fps):
    indices = i - direction * np.arange(4)
    if indices.min() < 0 or indices.max() >= len(positions):
        return None
    history = positions[indices]
    velocity = (history[0] - history[-1]) / 3
    speed = np.linalg.norm(velocity)
    if (2.4 * 25 / fps < speed < 75 * 25 / fps
            and np.linalg.norm(np.diff(history, axis=0) + velocity, axis=1).max() <= max(3.5, .24 * speed)):
        return velocity
    return None


def _walk(spots, positions, start, stop, velocity, fps):
    """Follow a small set of observed spots, including flights changing vertical speed at contact."""
    direction = 1 if start < stop else -1
    beam = [(0., positions[start], velocity, [])]
    paths = {}
    for duration in range(1, min(abs(stop - start), 17, round(.65 * fps)) + 1):
        i = start + direction * duration
        proposals = []
        for total, previous, velocity, path in beam:
            speed = np.linalg.norm(velocity)
            if speed < 1.5:
                continue
            rebound = (velocity * [.85, -.4], velocity * [.85, .12])
            seeds = [velocity]
            if abs(velocity[1]) > .45 * speed and speed > 8:
                seeds.extend(rebound)
            radius = int(np.clip(9 + .25 * speed, 10, 24))
            seen = []
            for seed in seeds:
                for point, peak in spots(i, *np.rint(previous + seed).astype(int), radius):
                    if any(np.linalg.norm(point - other) < 1.5 for other in seen):
                        continue
                    seen.append(point)
                    movement = point - previous
                    if not 1.5 <= np.linalg.norm(movement) <= max(2 * speed, speed + 16):
                        continue
                    residual = np.linalg.norm(movement - velocity) / max(5, .32 * speed)
                    at_contact = min(np.linalg.norm(movement - v) for v in rebound) / max(5, .42 * speed)
                    penalty = min(residual, 1.25 + at_contact)
                    if penalty <= 2.5:
                        score = total + 2.5 + .004 * min(peak, 160) - penalty
                        proposals.append((score, point, .15 * velocity + .85 * movement, path + [(i, point)]))
        beam = []
        for candidate in sorted(proposals, key=lambda row: -row[0]):
            if all(np.linalg.norm(candidate[1] - row[1]) > 2.5 for row in beam):
                beam.append(candidate)
                if len(beam) == 4:
                    break
        if not beam:
            break
        paths[i] = beam
    return paths


def repair_track_switches(frames, positions, fps):
    """Replace a distant tracklet only when independent searches from both original flights meet in the image."""
    out = positions.copy()
    changed = np.zeros(len(out), bool)
    known = np.flatnonzero(np.isfinite(positions).all(axis=1))
    dt = np.diff(known)
    jumps = np.flatnonzero((dt <= 3) & (np.linalg.norm(np.diff(positions[known], axis=0), axis=1) > 110 * 25 / fps * dt))

    @lru_cache(maxsize=768)
    def spots(i, x, y, radius):
        return _spots(frames, i, x, y, radius)

    for index, jump in enumerate(jumps):
        start = known[jump]
        incoming = _velocity(positions, start, 1, fps)
        if incoming is None:
            continue
        for back in jumps[index + 1:]:
            end = known[back + 1]
            if end - start > .8 * fps:
                break
            if end - start < 4:
                continue
            outgoing = _velocity(positions, end, -1, fps)
            if outgoing is None:
                continue
            interior = np.arange(start + 1, end)
            chord = positions[start] + ((interior - start) / (end - start))[:, None] * (positions[end] - positions[start])
            if (np.linalg.norm(positions[interior] - chord, axis=1) > 110).mean() < .5:
                continue
            left = _walk(spots, positions, start, end - 1, incoming, fps)
            right = _walk(spots, positions, end, start + 1, outgoing, fps)
            best, route = -np.inf, []
            for i in sorted(left.keys() & right.keys()):
                for (a, u, _, head), (b, v, _, tail) in product(left[i], right[i]):
                    distance = np.linalg.norm(u - v)
                    if min(len(head), len(tail)) < 2 or distance > 4 or min(a / len(head), b / len(tail)) < 1.7:
                        continue
                    score = a + b - .5 * distance
                    if score > best:
                        best, route = score, head + tail
            for i, point in route:
                if not np.isfinite(positions[i]).all() or np.linalg.norm(positions[i] - point) > 5:
                    out[i], changed[i] = point, True
    return out, changed


def _edge_spot(frames, i, center, radius):
    candidates = _spots(frames, i, *np.rint(center).astype(int), radius, border=True)
    if candidates:
        closest, _ = min(candidates, key=lambda row: np.linalg.norm(row[0] - center))
        if np.linalg.norm(closest - center) <= radius - 1:
            return closest
    return None


def _visible_crossings(frames, positions, fps, direction):
    n = len(positions)
    for base in np.flatnonzero((positions[:, 1] >= 0) & (positions[:, 1] < frames[0].shape[0] * .09)):
        idx = base - direction * np.arange(3, -1, -1)
        next_frame = base + direction
        if idx.min() < 0 or idx.max() >= n or not 0 <= next_frame < n:
            continue
        history = positions[idx]
        if not np.isfinite(history).all():
            continue
        velocity = np.median(np.diff(history, axis=0), axis=0)
        speed = np.linalg.norm(velocity)
        if velocity[1] > -2.5 * 25 / fps or speed > 60 * 25 / fps or history[-1, 1] + 5 * velocity[1] > 8:
            continue
        if np.linalg.norm(positions[next_frame] - history[-1] - velocity) < max(8, 1.2 * speed):
            continue
        measured = [_edge_spot(frames, j, positions[j], max(5, round(.15 * speed) + 4)) for j in idx]
        if measured[-1] is None or sum(q is not None for q in measured) < 3:
            continue
        history = np.array([q if q is not None else previous for q, previous in zip(measured, history, strict=True)])
        delta = np.diff(history, axis=0)
        velocity = np.median(delta, axis=0)
        speed = np.linalg.norm(velocity)
        if velocity[1] > -2 * 25 / fps or history[-1, 1] + 5 * velocity[1] > 6:
            continue
        # Allow one contaminated pixel measurement or uneven spacing between recorded exposures.
        line = np.linspace(history[0], history[-1], len(history))
        fitted = (np.linalg.norm(history - line, axis=1) <= 4).sum() >= 3 and history[0, 1] - history[-1, 1] > 7
        along = delta @ velocity / speed**2
        collinear = np.all((along >= .15) & (along <= 2.7)) and np.linalg.norm(delta - along[:, None] * velocity, axis=1).max() <= 4
        if not (fitted or collinear) or np.linalg.norm(positions[next_frame] - history[-1] - velocity) < max(8, 1.2 * speed):
            continue
        point = history[-1]
        for offset in range(5):
            i = base + direction * offset
            if point[1] <= 10 and point[1] + velocity[1] <= 1.5:
                yield i, point, velocity * direction
                break
            if not 0 <= i + direction < n:
                break
            following = _edge_spot(frames, i + direction, point + velocity, max(5, round(.3 * speed) + 4))
            if following is None or following[1] > point[1] - 1.5:
                break
            velocity = .3 * velocity + .7 * (following - point)
            point = following


def suppress_visible_edge_crossings(frames, positions, fps):
    """Discard interior switches when measured ball pixels establish both ends of an offscreen flight."""
    removed = np.zeros(len(positions), bool)
    exits = list(_visible_crossings(frames, positions, fps, 1)) if len(positions) else []
    if exits:
        entries = list(_visible_crossings(frames, positions, fps, -1))
        for start, leaving, outgoing in exits:
            for end, arriving, incoming in entries:
                gap = end - start
                if not 3 <= gap <= 2.5 * fps:
                    continue
                drift = (arriving[0] - leaving[0]) / gap
                if max(abs(outgoing[0] - drift), abs(incoming[0] - drift)) <= 2.5 * 25 / fps + .4 * abs(drift):
                    interior = slice(start + 1, end)
                    removed[interior] |= positions[interior, 1] > 20
                    break
    out = positions.copy()
    out[removed] = np.nan
    return out, removed
