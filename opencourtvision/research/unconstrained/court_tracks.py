"""Pair two source-clock ball tracks for opt-in court reconstruction."""

from dataclasses import replace
from math import isfinite

import numpy as np

from ...multi_angle.timeline import to_match_time
from .court_observations import MAX_SYNC_ERROR_S, triangulate


def _detections(track, offset_s):
    to_match_time(0, offset_s)  # Also validate offsets for empty tracks.
    times, samples = [], []
    previous = -np.inf
    for sample in track:
        t = to_match_time(float(sample.t_s), offset_s)
        if t <= previous:
            raise ValueError("each source track must have strictly increasing sample times")
        previous = t
        if sample.xy_px is not None:
            times.append(t)
            samples.append(sample)
    return np.asarray(times), samples


def _on_match_clock(sample, match_t, offset_s):
    pose = sample.pose
    if pose is not None and isfinite(pose.fitted_at_s):
        pose = replace(pose, fitted_at_s=to_match_time(float(pose.fitted_at_s), offset_s))
    return replace(sample, t_s=float(match_t), pose=pose)


def _nearest_stable(times, other, error_bound):
    insertion = np.searchsorted(other, times)
    left = np.maximum(insertion - 1, 0)
    right = np.minimum(insertion, len(other) - 1)
    closest = np.where(abs(times - other[left]) <= abs(times - other[right]), left, right)
    centres = other[closest]
    before = other[np.maximum(closest - 1, 0)]
    after = other[np.minimum(closest + 1, len(other) - 1)]
    # The clock uncertainty interval must stay strictly inside this
    # detection's nearest-neighbor cell. Edge cells are unbounded.
    lower = (closest == 0) | (times - error_bound > centres - (centres - before) / 2)
    upper = (closest == len(other) - 1) | (times + error_bound < centres + (after - centres) / 2)
    return closest, lower & upper


def _paired_views(first, second, *, first_offset_s, second_offset_s, sync_error_bound_s, max_sync_error_s):
    if not isfinite(max_sync_error_s) or max_sync_error_s < 0:
        raise ValueError("time tolerance must be finite and nonnegative")
    if sync_error_bound_s is None:
        return
    if not isfinite(sync_error_bound_s) or sync_error_bound_s < 0:
        raise ValueError("sync error bound must be finite and nonnegative")
    if sync_error_bound_s > max_sync_error_s:
        return

    a_times, a_samples = _detections(first, first_offset_s)
    b_times, b_samples = _detections(second, second_offset_s)
    if not a_times.size or not b_times.size:
        return
    a_nearest, a_stable = _nearest_stable(a_times, b_times, sync_error_bound_s)
    b_nearest, b_stable = _nearest_stable(b_times, a_times, sync_error_bound_s)
    allowable = max_sync_error_s - sync_error_bound_s

    for i in np.flatnonzero(a_stable):
        j = a_nearest[i]
        if not b_stable[j] or b_nearest[j] != i or abs(a_times[i] - b_times[j]) > allowable:
            continue
        yield (_on_match_clock(a_samples[i], a_times[i], first_offset_s),
               _on_match_clock(b_samples[j], b_times[j], second_offset_s))


def triangulate_tracks(
    first, second, *, first_offset_s, second_offset_s, sync_error_bound_s, max_sync_error_s=MAX_SYNC_ERROR_S,
):
    """Return checked court points for unambiguous pairs in two ball tracks.

    Each input is a chronological sequence of ViewObservation on its own
    media clock. Each sample carries only the pose valid for that exposure,
    timestamped on the same clock. Use the respective offset_s values from
    match-clock sync to convert timestamps and fit times together.

    Provide an independently justified bound on relative clock error for
    this interval. Absent such a bound, pass None. A capture-time offset or
    the size of a chirp correction does not establish the remaining error.
    A pair needs measured separation plus the bound within the tolerance.
    The detections must remain each other's unique nearest exposure
    throughout the clock-error interval. There is no interpolation or reuse.
    """
    points = []
    for a, b in _paired_views(
        first, second, first_offset_s=first_offset_s, second_offset_s=second_offset_s,
        sync_error_bound_s=sync_error_bound_s, max_sync_error_s=max_sync_error_s,
    ):
        point = triangulate(a, b, max_sync_error_s=max_sync_error_s)
        if point is not None:
            points.append(point)
    return points
