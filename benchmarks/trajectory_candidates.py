"""Offline association of weak TrackNet peaks, using the cached network output."""

import cv2
import numpy as np


def trajectory_peaks(heatmap, scale):
    """Keep bounded, frame-space local maxima, including faint moving targets."""
    heatmap = np.asarray(heatmap, dtype=np.float32)
    local = cv2.dilate(heatmap, np.ones((5, 5), np.uint8))
    maxima = cv2.bitwise_and(cv2.compare(heatmap, local, cv2.CMP_EQ),
                             cv2.compare(heatmap, 0.01, cv2.CMP_GE))
    coordinates = cv2.findNonZero(maxima)
    if coordinates is None:
        return np.empty((0, 3), dtype=np.float32)
    xy = coordinates.reshape(-1, 2)
    power = heatmap[xy[:, 1], xy[:, 0]]
    order = np.argsort(-power, kind="stable")[:48]
    return np.column_stack((xy[order] * scale, power[order])).astype(np.float32)


def _emissions(frames, peaks, positions, unit):
    """Measure a small bright moving spot at each candidate in the original frames."""
    height, width = frames[0].shape[:2]
    # Read only the 5x5 patches used by the candidates.
    offset = np.arange(-2, 3)
    emissions = []
    for i, row in enumerate(peaks):
        xy = np.rint(row[:, :2]).astype(np.intp)
        x = np.clip(xy[:, 0, None, None] + offset, 0, width - 1)
        y = np.clip(xy[:, 1, None, None] + offset[:, None], 0, height - 1)
        intensity = []
        for frame in (max(i - 3, 0), i, min(i + 3, len(frames) - 1)):
            patch = frames[frame][y, x]
            # OpenCV handles BGR conversion and keeps each patch independent.
            gray = cv2.cvtColor(patch.reshape(-1, 5, 3), cv2.COLOR_BGR2GRAY) if len(xy) else np.empty((0, 5))
            intensity.append(gray.reshape(-1, 25).astype(np.int16))
        before, current, following = intensity
        motion = np.maximum(0, (current - np.maximum(before, following)).max(axis=1))
        score = np.log(row[:, 2] / 0.018) + 1.3 * np.log((12 + motion) / 40) - 0.4
        score += 0.4 * (np.linalg.norm(row[:, :2] - positions[i], axis=1) < 6 * unit)
        border = np.minimum(xy, [width - 1, height - 1] - xy).min(axis=1)
        emissions.append(score - 7 * (border < 4 * unit))
    return emissions


def _best_path(peaks, emissions, unit, fps):
    """Trace a maximum-score path with restart, skip and velocity-change costs."""
    cumulative, parent, velocity = [], [], []
    absent_score, absent_parent = 0.0, None
    for t, (row, emission) in enumerate(zip(peaks, emissions, strict=True)):
        if t and cumulative[-1].size:
            prev = int(cumulative[-1].argmax())
            stop_score = cumulative[-1][prev] - 12
            if stop_score > absent_score:
                absent_score, absent_parent = stop_score, (t - 1, prev)
        best = np.full(len(row), absent_score - 12)
        links = [absent_parent] * len(row)
        speed_xy = np.full((len(row), 2), np.nan, dtype=np.float32)
        for lag in range(1, min(t, 3) + 1):
            if not len(peaks[t - lag]) or not len(row):
                continue
            previous = peaks[t - lag]
            scale = fps / (30 * unit * lag)
            vx = (row[None, :, 0] - previous[:, None, 0]) * scale
            vy = (row[None, :, 1] - previous[:, None, 1]) * scale
            speed = cv2.magnitude(vx, vy)
            ax = vx - velocity[t - lag][:, None, 0]
            ay = vy - velocity[t - lag][:, None, 1]
            acceleration = np.where(np.isfinite(ax), cv2.magnitude(ax, ay), 0.1 * speed)
            # Cap the turn cost so a hit or bounce can reverse a trajectory.
            cost = np.minimum(12, (acceleration / 4) ** 1.1) + 0.001 * speed
            cost += 0.08 * np.maximum(0, speed - 50) + 1.5 * (speed < 0.6) + 1.5 * (lag - 1)
            options = cumulative[t - lag][:, None] - cost
            predecessors = options.argmax(axis=0)
            scores = options[predecessors, np.arange(len(row))]
            selected = np.flatnonzero(scores > best)
            best[selected] = scores[selected]
            speed_xy[selected, 0] = vx[predecessors[selected], selected]
            speed_xy[selected, 1] = vy[predecessors[selected], selected]
            for j in selected:
                links[j] = (t - lag, predecessors[j])
        cumulative.append(best + emission)
        parent.append(links)
        velocity.append(speed_xy)

    tail = absent_parent
    if cumulative[-1].size and cumulative[-1].max() > absent_score:
        tail = len(peaks) - 1, int(cumulative[-1].argmax())
    track = np.full((len(peaks), 2), np.nan)
    while tail is not None:
        t, j = tail
        track[t] = peaks[t][j, :2]
        tail = parent[t][j]
    return track


def _supported_observations(positions, unit, fps):
    """Protect fast observations with a consistent short-range flight path."""
    supported = np.zeros(len(positions), dtype=bool)
    for direction in (1, -1):
        steps = np.diff(positions[::direction], axis=0)
        speed = np.linalg.norm(steps[1:-1], axis=1)
        tolerance = np.maximum(4 * unit, 0.25 * speed)
        stable = np.linalg.norm(steps[1:-1] - steps[:-2], axis=1) <= tolerance
        near = np.linalg.norm(steps[2:] - steps[1:-1], axis=1) <= tolerance
        # Slow, coherent peaks can still be clutter moving with the camera.
        supported[::direction][3:] |= (speed >= 9 * unit * 30 / fps) & stable & near
    return supported


def reselect_trajectory(frames, peaks, positions, fps, *, protected=None):
    """Replace or add observations using agreement between forward and backward paths."""
    if len(frames) != len(peaks) or len(frames) != len(positions) or not np.isfinite(fps) or fps <= 0:
        raise ValueError("expected one peak row and position per frame, and a positive frame rate")
    out = positions.copy()
    changed = np.zeros(len(frames), dtype=bool)
    if not len(frames):
        return out, changed
    unit = frames[0].shape[1] / 960
    peaks = [np.asarray(row, dtype=np.float32).reshape(-1, 3) for row in peaks]
    emissions = _emissions(frames, peaks, positions, unit)
    forward = _best_path(peaks, emissions, unit, fps)
    reverse = _best_path(peaks[::-1], emissions[::-1], unit, fps)[::-1]
    agreement = np.linalg.norm(forward - reverse, axis=1) < 5 * unit
    shift = np.linalg.norm(forward - positions, axis=1)
    # Retain centers from the component decoder for modest, ambiguous disagreements.
    changed = agreement & (~np.isfinite(shift) | (shift < 3.75 * unit) | (shift > 12 * unit))
    changed &= ~((shift > 12 * unit) & _supported_observations(positions, unit, fps))
    changed &= np.any(forward != positions, axis=1)
    if protected is not None:
        changed &= ~np.asarray(protected, dtype=bool)
    out[changed] = forward[changed]
    return out, changed
