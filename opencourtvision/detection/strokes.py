"""Opt-in audio-anchored stroke labels from one player's pose and point context."""

from math import isfinite

import numpy as np

from ..pose.skeleton import JOINTS, MIN_JOINT_CONFIDENCE
from ..pose.strokes import strokes

STROKE_LABELS = frozenset({"serve", "forehand", "backhand", "volley", "overhead", "unknown"})


def contact_rows(contacts):
    """Validate contact anchors and return (time, phase, airborne) rows."""
    rows = []
    previous = -1.0
    for contact in contacts:
        if not isinstance(contact, dict):
            raise ValueError("each contact must be an object")
        time = contact.get("time")
        if isinstance(time, bool) or not isinstance(time, (int, float)) or not isfinite(time) or time < 0 or time <= previous:
            raise ValueError("contact times must be finite, nonnegative, and strictly increasing")
        phase, airborne = contact.get("phase"), contact.get("airborne")
        if phase not in (None, "service", "rally") or (airborne is not None and type(airborne) is not bool):
            raise ValueError("expected service/rally phase and an optional boolean airborne flag")
        rows.append((float(time), phase, airborne))
        previous = time
    return rows


def label_hits(keypoints, fps, contacts, *, player_side, hand="right", joint_confidence=None):
    """Return one label per supplied contact, on the source video clock.

    Each contact has a `time` in seconds and an optional `phase` of
    `service` or `rally`. Supply phase from independent point context.
    An optional `airborne` flag means the ball had not bounced after the
    previous opponent contact. It can support a volley during live play.
    The pose must be from the same clock and track the named near/far player.
    Supply joint_confidence with shape (frames, joints) to treat scores
    outside [0.3, 1] as missing observations.
    """
    keypoints = np.asarray(keypoints, dtype=float)
    if keypoints.ndim != 3 or keypoints.shape[1:] != (len(JOINTS), 2):
        raise ValueError("keypoints must have shape (frames, joints, 2)")
    if not isfinite(fps) or fps <= 0:
        raise ValueError("fps must be finite and positive")
    if player_side not in ("near", "far") or hand not in ("left", "right"):
        raise ValueError("expected a near/far player and a left/right hitting hand")

    rows = contact_rows(contacts)
    times = [time for time, phase, _ in rows if phase is not None and time < len(keypoints) / fps]
    if joint_confidence is not None:
        joint_confidence = np.asarray(joint_confidence, dtype=float)
        if joint_confidence.shape != keypoints.shape[:2]:
            raise ValueError("joint confidence must have shape (frames, joints)")
        if times:
            usable = (joint_confidence >= MIN_JOINT_CONFIDENCE) & (joint_confidence <= 1)
            if not usable.all():
                keypoints = keypoints.copy()
                keypoints[~usable] = np.nan
    detected = {hit["t"]: hit for hit in strokes(keypoints, fps, times, hand)} if times else {}
    labels = []
    for time, phase, airborne in rows:
        hit = detected.get(time)
        label = "unknown"
        if hit is not None:
            kind = hit["kind"]
            if phase == "service" and kind == "serve":
                label = "serve"
            elif phase == "rally":
                label = {"serve": "overhead"}.get(kind, kind)
                if airborne and label in ("forehand", "backhand"):
                    label = "volley"
        labelled = label != "unknown"
        labels.append({
            "time": time, "label": label, "confidence": hit["confidence"] if labelled else 0.0,
            "player_side": player_side if labelled else None,
        })
    return labels
