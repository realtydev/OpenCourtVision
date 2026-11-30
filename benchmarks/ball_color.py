"""Use moving pixels to learn the ball's colour and verify disputed TrackNet peaks."""

import cv2
import numpy as np


def _sample(frames, index, point, radius):
    """Measure chroma at the strongest transient bright spot near the model's centre."""
    frame = frames[index]
    h, w = frame.shape[:2]
    x, y = np.rint(point).astype(int)
    left, right = max(0, x - 2 * radius - 1), min(w, x + 2 * radius + 2)
    top, bottom = max(0, y - 2 * radius - 1), min(h, y + 2 * radius + 2)
    if left >= right or top >= bottom:
        return 0., np.zeros(2)
    region = np.s_[top:bottom, left:right]

    def gray(i):
        return cv2.cvtColor(frames[i][region], cv2.COLOR_BGR2GRAY)

    now = gray(index)
    light = cv2.min(cv2.subtract(now, gray(max(0, index - 3))),
                    cv2.subtract(now, gray(min(len(frames) - 1, index + 3))))
    surround = cv2.GaussianBlur(light, (0, 0), radius * .55)
    signal = light.astype(np.int16) - surround
    yy, xx = np.ogrid[top:bottom, left:right]
    signal[(xx - x) ** 2 + (yy - y) ** 2 >= radius ** 2] = -256
    v, u = np.unravel_index(np.argmax(signal), signal.shape)
    chroma = np.diff(frame[top + v, left + u].astype(float))
    return float(signal[v, u]), chroma


def _forecasts(positions, trusted, i, unit):
    """Project nearby consecutive observations from before and after the dispute."""
    estimates = []
    for direction in (-1, 1):
        for steps in range(1, 7):
            j = i + steps * direction
            k = j + direction
            if not 0 <= k < len(positions) or not (trusted[j] and trusted[k]):
                continue
            velocity = positions[j] - positions[k]
            if np.linalg.norm(velocity) <= 45 * unit:
                estimates.append((positions[j] + steps * velocity, (3 + 1.6 * steps) * unit))
                break
    return estimates


def refine_with_ball_color(frames, positions, peak_rows):
    """Return positions, a mask of new/replaced observations, and a mask of removals.

    Learn two colour differences from strong detector observations in this clip. Reject
    repeatedly inconsistent observations on the same local track. Replace an observation
    or fill a gap only with a measured, colour-compatible peak near a projected track.
    """
    out = positions.copy()
    observed = np.zeros(len(positions), dtype=bool)
    removed = observed.copy()
    if not len(frames) or frames[0].ndim != 3 or frames[0].shape[2] != 3:
        return out, observed, removed
    if len(positions) != len(frames) or len(peak_rows) != len(frames):
        raise ValueError("positions and peak rows must span the supplied frames")
    unit = frames[0].shape[1] / 960
    radius = max(2, round(4 * unit))
    known = np.isfinite(positions).all(axis=1)
    strength = np.zeros(len(frames))
    chroma = np.zeros((len(frames), 2))
    confidence = np.zeros(len(frames))
    for i in np.flatnonzero(known):
        strength[i], chroma[i] = _sample(frames, i, positions[i], radius)
        peaks = peak_rows[i]
        if len(peaks):
            near = np.linalg.norm(peaks[:, :2] - positions[i], axis=1) < 5 * unit
            confidence[i] = np.max(peaks[near, 2], initial=0)
    hits = confidence[confidence > 0]
    if len(hits) < 8:
        return out, observed, removed
    references = (confidence >= max(.3, np.quantile(hits, .35))) & (strength > 12)
    if np.count_nonzero(references) < 8:
        return out, observed, removed
    centre = np.median(chroma[references], axis=0)
    spread = np.maximum(15, 1.4826 * np.median(np.abs(chroma[references] - centre), axis=0))

    def opposing(colours):
        opposite = (np.abs(centre) > 9) & (colours * np.sign(centre) < -9)
        return np.any(opposite & (np.abs(colours - centre) > 2.75 * spread), axis=-1)

    bad = known & opposing(chroma)
    still = known & (strength < 4)
    trusted = known & ~bad & ~still
    for i in np.flatnonzero(~trusted):
        if known[i]:
            nearby = np.arange(max(0, i - 5), min(len(out), i + 6))
            distance = np.linalg.norm(positions[nearby] - positions[i], axis=1)
            close = distance < (4 + 3 * np.abs(nearby - i)) * unit
            inconsistent = bad if bad[i] else still
            if np.count_nonzero(close & inconsistent[nearby]) >= 4:
                out[i] = np.nan
                removed[i] = True
        peaks = peak_rows[i]
        if not len(peaks):
            continue
        estimates = _forecasts(positions, trusted, i, unit)
        if not estimates:
            continue
        if known[i] and any(np.linalg.norm(positions[i] - p) < 2 * tolerance for p, tolerance in estimates):
            continue
        error = np.min([np.linalg.norm(peaks[:, :2] - p, axis=1) / tolerance
                        for p, tolerance in estimates], axis=0)
        best = 0.
        for j in np.flatnonzero((peaks[:, 2] >= .03) & (error < 1)):
            point = peaks[j, :2]
            contrast, colour = _sample(frames, i, point, radius)
            colour_error = np.linalg.norm((colour - centre) / spread)
            if contrast < 9 or colour_error >= 2.1 or opposing(colour):
                continue
            score = peaks[j, 2] ** .45 / ((1 + error[j] ** 2) * (1 + .3 * colour_error ** 2))
            if score > best:
                best = score
                out[i] = point
                observed[i], removed[i] = True, False
    return out, observed, removed
