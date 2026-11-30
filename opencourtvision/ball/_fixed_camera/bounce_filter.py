"""Validate fixed-camera rebound candidates against nearby observed ball centers."""

import numpy as np

_SUPPORT_SECONDS = 0.075


def _side_motion(positions, center, offsets, fps):
    """Median contact-anchored velocity, expressed in pixels per support interval."""
    frames = center + offsets
    frames = frames[(frames >= 0) & (frames < len(positions))]
    frames = frames[np.isfinite(positions[frames]).all(axis=1)]
    if len(frames) < 2:
        return None
    dt = ((frames - center) / fps)[:, None]
    return np.median((positions[frames] - positions[center]) / dt, axis=0) * _SUPPORT_SECONDS


def _rejection(positions, center, offsets, fps):
    if not 0 <= center < len(positions) or not np.isfinite(positions[center]).all():
        return "missing_contact_observation"
    before = _side_motion(positions, center, -offsets, fps)
    after = _side_motion(positions, center, offsets, fps)
    if before is None or after is None:
        return "insufficient_side_observations"
    # A one-pixel dip can arise from center quantization on a passing ball.
    if min(before[1], -after[1]) < 1:
        return "weak_vertical_rebound"
    # A pronounced lateral turn or acceleration suggests a hit or a track switch.
    # Allow small perspective and localization shifts near vertical trajectories.
    if before[0] * after[0] < 0 and min(abs(before[0]), abs(after[0])) > 2:
        return "lateral_reversal"
    if abs(after[0]) > 2 * abs(before[0]) + 2:
        return "lateral_acceleration"
    return None


def filter_bounces(positions, bounces, fps):
    """Return accepted events and rejected copies with a reason, in input order.

    Pass observed (x, y) centers in benchmark image pixels (960 × 540), with
    NaNs for missing detections. Interpolated points would fabricate support.
    """
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError("fps must be positive and finite")
    offsets = np.arange(1, max(3, round(fps * _SUPPORT_SECONDS)) + 1)
    accepted, rejected = [], []
    for bounce in bounces:
        reason = _rejection(positions, bounce["frame"], offsets, fps)
        if reason is None:
            accepted.append(bounce)
        else:
            rejected.append({**bounce, "reason": reason})
    return accepted, rejected
