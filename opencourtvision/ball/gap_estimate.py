"""Short image-space ball estimates from a track's observed positions."""

import cv2
import numpy as np


def estimate_short_gaps(positions, fps, image_size):
    """Return a completed copy and an estimate mask. Observations stay intact.

    These locations describe a continuation of the observed motion. They carry
    no independent evidence of visibility, contact or bounce timing.
    """
    scale = np.asarray(image_size) / (960, 540)
    observed = positions / scale
    values = observed.copy()
    known = np.flatnonzero(np.isfinite(observed).all(axis=1))
    endpoints = np.append(known, len(positions))
    horizon = round(fps * 0.18)
    time = np.arange(-5.0, 1.0)
    for left, right in zip(endpoints[:-1], endpoints[1:], strict=True):
        if right - left <= 1 or left < 5:
            continue
        history = observed[left - 5:left + 1]
        if not np.isfinite(history).all():
            continue
        acceleration, velocity, intercept = np.polyfit(time, history, 2)
        fit = time[:, None] ** 2 * acceleration + time[:, None] * velocity + intercept
        error = np.linalg.norm(history - fit, axis=1).max()
        if error > 1.7 or np.linalg.norm(velocity) < 0.5:
            continue
        velocity[0] = np.diff(history[-3:, 0]).mean()
        for step in range(1, min(horizon + 1, right - left)):
            x, y = history[-1] + step * velocity
            y += step**2 * np.clip(acceleration[1], -1.5, 1.5)
            if not (2 <= x < 958 and 2 <= y < 538):
                break
            values[left + step] = (x, y)

    for left, right in zip(known[:-1], known[1:], strict=True):
        span = right - left
        if not 2 <= span <= fps * 0.30 or left < 2 or right + 2 >= len(positions):
            continue
        start, end = observed[[left, right]]
        tangents = np.array([start - observed[left - 2], observed[right + 2] - end]) / 2
        if not np.isfinite(tangents).all():
            continue
        step = (end - start) / span
        if np.linalg.norm(tangents - step, axis=1).max() > max(3, 0.8 * np.linalg.norm(step)):
            continue
        entry, exit = tangents * span
        for frame in range(left + 1, right):
            t = (frame - left) / span
            x, y = (
                (2 * t**3 - 3 * t**2 + 1) * start
                + (t**3 - 2 * t**2 + t) * entry
                + (-2 * t**3 + 3 * t**2) * end
                + (t**3 - t**2) * exit
            )
            if 2 <= x < 958 and 2 <= y < 538:
                values[frame] = (x, y)
    estimated = np.isfinite(values).all(axis=1) & ~np.isfinite(observed).all(axis=1)
    completed = positions.copy()
    completed[estimated] = values[estimated] * scale
    return completed, estimated


def support_estimates_with_image(frames, positions, estimates, estimated):
    """Look for a bright, compact transient near each predicted location."""
    refined = positions.copy()
    supported = np.zeros(len(positions), dtype=bool)
    for index in np.flatnonzero(estimated):
        if index < 3 or index + 3 >= len(frames):
            continue
        center = estimates[index]
        x, y = np.rint(center).astype(int)
        height, width = frames[index].shape[:2]
        x0, x1 = max(0, x - 11), min(width, x + 12)
        y0, y1 = max(0, y - 11), min(height, y + 12)
        patches = np.array([frames[index + offset][y0:y1, x0:x1] for offset in (-3, 0, 3)], dtype=np.float32)
        signal = 0.2 * patches[..., 0] + 0.4 * (patches[..., 1] + patches[..., 2])
        transient = cv2.GaussianBlur(np.minimum(signal[1] - signal[0], signal[1] - signal[2]), (3, 3), 0.7)
        compact = transient - cv2.GaussianBlur(transient, (9, 9), 2)
        yy, xx = np.ogrid[y0:y1, x0:x1]
        distance_squared = (xx - center[0]) ** 2 + (yy - center[1]) ** 2
        scores = np.where((distance_squared <= 25) & (transient >= 14) & (compact >= 9),
                          compact * np.exp(-distance_squared / 36), 0)
        if scores.max() >= 9:
            row, column = np.unravel_index(scores.argmax(), scores.shape)
            refined[index] = (x0 + column, y0 + row)
            supported[index] = True
    return refined, supported
