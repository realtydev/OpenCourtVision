"""Running score from accepted point winners plus the rules of tennis.

This is the measured score path: the score before/after every point comes from replaying the winners
the engine actually emitted through the rules in `rules.py`. Audio/STT callouts are a cross-check only
(see `cross_check_callouts`): a callout that disagrees with the replayed score is recorded as a
mismatch and never overrides a legal winner path.

Confidence scale (0-1, on every row): `score_confidence` is the weakest accepted winner confidence
so far in the match (the chain is only as strong as its weakest point). The first abstained point
sets it to 0.0 from there on -- the score after an abstention is unknown, not estimated. A final
score is `measured` only when every point has an accepted winner; otherwise it is withheld (None)
with a reason, never invented. A supplied `--final` is an override, not a measured result, and is
handled by the caller, not here.
"""
from __future__ import annotations

from .callouts import parse_callout
from .formats import get_format
from .rules import USER_WINNER_SOURCES, advance, canonical_call, initial_state, score_call


def _state_dict(st, fmt):
    return dict(sets=list(st.sets), games=list(st.games), pts=list(st.pts), server=st.server,
                tiebreak=st.tb, call=None if st.done else score_call(st, fmt), done=st.done)


def _winner_of(entry):
    if isinstance(entry, dict):
        return entry.get("winner"), float(entry.get("winner_confidence") or 0.0)
    return entry, 0.0


def replay_points(winners, fmt=None, first_server="A"):
    """Replay a winner sequence through the rules.

    `winners`: per point, "A"/"B"/None or dict(winner, winner_confidence). Returns one row per point:
    point (1-based), winner, winner_confidence, score_before, score_after (state dicts),
    score_confidence (weakest accepted winner confidence so far; 0.0 once any point abstained),
    verified (False from the first abstention or point after match end on), note.
    """
    fmt = fmt or get_format("tennis", "advantage")
    st = initial_state(fmt, first_server)
    rows, worst, unknown = [], 1.0, False
    for i, entry in enumerate(winners):
        w, conf = _winner_of(entry)
        before = st
        note = None
        if unknown:
            # The chain is already broken: do not apply later winners to a score that skipped a point.
            note = "match_already_over" if st.done else "score_unknown_after_abstention"
        elif w in ("A", "B") and not st.done:
            st = advance(st, w, fmt)
            worst = min(worst, conf)
        else:
            unknown = True
            note = "match_already_over" if st.done else "winner_unknown"
        rows.append(dict(point=i + 1, winner=w, winner_confidence=conf if w in ("A", "B") else 0.0,
                         score_before=_state_dict(before, fmt), score_after=_state_dict(st, fmt),
                         score_confidence=0.0 if unknown else worst,
                         verified=not unknown, note=note))
    return rows


def final_score(winners, fmt=None, first_server="A"):
    """The final set score from a winner sequence, or a withheld result.

    Returns dict(sets, games, pts, server, done, confidence, measured, reason). `measured` is True
    only when every point has an accepted winner; otherwise sets/games/pts are None and the reason
    says how many points abstained. Never invents a final score.
    """
    rows = replay_points(winners, fmt, first_server)
    abstained = sum(1 for r in rows if r["winner"] not in ("A", "B"))
    last = rows[-1]["score_after"] if rows else None
    if not rows:
        return dict(sets=None, games=None, pts=None, server=None, done=False, confidence=0.0,
                    measured=False, reason="no points")
    if abstained:
        return dict(sets=None, games=None, pts=None, server=None, done=False, confidence=0.0,
                    measured=False, reason=f"{abstained} of {len(rows)} points abstained; final withheld")
    conf = min((r["winner_confidence"] for r in rows), default=0.0)
    return dict(sets=last["sets"], games=last["games"], pts=last["pts"], server=last["server"],
                done=last["done"], confidence=round(conf, 3), measured=True, reason=None)


