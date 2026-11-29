"""Bound stereo synchronization error from paired visual marker intervals."""

from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite

import numpy as np


@dataclass(frozen=True)
class VisualSyncEvent:
    """The same marker's inclusive time bracket in the two exposure clocks."""

    match_window_s: tuple[float, float]
    source_window_s: tuple[float, float]


@dataclass(frozen=True)
class VerifiedClockOffset:
    """Constant source-to-match offset and its worst error on one source interval."""

    offset_s: float
    sync_error_bound_s: float
    source_interval_s: tuple[float, float]

    def __post_init__(self):
        offset, error = float(self.offset_s), float(self.sync_error_bound_s)
        start, end = map(float, self.source_interval_s)
        if not isfinite(offset) or not isfinite(error) or error < 0:
            raise ValueError("verified clock offset and error bound must be finite, with nonnegative error")
        if not isfinite(start) or not isfinite(end) or end < start:
            raise ValueError("verified clock interval must be finite and ordered")
        object.__setattr__(self, "offset_s", offset)
        object.__setattr__(self, "sync_error_bound_s", error)
        object.__setattr__(self, "source_interval_s", (start, end))


def _envelope_sides(times, values, queries, drift):
    """Lower limits propagated from measurements on either side of a query."""
    order = np.argsort(times)
    times, values = times[order], values[order]
    left = np.r_[-np.inf, np.maximum.accumulate(values + drift * times)]
    right = np.r_[np.maximum.accumulate((values - drift * times)[::-1])[::-1], -np.inf]
    first = left[np.searchsorted(times, queries, side="right")] - drift * queries
    second = right[np.searchsorted(times, queries, side="left")] + drift * queries
    return first, second


def _min_lower_limit(times, values, duration, drift):
    if drift == 0:
        return float(values.max())
    knots = np.unique(np.r_[0.0, times[(times > 0) & (times < duration)], duration])
    left, right = _envelope_sides(times, values, knots, drift)
    if len(knots) == 1:
        return float(max(left[0], right[0]))
    # Within a segment the envelope is the max of one descending and one
    # ascending line. Its minimum is their crossing clamped to that segment.
    width = np.diff(knots)
    left, right = left[:-1], right[1:] - drift * width
    difference = left / 2 - right / 2
    excursion = drift * width
    delta = np.where(difference >= excursion, width, 0.0)
    np.divide(difference, drift, out=delta, where=(difference > 0) & (difference < excursion))
    return float(np.maximum(left - drift * delta, right + drift * delta).min())


def bound_visual_sync(
    events: Iterable[VisualSyncEvent], *, source_interval_s: tuple[float, float],
    max_relative_drift: float,
) -> VerifiedClockOffset | None:
    """Bound the error of one constant clock offset across a source interval.

    Each event must be the same independently identified visual marker in both
    clocks. Its brackets must include exposure, readout and timestamp uncertainty
    relevant to the observations. Supply a known upper bound on the rate of
    change of the relative offset, in seconds per source second. Zero asserts
    a fixed offset. An observed drift estimate alone does not establish a bound.
    Establish the drift limit over the full span of the marker windows and
    the requested interval.

    Return None for no evidence or incompatible marker windows. The result
    covers only source_interval_s. This does not locate markers in video.
    """
    start, end = map(float, source_interval_s)
    if not isfinite(start) or not isfinite(end) or end < start or not isfinite(end - start):
        raise ValueError("source interval must be finite and ordered")
    if not 0 <= max_relative_drift < 1:
        raise ValueError("maximum relative drift must be in [0, 1)")
    windows = np.asarray([(event.match_window_s, event.source_window_s) for event in events], dtype=float)
    if not len(windows):
        return None
    if windows.ndim != 3 or windows.shape[1:] != (2, 2) or not np.isfinite(windows).all() or (windows[..., 0] > windows[..., 1]).any():
        raise ValueError("visual marker windows must be finite and ordered")

    # A strictly increasing clock map f must satisfy f(source_end) >=
    # match_start and f(source_start) <= match_end for each paired marker.
    match, source = windows[:, 0], windows[:, 1]
    lower_times, upper_times = source[:, 1] - start, source[:, 0] - start
    padding = float(8 * np.finfo(float).eps * max(1.0, abs(start), abs(end), np.abs(windows).max()))
    lower = match[:, 0] - source[:, 1]
    upper = match[:, 1] - source[:, 0]
    if not np.isfinite([lower_times, upper_times, lower, upper]).all():
        raise ValueError("clock bounds exceed the supported numeric range")

    at_upper = _envelope_sides(lower_times, lower, upper_times, max_relative_drift)
    if (np.maximum(*at_upper) > upper).any():
        return None
    duration = end - start
    # Round the final uncertainty outward after checking consistency of the
    # declared windows. Padding the inputs could hide contradictory markers.
    lo = _min_lower_limit(lower_times, lower, duration, max_relative_drift) - padding
    hi = -_min_lower_limit(upper_times, -upper, duration, max_relative_drift) + padding
    if not isfinite(lo) or not isfinite(hi) or not isfinite(hi - lo):
        raise ValueError("clock bounds exceed the supported numeric range")
    offset = lo / 2 + hi / 2
    error = max(offset - lo, hi - offset)
    return VerifiedClockOffset(offset, error, (start, end))
