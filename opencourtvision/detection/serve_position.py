"""Server and serve side for each serve, read from player positions (step 2: serve).

A person scoring by hand looks at who is set at the baseline next to the centre mark, and on which half,
just before the serve. This module does the same from per-frame player positions in court metres:

  * server: of the two players, the one standing in a legal serve stance (behind the baseline, inside the
    singles sideline extension) closest to the centre mark. The receiver stands wide on the diagonal, so
    the gap between the two lateral offsets is the confidence. Too small a gap abstains.
  * side: the deuce half is each player's right as they face the net (image-right at the near end,
    image-left at the far end; see labels.schema.court_position). Server and receiver stand on the same
    named half (the diagonal), so both vote. The server's vote counts most when the server is known.
    When the server abstains, side can still be read because both players vote equally.
  * ends: 0 when team A is at the near (camera) end, else 1.

Positions are the median over a window just before the serve time, never a single frame. Audio serve
times can start late (the far serve is the quietest sound in the point, see AGENTS.md), and the median
over the window tolerates a few post-contact frames.

Track format (the same JSON shape as the serve-ritual scaffold, one dict per sampled frame):

    {"t_s": 12.3, "players": {"A": {"court_xy": [6.9, -0.5]}, "B": {"court_xy": [3.9, 24.1]}}}

`court_xy` is in the players.geometry frame: x across 0..10.97, y from the near baseline (0) to the far
baseline (23.77), net at 11.885. Tracks are keyed by player identity (for example from the clothing-colour
tracker), so "A" is the same person after a change of ends. Singles only. A player not seen in a frame is
null or absent. Every output field is None when the evidence is not good enough. Nothing is guessed.
"""
from __future__ import annotations

import json
from math import isfinite
from pathlib import Path
from statistics import median

COURT_W, COURT_L, NET_Y = 10.97, 23.77, 11.885
CENTRE_X = COURT_W / 2
SINGLES_HALF_W = 4.115          # centre mark to singles sideline (m)

WINDOW_S = (2.5, 0.3)           # positions from [t - 2.5 s, t - 0.3 s] before the serve time
MIN_SAMPLES = 3                 # per player in the window
INSIDE_TOLERANCE_M = 0.5        # a server may be read up to this far inside the baseline (foot noise)
LATERAL_LIMIT_M = SINGLES_HALF_W + 0.6
DEEP_FREE_M = 1.0               # depth behind the baseline that costs nothing for the server
SERVER_MARGIN_M = 1.5           # lateral-offset gap for full server confidence
SERVER_MIN_CONFIDENCE = 0.34    # below this (gap < 0.5 m) the server abstains
SIDE_SCALE_SERVER_M = 0.6       # server offset from the centre for a full side vote
SIDE_SCALE_RECEIVER_M = 1.5     # receiver offset from the centre for a full side vote
SIDE_MIN_CONFIDENCE = 0.3


def _clip(v, lo=-1.0, hi=1.0):
    return max(lo, min(hi, v))


def _frames(frames):
    if not isinstance(frames, list):
        raise ValueError("player tracks must be a JSON array of frames")
    previous = -1.0
    for i, row in enumerate(frames):
        if not isinstance(row, dict):
            raise ValueError(f"frame {i} must be an object")
        t = row.get("t_s")
        if type(t) not in (int, float) or not isfinite(t) or t < 0 or t <= previous:
            raise ValueError("frame times must be finite, nonnegative, and strictly increasing")
        players = row.get("players") or {}
        if not isinstance(players, dict) or not set(players) <= {"A", "B"}:
            raise ValueError(f"frame {i}: players must be an object keyed by A/B")
        out = {}
        for team in ("A", "B"):
            obs = players.get(team)
            xy = obs.get("court_xy") if isinstance(obs, dict) else None
            if obs is not None and not isinstance(obs, dict):
                raise ValueError(f"frame {i} player {team}: observation must be an object or null")
            if xy is not None:
                if (not isinstance(xy, (list, tuple)) or len(xy) != 2
                        or any(type(v) not in (int, float) or not isfinite(v) for v in xy)):
                    raise ValueError(f"frame {i} player {team}: court_xy must be [x, y] in court metres or null")
                out[team] = (float(xy[0]), float(xy[1]))
        yield float(t), out
        previous = t


