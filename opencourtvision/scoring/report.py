"""Serialize tennis and padel rules states as MatchReport v2 snapshots."""

from .formats import game_point_state
from .rules import advance, score_call, serve_side


def abstain_score_snapshot():
    """Return an unlocked model snapshot with every score field withheld."""
    return dict.fromkeys((
        "sets", "games", "points", "call", "server_team", "serve_side", "tiebreak", "deciding_point",
        "deuce_index", "advantage_team", "game_point", "break_point", "set_point", "match_point", "done",
    )) | dict(state="abstain", confidence=0.0, source="model", locked=False)


def _flags(st, fmt):
    set_point = match_point = False
    if not st.done:
        for winner in ("A", "B"):
            nxt = advance(st, winner, fmt)
            if sum(nxt.sets) > sum(st.sets):
                set_point = True
            if nxt.done:
                match_point = True
    return set_point, match_point


def describe_score_snapshot(st, fmt, *, source="model", confidence=0.92):
    """Serialize one measured ScoreState in team A/B order for MatchReport v2."""
    if fmt.sport not in ("tennis", "padel") or fmt.system != "games_sets":
        raise ValueError("MatchReport v2 score snapshots support tennis and padel")
    if source not in ("model", "user"):
        raise ValueError("snapshot source must be model or user")
    confidence = float(confidence)
    if not 0.0 <= confidence <= 1.0:
        raise ValueError("snapshot confidence must be between 0 and 1")
    set_point, match_point = _flags(st, fmt)
    if st.done:
        body = dict(
            sets=list(st.sets), games=list(st.games), points=list(st.pts), call="0-0", server_team=st.server,
            serve_side=None, tiebreak=False, deciding_point=None, deuce_index=0, advantage_team=None,
            game_point=False, break_point=False, set_point=False, match_point=False, done=True,
        )
    elif st.tb:
        body = dict(
            sets=list(st.sets), games=list(st.games), points=list(st.pts), call=score_call(st, fmt),
            server_team=st.server, serve_side=serve_side(st, fmt), tiebreak=True, deciding_point=None,
            deuce_index=0, advantage_team=None, game_point=False, break_point=False, set_point=set_point,
            match_point=match_point, done=False,
        )
    else:
        si = 0 if st.server == "A" else 1
        g = game_point_state(st.pts[si], st.pts[1 - si], fmt.deuce_rule)
        deciding = None
        if g["deciding"]:
            deciding = "star_point" if fmt.deuce_rule == "star_point" else "golden_point"
        adv = None
        if g["call"] == "ad in":
            adv = st.server
        elif g["call"] == "ad out":
            adv = "B" if st.server == "A" else "A"
        body = dict(
            sets=list(st.sets), games=list(st.games), points=list(st.pts), call=g["call"], server_team=st.server,
            serve_side=serve_side(st, fmt), tiebreak=False, deciding_point=deciding, deuce_index=g["deuce_n"],
            advantage_team=adv, game_point=g["game_point_for"] is not None, break_point=bool(g["break_point"]),
            set_point=set_point, match_point=match_point, done=False,
        )
    body.update(state="measured", confidence=round(confidence, 4), source=source, locked=source == "user")
    return body
