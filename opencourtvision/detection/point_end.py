"""Estimate ball-dead time after a point from observed pickup or player movement.

Each frame contains a source-video timestamp and calibrated singles player
positions, for example {"t_s": 10.2, "players": {"A": {"court_xy": [4, 3]}}}.
Omit a player when occluded. A one-frame "ball_pickup": true records a
visible pickup and can be supplied even if player position is unavailable.
"""

import json
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import dist, isfinite
from pathlib import Path

END_SEARCH_S = 7.0
MAX_SAMPLE_GAP_S = 0.45
STOP_SPEED_MPS = 0.30
WALK_SPEED_MPS = (0.45, 2.1)
STOP_DWELL_S = 0.6
WALK_DWELL_S = 0.6


@dataclass(frozen=True)
class TrackFrame:
    t_s: float
    players: tuple[tuple[float, float] | None, tuple[float, float] | None]
    ball_pickup: bool


def _finite(value):
    return type(value) in (int, float) and isfinite(value)


def _position(observation):
    if observation is None:
        return None
    if not isinstance(observation, dict):
        raise ValueError("player track observation must be an object or null")
    xy = observation.get("court_xy")
    if xy is None:
        return None
    if not isinstance(xy, list) or len(xy) != 2 or not all(map(_finite, xy)):
        raise ValueError("court_xy must contain two finite court coordinates")
    return tuple(xy)


def read_point_end_tracks(path):
    """Read timestamped singles tracks, optionally with one-frame ball pickup events."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = doc.get("frames") if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        raise ValueError("point end tracks must contain an array of frames")
    frames = []
    previous = -1.0
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("each point end track frame must be an object")
        t = row.get("t_s")
        players, pickup = row.get("players", {}), row.get("ball_pickup", False)
        if not _finite(t) or t < 0 or t <= previous:
            raise ValueError("point end track times must be nonnegative and strictly increasing")
        if not isinstance(players, dict) or not set(players) <= {"A", "B"} or type(pickup) is not bool:
            raise ValueError("expected players keyed by A/B and a boolean ball_pickup")
        frames.append(TrackFrame(t, tuple(_position(players.get(team)) for team in ("A", "B")), pickup))
        previous = t
    return frames


def _speeds(previous, current):
    if previous is None or None in (*previous.players, *current.players):
        return None
    dt = current.t_s - previous.t_s
    if dt > MAX_SAMPLE_GAP_S:
        return None
    return [dist(a, b) / dt for a, b in zip(previous.players, current.players)]


def detect_point_end(frames):
    """Use frames after the last contact, ending before the start of the next point."""
    previous = None
    stop_s = walk_s = None
    for frame in frames:
        if frame.ball_pickup:
            return {"t_s": frame.t_s, "method": "ball_pickup"}

        speeds = _speeds(previous, frame)
        if speeds is None:
            stop_s = walk_s = None
        elif max(speeds) <= STOP_SPEED_MPS:
            if stop_s is None or walk_s is not None:
                stop_s = previous.t_s
            walk_s = None
        elif (stop_s is not None and previous.t_s - stop_s >= STOP_DWELL_S
              and WALK_SPEED_MPS[0] <= max(speeds) <= WALK_SPEED_MPS[1]):
            if walk_s is None:
                walk_s = previous.t_s
            if frame.t_s - walk_s >= WALK_DWELL_S:
                return {"t_s": stop_s, "method": "players_stopped_then_walked"}
        else:
            stop_s = walk_s = None
        previous = frame
    return None


def apply_point_ends(segments, frames, duration):
    """Return clips using detected ends, with one evidence record per detection."""
    times = [frame.t_s for frame in frames]
    updated = [dict(segment) for segment in segments]
    evidence = []
    for i, clip in enumerate(updated):
        has_next = i + 1 < len(updated)
        next_start = updated[i + 1]["A"] if has_next else duration
        last = clip["rallies"][-1]["t1"]
        lo = bisect_right(times, last)
        hi = bisect_right(times, min(last + END_SEARCH_S, next_start, duration))
        if has_next:
            hi = min(hi, bisect_left(times, next_start))
        result = detect_point_end(frames[lo:hi])
        if result is None or not (max(clip["A"], last) < result["t_s"] <= next_start):
            continue
        old_end = clip["B"]
        end = result["t_s"]
        clip["B"] = end
        if has_next:
            clip["gap_after"] = next_start - end
        if clip.get("parts"):
            parts = list(clip["parts"])
            parts[-1] = (parts[-1][0], end)
            clip["parts"] = [part for part in parts if part[0] < part[1]]
        evidence.append({"point": i + 1, "previous_end_s": old_end, **result})
    return updated, evidence
