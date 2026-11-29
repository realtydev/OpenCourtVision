"""Fix screen: surface the least-certain calls (bounce, point winner, player ID) for one-tap confirm / click to fix.

Priority: model struggle tags from capture-quality first (hard conditions), then lowest confidence. Every answer is stored
as a labelled example under session/fixes/ (no faces, no names). Watch taps arrive via taps.py as weak labels.
"""
import json
import os
import time
import uuid

from ..scoring.rules import USER_WINNER_SOURCES

KINDS = ("bounce", "point_winner", "player_id", "score_check", "cut_off")


def prioritise(items, struggle_tags=()):
    """Sort review items: struggle-tagged first, then ascending confidence, then time order."""
    struggle = set(struggle_tags or ())

    def key(it):
        hard = 0 if (set(it.get("struggle_tags") or ()) & struggle or it.get("hard_condition")) else 1
        return (hard, float(it.get("confidence", 1.0)), float(it.get("t", 0.0)))

    return sorted(items, key=key)


def _decoder_priorities(points, decoded, point_ids):
    if decoded is None and point_ids is None:
        return {}, set()
    if decoded is None or point_ids is None:
        raise ValueError("a decoder result and its point IDs must be supplied together")
    ids = tuple(point_ids)
    unique_ids = set(ids)
    if len(ids) != len(decoded.confidence) or len(unique_ids) != len(ids):
        raise ValueError("provide one distinct point ID per decoded segment")
    if not unique_ids <= {point["id"] for point in points}:
        raise ValueError("decoded point IDs must belong to the current match")
    confirmed = {ids[index] for index in decoded.confirmed_indices}
    order = decoded.ask_order(exclude=decoded.confirmed_indices)
    return {ids[index]: rank for rank, index in enumerate(order)}, confirmed


def build_queue(session, n=12, *, decoded=None, decoded_point_ids=None):
    """Refresh review, optionally using a decoder result mapped by stable point IDs."""
    items = []
    struggle = (session.get("quality") or {}).get("struggle_tags") or []
    points = session.get("points") or []
    ranks, confirmed = _decoder_priorities(points, decoded, decoded_point_ids)
    for p in points:
        if p.get("winner_src") not in USER_WINNER_SOURCES and p["id"] not in confirmed:
            items.append(dict(id=f"pw-{p['id']}", kind="point_winner", point=p["id"], t=p.get("first_hit", 0),
                              confidence=float(p.get("winner_confidence", 0.5)),
                              prompt="Who won this point?", options=["A", "B", "skip"],
                              current=p.get("winner"), struggle_tags=struggle,
                              hard_condition=bool(struggle)))
        if p.get("bounce_confidence", 1.0) < 0.8:
            items.append(dict(id=f"bc-{p['id']}", kind="bounce", point=p["id"], t=p.get("last_hit", 0),
                              confidence=float(p.get("bounce_confidence", 0.5)),
                              prompt="Click where the final bounce landed (or N if none / cut off).",
                              current=p.get("bounce"), struggle_tags=struggle, hard_condition=bool(struggle)))
        if p.get("player_id_confidence", 1.0) < 0.75:
            items.append(dict(id=f"pid-{p['id']}", kind="player_id", point=p["id"], t=p.get("first_hit", 0),
                              confidence=float(p.get("player_id_confidence", 0.5)),
                              prompt="Confirm who is who (court side / role, never a face).",
                              current=p.get("player_id"), struggle_tags=struggle, hard_condition=bool(struggle)))
    ordered = prioritise(items, struggle)
    if ranks:
        slots = [i for i, item in enumerate(ordered) if item["kind"] == "point_winner" and item["point"] in ranks]
        ranked = sorted((ordered[i] for i in slots), key=lambda item: ranks[item["point"]])
        for index, item in zip(slots, ranked, strict=True):
            ordered[index] = item
    queue = ordered[:n]
    session["review"] = queue
    return queue


def apply_fix(session, item_id, value, source="user"):
    """Record one fix as a labelled example. source: user | watch | confirm.
    Returns the example and, for a point winner, the updated score timeline.
    The caller saves the session. The fix record stays a labelled example."""
    item = next((x for x in session.get("review") or [] if x["id"] == item_id), None)
    if item is None:
        raise KeyError(item_id)
    if item["kind"] == "point_winner":
        from ..api.engine import rescore_corrections
        from ..api.types import MatchResult

        meta = {key: session.get(key) for key in ("sport", "format_preset", "format", "first_server")}
        match = MatchResult(points=session.get("points") or [], uncertain_queue=session["review"], meta=meta)
        points, _, (timeline, _) = rescore_corrections(match, [{"item_id": item_id, "value": value, "source": source}])
    ex = dict(schema="vamos.fix.v1", id=str(uuid.uuid4()), item_id=item_id, kind=item["kind"],
              point=item.get("point"), t=item.get("t"), value=value, source=source,
              struggle_tags=item.get("struggle_tags") or [],
              created=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              # privacy: no face embeddings, no biometric templates, no real names
              privacy=dict(faces=False, biometrics=False, names=False))
    path = os.path.join(session["paths"]["fixes"], f"{ex['id']}.json")
    with open(path, "w") as f:
        json.dump(ex, f, indent=2)
    # reflect into session points
    if item["kind"] == "point_winner":
        session["points"] = points
        session["score_timeline"] = timeline
        ex["score_timeline"] = timeline
    else:
        for p in session.get("points") or []:
            if p["id"] != item.get("point"): continue
            if item["kind"] == "bounce":
                p["bounce"] = value; p["bounce_confidence"] = 1.0
            elif item["kind"] == "player_id":
                p["player_id"] = value; p["player_id_confidence"] = 1.0
    session["review"] = [x for x in session["review"] if x["id"] != item_id]
    session.setdefault("n_fixes", 0)
    session["n_fixes"] += 1
    return ex


def list_fixes(session):
    d = session["paths"]["fixes"]
    out = []
    for name in sorted(os.listdir(d)):
        if name.endswith(".json"):
            out.append(json.load(open(os.path.join(d, name))))
    return out
