"""Read and fit ball observations on the native source clock."""

from math import isfinite

import numpy as np

from ...ball import physics3d
from ...players.geometry import far_roi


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


def _validate_native_cadence(times_s, fps, frame_count):
    times = np.asarray(times_s, dtype=float)
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError("source fps must be finite and positive")
    if times.shape != (frame_count,) or not len(times) or not np.isfinite(times).all():
        raise ValueError("provide one finite presentation time per frame")
    expected = times[0] + np.arange(len(times)) / fps
    if (np.diff(times) <= 0).any() or (np.abs(times - expected) > min(0.001, 0.49 / fps)).any():
        raise ValueError("presentation times must match the configured source cadence")
    return times


def track_native(tracker, frames, times_s, camera, config, *, far_pass=False, batch=8, include_raw=False):
    """Fit checked flights to HeatNet candidates on one fixed-camera source window.

    Inputs are successive native BGR frames, presentation seconds, and an
    undistorted pinhole camera for those pixels. Use the source cadence for
    config.fps. The fixed-cadence flight model accepts timestamp jitter up to
    1 ms (and less than half a frame), without dropping or resampling rows.

    The optional second pass uses the same tracker on a source-pixel crop.
    Crop candidates compete with full-frame candidates in the existing flight
    fit. Both arms return the normal physics3d result and original exposure
    times. See conf for inlier-backed versus model-filled positions. With
    include_raw, raw_pos contains the strongest candidate per exposure before
    fitting, including the crop candidates when enabled.
    """
    times = _validate_native_cadence(times_s, config.fps, len(frames))
    width, height = camera.image_size
    if any(frame.shape != (height, width, 3) or frame.dtype != np.uint8 for frame in frames):
        raise ValueError("frames must be native BGR pixels matching the calibrated image size")

    full, _ = tracker.run(frames, batch=batch)
    if far_pass and (box := _native_far_roi(camera)) is not None:
        x, y, w, h = box
        cropped, _ = tracker.run([frame[y:y + h, x:x + w] for frame in frames], batch=batch)
        # Keep the full-frame point where both passes see approximately the
        # same peak. Competing, spatially distinct peaks go to the flight fit.
        for row, extra in zip(full, cropped):
            for u, v, score in extra:
                u, v = u + x, v + y
                if not any(np.hypot(u - px, v - py) <= 2.0 for px, py, _ in row):
                    row.append((u, v, score))

    candidates = np.full((len(times), max(1, max(map(len, full))), 3), np.nan)
    for values, row in zip(candidates, full):
        if row:
            values[:len(row)] = row
    result = dict(physics3d.track(camera, candidates, config), times_s=times.copy())
    if include_raw:
        raw = np.full((len(times), 2), np.nan)
        for i, row in enumerate(full):
            if row:
                raw[i] = max(row, key=lambda point: point[2])[:2]
        result["raw_pos"] = raw
    return result


def _native_far_roi(camera):
    width, height = camera.image_size
    ground_to_image = camera.P[:, (0, 1, 3)]
    if camera.centre[1] > physics3d.NET_Y:
        # The player crop uses camera-local near/far; the camera may instead
        # refer to a shared court frame whose near end is opposite this view.
        ground_to_image = ground_to_image @ np.array([
            [-1, 0, physics3d.COURT_W],
            [0, -1, physics3d.COURT_L],
            [0, 0, 1],
        ])
    # Avoid projecting a crop through the camera plane.
    z = ground_to_image[2]
    depths = [
        z @ (x, y, 1)
        for x in (-3.5, physics3d.COURT_W + 3.5)
        for y in (physics3d.NET_Y - 1, physics3d.COURT_L + 5.5)
    ]
    if not all(depth > 0 for depth in depths):
        return None
    try:
        roi = far_roi(np.linalg.inv(ground_to_image), width, height)
    except np.linalg.LinAlgError:
        return None
    return None if roi == (0, 0, width, height) else roi
