"""Resolve competing heatmap peaks using the flight immediately around a frame."""

import numpy as np


def _local_turns(positions, rows, unit, step_scale, protected):
    # The chord constrains where the ball crossed this frame. At a hit or bounce
    # just one of the incoming and outgoing velocities may still be valid.
    before, after = positions[2:-4], positions[4:-2]
    chord = (before + after) / 2
    incoming = before + (before - positions[:-6]) / 2
    outgoing = after + (after - positions[6:]) / 2
    span = np.linalg.norm(after - before, axis=1)
    offset = np.linalg.norm(positions[3:-3] - chord, axis=1)
    suspect = (~np.isfinite(offset) | (offset > 4 * unit)) & ~protected[3:-3]
    for j in np.flatnonzero(suspect & (span > 4 * step_scale) & (span < 125 * step_scale)):
        i = j + 3
        row = rows[i]
        if not len(row) or not np.isfinite([incoming[j], outgoing[j]]).all():
            continue

        def error(xy):
            approach = np.minimum(np.linalg.norm(xy - incoming[j], axis=-1),
                                  np.linalg.norm(xy - outgoing[j], axis=-1))
            return (approach + .3 * np.linalg.norm(xy - chord[j], axis=-1)) / unit

        power = row[:, 2]
        strongest = power.max()
        strong = power >= max(.07, .37 * strongest)
        if not strong.any():
            continue
        candidates = row[strong]
        scores = error(candidates[:, :2]) - np.log(candidates[:, 2] / strongest)
        best = scores.argmin()
        peak = candidates[best, :2]
        if scores[best] >= 6:
            continue
        if np.isfinite(offset[j]):
            if (error(positions[i]) > scores[best] + 1.75
                    and np.linalg.norm(peak - positions[i]) <= 40 * unit):
                yield i, peak
        elif (np.linalg.norm(incoming[j] - outgoing[j]) <= 9 * unit
              and np.linalg.norm(peak - chord[j]) <= 7.5 * unit):
            # The detector maximum can lie at the end of a streak. Bound its
            # adjustment with the two immediately adjacent observations.
            yield i, (peak + chord[j]) / 2


def _fast_continuations(positions, rows, unit, step_scale, protected):
    # A competing object can carry the selected track far from the ball. Accept
    # a distant alternative only when raw peaks trace the same fast flight.
    a, b = positions[1:-1], positions[2:]
    velocity = b - a
    speed = np.linalg.norm(velocity, axis=1)
    forecast = a - velocity
    offset = np.linalg.norm(positions[:-2] - forecast, axis=1)
    suspect = (~np.isfinite(offset) | (offset > 40 * unit)) & ~protected[:-2]
    for i in np.flatnonzero(suspect & (speed > 13 * step_scale) & (speed < 60 * step_scale)):
        row = rows[i]
        if not len(row):
            continue
        distance = np.linalg.norm(row[:, :2] - forecast[i], axis=1)
        strong = row[:, 2] >= max(.3, .7 * row[:, 2].max())
        near = distance < np.clip(.36 * speed[i], 5 * unit, 11 * unit)
        if not np.any(near & strong):
            continue
        peak = row[np.argmin(np.where(near & strong, distance, np.inf)), :2]
        confirmations = 0
        for lag in (-2, -1, 3, 4):
            if not 0 <= i + lag < len(rows):
                continue
            neighbors = rows[i + lag]
            error = np.linalg.norm(neighbors[:, :2] - peak - lag * velocity[i], axis=1)
            tolerance = min(12, 3 + 2 * lag ** 2) * unit
            confirmations += np.any((neighbors[:, 2] > .18) & (error < tolerance))
        if confirmations >= 2:
            yield i, peak


def reconcile_peak_choices(positions, peak_rows, width, fps, rejected):
    """Return locally supported peak changes, preserving explicit image-based rejections."""
    if (len(positions) != len(peak_rows) or len(rejected) != len(positions)
            or not np.isfinite([width, fps]).all() or min(width, fps) <= 0):
        raise ValueError("expected one peak row and rejection flag per position, and positive width and fps")
    out = positions.copy()
    changed = np.zeros(len(positions), dtype=bool)
    if len(out) < 7:
        return out, changed
    unit = width / 960
    step_scale = unit * 25 / fps
    for i, point in _local_turns(positions, peak_rows, unit, step_scale, rejected):
        out[i], changed[i] = point, True
    conflicting = np.zeros_like(changed)
    for direction in (1, -1):
        for j, point in _fast_continuations(positions[::direction], peak_rows[::direction],
                                             unit, step_scale, rejected[::direction]):
            i = j if direction == 1 else len(out) - j - 1
            if changed[i] and np.linalg.norm(out[i] - point) > 5 * unit:
                conflicting[i] = True
            else:
                out[i], changed[i] = point, True
    out[conflicting] = positions[conflicting]
    changed[conflicting] = False
    return out, changed
