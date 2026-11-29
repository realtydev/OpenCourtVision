"""Choose camera sources at whole-point boundaries on the match clock."""

import math
from collections import defaultdict


def _coverage_by_source(rows):
    by_source = defaultdict(list)
    for row in rows:
        by_source[row["source_id"]].append((row["t0"], row["t1"]))
    for source_id, spans in by_source.items():
        merged = []
        for start, end in sorted(spans):
            if merged and start <= merged[-1][1]:
                previous_start, previous_end = merged[-1]
                merged[-1] = (previous_start, max(previous_end, end))
            else:
                merged.append((start, end))
        by_source[source_id] = merged
    return by_source


def choose_angles(points, timeline, *, user_picks=None):
    """Return a source ID for each whole-point clip ID.

    Points use MatchResult.clips fields point/a/b and may include serving_end.
    Timeline sources are in import order. User picks map point IDs to source
    IDs and require whole-point coverage. All bounds are match-clock seconds.
    """
    picks = {} if user_picks is None else user_picks
    primary = timeline["match_clock"]["primary_source_id"]
    sources = {source["id"]: source for source in timeline["sources"]}
    coverage = _coverage_by_source(timeline["coverage"])
    # Point clips were computed from the primary recording.
    coverage.setdefault(primary, [(-math.inf, math.inf)])

    drop_ins = sorted(
        (source for source in sources.values() if source["role"] == "drop_in"),
        key=lambda source: source.get("sync", {}).get("confidence") or 0.0,
        reverse=True,
    )
    drop_in_ids = [source["id"] for source in drop_ins]
    paired_by_end = {"near": [], "far": []}
    for source in sources.values():
        end = source.get("end")
        if source["role"] == "paired" and end in paired_by_end:
            paired_by_end[end].append(source["id"])

    def covers(source_id, a, b):
        return any(start <= a and b <= end for start, end in coverage.get(source_id, ()))

    chosen = {}
    for point in points:
        point_id, a, b = point["point"], point["a"], point["b"]
        if point_id in chosen:
            raise ValueError(f"duplicate point ID: {point_id}")
        if not -math.inf < a < b < math.inf:
            raise ValueError(f"point {point_id} must have finite bounds and positive duration")

        if point_id in picks:
            source_id = picks[point_id]
            if not isinstance(source_id, str) or source_id not in sources:
                raise ValueError(f"user pick for point {point_id} names unknown source {source_id!r}")
        else:
            candidates = drop_in_ids + paired_by_end.get(point.get("serving_end"), [])
            source_id = next((candidate for candidate in candidates if covers(candidate, a, b)), primary)

        if not covers(source_id, a, b):
            raise ValueError(f"source {source_id} does not cover the whole point {point_id}")
        chosen[point_id] = source_id

    for point_id in picks.keys() - chosen.keys():
        raise ValueError(f"user pick names unknown point {point_id}")
    return chosen