def cross_check_callouts(rows, callouts, fmt=None, *, segs=None):
    """Compare heard score callouts against the replayed score_before. Callouts are a cross-check only.

    Callouts carry a 1-based point number and heard text. With `segs`, the numbers identify original
    segments and are translated to replay points, skipping first-serve faults. Only independently
    verified before-scores are comparable, including the before-score of the first unresolved point.
    Returned mismatches carry the replay point number. Nothing here changes any score.
    """
    fmt = fmt or get_format("tennis", "advantage")
    by_point = {r["point"]: r for r in rows}
    segment_points = None
    if segs is not None:
        scored = (i for i, seg in enumerate(segs, 1) if not _is_first_serve_fault(seg))
        segment_points = {segment: point for point, segment in enumerate(scored, 1)}
    out = []
    for c in callouts or []:
        point = c.get("point")
        if segment_points is not None:
            point = segment_points.get(point)
        row = by_point.get(point)
        if row is None or not (row["verified"] or row["note"] == "winner_unknown"):
            continue
        parsed = parse_callout(c.get("text") or "")
        if parsed is None:
            continue
        if parsed[0] in ("deuce_n", "ad_n", "deciding") and fmt.deuce_rule == "advantage":
            continue  # numbered/deuce-count calls are not comparable under advantage scoring
        call = canonical_call(parsed)
        if call is None:
            continue
        expected = row["score_before"]["call"]
        if expected is not None and call != expected:
            out.append(dict(point=point, heard=c.get("text"), expected=expected,
                            note=f"callout says {call}, replayed score before the point is {expected}"))
    return out


OTHER = {"A": "B", "B": "A"}
SCORED_SERVE_OUTCOMES = ("ace", "unreturned", "double_fault")
SERVE_WINNER_REASONS = tuple([f"serve outcome {outcome}"] for outcome in SCORED_SERVE_OUTCOMES)


def _is_first_serve_fault(seg):
    """A known first-serve fault is not a scored point."""
    if seg.get("serve_outcome") == "fault":
        return True
    if seg.get("fault_like") and seg.get("serve_outcome") not in SCORED_SERVE_OUTCOMES:
        return True
    return False


def entries_from_segments(segs, first_server="A", fmt=None, stamp=True):
    """Winner sequence for score replay, skipping known first-serve faults.

    A classified double fault can award the point to the receiver and an ace or unreturned serve
    to the server while the replay has a verified score prefix. Recompute previously stamped serve
    winners so an earlier correction can change which team was serving. With `stamp=False`, inputs
    are read-only.
    """
    fmt = fmt or get_format("tennis", "advantage")
    server = first_server if first_server in ("A", "B") else "A"
    st = initial_state(fmt, server)
    entries = []
    verified = True
    for s in segs:
        if _is_first_serve_fault(s):
            continue
        outcome = s.get("serve_outcome")
        source = s.get("winner_src")
        was_serve_winner = source == "model" and s.get("winner_reasons") in SERVE_WINNER_REASONS
        w = None if was_serve_winner else s.get("winner")
        can_replay = verified and not st.done
        from_serve = (
            w not in ("A", "B")
            and source not in USER_WINNER_SOURCES
            and outcome in SCORED_SERVE_OUTCOMES
            and can_replay
            and st.server in ("A", "B")
        )
        if from_serve:
            w = OTHER[st.server] if outcome == "double_fault" else st.server
        confidence_key = "serve_outcome_confidence" if from_serve else "winner_confidence"
        conf = 0.0
        if w in ("A", "B"):
            try:
                conf = float(s.get(confidence_key) or 0.0)
            except (TypeError, ValueError):
                pass
        else:
            w = None
        entries.append(dict(winner=w, winner_confidence=conf))
        if stamp and (from_serve or was_serve_winner):
            s["winner"] = w
            s["winner_confidence"] = conf
            s["winner_src"] = "model"
            s["winner_method"] = (s.get("serve_outcome_method") or outcome) if from_serve else "abstain"
            s["winner_reasons"] = [f"serve outcome {outcome}"] if from_serve else ["serve winner could not be replayed"]
        verified = can_replay and w is not None
        if verified:
            st = advance(st, w, fmt)
    return entries
