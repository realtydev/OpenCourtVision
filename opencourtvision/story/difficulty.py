"""Bounded audio and pose cues for ranking difficult-shot candidates."""

from bisect import bisect_left, bisect_right
from math import isfinite

import numpy as np

from ..detection.audio import FRAME_RATE

_PEAK_WINDOW = np.arange(-2, 3)
_BACKGROUND_BEFORE = np.arange(-12, -3)
_BACKGROUND_AFTER = np.arange(4, 13)


def contact_strength(times, loudness):
    """Return nonnegative contact contrast in dB against nearby background.

    The louder shoulder of the window wins so a sustained change in level
    does not turn into a sharp contact. Out-of-range samples supply no cue.
    """
    strengths = np.zeros(len(times))
    frames = np.rint(np.asarray(times) * FRAME_RATE).astype(int)
    valid = (frames >= -_BACKGROUND_BEFORE[0]) & (frames < len(loudness) - _BACKGROUND_AFTER[-1])
    centers = frames[valid, None]
    if len(centers):
        peak = loudness[centers + _PEAK_WINDOW].max(axis=1)
        before = np.median(loudness[centers + _BACKGROUND_BEFORE], axis=1)
        after = np.median(loudness[centers + _BACKGROUND_AFTER], axis=1)
        contrast = peak - np.maximum(before, after)
        strengths[valid] = np.where(np.isfinite(contrast), np.maximum(0, contrast), 0)
    return strengths


def isolated_reflex(gaps, i):
    """Return 0–1.72 for one short return gap between longer gaps."""
    if not 1 < i < len(gaps):
        return 0.0
    gap = gaps[i - 1]
    if 0.36 <= gap < 0.6 and min(gaps[i - 2], gaps[i]) >= 0.7:
        return 1.0 + 3.0 * (0.6 - gap)
    return 0.0


def reply_after_strong_contact(gaps, levels, typical_level, i):
    """Return 0–1.7 for a clear reply after an unusually strong incoming contact."""
    if not 1 < i < len(gaps) or gaps[i - 2] < 0.7 or not 0.7 <= gaps[i - 1] <= 1.8:
        return 0.0
    relative = levels[i - 1] - typical_level
    return min(1.7, 0.9 + relative / 20.0) if relative >= 8 and levels[i] >= 12 else 0.0


def long_gap_contact(gaps, levels, i):
    """Return 0 or 0.5 for a clear mid-rally contact after a long gap."""
    return 0.5 if 1 < i < len(gaps) and gaps[i - 1] >= 2.2 and levels[i] >= 12 else 0.0


def fast_finish(gaps, i):
    """Return 0 or 0.6 for a quick final reply after at least six hits."""
    return 0.6 if i == len(gaps) and len(gaps) >= 5 and 0 < gaps[i - 1] < 0.9 else 0.0


def running_contact(distance_m):
    """Return 0–2.2 for a verified pre-contact displacement of at least 1.4 m."""
    if type(distance_m) not in (float, int) or not isfinite(distance_m) or distance_m < 1.4:
        return 0.0
    return min(2.2, 1.0 + (distance_m - 1.4))


def rank_difficult_shots(segments, loudness, pose_events=()):
    """Rank candidates from the existing 10 ms audio and detected contact times."""
    loudness = np.asarray(loudness)
    contacts = sorted((event for event in pose_events if event.verified and event.type == "contact"
                       and isfinite(event.t)), key=lambda event: event.t)
    contact_times = [event.t for event in contacts]
    ranked = []
    for point, segment in enumerate(segments, 1):
        if segment.get("fault_like") or segment.get("serve_only"):
            continue
        for rally in segment["rallies"]:
            times = rally["times"]
            if len(times) < (2 if contacts else 4):
                continue
            gaps = np.diff(times)
            levels = contact_strength(times, loudness)
            typical = np.median(levels)
            for i in range(1 if contacts else 2, len(times)):
                time = times[i]
                distance = None
                if contacts:
                    first = bisect_left(contact_times, time - 0.025)
                    last = bisect_right(contact_times, time + 0.025)
                    if last - first == 1:
                        distance = contacts[first].attrs.get("precontact_displacement_m")
                movement = running_contact(distance) if distance is not None else 0.0
                cues = [
                    ("isolated quick reply", isolated_reflex(gaps, i)),
                    ("reply after strong contact", reply_after_strong_contact(gaps, levels, typical, i)),
                    ("long gap before clear contact", long_gap_contact(gaps, levels, i)),
                    ("fast finish", fast_finish(gaps, i)),
                    ("running contact", movement),
                ]
                score = sum(value for _, value in cues)
                if score:
                    shot = dict(point=point, t=round(time, 2), score=round(score, 2),
                                why=[reason for reason, value in cues if value])
                    if movement:
                        shot["movement_m"] = distance
                    ranked.append(shot)
    return sorted(ranked, key=lambda row: -row["score"])
