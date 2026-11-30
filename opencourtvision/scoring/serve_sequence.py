"""Track serve attempts from explicit observations in chronological match order."""

import json
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

MAX_RETRY_GAP_S = 20.0


@dataclass(frozen=True)
class _Attempt:
    t_s: float
    server: str
    side: str
    tiebreak: bool
    serve_in: bool | None
    let: bool | None
    receiver_swing: bool | None
    hits: int | None

    @property
    def court(self):
        return self.server, self.side, self.tiebreak


def _attempts(rows):
    if not isinstance(rows, list):
        raise ValueError("serve attempts must be a JSON array")
    previous = -1.0
    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"serve attempt {i} must be an object")
        t = row.get("t_s")
        if type(t) not in (int, float) or not isfinite(t) or t < 0 or t <= previous:
            raise ValueError(f"serve attempt {i}: t_s must be nonnegative and strictly increasing")
        server, side, tiebreak = row.get("server"), row.get("side"), row.get("tiebreak", False)
        if server not in ("A", "B") or side not in ("deuce", "ad") or type(tiebreak) is not bool:
            raise ValueError(f"serve attempt {i}: expected server A/B, side deuce/ad and a boolean tiebreak flag")
        evidence = [row.get(key) for key in ("serve_in", "let", "receiver_swing")]
        if any(value is not None and type(value) is not bool for value in evidence):
            raise ValueError(f"serve attempt {i}: serve_in, let and receiver_swing must be booleans or null")
        hits = row.get("hits")
        if hits is not None and (type(hits) is not int or hits < 0):
            raise ValueError(f"serve attempt {i}: hits must be a nonnegative integer or null")
        yield _Attempt(t, server, side, tiebreak, *evidence, hits)
        previous = t


def _outcome(event, number):
    if event.let is True:
        return "let", False
    if event.serve_in is True:
        return "in_play", True
    if event.serve_in is False:
        if number == 1:
            return "fault", False
        if number == 2:
            return "double_fault", True
    if number == 2 and event.hits == 1 and event.receiver_swing is False:
        return "double_fault", True
    return "abstain", None


def classify_serve_attempts(rows):
    """Report each attempt and whether it resolved the serve sequence for a point.

    Start at a known first serve with rows ordered by contact time. Each row
    names the server and side, with optional tiebreak, serve_in, let,
    receiver_swing and hits observations. A replay stays on the same court.
    Missing evidence can leave the next attempt number unknown.
    """
    results = []
    previous = None
    next_number = 1
    completed_court = None
    for event in _attempts(rows):
        issue = None
        awaiting_retry = bool(results and results[-1]["point_resolved"] is False)
        if previous is not None and event.tiebreak != previous.tiebreak:
            completed_court = None

        if (awaiting_retry or next_number is None) and event.court == previous.court:
            number = next_number
            if awaiting_retry and event.t_s - previous.t_s >= MAX_RETRY_GAP_S:
                issue, number = "retry_gap", None
        else:
            number = 1
            if awaiting_retry:
                issue = "retry_changed_court"

        if event.court == completed_court and not event.tiebreak:
            outcome, resolved = "invalid", None
            issue, number = "repeated_court", None
        else:
            outcome, resolved = _outcome(event, number)
            if resolved:
                completed_court = event.court
        results.append({"t_s": event.t_s, "server": event.server, "side": event.side,
                        "tiebreak": event.tiebreak, "attempt": number, "outcome": outcome,
                        "point_resolved": resolved, "sequence_issue": issue})

        if outcome == "fault":
            next_number = 2
        elif outcome == "let":
            next_number = number
        else:
            next_number = None if outcome == "abstain" else 1
        previous = event
    return results


def read_serve_attempts(path):
    """Read a bare attempt array or a JSON document containing an attempts array."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return classify_serve_attempts(doc.get("attempts") if isinstance(doc, dict) else doc)
