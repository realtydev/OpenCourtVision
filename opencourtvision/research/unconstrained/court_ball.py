"""Read measured pixels from the fixed-cadence ball engine for stereo input."""

from math import isfinite

import numpy as np


def ball_engine_positions(engine, times, frames, *, min_confidence=0.6, cadence_tolerance_s=0.001):
    """Return measured ball pixels in decoded order for one configured BallEngine.

    Configure the engine's fps and t0 for this source window and use a separate
    engine per camera. Every decoded timestamp must match that fixed cadence
    within the supplied tolerance. The returned rows retain their original
    times when passed to court_view_from_video. Missing and low-confidence
    detections become None.
    """
    if not 0 <= min_confidence <= 1:
        raise ValueError("minimum ball confidence must lie in [0, 1]")
    fps, t0 = engine.fps, engine.t0
    if not isfinite(fps) or fps <= 0 or not isfinite(t0):
        raise ValueError("ball engine fps and source start time must be finite, with positive fps")
    if not 0 <= cadence_tolerance_s < 0.5 / fps:
        raise ValueError("cadence tolerance must be nonnegative and smaller than half a frame")

    times = np.asarray(times, dtype=float)
    if times.shape != (len(frames),) or not times.size:
        raise ValueError("ball engine needs one timestamp per decoded frame")
    expected = t0 + np.arange(len(times)) / fps
    if not (np.abs(times - expected) <= cadence_tolerance_s).all() or not (np.diff(times) > 0).all():
        raise ValueError("decoded timestamps do not match the ball engine's configured source cadence")

    result = engine.run(frames)
    positions, confidence = np.asarray(result["pos"]), np.asarray(result["conf"])
    if positions.shape != (len(times), 2) or confidence.shape != times.shape:
        raise ValueError("ball engine must return a position and confidence row per decoded frame")
    valid = (confidence >= min_confidence) & (confidence <= 1) & np.isfinite(positions).all(axis=1)
    return [tuple(map(float, xy)) if use else None for xy, use in zip(positions, valid)]
