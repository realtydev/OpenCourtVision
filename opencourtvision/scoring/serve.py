"""Serve-outcome classification for serve-only segments (one hit in clip_bounds).

A serve-only segment is usually a fault, a double fault, an ace, or an unreturned serve. The old
`fault_like` flag (next serve within 20 s) missed all 18 serve-only segments on the measured run:
after `attach_faults` merges the quick ones, the survivors are exactly the cases where the next
serve was NOT quick -- so the classifier below looks at the gap to the next segment and at what
that next segment is, and abstains whenever the audio alone cannot tell a fault from an ace.

Confidence scale (0-1, on every result): audio-only calls top out around 0.7 -- the gap between a
fault + quick second serve and an ace + next point is a matter of seconds, and slow retrievals blur
it further. A ball-track `serve_in` value, when present, is what lifts a call toward the 0.95
coach bar; without it the engine says what it can and abstains on the rest.

Outcomes: 'fault' (first serve faulted, a second serve followed), 'double_fault' (second serve
faulted, point over), 'ace' (serve in, unreturned -- only with landing evidence), 'unreturned'
(serve in or unknown, point over after one hit, no landing evidence), 'abstain'.
"""
from __future__ import annotations

QUICK_SECOND_SERVE_S = 15.0    # a second serve within this of a fault is a quick re-serve
FAULT_NEXT_SERVE_S = 25.0       # a serve-only segment followed this soon by another serve was a fault
NORMAL_POINT_GAP_S = 30.0       # a longer gap after one hit means the point ended (ace / unreturned)
ACE_CONFIDENCE = 0.9            # serve in (ball track) + no return made
FAULT_CONFIDENCE = 0.7          # fault + quick second serve + rally after it
DOUBLE_FAULT_CONFIDENCE = 0.6   # two serve-only segments in a row, then a normal gap
UNRETURNED_CONFIDENCE = 0.55    # one hit, then a long reset before the next point


def classify_serve(seg, next_seg=None, prev_seg=None):
    """Classify one serve-only segment. `seg`/`next_seg`/`prev_seg` are clip_bounds dicts (or any dict
    with hits, t0, t1); `seg` may also carry `serve_in` (ball track, True/False/None).

    Returns dict(outcome, confidence, reasons). Non-serve-only segments return outcome None with
    confidence 0.0 -- this classifier only speaks about serve-only segments.
    """
    if seg.get("hits") != 1:
        return {"outcome": None, "confidence": 0.0, "method": "not_serve_only",
                "reasons": ["not a serve-only segment"]}
    serve_in = seg.get("serve_in")
    if serve_in is True and seg.get("return_made") is False:
        return {"outcome": "ace", "confidence": ACE_CONFIDENCE, "method": "ace_unreturned",
                "reasons": ["serve landed in, no return made"]}
    prev_fault = bool(prev_seg and prev_seg.get("hits") == 1
                      and seg["t0"] - prev_seg["t1"] <= FAULT_NEXT_SERVE_S)
    if serve_in is False:
        # Ball track says the serve missed. This does not need a next segment. A miss after a recent
        # serve-only segment is a double fault (the point ended); otherwise it is a first-serve fault.
        if prev_fault:
            return {"outcome": "double_fault", "confidence": 0.8, "method": "double_fault",
                    "reasons": ["ball track: second serve out"]}
        return {"outcome": "fault", "confidence": 0.8, "method": "fault",
                "reasons": ["ball track: serve out"]}
    if next_seg is None:
        return {"outcome": "abstain", "confidence": 0.0, "method": "abstain",
                "reasons": ["no next segment to judge against"]}
    gap = next_seg["t0"] - seg["t1"]
    nxt_hits = next_seg.get("hits", 0)
    if prev_fault and gap >= NORMAL_POINT_GAP_S:
        # Two serve-only segments in a row, then a normal between-point gap: the second serve faulted.
        return {"outcome": "double_fault", "confidence": DOUBLE_FAULT_CONFIDENCE, "method": "double_fault",
                "reasons": ["second serve-only segment after a fault, point ended after it"]}
    if nxt_hits == 1 and gap <= FAULT_NEXT_SERVE_S:
        return {"outcome": "fault", "confidence": FAULT_CONFIDENCE, "method": "fault",
                "reasons": ["another serve followed quickly"]}
    if nxt_hits >= 2 and gap <= QUICK_SECOND_SERVE_S:
        return {"outcome": "fault", "confidence": FAULT_CONFIDENCE, "method": "fault",
                "reasons": ["second serve followed quickly and a rally ensued"]}
    if nxt_hits >= 2 and gap >= NORMAL_POINT_GAP_S:
        return {"outcome": "unreturned", "confidence": UNRETURNED_CONFIDENCE, "method": "unreturned",
                "reasons": ["one hit, then a long reset before the next point"]}
    return {"outcome": "abstain", "confidence": 0.0, "method": "abstain",
            "reasons": [f"gap to next segment {gap:.1f}s is ambiguous (fault vs ace)"]}


def classify_serves(segments):
    """Attach serve_outcome / serve_outcome_confidence / serve_outcome_reason to every segment in a
    clip_bounds list (in place). Non-serve-only segments get outcome None and confidence 0.0."""
    for i, s in enumerate(segments):
        res = classify_serve(s, segments[i + 1] if i + 1 < len(segments) else None,
                             segments[i - 1] if i else None)
        s["serve_outcome"] = res["outcome"]
        s["serve_outcome_confidence"] = res["confidence"]
        s["serve_outcome_method"] = res.get("method", "abstain")
        s["serve_outcome_reason"] = "; ".join(res["reasons"])
    return segments
