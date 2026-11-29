"""Pose stage entry point: keypoints (+ audio hits, court) -> strokes with mechanics, contact events, footwork, syllables."""
from collections.abc import Mapping

import numpy as np

from ..events import Event, verify
from ..labels.schema import ShotLabel, court_position
from . import metrics as M
from . import strokes as S
from .skeleton import J, ground_point


def _syllables():
    """Movement syllables are a research / dev-build module (Legal 05:55: not packaged into Vamos US). None if absent."""
    try:
        from . import syllables
    except ImportError:
        return None
    return syllables


def analyze(kp, fps, hit_times=None, court=None, hand="right", k=12, player="near", do_syllables=True, min_confidence=0.6,
            *, match_hands=None, hand_diagnostics=False, movement_confidence=None):
    """Analyze one tracked player.

    Opt in with match_hands (player ID to left/right), hand="auto", or
    hand_diagnostics. A match setting for this player takes precedence. Auto
    without enough supporting contact evidence leaves the hand unresolved.
    """
    handedness = None
    if hand == "auto" or match_hands is not None or hand_diagnostics:
        from .handedness import HANDS, analyze_hands

        if match_hands is not None and (
            not isinstance(match_hands, Mapping) or any(h not in HANDS for h in match_hands.values())
        ):
            raise ValueError("match_hands must map player IDs to left or right")
        configured = (match_hands or {}).get(player)
        hand = configured or hand
        if hand not in (*HANDS, "auto"):
            raise ValueError("hand must be left, right, or auto")
        handedness, strokes = analyze_hands(kp, fps, hit_times, hand, "match" if configured else "selection")
        hand = handedness["hand"]
        st = [M.stroke_metrics(kp, fps, s, court, hand if s["kind"] != "unknown" else None) for s in strokes]
    else:
        st = [M.stroke_metrics(kp, fps, s, court, hand) for s in S.strokes(kp, fps, hit_times, hand)]
    g = ground_point(kp); ev = []
    for s in st:
        pos = None
        if court is not None:
            i = int(np.clip(round(s["t"] * fps), 0, len(kp) - 1))
            if np.isfinite(g[i]).all():
                cx, cy = court.to_court(g[i]); pos = court_position(cx, cy, court.width, court.length)
        kind = s["kind"]
        label_hand = None if handedness is not None and kind == "unknown" else hand
        lab = ShotLabel(position=pos, hand=label_hand, shot_type="serve" if kind == "serve" else None,
                        side=kind if kind in ("forehand", "backhand") else None)
        evid = [f"pose: {x}" for x in s["evidence"]]
        if hit_times is not None: evid.insert(0, f"audio: ball hit at {s['t']:.3f} s")
        ev.append(Event("contact", s["t"], player, lab, s["confidence"], evid))
    verify(ev, min_confidence=min_confidence)
    if handedness is not None:
        for event, stroke in zip(ev, st):
            if stroke["kind"] == "unknown":
                event.verified = False
    if movement_confidence is not None:
        confidence = np.asarray(movement_confidence)
        if court is None or hit_times is None or confidence.shape != kp.shape[:2]:
            raise ValueError("story movement needs a court, audio contacts, and per-joint confidence")
        ankles = [J["l_ankle"], J["r_ankle"]]
        ankle_confidence = confidence[:, ankles]
        observed = (np.isfinite(ankle_confidence) & (ankle_confidence >= 0.3)).all(axis=1)
        locations = kp[:, ankles].mean(axis=1)
        locations[~observed] = np.nan
        positions = court.to_court(locations)
        for event in ev:
            if event.verified:
                distance = M.precontact_displacement(positions, fps, event.t)
                if distance is not None:
                    event.attrs["precontact_displacement_m"] = round(distance, 3)
    footwork = M.footwork(kp, fps, court)
    if handedness is not None:
        # With no usable scale or landmark, an opt-in measurement is unknown.
        for measurements in (footwork, *st):
            for key, value in measurements.items():
                if isinstance(value, float) and not np.isfinite(value):
                    measurements[key] = None
    out = dict(fps=fps, hand=hand, strokes=st, events=[e.to_dict() for e in ev], footwork=footwork)
    if handedness is not None:
        out["handedness"] = handedness
    SY = _syllables() if do_syllables else None
    if SY is not None and len(kp) > fps * 3:
        sy = SY.fit(kp, fps, k=k)
        out["syllables"] = dict(k=sy["k"], instances=sy["instances"])
    return out


def stroke_rows(result, session, group=None):
    """Flatten strokes for compare.compare(): one row per stroke with session/group tags."""
    return [dict(s, session=session, group=group if group is not None else session) for s in result["strokes"]]
