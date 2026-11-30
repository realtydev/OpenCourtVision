"""Recover short ball flights by following local moving pixels from detector observations."""

from functools import lru_cache

import cv2
import numpy as np

from benchmarks.ball_color import _sample


def _confidence(peaks, point, radius):
    dx = peaks[:, 0] - point[0]
    dy = peaks[:, 1] - point[1]
    nearby = dx * dx + dy * dy <= radius ** 2
    return peaks[nearby, 2].max(initial=0.)


def _clip_color(frames, positions, peaks, unit):
    samples = []
    radius = max(2, round(4 * unit))
    for i in range(3, len(frames) - 3, 4):
        point = positions[i]
        if np.isfinite(point).all() and _confidence(peaks[i], point, 5 * unit) >= .35:
            strength, chroma = _sample(frames, i, point, radius)
            if strength > 10:
                samples.append(chroma)
    if len(samples) < 6:
        return np.zeros(2), np.full(2, np.inf)
    center = np.median(samples, axis=0)
    spread = 1.4826 * np.median(np.abs(samples - center), axis=0)
    return center, np.maximum(24, spread)


def _anchors(track, unit):
    """Fit a velocity to agreeing observations in the last six frames."""
    # Score all six earlier observations together, oldest first to preserve ties.
    ends = np.arange(3, len(track) - 1)
    lag = np.arange(6, 0, -1)
    earlier = ends[:, None] - lag
    offset = track[ends, None] - track[np.maximum(0, earlier)]
    slopes = offset / lag[:, None]
    slopes[earlier < 0] = np.nan
    delta = slopes[:, :, None] - slopes[:, None, :]
    agree = np.sum(delta ** 2, axis=-1) < (2.8 * unit) ** 2
    votes = agree.sum(axis=-1)
    rows = np.arange(len(ends))
    winners = votes.argmax(axis=1)
    counts = votes[rows, winners]
    winners[counts == 1] = len(lag) - 1
    fit = agree[rows, winners]
    denominator = (fit * lag ** 2).sum(axis=1)
    has_fit = denominator > 0
    numerator = (np.where(fit[:, :, None], offset, 0) * lag[:, None]).sum(axis=1)
    velocity = numerator / np.maximum(1, denominator[:, None])
    speed = np.linalg.norm(velocity, axis=1)
    error = np.linalg.norm(track[ends + 1] - track[ends] - velocity, axis=1)
    disrupted = ~(error < np.maximum(4 * unit, .25 * speed))
    for row in np.flatnonzero(has_fit & (speed > 3.2 * unit) & (speed < 65 * unit) & disrupted):
        yield ends[row], velocity[row]


def _patch_candidates(frames, i, x, y, radius, color, spread):
    height, width = frames[i].shape[:2]
    left, right = max(0, x - radius), min(width, x + radius + 1)
    top, bottom = max(0, y - radius), min(height, y + radius + 1)
    if left >= right or top >= bottom:
        return None
    tile = np.s_[top:bottom, left:right]
    now = frames[i][tile]
    gray = cv2.cvtColor(now, cv2.COLOR_BGR2GRAY)
    previous = cv2.cvtColor(frames[max(0, i - 3)][tile], cv2.COLOR_BGR2GRAY)
    following = cv2.cvtColor(frames[min(i + 3, len(frames) - 1)][tile], cv2.COLOR_BGR2GRAY)
    motion = cv2.min(cv2.subtract(gray, previous), cv2.subtract(gray, following))
    smooth = cv2.GaussianBlur(motion, (3, 3), .8).astype(float)
    contrast = smooth - .5 * cv2.GaussianBlur(smooth, (0, 0), 2.7)
    # Both penalties are at least one, so only these pixels can continue a flight.
    v, u = np.nonzero(contrast >= 4)
    b, g, r = now[v, u].astype(np.int16).T
    bg_error = (g - b - color[0]) / spread[0]
    gr_error = (r - g - color[1]) / spread[1]
    color_penalty = 1 + .4 * (bg_error * bg_error + gr_error * gr_error)
    return u + left, v + top, contrast[v, u] / color_penalty


def _measure(patch_candidates, i, center, radius):
    x, y = np.rint(center).astype(int)
    candidates = patch_candidates(i, x, y, radius)
    if candidates is None:
        return None, 0.
    x, y, response = candidates
    if not len(response):
        return center, 0.
    displacement = (x - center[0]) ** 2 + (y - center[1]) ** 2
    score = response / (1 + displacement / (.85 * radius) ** 2)
    best = score.argmax()
    return np.array([x[best], y[best]]), score[best]


