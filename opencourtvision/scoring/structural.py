"""Structural cross-checks for the replayed score: serve position and changes of end.

Winners and the running score are never decided from audio alone. The court itself constrains
the score, and these checks read those constraints off the state machine in `rules.py`:

  * serve side: within a game the server alternates deuce court then ad court each point, so the
    serve side constrains the point-count parity (serve side is the biggest marker: deuce = an even
    number of points played in the game, ad = odd). In a tiebreak the side alternates every point
    too. On a deciding (golden / star) point the receivers choose the side, so the score determines
    no side and the check abstains for that point.
  * server: the server changes every game (and every two points in a tiebreak).
  * ends: players change ends after odd games (1, 3, 5, ...) and every 6 points in a tiebreak.

Each check returns its own numeric confidence (0-1). A check that agrees reports the observation's
confidence; a check with no observation, or one the score cannot determine, reports None (no
evidence either way). A conflict never forces a score: a serve-side or server conflict makes the
score unknown from that point on (the replayed score is withheld, exactly as after a winner
abstention), while an ends conflict only lowers confidence -- changeovers are unreliable (players
sometimes do not switch), so a missed end change is weak evidence against the replay.

`replay_with_structural_checks` is `replay.replay_points` with these checks folded in: every row
carries the per-point checks under `structural` plus `structural_confidence` (1.0 = no objection,
0.5 = an ends conflict has cast doubt on the game count, 0.0 = a hard conflict withheld the score).
The soft (ends) cap persists once it appears: the game count stays doubtful until re-anchored by an
external anchor, which this module does not provide.
"""
from __future__ import annotations

from .formats import get_format
from .rules import advance, initial_state, score_call, serve_side

DEFAULT_SIDE_CONFIDENCE = 0.9    # a serve-side observation (labels / court geometry) is fairly reliable
DEFAULT_SERVER_CONFIDENCE = 0.9  # a server observation is fairly reliable
DEFAULT_ENDS_CONFIDENCE = 0.7    # an ends observation is weaker: changeovers are unreliable
ENDS_CONFLICT_CAP = 0.5          # an ends conflict lowers the score confidence to at most this


def _check(name, expected, observed, confidence, hard=True):
    """One structural check. `expected` None means the score determines nothing here."""
    if observed is None:
        return dict(check=name, expected=expected, observed=None, agrees=None, confidence=None,
                    note="no observation")
    if expected is None:
        return dict(check=name, expected=None, observed=observed, agrees=None, confidence=None,
                    note="side not determined by the score (deciding point)")
    if observed == expected:
        return dict(check=name, expected=expected, observed=observed, agrees=True,
                    confidence=round(float(confidence), 3), note="agrees with the replayed score")
    return dict(check=name, expected=expected, observed=observed, agrees=False,
                confidence=0.0 if hard else ENDS_CONFLICT_CAP,
                note=f"conflicts with the replayed score (expected {expected}, observed {observed})")


def check_serve_side(state, observed_side, fmt, confidence=DEFAULT_SIDE_CONFIDENCE):
    """Serve side for the point played from `state` vs the observed side ('deuce'/'ad'/None)."""
    return _check("serve_side", serve_side(state, fmt), observed_side, confidence, hard=True)


def check_server(state, observed_server, confidence=DEFAULT_SERVER_CONFIDENCE):
    """Server for the point played from `state` vs the observed server ('A'/'B'/None)."""
    return _check("server", state.server, observed_server, confidence, hard=True)


def check_ends(state, observed_ends, confidence=DEFAULT_ENDS_CONFIDENCE):
    """Which end team A is at for the point played from `state` vs the observed end (0/1/None)."""
    return _check("ends", state.ends, observed_ends, confidence, hard=False)


def observations_from_evidence(evidence):
    """PointEvidence list -> per-point observation dicts (side/server/ends + confidences).

    Only the values the evidence actually carries are included; a missing observation means that
    check is skipped for the point, never guessed.
    """
    out = []
    for ev in evidence or []:
        obs = {}
        if getattr(ev, "side", None) is not None:
            obs["side"] = ev.side.value
            obs["side_confidence"] = ev.side.acc
        if getattr(ev, "server", None) is not None:
            obs["server"] = ev.server.value
            obs["server_confidence"] = ev.server.acc
        if getattr(ev, "ends", None) is not None:
            obs["ends"] = ev.ends.value
            obs["ends_confidence"] = ev.ends.acc
        out.append(obs)
    return out