def load_tracks(frames):
    """Validate a track list and return [(t_s, {team: (x, y)})] in time order."""
    return list(_frames(frames))


def read_player_tracks(path):
    """Read and validate a player-track JSON file."""
    return load_tracks(json.loads(Path(path).read_text(encoding="utf-8")))


def _stance(xy):
    """Per-player stance relative to the player's own end: end, depth behind own baseline, signed half."""
    x, y = xy
    near = y < NET_Y
    depth = -y if near else y - COURT_L                      # > 0 behind the baseline
    offset = x - CENTRE_X
    deuce_offset = offset if near else -offset               # > 0 on the player's own deuce (right) half
    return dict(end="near" if near else "far", depth=depth, lateral=abs(offset), deuce_offset=deuce_offset)


def _server_cost(st):
    legal = st["depth"] >= -INSIDE_TOLERANCE_M and st["lateral"] <= LATERAL_LIMIT_M
    return st["lateral"] + 0.5 * max(0.0, st["depth"] - DEEP_FREE_M) if legal else None


def serve_observation(positions):
    """Server, side and ends from one median position per player: {"A": (x, y), "B": (x, y)}.

    Returns dict(server, side, ends, server_confidence, side_confidence, evidence). Fields the positions
    cannot support are None (confidence 0.0).
    """
    out = dict(server=None, side=None, ends=None, server_confidence=0.0, side_confidence=0.0, evidence={})
    stances = {team: _stance(xy) for team, xy in positions.items() if xy is not None}
    out["evidence"] = {team: {k: (round(v, 2) if isinstance(v, float) else v) for k, v in st.items()}
                       for team, st in stances.items()}
    if set(stances) != {"A", "B"}:
        out["evidence"]["reason"] = "both players are needed"
        return out
    if stances["A"]["end"] == stances["B"]["end"]:
        out["evidence"]["reason"] = "both players at the same end"
        return out
    out["ends"] = 0 if stances["A"]["end"] == "near" else 1

    costs = {team: _server_cost(st) for team, st in stances.items()}
    legal = [team for team in ("A", "B") if costs[team] is not None]
    server, server_conf = None, 0.0
    if len(legal) == 1:
        server, server_conf = legal[0], 0.8
    elif len(legal) == 2:
        first, second = sorted(legal, key=costs.get)
        server, server_conf = first, _clip((costs[second] - costs[first]) / SERVER_MARGIN_M, 0.0, 1.0)
    if server is not None and server_conf >= SERVER_MIN_CONFIDENCE:
        out["server"], out["server_confidence"] = server, round(server_conf, 3)
    else:
        server = None

    if server is not None:
        receiver = "B" if server == "A" else "A"
        vote = (0.7 * _clip(stances[server]["deuce_offset"] / SIDE_SCALE_SERVER_M)
                + 0.3 * _clip(stances[receiver]["deuce_offset"] / SIDE_SCALE_RECEIVER_M))
    else:
        vote = 0.5 * sum(_clip(st["deuce_offset"] / SIDE_SCALE_RECEIVER_M) for st in stances.values())
    if abs(vote) >= SIDE_MIN_CONFIDENCE:
        out["side"], out["side_confidence"] = ("deuce" if vote > 0 else "ad"), round(abs(vote), 3)
    return out


def window_positions(tracks, t_serve, window=WINDOW_S, min_samples=MIN_SAMPLES):
    """Median court position per player over [t_serve - window[0], t_serve - window[1]], or None per player."""
    lo, hi = t_serve - window[0], t_serve - window[1]
    samples = {"A": [], "B": []}
    for t, players in tracks:
        if t > hi:
            break
        if t >= lo:
            for team, xy in players.items():
                samples[team].append(xy)
    return {team: (median(p[0] for p in xy), median(p[1] for p in xy)) if len(xy) >= min_samples else None
            for team, xy in samples.items()}


def serve_observations(tracks, serve_times, window=WINDOW_S):
    """One observation per serve time (see `serve_observation`), each with its `t_s`."""
    out = []
    for t in serve_times:
        obs = serve_observation(window_positions(tracks, t, window))
        out.append(dict(t_s=round(float(t), 3), **obs))
    return out


def segment_serve_times(segs):
    """Serve time of each segment: its first detected hit (the serve), else the segment start."""
    return [float((s.get("rallies") or [{"t0": s["A"]}])[0]["t0"]) for s in segs]
