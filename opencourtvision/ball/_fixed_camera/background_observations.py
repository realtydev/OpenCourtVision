"""Suppress weak ball observations that reproduce the surrounding scene."""

import cv2
import numpy as np


def _aligned_patch(neighbor, template, x, y, context, search):
    """Register the neighboring frame using the scene around the candidate."""
    area = neighbor[y - context - search:y + context + search + 1,
                    x - context - search:x + context + search + 1]
    scores = cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED)
    _, correlation, _, (left, top) = cv2.minMaxLoc(scores)
    if correlation < .9:
        return None
    return area[top:top + len(template), left:left + len(template)]


def _on_large_foreground(frames, i, x, y, radius, disk):
    """Does the weak peak sit inside a moving object with no distinct ball-sized spot?"""
    reach = 3 * radius + 2
    height, width = frames[i].shape[:2]
    if not (reach <= x < width - reach and reach <= y < height - reach):
        return False
    crop = np.s_[y - reach:y + reach + 1, x - reach:x + reach + 1]

    def gray(index):
        return cv2.cvtColor(frames[index][crop], cv2.COLOR_BGR2GRAY)

    neighbors = np.stack([gray(i + shift) for shift in (-6, -4, -2, 2, 4, 6)])
    background = np.median(neighbors, axis=0)
    moving = (gray(i) > background + 32).astype(np.uint8)
    center = slice(reach - radius, reach + radius + 1)
    if moving[center, center][disk].sum() < disk.sum() / 4:
        return False
    _, labels, stats, _ = cv2.connectedComponentsWithStats(moving)
    nearby = np.unique(labels[center, center][disk])
    broad = False
    for label in nearby[nearby != 0]:
        _, _, width, height, area = stats[label]
        extent = max(width, height)
        if 2 <= area <= disk.sum() / 2 and extent <= 1.5 * radius and area >= .25 * extent ** 2:
            return False
        broad |= extent >= 3 * radius
    return broad


def reject_background_observations(frames, positions, peak_rows):
    """Return filtered positions and a mask of observations explained by background.

    Keep strong TrackNet observations. Check faint peaks for overlap with large
    moving objects. For weak observations, register the surrounding
    scene independently before and after the predicted location. Require both
    neighboring images to explain the center, including its color. A transient
    bright or dark spot, or an ambiguous registration, preserves the observation.
    """
    if len(frames) != len(positions) or len(frames) != len(peak_rows):
        raise ValueError("expected one position and peak row per frame")
    out = positions.copy()
    removed = np.zeros(len(frames), dtype=bool)
    if len(frames) < 7:
        return out, removed
    height, width = frames[0].shape[:2]
    unit = width / 960
    radius = max(2, round(4 * unit))
    context = max(radius + 2, round(18 * unit))
    search = max(2, round(13 * unit))
    margin = context + search
    ys, xs = np.ogrid[-radius:radius + 1, -radius:radius + 1]
    disk = xs ** 2 + ys ** 2 <= radius ** 2
    center = slice(context - radius, context + radius + 1)
    for i in range(3, len(frames) - 3):
        point = positions[i]
        if not np.isfinite(point).all():
            continue
        x, y = np.rint(point).astype(int)
        if not (margin <= x < width - margin and margin <= y < height - margin):
            continue
        peaks = np.asarray(peak_rows[i]).reshape(-1, 3)
        near = np.sum((peaks[:, :2] - point) ** 2, axis=1) <= radius ** 2
        confidence = np.max(peaks[near, 2], initial=0)
        if confidence >= .5:
            continue
        if (0 < confidence < .1 and 6 <= i < len(frames) - 6
                and _on_large_foreground(frames, i, x, y, radius, disk)):
            removed[i] = True
            out[i] = np.nan
            continue
        template = frames[i][y - context:y + context + 1, x - context:x + context + 1]
        if np.max(np.ptp(template, axis=(0, 1))) < 20:
            continue
        target = template[center, center][disk].astype(np.int16)
        differences = []
        for neighbor in (frames[i - 3], frames[i + 3]):
            aligned = _aligned_patch(neighbor, template, x, y, context, search)
            if aligned is None:
                break
            delta = target - aligned[center, center][disk]
            # A large change on either side makes static-background rejection unsafe.
            if np.max(np.abs(delta)) > 32:
                break
            differences.append(delta)
        if len(differences) == 2:
            before, after = differences
            transient = np.minimum(np.abs(before), np.abs(after)) * (np.sign(before) == np.sign(after))
            if np.max(transient) <= 16:
                removed[i] = True
                out[i] = np.nan
    return out, removed