def structural_checks(states_before, observations, fmt):
    """Per-point {serve_side, server, ends} check dicts for states before each point."""
    rows = []
    for st, obs in zip(states_before, observations or []):
        obs = obs or {}
        rows.append(dict(
            serve_side=check_serve_side(st, obs.get("side"), fmt, obs.get("side_confidence", DEFAULT_SIDE_CONFIDENCE)),
            server=check_server(st, obs.get("server"), obs.get("server_confidence", DEFAULT_SERVER_CONFIDENCE)),
            ends=check_ends(st, obs.get("ends"), obs.get("ends_confidence", DEFAULT_ENDS_CONFIDENCE))))
    return rows


def _state_dict(st, fmt):
    return dict(sets=list(st.sets), games=list(st.games), pts=list(st.pts), server=st.server,
                tiebreak=st.tb, call=None if st.done else score_call(st, fmt), done=st.done)


def _winner_of(entry):
    if isinstance(entry, dict):
        return entry.get("winner"), float(entry.get("winner_confidence") or 0.0)
    return entry, 0.0


def replay_with_structural_checks(winners, observations=None, fmt=None, first_server="A"):
    """Replay a winner sequence through the rules, cross-checked against structural observations.

    `winners`: per point, "A"/"B"/None or dict(winner, winner_confidence). `observations`: per point,
    dicts with any of side ('deuce'/'ad'), server ('A'/'B'), ends (0/1), each optionally with a
    *_confidence. Rows match `replay.replay_points` plus `structural` (the three checks),
    `structural_confidence` (1.0 / 0.5 / 0.0, see the module docstring) and a `note` naming a
    structural conflict when one withholds or doubts the score.
    """
    fmt = fmt or get_format("tennis", "advantage")
    st = initial_state(fmt, first_server)
    rows, worst, unknown, withheld, ends_cap = [], 1.0, False, False, 1.0
    for i, entry in enumerate(winners):
        w, conf = _winner_of(entry)
        before = st
        obs = (observations[i] if observations and i < len(observations) else None) or {}
        checks = dict(
            serve_side=check_serve_side(before, obs.get("side"), fmt,
                                        obs.get("side_confidence", DEFAULT_SIDE_CONFIDENCE)),
            server=check_server(before, obs.get("server"),
                                obs.get("server_confidence", DEFAULT_SERVER_CONFIDENCE)),
            ends=check_ends(before, obs.get("ends"), obs.get("ends_confidence", DEFAULT_ENDS_CONFIDENCE)))
        hard = next((c for c in (checks["serve_side"], checks["server"]) if c["agrees"] is False), None)
        soft = checks["ends"]["agrees"] is False
        note = None
        if unknown:
            note = "match_already_over" if st.done else "score_unknown_after_abstention"
        elif hard is not None:
            unknown = True
            withheld = True
            note = f"structural_conflict_{hard['check']}"
        elif w in ("A", "B") and not st.done:
            st = advance(st, w, fmt)
            worst = min(worst, conf)
            if soft:
                ends_cap = min(ends_cap, ENDS_CONFLICT_CAP)
                note = "structural_ends_mismatch"
        else:
            unknown = True
            note = "match_already_over" if st.done else "winner_unknown"
            if soft:
                ends_cap = min(ends_cap, ENDS_CONFLICT_CAP)
        struct_conf = 0.0 if withheld else ends_cap
        rows.append(dict(point=i + 1, winner=w, winner_confidence=conf if w in ("A", "B") else 0.0,
                         score_before=_state_dict(before, fmt), score_after=_state_dict(st, fmt),
                         score_confidence=0.0 if unknown else round(min(worst, ends_cap), 3),
                         verified=not unknown, note=note, structural=checks,
                         structural_confidence=struct_conf))
    return rows


def structural_final(rows):
    """Final set score from structural replay rows, or a withheld result.

    Returns dict(sets, games, pts, server, done, confidence, measured, reason). `measured` is True
    only when every point has an accepted winner and no hard structural conflict withheld the score.
    """
    if not rows:
        return dict(sets=None, games=None, pts=None, server=None, done=False, confidence=0.0,
                    measured=False, reason="no points")
    abstained = sum(1 for r in rows if r["winner"] not in ("A", "B"))
    conflicted = [r["point"] for r in rows if r["note"] and r["note"].startswith("structural_conflict_")]
    last = rows[-1]["score_after"]
    if abstained or conflicted:
        why = []
        if abstained:
            why.append(f"{abstained} of {len(rows)} points abstained")
        if conflicted:
            why.append(f"structural conflict at point {conflicted[0]}")
        return dict(sets=None, games=None, pts=None, server=None, done=False, confidence=0.0,
                    measured=False, reason="; ".join(why) + "; final withheld")
    conf = min((r["score_confidence"] for r in rows), default=0.0)
    return dict(sets=last["sets"], games=last["games"], pts=last["pts"], server=last["server"],
                done=last["done"], confidence=round(conf, 3), measured=True, reason=None)
