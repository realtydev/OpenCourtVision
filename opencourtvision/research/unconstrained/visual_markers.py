"""Bracket a caller-identified synchronization marker in one camera's clock."""

from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite
from typing import Literal

import numpy as np


@dataclass(frozen=True)
class MarkerSample:
    """A selected uint8 grayscale ROI and its inclusive exposure bounds."""

    exposure_window_s: tuple[float, float]
    roi: np.ndarray


def bracket_visual_transition(
    samples: Iterable[MarkerSample], *, edge: Literal["rising", "falling"],
    off_max: float, on_min: float, min_steady_fraction: float = 0.90,
) -> tuple[float, float] | None:
    """Return the outer time bounds for one observed transition, or None.

    Supply same-size ROIs of the identified marker and known bounds for
    that camera's steady off and on levels. Use ordered source-clock
    exposure windows including the relevant row timing and uncertainty.
    Window endpoints must each increase across samples, but may overlap.

    The samples must show a confident old state, an optional contiguous
    run of uncertain exposures, and a confident new state. Reversals or
    other ambiguous samples leave the edge unresolved. The lower endpoint
    is the start of the last confident old exposure. The upper endpoint
    is the end of the first confident new exposure. Even a confident
    exposure can contain part of the transition.

    The caller identifies the physical event and its expected direction.
    This checks observed states and cannot rule out an unsampled toggle.
    """
    if edge not in ("rising", "falling"):
        raise ValueError("marker edge must be rising or falling")
    if not 0 <= off_max < on_min <= 255:
        raise ValueError("require separated off/on levels in the uint8 range")
    if not 0.5 < min_steady_fraction <= 1:
        raise ValueError("steady marker fraction must be greater than one half and at most one")

    previous_start = previous_end = -np.inf
    old_start = new_end = None
    transition_started = False
    roi_shape = None
    for sample in samples:
        start, end = map(float, sample.exposure_window_s)
        if not (isfinite(start) and isfinite(end) and start <= end
                and start > previous_start and end > previous_end):
            raise ValueError("exposure windows must be finite, ordered and increasing")
        previous_start, previous_end = start, end

        roi = np.asarray(sample.roi)
        if roi.ndim != 2 or not roi.size or roi.dtype != np.uint8 or (roi_shape is not None and roi.shape != roi_shape):
            return None
        roi_shape = roi.shape
        off = np.count_nonzero(roi <= off_max)
        on = np.count_nonzero(roi >= on_min)
        old, new = (off, on) if edge == "rising" else (on, off)
        minimum = min_steady_fraction * roi.size

        if old >= minimum:
            if transition_started:
                return None
            old_start = start
        elif new >= minimum:
            if old_start is None:
                return None
            if new_end is None:
                new_end = end
            transition_started = True
        elif old_start is None or new_end is not None:
            return None
        else:
            transition_started = True

    return (old_start, new_end) if old_start is not None and new_end is not None else None
