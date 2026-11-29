"""Stroke detection and serve/forehand/backhand labelling from one player's keypoints.

Contact times come from the audio stage (preferred, ms-accurate) or from hitting-wrist speed peaks. A hit is the
tracked player's when their hitting wrist has a speed peak near it. Labels are rule-based on body geometry, so they
work without training data; a nearest-centroid model can be fitted later from labelled strokes.
"""
import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import find_peaks

from .skeleton import J, interpolate_gaps

KINDS = ("forehand", "backhand", "serve")
_HIPS = [J["l_hip"], J["r_hip"]]
_SHOULDERS = [J["l_shoulder"], J["r_shoulder"]]
_TORSO = _SHOULDERS + _HIPS
_MIN_SHOULDER_SPAN = 0.15  # torso lengths; a nearly collapsed shoulder axis cannot resolve side
_CONTACT_WINDOW_S = 0.25
_MIN_WRIST_SPEED = 4.0  # torso lengths per second


def body_scale(kp):
    """Median positive, finite shoulder-to-hip center distance in pixels."""
    torso = kp[:, _TORSO]
    torso = torso[np.isfinite(torso).all(axis=(1, 2))]
    delta = (torso[:, :2] - torso[:, 2:]).mean(axis=1)
    lengths = np.hypot(delta[:, 0], delta[:, 1])
    lengths = lengths[np.isfinite(lengths) & (lengths > 0)]
    return float(np.median(lengths)) if lengths.size else float("nan")


def _wrist_speed(kp, fps, hand, scale):
    speed = np.full(len(kp), np.nan)
    if not np.isfinite(scale) or scale <= 0:
        return speed

    wrist = kp[:, J["r_wrist" if hand == "right" else "l_wrist"]]
    hips = kp[:, _HIPS]
    observed = np.isfinite(wrist).all(axis=1) & np.isfinite(hips).all(axis=(1, 2))
    relative = np.full_like(wrist, np.nan, dtype=float)
    relative[observed] = wrist[observed] - hips[observed].mean(axis=1)
    relative = interpolate_gaps(relative)
    valid = np.isfinite(relative).all(axis=1)
    edges = np.flatnonzero(np.diff(np.r_[False, valid, False]))
    # Smooth within usable runs. A long missing span must not spoil later observations.
    for start, end in zip(edges[::2], edges[1::2]):
        if end - start >= 2:
            smoothed = uniform_filter1d(relative[start:end], 3, axis=0)
            velocity = np.gradient(smoothed, axis=0) * fps
            speed[start:end] = np.hypot(velocity[:, 0], velocity[:, 1]) / scale
    speed[~observed] = np.nan
    return speed


def wrist_speed(kp, fps, hand="right"):
    """Hitting-wrist speed relative to the hips, in torso lengths per second (T,)."""
    return _wrist_speed(kp, fps, hand, body_scale(kp))


def _contact_times(speed, fps, hit_times, win=_CONTACT_WINDOW_S, min_peak=_MIN_WRIST_SPEED):
    sp = np.where(np.isfinite(speed), speed, 0.0)
    if hit_times is None:
        pk, _ = find_peaks(sp, height=min_peak, distance=max(1, int(0.6 * fps)))
        return [float(p / fps) for p in pk]
    out = []
    for t in hit_times:
        a, b = int(max(0, (t - win) * fps)), int(min(len(sp), (t + win) * fps + 1))
        if b > a and sp[a:b].max() >= min_peak:
            out.append(float(t))
    return out


def contacts(kp, fps, hit_times=None, hand="right", win=_CONTACT_WINDOW_S, min_peak=_MIN_WRIST_SPEED):
    """Contact times (s) for this player. With hit_times: keep the audio hits that have a wrist-speed peak within
    ±win s (contact = the audio time). Without: wrist-speed peaks above min_peak torso/s at least 0.6 s apart."""
    return _contact_times(wrist_speed(kp, fps, hand), fps, hit_times, win, min_peak)


def _classify_frame(frame, hand, scale):
    if not np.isfinite(scale) or scale <= 0:
        return "unknown", 0.0, ["torso scale unavailable"]
    wrist = frame[J["r_wrist" if hand == "right" else "l_wrist"]]
    hips = frame[_HIPS]
    if not np.isfinite(wrist).all() or not np.isfinite(hips).all():
        return "unknown", 0.0, ["hitting wrist or hips not visible at contact"]

    head = frame[J["head"]]
    head_visible = np.isfinite(head).all()
    if head_visible:
        above = (head[1] - wrist[1]) / scale
        if above > 0.15:
            return "serve", float(min(1, 0.6 + above)), [f"wrist {above:.2f} torso above head at contact"]

    shoulders = frame[_SHOULDERS]
    if not np.isfinite(shoulders).all():
        return "unknown", 0.0, ["shoulder orientation unavailable at contact"]
    axis = (shoulders[1] - shoulders[0]) / scale
    span = np.hypot(axis[0], axis[1])
    if not np.isfinite(span) or span < _MIN_SHOULDER_SPAN:
        return "unknown", 0.0, ["shoulder span too small to resolve stroke side"]
    if not head_visible and wrist[1] < shoulders[:, 1].mean():
        return "unknown", 0.0, ["head not visible at raised-wrist contact"]

    side = float(np.dot((wrist - hips.mean(axis=0)) / scale, axis / span))
    if hand == "left":
        side = -side
    conf = float(min(1, 0.5 + abs(side) / 2))
    return ("forehand" if side > 0 else "backhand"), conf, [f"wrist {side:+.2f} torso to the hitting-hand side of the hips"]


def classify(kp, fps, t, hand="right"):
    """Return (kind, confidence, evidence) at one contact using anatomical landmark IDs."""
    if not len(kp):
        return "unknown", 0.0, ["no pose frames"]
    i = int(np.clip(round(t * fps), 0, len(kp) - 1))
    return _classify_frame(kp[i], hand, body_scale(kp))


def strokes(kp, fps, hit_times=None, hand="right"):
    """Return contact records with t, kind, confidence, and evidence."""
    scale = body_scale(kp)
    speed = _wrist_speed(kp, fps, hand, scale)
    out = []
    for t in _contact_times(speed, fps, hit_times):
        i = int(np.clip(round(t * fps), 0, len(kp) - 1))
        kind, confidence, evidence = _classify_frame(kp[i], hand, scale)
        out.append(dict(t=t, kind=kind, confidence=round(confidence, 2), evidence=evidence))
    return out
