"""Centered TrackNet crop recovery for sustained full-frame dropouts."""

import numpy as np

from opencourtvision.ball.bounce import clean_bounces
from opencourtvision.ball.tracknet3 import SEQ_LEN, H, W


def _runs(mask):
    indices = np.flatnonzero(mask)
    return np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)


def _rebound_candidates(frames, points, fps):
    """Require observed descent and ascent on each side of a small projected rebound."""
    for index in range(3, len(frames) - 3):
        point = points[index]
        span = points[index - 3:index + 4]
        if point[1] != span[:, 1].max():
            continue
        descent = point[1] - span[0, 1]
        ascent = point[1] - span[-1, 1]
        if min(descent, ascent) < 1.5 * 60 / fps:
            continue
        if (point[0] - span[0, 0]) * (span[-1, 0] - point[0]) <= 0:
            continue
        frame = int(frames[index])
        yield dict(frame=frame, t=frame / fps, x=float(point[0]), y=float(point[1]), source="center_crop")


def recover_from_center_crop(model, frames, positions, bounces, fps, *, crop_size=(W, H), center_y=0.5):
    """Run the same checkpoint on centered, native-resolution pixels during long gaps."""
    height, width = frames[0].shape[:2]
    crop_width, crop_height = min(width, crop_size[0]), min(height, crop_size[1])
    x0 = (width - crop_width) // 2
    y0 = min(max(0, (height - crop_height) // 2 + round(height * (center_y - 0.5))), height - crop_height)
    recovered = np.zeros(len(positions), dtype=bool)
    if not (x0 or y0):
        return positions, recovered, bounces

    missing = ~np.isfinite(positions[:, 0])
    starts = set()
    half_window = SEQ_LEN // 2
    for gap in _runs(missing):
        if len(gap) < max(4, round(fps * 0.15)):
            continue
        first_block = (gap[0] - half_window) // SEQ_LEN
        last_block = (gap[-1] - half_window) // SEQ_LEN
        starts.update(max(0, block * SEQ_LEN + half_window) for block in range(first_block, last_block + 1))
    if not starts:
        return positions, recovered, bounces

    crops = [frame[y0:y0 + crop_height, x0:x0 + crop_width] for frame in frames]
    crop_positions = np.full_like(positions, np.nan)
    background = model.bg
    try:
        model.set_background(crops[::max(1, len(crops) // 24)])
        for start in sorted(starts):
            for index, peaks in enumerate(model.detect(crops[start:start + SEQ_LEN]), start):
                if peaks and missing[index]:
                    x, y, _ = peaks[0]
                    crop_positions[index] = (x + x0, y + y0)
    finally:
        model.bg = background

    candidates = []
    for run in _runs(np.isfinite(crop_positions[:, 0])):
        if len(run) < 5:
            continue
        points = crop_positions[run]
        if np.linalg.norm(np.diff(points, axis=0), axis=1).max() > max(4, 360 / fps):
            continue
        if np.linalg.norm(np.ptp(points, axis=0)) < 3:
            continue
        recovered[run] = True
        candidates.extend(event for event in _rebound_candidates(run, points, fps)
                          if all(abs(event["frame"] - bounce["frame"]) >= 0.4 * fps for bounce in bounces))
    result = positions.copy()
    result[recovered] = crop_positions[recovered]
    return result, recovered, clean_bounces([*bounces, *candidates], fps)[0]
