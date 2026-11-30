"""Refine detector centers on fast, motion-blurred tennis balls."""

import cv2
import numpy as np


def _transient_patch(frames, i, center, radius, lag, unit):
    height, width = frames[i].shape[:2]
    x, y = np.rint(center).astype(int)
    left, right = max(0, x - radius), min(width, x + radius + 1)
    top, bottom = max(0, y - radius), min(height, y + radius + 1)
    if left >= right or top >= bottom:
        return None
    region = np.s_[top:bottom, left:right]

    def gray_patch(j):
        patch = frames[j][region]
        if patch.ndim == 3:
            patch = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        return patch.astype(np.float32)

    now = gray_patch(i)
    before = gray_patch(max(0, i - lag))
    after = gray_patch(min(len(frames) - 1, i + lag))
    background = np.maximum(np.maximum(before, after), cv2.GaussianBlur(now, (0, 0), 2.3 * unit))
    return now - background, left, top


def _streak_velocities(positions, unit, fps):
    """Average the adjacent, plausible displacements that point in the same direction."""
    steps = np.diff(positions, axis=0)
    speeds = np.linalg.norm(steps, axis=1)
    usable = (speeds > 3 * unit) & (speeds < 1900 * unit / fps)
    steps = np.where(usable[:, None], steps, 0)
    velocities = np.zeros_like(positions, dtype=np.result_type(steps, np.float32))
    velocities[1:] += steps
    velocities[:-1] += steps
    both = usable[:-1] & usable[1:]
    center = velocities[1:-1]
    center[both] *= .5
    center[both & ((steps[:-1] * steps[1:]).sum(axis=1) <= 0)] = 0
    return velocities


def refine_streak_centers(frames, positions, fps):
    """Blend a detector point with the center of an elongated transient along its flight.

    A network trained on a small ball can peak near either end of a long exposure.
    Neighboring observations give its direction. Only a spatially bright streak that
    disappears in both neighboring images supplies an independent center measurement.
    """
    if len(frames) != len(positions) or not np.isfinite(fps) or fps <= 0:
        raise ValueError("one position per frame and a positive frame rate are required")
    out = positions.copy()
    changed = np.zeros(len(out), dtype=bool)
    if not len(out):
        return out, changed
    unit = frames[0].shape[1] / 960
    radius = max(4, round(17 * unit))
    lag = max(1, round(fps * .12))
    velocities = _streak_velocities(positions, unit, fps)
    speeds = np.linalg.norm(velocities, axis=1)
    for i in np.flatnonzero(speeds >= 6 * unit):
        point = positions[i]
        speed = speeds[i]
        vx, vy = velocities[i] / speed
        patch = _transient_patch(frames, i, point, radius, lag, unit)
        if patch is None:
            continue
        signal, left, top = patch
        yy = np.arange(top, top + signal.shape[0])[:, None]
        xx = np.arange(left, left + signal.shape[1])
        dx, dy = xx - point[0], yy - point[1]
        along, across = dx * vx + dy * vy, -dx * vy + dy * vx
        aperture = (np.abs(along) < min(.62 * speed + 3 * unit, 15 * unit)) & (np.abs(across) < 3.2 * unit)
        response = np.where(aperture, signal, 0)
        peak = response.max()
        if peak < 6:
            continue
        weights = np.maximum(0, response - max(3, .18 * peak))
        weights /= weights.sum()
        along_sigma = np.sqrt(np.sum(weights * (along - np.sum(weights * along)) ** 2))
        across_sigma = np.sqrt(np.sum(weights * (across - np.sum(weights * across)) ** 2))
        if along_sigma < max(2 * unit, 2.5 * across_sigma):
            continue
        # The detector remains informative when part of a faint streak disappears.
        offset = np.array([np.sum(weights * dx), np.sum(weights * dy)])
        out[i] = point + .65 * offset
        changed[i] = bool(np.any(out[i] != point))
    return out, changed


def _measure_spot(frames, i, center, lag, unit):
    patch = _transient_patch(frames, i, center, max(3, round(10 * unit)), lag, unit)
    if patch is None:
        return None
    signal, left, top = patch
    yy = np.arange(top, top + signal.shape[0])[:, None]
    xx = np.arange(left, left + signal.shape[1])
    distance_sq = ((xx - center[0]) ** 2 + (yy - center[1]) ** 2) / unit ** 2
    score = np.where(distance_sq < 25, signal / (1 + distance_sq / 12), 0)
    y, x = np.unravel_index(score.argmax(), score.shape)
    return np.array([left + x, top + y]) if score[y, x] >= 14 else None


def _confirmed_bridges(frames, positions, fps):
    unit = frames[0].shape[1] / 960
    lag = max(1, round(fps * .12))
    known = np.isfinite(positions).all(axis=1)
    steps = np.diff(positions, axis=0)
    # The middle velocity of each two-step run seeds a search only at a disruption.
    velocities = .5 * (steps[:-2] + steps[1:-1])
    speeds = np.linalg.norm(velocities, axis=1) * fps / (25 * unit)
    coherent = np.linalg.norm(steps[:-2] - steps[1:-1], axis=1) <= 4 * unit
    disrupted = ~(np.linalg.norm(steps[2:] - velocities, axis=1) < 6 * unit)
    for start in np.flatnonzero(coherent & (speeds > .8) & (speeds < 15) & disrupted):
        anchor = start + 2
        velocity = velocities[start]
        last = positions[anchor]
        path = []
        confirmations = 0
        for i in range(anchor + 1, min(len(positions), anchor + max(4, round(.6 * fps)) + 1)):
            point = _measure_spot(frames, i, last + velocity, lag, unit)
            if point is None:
                break
            velocity = .4 * velocity + .6 * (point - last)
            last = point
            path.append(point)
            confirmations = confirmations + 1 if np.linalg.norm(point - positions[i]) < 4.5 * unit else 0
            if confirmations == 2:
                for j, candidate in enumerate(path[:-2], anchor + 1):
                    if not known[j] or np.linalg.norm(candidate - positions[j]) >= 8 * unit:
                        yield j, candidate
                break


def bridge_transient_positions(frames, positions, fps):
    """Follow a disrupted track through measured bright spots until two detector points agree.

    Work in both time directions. A missing spot ends a search. Extrapolation alone
    never supplies a position, and paths that fail to rejoin the detector are discarded.
    """
    if len(frames) != len(positions) or not np.isfinite(fps) or fps <= 0:
        raise ValueError("one position per frame and a positive frame rate are required")
    out = positions.copy()
    changed = np.zeros(len(out), dtype=bool)
    if len(out) < 6:
        return out, changed
    disputed = changed.copy()
    tolerance = 4.5 * frames[0].shape[1] / 960
    for step in (1, -1):
        for j, point in _confirmed_bridges(frames[::step], positions[::step], fps):
            i = j if step == 1 else len(out) - 1 - j
            if changed[i] and np.linalg.norm(out[i] - point) > tolerance:
                disputed[i] = True
            if not changed[i]:
                out[i] = point
                changed[i] = True
    out[disputed] = positions[disputed]
    changed[disputed] = False
    return out, changed
