"""Reject jumps to on-court objects while a lob travels above a fixed camera's view."""

import numpy as np


def _crossings(positions, window, unit):
    """Find top-edge endpoints with a measured incoming flight and an abrupt loss."""
    for i in np.flatnonzero(positions[:, 1] <= 10 * unit):
        if i < window or i + 1 >= len(positions):
            continue
        flight = positions[i - window:i + 1]
        times = np.flatnonzero(np.isfinite(flight).all(axis=1))
        if len(times) < max(3, window):
            continue
        flight = flight[times]
        times -= times[0]
        velocity = (flight[-1] - flight[0]) / times[-1]
        if velocity[1] * times[-1] > -6 * unit:
            continue
        offsets = flight - flight[0] - times[:, None] * velocity
        if np.linalg.norm(offsets, axis=1).max() > 7 * unit:
            continue
        delta = positions[i + 1] - positions[i] - velocity
        if np.isfinite(delta).all() and np.linalg.norm(delta) < max(18 * unit, 2 * np.linalg.norm(velocity)):
            continue
        yield i, velocity


def suppress_offscreen_lobs(positions, frame_size, fps):
    """Remove interior detections between compatible top-edge exit and entry flights.

    The exit and entry each need several observations moving toward the boundary
    in their own time direction. Horizontal travel across the gap must agree with
    both measured flights. Near-edge observations are retained because the exact
    crossing frame can be ambiguous when the ball is clipped.
    """
    if not np.isfinite(fps) or fps <= 0 or min(frame_size) <= 0:
        raise ValueError("positive frame size and frame rate are required")
    out = positions.copy()
    removed = np.zeros(len(out), dtype=bool)
    unit = frame_size[0] / 960
    window = max(2, round(fps * .16))
    exits = list(_crossings(positions, window, unit))
    entries = sorted((len(out) - 1 - i, -v) for i, v in _crossings(positions[::-1], window, unit))
    for start, outgoing in exits:
        for end, returning in entries:
            gap = end - start
            if gap < 3:
                continue
            if gap > 2.5 * fps:
                break
            drift = (positions[end, 0] - positions[start, 0]) / gap
            # Perspective and pixel quantization limit endpoint velocity estimates.
            tolerance = 2.5 * unit * 25 / fps + .4 * abs(drift)
            if max(abs(drift - outgoing[0]), abs(drift - returning[0])) > tolerance:
                break
            interior = slice(start + 1, end)
            removed[interior] |= positions[interior, 1] > 20 * unit
            break
    out[removed] = np.nan
    return out, removed
