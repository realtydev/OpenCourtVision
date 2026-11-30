"""An advisory match-start check from independently observed tennis points."""

import json
from math import isfinite
from pathlib import Path


def _observations(points):
    if not isinstance(points, list):
        raise ValueError("structural observations must be a JSON array")
    previous = -1
    for i, row in enumerate(points):
        if not isinstance(row, dict):
            raise ValueError(f"observation {i} must be an object")
        t = row.get("t_s")
        if type(t) not in (int, float) or not isfinite(t) or t < 0 or t <= previous:
            raise ValueError("observation times must be finite, nonnegative, and strictly increasing")
        server, side, ends = (row.get(field) for field in ("server", "side", "ends"))
        if server not in ("A", "B", None) or side not in ("deuce", "ad", None):
            raise ValueError(f"observation {i}: server must be A/B and side deuce/ad, or null")
        if ends is not None and (type(ends) is not int or ends not in (0, 1)):
            raise ValueError(f"observation {i}: ends must be 0/1 or null")
        yield t, server, side, ends
        previous = t


def structural_match_start(points):
    """Return an opening-game estimate only if the first observed boundary supports it.

    Provide ordered point starts covering the lead-in and match opening.
    Server, serve side, and the end occupied by team A must come from
    observations. Leave any uncertain field null. Unknown rows break runs.
    """
    rows = list(_observations(points))
    start, length = None, 0
    for i, (t, server, side, ends) in enumerate(rows):
        if None in (server, side, ends):
            start, length = None, 0
            continue
        if start is not None:
            last_t, last_server, last_side, last_ends = rows[i - 1]
            spaced = 18 <= t - last_t <= 30
            # Once a complete-looking game ends, later games cannot stand
            # in for the opener. Game one requires an observed end change.
            if length >= 4 and server != last_server and side == "deuce":
                if not spaced or ends == last_ends:
                    return None
                return {
                    "method": "structural",
                    "start_s": start,
                    "opening_server": last_server,
                    "opening_points": length,
                    "changeover_confirmed_by_s": t,
                }
            if server == last_server and side != last_side and ends == last_ends and spaced:
                length += 1
                continue
        start, length = (t, 1) if side == "deuce" else (None, 0)
    return None


def read_structural_match_start(path):
    """Read an observed point sequence from a local JSON file."""
    points = json.loads(Path(path).read_text(encoding="utf-8"))
    return structural_match_start(points)
