"""Experimental padel hit selection for synthetic and reviewed-audio evaluation."""

import numpy as np
from scipy import fft, signal

from .audio import FRAME_RATE, detect_hits

_LEAD_S = 0.005
_TAIL_S = 0.030
_LOW_HZ = 300
_SPLIT_HZ = 2100
_HIGH_HZ = 6000
_BATCH_SIZE = 256


def detect_padel_hits(sr, samples, band, background, *, min_dist=30):
    """Reject low-band-dominant candidates before peak-distance suppression.

    Use mono samples and their 10 ms loudness features. Measure the power
    from 300 to 2100 Hz and from 2100 to 6000 Hz in each complete 35 ms
    candidate window. Keep candidates with incomplete windows and pass
    through the original timestamps and peak strengths of selected hits.
    """
    times, strengths = detect_hits(band, background, min_dist=1)
    indices = np.rint(times * FRAME_RATE).astype(np.intp)
    starts = indices * (sr // FRAME_RATE) - round(_LEAD_S * sr)
    length = round(_LEAD_S * sr) + round(_TAIL_S * sr)
    measurable = np.flatnonzero((starts >= 0) & (starts + length <= len(samples)))
    keep = np.ones(len(indices), dtype=bool)
    if len(measurable):
        offsets = np.arange(length)
        taper = signal.windows.tukey(length, alpha=.25)
        frequencies = fft.rfftfreq(length, d=1 / sr)
        low_start, split, high_end = np.searchsorted(frequencies, [_LOW_HZ, _SPLIT_HZ, _HIGH_HZ])
        for start in range(0, len(measurable), _BATCH_SIZE):
            batch = measurable[start:start + _BATCH_SIZE]
            windows = samples[starts[batch, None] + offsets] * taper
            power = np.abs(fft.rfft(windows, axis=1)) ** 2
            low = power[:, low_start:split].sum(axis=1)
            high = power[:, split:high_end].sum(axis=1)
            keep[batch] = low <= high

    # Distances still use the original 10 ms grid and candidate strengths.
    peaks = np.full(len(band), -np.inf)
    peaks[indices[keep]] = strengths[keep]
    selected, _ = signal.find_peaks(peaks, distance=min_dist)
    return selected / float(FRAME_RATE), peaks[selected]
