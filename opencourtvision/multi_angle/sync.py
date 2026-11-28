"""Place a recording on the primary clock using capture times and an optional stored chirp."""

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite

import numpy as np
from numpy.typing import ArrayLike
from scipy.signal import correlate

_MATCH_BLOCK_SIZE = 262_144


def _window_scores(samples: np.ndarray, template: np.ndarray) -> np.ndarray:
    """Score the complete windows in a block against a zero-mean unit template."""
    recording = np.array(samples, dtype=float, copy=True)
    if not np.isfinite(recording).all():
        raise ValueError("recording and template samples must be finite")
    width = template.size
    recording_peak = np.abs(recording).max()
    if recording_peak == 0:
        return np.zeros(recording.size - width + 1)
    recording /= recording_peak
    recording -= recording.mean()

    # The template has zero mean, so only the window's energy needs centering.
    sums = np.cumsum(recording)
    sums = sums[width - 1:] - np.r_[0.0, sums[:-width]]
    sum_squares = np.cumsum(recording ** 2)
    energy = sum_squares[width - 1:] - np.r_[0.0, sum_squares[:-width]] - sums ** 2 / width
    correlations = correlate(recording, template, mode="valid")
    energy_floor = np.finfo(float).eps * max(1.0, sum_squares[-1])
    return np.divide(
        np.abs(correlations),
        np.sqrt(np.maximum(energy, energy_floor)),
        out=np.zeros_like(correlations),
        where=energy > energy_floor,
    )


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
    An ndarray recording stays in its input dtype while the matcher scores blocks.
    """
    if not isfinite(sample_rate) or sample_rate <= 0:
        raise ValueError("sample_rate must be a positive finite number")
    if not 0 < min_score < 1:
        raise ValueError("min_score must be strictly between 0 and 1")

    recording = np.asarray(recording_samples)
    template = np.asarray(template_samples, dtype=float)
    if recording.ndim != 1 or template.ndim != 1:
        raise ValueError("recording and template must be one-dimensional mono samples")
    if not np.isfinite(template).all():
        raise ValueError("recording and template samples must be finite")
    if template.size < 2 or template.min() == template.max():
        raise ValueError("template must contain at least two distinct samples")
    if recording.size < template.size:
        if not np.isfinite(np.asarray(recording, dtype=float)).all():
            raise ValueError("recording and template samples must be finite")
        return None

    template = template / np.abs(template).max()
    template -= template.mean()
    template /= np.linalg.norm(template)

    width = template.size
    window_count = recording.size - width + 1
    peaks = []
    for start in range(0, window_count, _MATCH_BLOCK_SIZE):
        stop = min(start + _MATCH_BLOCK_SIZE, window_count)
        # Include the full final window even when it extends into the next block.
        scores = _window_scores(recording[start:stop + width - 1], template)
        peak = int(scores.argmax())
        peaks.append((start, start + peak, float(scores[peak])))

    _, best, score = max(peaks, key=lambda peak: peak[2])
    if score < min_score:
        return None

    competing_score = max(min_score, score - 0.05)
    left_stop, right_start = best - width + 1, best + width
    for start, peak, peak_score in peaks:
        if peak_score < competing_score:
            continue
        if peak < left_stop or peak >= right_start:
            return None
        stop = min(start + _MATCH_BLOCK_SIZE, window_count)
        if start >= left_stop and stop <= right_start:
            continue
        # A block peak overlaps the winner. Check that block's disjoint windows.
        scores = _window_scores(recording[start:stop + width - 1], template)
        other_score = max(scores[:max(0, left_stop - start)].max(initial=0.0), scores[right_start - start:].max(initial=0.0))
        if other_score >= competing_score:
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
