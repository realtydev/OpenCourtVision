"""Place a recording on the primary clock using capture times and an optional stored chirp."""

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite

import numpy as np
from numpy.typing import ArrayLike
from scipy.signal import correlate


def match_chirp(
    recording_samples: ArrayLike,
    template_samples: ArrayLike,
    sample_rate: float,
    *,
    min_score: float = 0.6,
) -> float | None:
    """Return the template start in recording seconds, or None without a unique, strong match.

    Inputs are mono samples at the same rate. The template is a known generated chirp.
    Each complete window is scored by absolute zero-mean normalized correlation, so input
    gain and polarity can differ. Non-overlapping hits within 0.05 of the best score
    are ambiguous if both clear the minimum score.
    """
    if not isfinite(sample_rate) or sample_rate <= 0:
        raise ValueError("sample_rate must be a positive finite number")
    if not 0 < min_score < 1:
        raise ValueError("min_score must be strictly between 0 and 1")

    recording = np.asarray(recording_samples, dtype=float)
    template = np.asarray(template_samples, dtype=float)
    if recording.ndim != 1 or template.ndim != 1:
        raise ValueError("recording and template must be one-dimensional mono samples")
    if not np.isfinite(recording).all() or not np.isfinite(template).all():
        raise ValueError("recording and template samples must be finite")
    if template.size < 2 or template.min() == template.max():
        raise ValueError("template must contain at least two distinct samples")
    if recording.size < template.size:
        return None

    recording_peak = np.abs(recording).max()
    if recording_peak == 0:
        return None
    recording = recording / recording_peak
    recording -= recording.mean()
    template = template / np.abs(template).max()
    template -= template.mean()
    template /= np.linalg.norm(template)

    # The template has zero mean, so only the window's energy needs centering.
    width = template.size
    sums = np.cumsum(recording)
    sums = sums[width - 1:] - np.r_[0.0, sums[:-width]]
    sum_squares = np.cumsum(recording ** 2)
    energy = sum_squares[width - 1:] - np.r_[0.0, sum_squares[:-width]] - sums ** 2 / width
    correlations = correlate(recording, template, mode="valid")
    energy_floor = np.finfo(float).eps * max(1.0, sum_squares[-1])
    scores = np.divide(
        np.abs(correlations),
        np.sqrt(np.maximum(energy, energy_floor)),
        out=np.zeros_like(correlations),
        where=energy > energy_floor,
    )
    best = int(scores.argmax())
    score = scores[best]
    if score < min_score:
        return None
    other_score = max(scores[:max(0, best - width + 1)].max(initial=0.0), scores[best + width:].max(initial=0.0))
    if other_score >= max(min_score, score - 0.05):
        return None
    return best / sample_rate


@dataclass(frozen=True)
class SyncOffset:
    """Offset added to source media time, with its capture-time baseline and any chirp correction."""

    coarse_offset_s: float
    offset_s: float
    residual_s: float | None


def compute_sync_offset(
    primary_captured_at: datetime,
    source_captured_at: datetime,
    *,
    primary_hit_s: float | None = None,
    source_hit_s: float | None = None,
) -> SyncOffset:
    """Align two capture timestamps and optionally two independently measured template hits.

    Capture datetimes must be timezone-aware. If either hit is absent, return just
    the coarse placement, with no residual.
    """
    if primary_captured_at.utcoffset() is None or source_captured_at.utcoffset() is None:
        raise ValueError("capture timestamps must be timezone-aware")
    coarse_offset = (source_captured_at.astimezone(timezone.utc) - primary_captured_at.astimezone(timezone.utc)).total_seconds()
    for hit in (primary_hit_s, source_hit_s):
        if hit is not None and (not isfinite(hit) or hit < 0):
            raise ValueError("template hit times must be finite, nonnegative media seconds")
    if primary_hit_s is None or source_hit_s is None:
        return SyncOffset(coarse_offset, coarse_offset, None)
    offset = primary_hit_s - source_hit_s
    return SyncOffset(coarse_offset, offset, offset - coarse_offset)