def _proposals(frames, positions, peaks, unit, supported):
    color, spread = _clip_color(frames, positions, peaks, unit)

    # Nearby flights often query the same integer patch with different subpixel centers.
    @lru_cache(maxsize=128)
    def patch_candidates(i, x, y, radius):
        return _patch_candidates(frames, i, x, y, radius, color, spread)

    votes = [[] for _ in frames]
    for direction in (-1, 1):
        track = positions[::direction]
        protected = supported[::direction]
        for end, velocity in _anchors(track, unit):
            if protected[end + 1:end + 12].all():
                continue
            last = track[end]
            path = []
            skipped = False
            for step in range(1, min(len(frames) - end, 12)):
                index = end + step if direction > 0 else len(frames) - 1 - end - step
                center = last + velocity
                radius = max(1, int(min(22 * unit, max(8 * unit, .48 * np.hypot(*velocity)))))
                point, strength = _measure(patch_candidates, index, center, radius)
                if strength < 4:
                    if skipped or point is None:
                        break
                    skipped, last = True, center
                    continue
                confidence = _confidence(peaks[index], point, 5 * unit)
                path.append((index, point, strength, confidence, step))
                velocity = .28 * velocity + .72 * (point - last)
                last = point
            if len(path) < 2:
                continue
            for j, (index, point, strength, confidence, step) in enumerate(path):
                if any(other[3] >= .04 for other in path[max(0, j - 2):j + 3]):
                    votes[index].append((point, strength * (1 + 2 * min(confidence, .65)), direction, step))
    return votes


def _supported(positions, unit):
    """Protect observations on a locally consistent flight in either direction."""
    supported = np.zeros(len(positions), dtype=bool)
    for direction in (-1, 1):
        steps = np.diff(positions[::direction], axis=0)
        consistent = np.linalg.norm(steps[:-2] - .5 * (steps[1:-1] + steps[2:]), axis=1) < 4 * unit
        consistent &= np.linalg.norm(steps[1:-1] - steps[2:], axis=1) < 6 * unit
        supported[::direction][:-3] |= consistent
    return supported


def recover_flight_observations(frames, positions, peak_rows):
    """Replace inconsistent centers and fill gaps with measured moving pixels.

    Follow a short flight from each side of a discontinuity. Existing observations
    with both motion and network support need corroboration to replace them. A
    gap needs a nearby neural peak or several agreeing searches, one of which
    starts within two frames. No coordinates from skipped frames are returned.
    """
    if len(frames) != len(positions) or len(frames) != len(peak_rows):
        raise ValueError("frames, positions and peaks must have matching lengths")
    out = positions.copy()
    changed = np.zeros(len(positions), dtype=bool)
    if len(frames) < 4:
        return out, changed
    unit = frames[0].shape[1] / 960
    peaks = [np.asarray(row).reshape(-1, 3) for row in peak_rows]
    supported = _supported(positions, unit)
    for i, votes in enumerate(_proposals(frames, positions, peaks, unit, supported)):
        if not votes or supported[i]:
            continue
        points = np.array([v[0] for v in votes])
        agree = np.linalg.norm(points[:, None] - points, axis=2) < 5 * unit
        scores = np.array([v[1] for v in votes]) * (1 + .25 * agree.sum(axis=1))
        best = scores.argmax()
        point, strength, _, _ = votes[best]
        distance = np.linalg.norm(positions[i] - point)
        if distance < 4 * unit or (distance < 18 * unit and _confidence(peaks[i], positions[i], 5 * unit) > .35):
            continue
        confidence = _confidence(peaks[i], point, 6 * unit)
        agreeing = [v for v, close in zip(votes, agree[best], strict=True) if close]
        corroborated = len(agreeing) >= 3 and min(v[3] for v in agreeing) <= 2
        if np.isfinite(distance):
            if confidence < .08 and len({v[2] for v in agreeing}) < 2:
                contrast, _ = _sample(frames, i, positions[i], max(2, round(4 * unit)))
                if contrast > 18:
                    continue
        elif (confidence < .10 or strength < 14) and not corroborated:
            continue
        if strength >= 6 and (strength >= 14 or confidence >= .08 or corroborated):
            out[i], changed[i] = point, True
    return out, changed
