"""Opt-in match hand and per-contact cues for one already tracked player.

Use wrist peaks within the existing 250 ms contact window. A clear mover is
at least 4 torso lengths/s, 1 torso length/s faster and at least 1.35 times
as fast as the other wrist. Spacing at contact is close up to 0.35 torso lengths
and separated from 0.60. Intermediate spacing leaves the judgment unknown.

Stępień et al. observed a faster non-dominant wrist at two-handed backhand
contact. Wrist speed alone is insufficient to identify a hand in that case.
https://pmc.ncbi.nlm.nih.gov/articles/PMC3588639/
"""

from collections import Counter

import numpy as np

from . import strokes as S
from .skeleton import J

HANDS = ("right", "left")
# All distances are relative to the clip's torso scale. The gap between these
# thresholds avoids claiming either grip from an intermediate wrist spacing.
_CLOSE = 0.35
_SEPARATED = 0.60
_MIN_SPEED_RATIO = 1.35
_MIN_SPEED_GAP = 1.0  # torso lengths per second
_MIN_VOTES = 2
_MIN_SUPPORT = 2 / 3
_WRISTS = [J["r_wrist"], J["l_wrist"]]


def _contact_cue(frame, peaks, scale):
    wrists = frame[_WRISTS]
    if not np.isfinite(scale) or scale <= 0 or not np.isfinite(wrists).all() or not np.isfinite(frame[S._HIPS]).all():
        return "unknown", None
    distance = float(np.hypot(*(wrists[0] - wrists[1])) / scale)
    if distance <= _CLOSE:
        # The non-dominant wrist can contribute more speed to a two-hander.
        # Close wrists should never be treated as a switch or vote for a hand.
        return "close", None
    if distance < _SEPARATED or not all(np.isfinite(peak) for peak in peaks):
        return "unknown", None
    fast = int(peaks[1] > peaks[0])
    strongest, other = peaks[fast], peaks[1 - fast]
    if strongest < S._MIN_WRIST_SPEED or strongest - other < _MIN_SPEED_GAP or strongest < _MIN_SPEED_RATIO * other:
        return "apart", None
    return "apart", HANDS[fast]


def _auto_hand(kp, cues, scale):
    votes = Counter()
    serves = Counter()
    for _, i, _, hand in cues:
        if hand is not None:
            votes[hand] += 1
            if S._classify_frame(kp[i], hand, scale)[0] == "serve":
                serves[hand] += 1
    # Prefer repeated serve-like evidence. In the absence of repeated serves,
    # one serve-like contact can carry extra weight but needs another vote.
    weighted = serves if serves.total() >= _MIN_VOTES else votes + serves + serves
    order = weighted.most_common(1)
    hand, confidence = (None, 0.0)
    if votes.total() >= _MIN_VOTES and order:
        winner, count = order[0]
        support = count / weighted.total()
        if support >= _MIN_SUPPORT:
            hand, confidence = winner, round(support, 3)
    return dict(hand=hand, source="inferred" if hand else "unknown", confidence=confidence,
                votes={h: votes[h] for h in HANDS}, serve_like_votes={h: serves[h] for h in HANDS})


def _shot(frame, t, separation, mover, hand, scale):
    switch = None
    style = None
    if hand is None:
        kind, confidence, evidence = "unknown", 0.0, ["match hand unresolved"]
    elif mover is not None and mover != hand:
        kind, confidence, evidence = "unknown", 0.0, ["opposite wrist moves clearly faster with the wrists apart"]
        switch = True
    else:
        kind, confidence, evidence = S._classify_frame(frame, hand, scale)
        if separation == "close" and kind == "backhand":
            style, switch = "two_handed", False
        elif mover == hand:
            switch = False
            if kind == "backhand":
                style = "one_handed"
        elif kind != "unknown":
            style = "unknown" if kind == "backhand" else None
            kind, confidence, evidence = "unknown", 0.0, ["hitting wrist unclear at contact"]
    return dict(t=t, kind=kind, confidence=round(confidence, 2), evidence=evidence,
                hitting_hand=mover, switch_hand=switch, backhand_style=style)


def analyze_hands(kp, fps, hit_times, hand, source):
    """Return match-hand metadata and diagnostic strokes.

    Inference uses only supplied contact times. Confidence for an inferred hand
    is weighted vote share, not a calibrated probability. Without sufficient
    evidence there is no inferred hand, and no handed stroke label is issued.
    """
    if hit_times is None and hand == "auto":
        return _auto_hand(kp, (), None), []
    scale = S.body_scale(kp)
    speeds = [S._wrist_speed(kp, fps, candidate, scale) for candidate in HANDS]
    if hit_times is None:
        times = S._contact_times(speeds[HANDS.index(hand)], fps, None)
    else:
        times = S._contact_times(np.fmax(*speeds), fps, hit_times)

    cues = []
    for t in times:
        i = int(np.clip(round(t * fps), 0, len(kp) - 1))
        a = int(max(0, (t - S._CONTACT_WINDOW_S) * fps))
        b = int(min(len(kp), (t + S._CONTACT_WINDOW_S) * fps + 1))
        peaks = [np.fmax.reduce(speed[a:b], initial=np.nan) for speed in speeds]
        separation, mover = _contact_cue(kp[i], peaks, scale)
        cues.append((t, i, separation, mover))

    summary = _auto_hand(kp, cues, scale) if hand == "auto" else dict(hand=hand, source=source, confidence=1.0)
    strokes = [_shot(kp[i], t, separation, mover, summary["hand"], scale) for t, i, separation, mover in cues]
    return summary, strokes
