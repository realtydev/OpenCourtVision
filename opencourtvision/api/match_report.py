"""MatchReport v2 helpers. Sibling of MatchResult (`vamos.match_result.v1.1`); nothing here changes that type.

The JSON Schema is `schemas/match_report_v2.schema.json` (draft 2020-12). Producers load models by registry
name only. A user score cell (`source` `user`, `locked` true) is copied through a model rescore unchanged.
"""
import copy
import json
import math
import re
from collections import Counter
from pathlib import Path

SCHEMA_ID = "vamos.match_report.v2"
SCHEMA_VERSION = "2.0.0"
MATCH_RESULT_SCHEMA = "vamos.match_result.v1.1"
SCHEMA_PATH = Path(__file__).with_name("schemas") / "match_report_v2.schema.json"

# Keys that must not appear anywhere in a report. `name` is allowed on models and court keypoints.
# Whole key, or a _-separated piece. Bare "face" must not match the court key "surface".
FORBIDDEN_KEY = re.compile(
    r"(^|_)(face|faces|embedding|biometric|biometrics|person_name|player_name|full_name|email|phone|gps|"
    r"latitude|longitude|depth|portrait|world_xyz|xyz|intrinsic|extrinsic|camera_matrix)($|_)|(^|_)z(_m)?$",
    re.I,
)


class LockedScoreError(ValueError):
    """A model write tried to replace or unlock a user score."""


def load_schema():
    return json.loads(SCHEMA_PATH.read_text())


def project_locked(current, model_value):
    """Cell to keep when a model rescore arrives.

    A `source: user` object is returned unchanged (it must already be `locked` true). The model cannot
    create a user lock. Model objects are stored with `source` model and `locked` false.
    """
    if isinstance(current, dict) and current.get("source") == "user":
        if current.get("locked") is not True:
            raise LockedScoreError("a user score is stored locked")
        return copy.deepcopy(current)
    if isinstance(model_value, dict) and (model_value.get("source") == "user" or model_value.get("locked") is True):
        raise LockedScoreError("the model cannot write a user lock")
    if isinstance(model_value, dict):
        bad = [k for k in model_value if FORBIDDEN_KEY.search(str(k))]
        if bad:
            raise LockedScoreError(f"forbidden field(s) {bad}")
    out = copy.deepcopy(model_value)
    if isinstance(out, dict):
        out["source"] = "model"
        out["locked"] = False
    return out


_POINT_FIELDS = ("winner", "server_team", "server_player_id", "before", "after")


def apply_model_rescore(scoring, updates):
    """Return a new scoring object. `user_overrides` is copied byte for byte. Locked user cells stay put.

    `updates` may contain `final_sets`, `final_games`, and `points`: a map of point id to a map of
    winner / server_team / server_player_id / before / after model cells.
    """
    if not isinstance(scoring, dict):
        raise TypeError("scoring must be an object")
    overrides = copy.deepcopy(scoring.get("user_overrides"))
    out = copy.deepcopy(scoring)
    published = out["published"]
    for key in ("final_sets", "final_games"):
        if key in updates:
            published[key] = project_locked(published[key], updates[key])
    by_id = {p["point_id"]: p for p in published["points"]}
    for pid, fields in (updates.get("points") or {}).items():
        if pid not in by_id:
            raise KeyError(pid)
        point = by_id[pid]
        for field, model_value in fields.items():
            if field not in _POINT_FIELDS:
                raise LockedScoreError(f"unknown score field {field}")
            point[field] = project_locked(point[field], model_value)
    if out["user_overrides"] != overrides:
        raise LockedScoreError("user overrides were rewritten")
    return out


def bin_bounce_heatmap(
    points, *, bin_x_m, bin_y_m, confidence=1.0,
    margin_m=None, court_width_m=None, court_length_m=None, no_bounce_points=(),
):
    """Count court-metre bounces and optional non-bouncing shot endpoints.

    Without a margin, bins start at the near-left court origin and negative
    coordinates are skipped. A margin moves the origin to (-margin_m, -margin_m)
    and requires court width and length in metres. Include the expanded edges and
    count court lines as in. Split bins by kind and in-court status when needed.
    Skip nonfinite coordinates in either mode.
    """
    if not (0 < bin_x_m < math.inf and 0 < bin_y_m < math.inf):
        raise ValueError("heatmap bin widths must be positive and finite")
    if not 0 <= confidence <= 1:
        raise ValueError("heatmap confidence must be between zero and one")

    if margin_m is not None:
        if not 0 <= margin_m < math.inf:
            raise ValueError("heatmap margin must be nonnegative and finite")
        if court_width_m is None or court_length_m is None or not (0 < court_width_m < math.inf and 0 < court_length_m < math.inf):
            raise ValueError("heatmap margin requires positive finite court width and length")
        max_x_m = court_width_m + margin_m
        max_y_m = court_length_m + margin_m
        if not math.isfinite(max(max_x_m, max_y_m) + margin_m):
            raise ValueError("heatmap extent including margin must be finite")

    counts = Counter()
    for kind, samples in (("bounce", points), ("no_bounce", no_bounce_points)):
        if margin_m is None:
            counts.update(
                (math.floor(x_m / bin_x_m), math.floor(y_m / bin_y_m), kind, None)
                for x_m, y_m in samples
                if 0 <= x_m < math.inf and 0 <= y_m < math.inf
            )
        else:
            for x_m, y_m in samples:
                if -margin_m <= x_m <= max_x_m and -margin_m <= y_m <= max_y_m:
                    ix = math.floor((x_m + margin_m) / bin_x_m)
                    iy = math.floor((y_m + margin_m) / bin_y_m)
                    in_court = bool(0 <= x_m <= court_width_m and 0 <= y_m <= court_length_m)
                    counts[ix, iy, kind, in_court] += 1

    return [
        {
            "kind": kind,
            "player_id": None,
            "ix": ix,
            "iy": iy,
            "count": count,
            "state": "measured",
            "confidence": float(confidence),
            "source": "physics",
            **({"in_court": in_court} if in_court is not None else {}),
        }
        for (ix, iy, kind, in_court), count in sorted(counts.items())
    ]
