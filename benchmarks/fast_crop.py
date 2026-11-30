"""Recover small rebounds in fixed-camera footage using local motion during detector gaps."""

from typing import NamedTuple

import cv2
import numpy as np

from benchmarks.crop_recovery import _rebound_candidates, _runs


def _forecast(track, steps):
    """Fit pinhole projection of constant depth velocity and a ballistic vertical arc.

    The horizontal coordinate has the form a + b/(t-origin). Use it to estimate the
    depth term, then fit vertical position with an additional linear term for gravity.
    """
    times = np.arange(len(track), dtype=float)
    origins = np.arange(-85, -10, 2, dtype=float)
    depth = 1 / (times - origins[:, None])
    centered = depth - depth.mean(axis=1, keepdims=True)
    horizontal = track[:, 0] - track[:, 0].mean()
    slopes = (centered @ horizontal) / (centered ** 2).sum(axis=1)
    errors = ((centered * slopes[:, None] - horizontal) ** 2).sum(axis=1)
    best = np.argmin(errors)
    future = times[-1] + np.arange(1, steps + 1)
    future_depth = 1 / (future - origins[best])
    x = track[:, 0].mean() + slopes[best] * (future_depth - depth[best].mean())
    basis = np.column_stack((depth[best], times, np.ones_like(times)))
    a, b, c = np.linalg.lstsq(basis, track[:, 1], rcond=None)[0]
    return np.column_stack((x, a * future_depth + b * future + c))


def _motion_peaks(frames, index, center):
    """Find transient bright spots near the projected ball, retaining the intensity image."""
    height, width = frames[index].shape[:2]
    cx, cy = np.rint(center).astype(int)
    left, right = max(0, cx - 22), min(width, cx + 23)
    top, bottom = max(0, cy - 22), min(height, cy + 23)
    if right - left < 5 or bottom - top < 5:
        return None

    def patch(frame):
        roi = frames[frame][top:bottom, left:right]
        return cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi

    current = patch(index)
    before = patch(max(0, index - 5))
    after = patch(min(len(frames) - 1, index + 5))
    signal = np.minimum(cv2.subtract(current, before), cv2.subtract(current, after))
    signal = cv2.GaussianBlur(signal, (3, 3), 0.55)
    signal = cv2.subtract(signal, cv2.GaussianBlur(signal, (9, 9), 2))
    ys, xs = np.nonzero((signal > 5) & (signal == cv2.dilate(signal, None)))
    return np.column_stack((xs + left, ys + top)), signal[ys, xs], signal, (left, top)


class _Path(NamedTuple):
    point: np.ndarray
    velocity: np.ndarray
    score: float
    missing: int
    observations: tuple


def _refine(point, signal, offset):
    """Subpixel intensity centroid for a measured peak."""
    x, y = point - offset
    patch = signal[y - 2:y + 3, x - 2:x + 3]
    if patch.shape != (5, 5):
        return point
    weights = np.maximum(patch - signal[y, x] * 0.35, 0)
    axis = np.arange(-2, 3)
    return point + np.array([weights.sum(axis=0) @ axis, weights.sum(axis=1) @ axis]) / weights.sum()


def _follow(frames, track, start, steps):
    """Follow competing velocity-consistent paths, allowing short occlusions."""
    velocity = np.polyfit(np.arange(13), track[-13:], 1)[0]
    paths = [_Path(track[-1], velocity, 0, 0, ())]
    for index, center in enumerate(_forecast(track, steps), start):
        peaks = _motion_peaks(frames, index, center)
        if peaks is None:
            break
        points, strengths, signal, offset = peaks
        proposals = []
        for path in paths:
            expected = path.point + path.velocity
            errors = ((points - expected) ** 2).sum(axis=1)
            for hit in np.flatnonzero(errors < 14):
                point = points[hit]
                drift = min(12, np.linalg.norm(point - center))
                score = path.score + np.log1p(strengths[hit] / 6) - 0.44 * errors[hit] - 0.22 * drift
                velocity = 0.68 * path.velocity + 0.32 * (point - path.point)
                observation = _refine(point, signal, offset)
                proposals.append(_Path(point, velocity, score, 0, (*path.observations, observation)))
            if path.missing < 7:
                score = path.score - 0.55 - 0.15 * min(12, np.linalg.norm(expected - center))
                proposals.append(_Path(expected, path.velocity, score, path.missing + 1, (*path.observations, (np.nan, np.nan))))
        if not proposals:
            break
        paths = []
        seen = set()
        for path in sorted(proposals, key=lambda p: p.score, reverse=True):
            key = tuple(np.rint(np.r_[path.point, path.velocity] * 1.25))
            if key not in seen:
                paths.append(path)
                seen.add(key)
                if len(paths) == 8:
                    break
    return np.asarray(paths[0].observations).reshape(-1, 2)


def recover_from_fast_crop(frames, positions, bounces, fps):
    """Add only observed positions on a continuous, previously missed rebound.

    Start a small pixel search after a sustained low-speed track disappears. Require
    continuous measured descent and ascent before accepting new positions or a bounce.
    """
    result = positions.copy()
    recovered = np.zeros(len(result), dtype=bool)
    events = list(bounces)
    known = np.isfinite(positions).all(axis=1)
    for gap in _runs(~known):
        if len(gap) < 7:
            continue
        start = int(gap[0])
        first = start - 1
        while first > 0 and start - first < 35 and known[first - 1] and np.linalg.norm(positions[first - 1] - positions[first]) <= 8:
            first -= 1
        if start - first < 13:
            continue
        track = positions[first:start]
        observed = _follow(frames, track, start, min(len(gap), round(fps * 0.57)))
        for run in _runs(np.isfinite(observed).all(axis=1)):
            for event in _rebound_candidates(start + run, observed[run], fps):
                if all(abs(event["frame"] - other["frame"]) >= 0.4 * fps for other in events):
                    event["source"] = "fast_crop"
                    events.append(event)
                    recovered[start + run] = True
                    result[start + run] = observed[run]
    return result, recovered, sorted(events, key=lambda event: event["frame"])
