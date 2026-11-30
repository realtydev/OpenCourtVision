"""Follow measured flights across abrupt switches in a 960×540 source track."""

import cv2
import numpy as np


class _MovingComponents:
    """Query bright moving pixels near flight predictions only, reusing local tiles."""

    def __init__(self, frames):
        self.frames = frames
        self.tiles = {}

    def nearest(self, frame, target):
        height, width = self.frames[frame].shape[:2]
        x, y = target
        if not (-45 < x < width + 45 and -45 < y < height + 45):
            return np.inf, None
        tx, ty = int(x // 48) * 48, int(y // 48) * 48
        key = frame, tx, ty
        if key not in self.tiles:
            left, right = max(0, tx - 47), min(width, tx + 95)
            top, bottom = max(0, ty - 47), min(height, ty + 95)
            patches = [f[top:bottom, left:right] for f in self.frames[frame - 1:frame + 2]]
            if len(self.tiles) >= 768:
                del self.tiles[next(iter(self.tiles))]
            self.tiles[key] = _centres(patches) + (left, top)
        points = self.tiles[key]
        if not len(points):
            return np.inf, None
        delta = points - target
        squared = np.sum(delta * delta, axis=1)
        nearest = squared.argmin()
        return np.sqrt(squared[nearest]), points[nearest]


def _centres(patches):
    before, current, after = (cv2.cvtColor(p, cv2.COLOR_BGR2GRAY) for p in patches)
    change = np.minimum(cv2.subtract(current, before), cv2.subtract(current, after))
    blue, green, red = cv2.split(patches[1])
    yellow = (cv2.subtract(green, blue) > 15) & (cv2.subtract(red, blue) > 8)
    mask = ((yellow & (green > 95) & (change >= 8)) | ((current > 135) & (change >= 28))).astype(np.uint8)
    _, _, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    width, height, area = stats[1:, 2:].T
    keep = (area >= 2) & (area <= 110) & (np.maximum(width, height) <= 25)
    keep &= np.maximum(width, height) <= 5 * np.minimum(width, height)
    return centroids[1:][keep] + 0.25


def _follow(components, start, point, velocity, step, count):
    samples = {}
    missing = 0
    for frame in range(start + step, start + step * 37, step):
        if not 0 < frame < count - 1:
            break
        gap = missing + 1
        target = point + velocity * gap
        distance, ball = components.nearest(frame, target)
        radius = np.clip(np.linalg.norm(velocity) * .85, 14, 20) * (1 + .35 * missing)
        if distance > radius:
            missing += 1
            if missing > 2:
                break
            continue
        samples[frame] = ball, distance
        velocity = .66 * (ball - point) / gap + .34 * velocity
        point = ball
        missing = 0
    return samples


def _abstentions(positions, jumps, measured):
    abstain = np.zeros(len(positions), bool)
    for left, right in zip(jumps, jumps[1:]):
        span = positions[left:right]
        if not 3 <= len(span) <= 24 or not np.isfinite(span).all():
            continue
        speed = np.linalg.norm(np.diff(span, axis=0), axis=1)
        displaced_line = measured[left:right].mean() >= .4 and np.ptp(span[:, 1]) <= 3
        boundary_jumps = np.linalg.norm(positions[[left, right]] - positions[[left-1, right-1]], axis=1)
        isolated = len(span) <= 9 and speed.mean() < 6 and boundary_jumps.min() > 175
        if displaced_line or isolated:
            abstain[left:right] = ~measured[left:right]
    return abstain


def recover_switch_flights(frames, positions):
    """Return positions and disjoint masks for measured replacements and abstentions."""
    positions = np.asarray(positions, dtype=float)
    count = len(positions)
    if count != len(frames) or positions.shape != (count, 2):
        raise ValueError("frames and positions must be aligned")
    if count and frames[0].shape[:2] != (540, 960):
        raise ValueError("switch recovery requires native 960×540 analysis frames")
    repaired = positions.copy()
    measured = np.zeros(count, bool)
    velocity = np.diff(positions, axis=0)
    speed = np.linalg.norm(velocity, axis=1)
    jumps = np.flatnonzero(speed > 75) + 1
    if not len(jumps):
        return repaired, measured, measured.copy()
    components = _MovingComponents(frames)
    best = np.zeros(count)
    best_crossings = np.full(count, count)
    near_jumps = np.zeros(count, dtype=bool)
    for jump in jumps:
        near_jumps[max(2, jump - 37):min(count - 2, jump + 38)] = True
    for i in np.flatnonzero(near_jumps):
        if not 7.5 <= speed[i - 1] <= 47.5:
            continue
        if any(components.nearest(j, positions[j])[0] > 4 for j in (i, i-1)):
            continue
        for step, start in ((1, i), (-1, i-1)):
            samples = _follow(components, start, positions[start], velocity[i-1] * step, step, count)
            if len(samples) < 5:
                continue
            path = np.array([positions[start], *(xy for xy, _ in samples.values())])
            length = np.linalg.norm(np.diff(path, axis=0), axis=1).sum()
            if np.linalg.norm(path[-1] - path[0]) < .78 * length:
                continue
            quality = len(samples) / (1 + np.mean([d for _, d in samples.values()]) / 3.5)
            previous = start
            crossings = 0
            for k, (ball, _) in samples.items():
                if not np.isfinite(positions[k]).all():
                    continue
                distance = np.linalg.norm(ball - positions[k])
                if distance < 12.5:
                    crossings = 0
                else:
                    crossings += np.count_nonzero((jumps > min(k, previous)) & (jumps <= max(k, previous)))
                previous = k
                # Rank a route across one discontinuity over a competing route
                # that has to cross several distinct objects before this frame.
                if not crossings or crossings > best_crossings[k] or distance <= 10:
                    continue
                if crossings == best_crossings[k] and quality <= best[k]:
                    continue
                nearby = positions[max(0, k-3):k+4]
                nearby = nearby[np.linalg.norm(nearby - positions[k], axis=1) < 45]
                isolated = min(speed[k-1], speed[k]) > 75 and np.isfinite(speed[k-1:k+1]).all()
                if isolated or (len(nearby) >= 4 and np.ptp(nearby[:, 1]) < 2.5):
                    repaired[k], best[k], measured[k] = ball, quality, True
                    best_crossings[k] = crossings
    for k in range(1, count - 1):
        if not (speed[k-1] >= 75 and speed[k] >= 75):
            continue
        before, after = positions[k-1], positions[k+1]
        if np.linalg.norm(after - before) <= 80:
            distance, ball = components.nearest(k, (before + after) * .5)
            if distance < 11:
                repaired[k], measured[k] = ball, True
    abstain = _abstentions(positions, jumps, measured)
    repaired[abstain] = np.nan
    return repaired, measured, abstain
