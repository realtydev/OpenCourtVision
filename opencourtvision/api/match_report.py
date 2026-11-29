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

import numpy as np

from ..scoring.report import abstain_score_snapshot, describe_score_snapshot
from ..scoring.rules import USER_WINNER_SOURCES, advance

SCHEMA_ID = "vamos.match_report.v2"
SCHEMA_VERSION = "2.0.0"
MATCH_RESULT_SCHEMA = "vamos.match_result.v1.1"
SCHEMA_PATH = Path(__file__).with_name("schemas") / "match_report_v2.schema.json"
_SPEED_CAP_KMH = {"serve": 260, "rally": 200}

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


def classify_line_distance(distance_m):
    """Return the MatchReport call and band from a signed distance in metres.

    Positive means inside. A distance within 3 cm of the line carries no
    in/out verdict; a close call extends through 10 cm on either side.
    """
    if distance_m is None or isinstance(distance_m, (bool, np.bool_)) or not math.isfinite(distance_m):
        return "abstain", "unobserved"
    magnitude = abs(distance_m)
    if magnitude <= 0.03:
        return "unsure", "unsure_band"
    return ("in" if distance_m > 0 else "out"), ("close" if magnitude <= 0.10 else "clear")


def make_court_fit(*, fit_id, point_id, t_s, reason, homography, reprojection_error_px, frame_diagonal_px, confidence, source):
    """Build one court fit from a pixel-to-metre homography and pixel reprojection error.

    Raise ValueError unless confidence is finite and in [0, 1]. Without a usable
    projection, publish an abstention with null measurements and zero confidence.
    """
    if not 0 <= confidence <= 1:
        raise ValueError("court fit confidence must be between zero and one")

    fit = {
        "id": fit_id,
        "point_id": point_id,
        "t_s": None,
        "reason": reason,
        "homography": None,
        "reprojection_error_frac": None,
        "state": "abstain",
        "confidence": 0.0,
        "source": source,
    }
    if (
        t_s is None
        or not math.isfinite(t_s)
        or t_s < 0
        or frame_diagonal_px is None
        or not math.isfinite(frame_diagonal_px)
        or frame_diagonal_px <= 0
        or reprojection_error_px is None
        or not 0 <= reprojection_error_px <= frame_diagonal_px
    ):
        return fit
    try:
        matrix = np.asarray(homography, dtype=float)
    except (TypeError, ValueError, OverflowError):
        return fit
    if matrix.shape != (3, 3) or not np.isfinite(matrix).all():
        return fit
    # A nonzero scale factor preserves the homography. Use the determinant sign to check invertibility.
    determinant_sign, _ = np.linalg.slogdet(matrix)
    if determinant_sign not in (-1, 1):
        return fit
    fit.update(
        t_s=float(t_s),
        homography=matrix.tolist(),
        reprojection_error_frac=float(reprojection_error_px / frame_diagonal_px),
        state="measured",
        confidence=float(confidence),
    )
    return fit


def apply_point_winner_locks(scoring, points, *, point_ids=None):
    """Project live A/B user locks into a copy of MatchReport scoring.

    Supply point_ids from live IDs to report IDs when the two documents use
    different IDs. Skipped points have no A/B lock to publish.
    """
    report_ids = {row["point_id"] for row in scoring["published"]["points"]}
    locks = {}
    for point in points:
        winner = point.get("winner")
        if point.get("winner_src") not in USER_WINNER_SOURCES or winner not in ("A", "B"):
            continue
        live_id = point["id"]
        report_id = live_id if point_ids is None else point_ids[live_id]
        if not isinstance(report_id, str) or not report_id:
            raise ValueError("point_ids must map live points to MatchReport string IDs")
        if report_id in locks:
            raise ValueError(f"more than one live lock maps to report point {report_id!r}")
        if report_id not in report_ids:
            raise KeyError(report_id)
        locks[report_id] = point

    out = copy.deepcopy(scoring)
    published = {p["point_id"]: p for p in out["published"]["points"]}
    overrides = out["user_overrides"]
    existing = {row["point_id"]: row for row in overrides if row["scope"] == "point_winner"}
    override_ids = {row["id"] for row in overrides}
    for report_id, point in locks.items():
        row = published[report_id]
        winner = point["winner"]
        if report_id in existing:
            existing[report_id]["value"] = winner
        else:
            model = row["winner"]
            prior = point.get("model_value_at_lock", model.get("value") if model.get("source") == "model" else None)
            override_id = f"point-winner-{report_id}"
            while override_id in override_ids:
                override_id += "-lock"
            override_ids.add(override_id)
            overrides.append({
                "id": override_id, "scope": "point_winner", "point_id": report_id,
                "value": winner, "source": "user", "locked": True,
                "model_value_at_lock": prior if prior in ("A", "B") else None,
            })
        row["winner"] = {"state": "measured", "confidence": 1.0, "source": "user", "value": winner, "locked": True}
    return out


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


def _score_cell(value, state, confidence):
    return {"value": value, "state": state, "confidence": float(confidence)}


def _assert_snapshot_lock(row, field, proposed):
    stored = row[field]
    if stored["source"] == "user" and any(
        stored[key] != value for key, value in proposed.items() if key not in ("source", "confidence", "locked")
    ):
        raise LockedScoreError(f"cannot replay across conflicting {field} lock at {row['point_id']}")


def apply_decoder_winners(scoring, decoded, *, point_ids, fmt, min_winner_confidence):
    """Publish selected decoder winners into a new MatchReport v2 scoring object.

    The decoder segment IDs must match all published rows in chronological
    order. Replay from the decoder's initial state, advancing only for retained
    winners. A low-confidence A/B call is unsure, while a MAP non-point
    abstains from both snapshots. Preserve existing user cells. A locked
    snapshot incompatible with the replay raises LockedScoreError.
    """
    if not 0 <= min_winner_confidence <= 1:
        raise ValueError("min_winner_confidence must be a probability")
    if fmt.sport not in ("tennis", "padel") or any(
        getattr(fmt, field, None) != value for field, value in scoring["format"].items()
    ):
        raise ValueError("decoder format must match the tennis or padel report format")
    rows = scoring["published"]["points"]
    ids = tuple(point_ids)
    if len(set(ids)) != len(rows) or ids != tuple(row["point_id"] for row in rows):
        raise ValueError("point_ids must match all published point IDs in chronological order")
    if len(ids) != len(decoded.winners) or len(ids) != len(decoded.confidence) or len(decoded.states) != len(ids) + 1:
        raise ValueError("the decoder result must cover all published point IDs")

    state = decoded.states[0]
    snapshot_confidence = 1.0
    snapshot = describe_score_snapshot(state, fmt, confidence=snapshot_confidence)
    unresolved = False
    updates = {}
    blank_snapshot = abstain_score_snapshot()
    blank_cell = _score_cell(None, "abstain", 0.0)
    for row, model_winner, confidence in zip(rows, decoded.winners, decoded.confidence, strict=True):
        if model_winner not in ("A", "B", "skip") or not -1e-9 <= confidence <= 1 + 1e-9:
            raise ValueError("decoder returned an invalid winner or confidence")
        confidence = min(1.0, max(0.0, confidence))
        stored_winner = row["winner"]
        if stored_winner["source"] == "user":
            winner, kind, confidence = stored_winner["value"], stored_winner["state"], stored_winner["confidence"]
            if kind == "measured" and state.done:
                raise LockedScoreError(f"locked point {row['point_id']} occurs after the match is over")
        elif model_winner == "skip" or state.done:
            unresolved |= model_winner == "skip" and confidence < min_winner_confidence
            winner, kind, confidence = None, "abstain", 0.0
        elif confidence < min_winner_confidence:
            winner, kind = None, "unsure"
        else:
            winner, kind = model_winner, "measured"

        before = snapshot if kind != "abstain" else blank_snapshot
        after = blank_snapshot
        if kind == "measured":
            state = advance(state, winner, fmt)
            snapshot_confidence = min(snapshot_confidence, confidence)
            snapshot = after = describe_score_snapshot(state, fmt, confidence=snapshot_confidence)
        elif kind == "unsure" or stored_winner["source"] == "user":
            unresolved = True

        fields = {"winner": _score_cell(winner, kind, confidence), "before": before, "after": after}
        for field in ("before", "after"):
            _assert_snapshot_lock(row, field, fields[field])
        updates[row["point_id"]] = fields

    final_sets = final_games = blank_cell
    if state.done and not unresolved:
        final_sets = _score_cell(list(state.sets), "measured", snapshot_confidence)
        final_games = _score_cell(list(state.games), "measured", snapshot_confidence)
    return apply_model_rescore(scoring, {"points": updates, "final_sets": final_sets, "final_games": final_games})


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


def make_shot(*, shot_id, point_id, stroke, hit_id=None, player_id=None, side=None, direction=None, image=None, court=None):
    """Assemble a shot row from independent, schema-shaped observations.

    Missing side and direction become model abstentions. The enclosing report
    schema checks the stroke vocabulary for the sport.
    """
    abstain = {"value": None, "state": "abstain", "confidence": 0.0, "source": "model"}
    return {
        "id": shot_id,
        "point_id": point_id,
        "hit_id": hit_id,
        "player_id": player_id,
        "stroke": copy.deepcopy(stroke),
        "side": copy.deepcopy(abstain if side is None else side),
        "direction": copy.deepcopy(abstain if direction is None else direction),
        "image": copy.deepcopy(image),
        "court": copy.deepcopy(court),
    }


def make_ball_speed_sample(*, sample_id, speed_class, kmh, hit_id, player_id, stroke, confidence, unsure=False):
    """Build a report sample from an observed speed in km/h.

    Apply the class cap to the raw observation. A withheld measurement carries
    no speed or shot association. The report schema validates the association
    and stroke vocabulary for measured samples.
    """
    cap = _SPEED_CAP_KMH.get(speed_class)
    if cap is None:
        raise ValueError("ball speed class must be serve or rally")
    if not 0 <= confidence <= 1:
        raise ValueError("ball speed confidence must be between zero and one")

    usable = kmh is not None and not isinstance(kmh, (bool, np.bool_)) and math.isfinite(kmh) and kmh > 0
    if usable and kmh > cap:
        state, reason = "abstain", "above_cap"
    elif unsure:
        state, reason = "unsure", "unsure_band"
    elif usable:
        state, reason = "measured", None
    else:
        state, reason = "abstain", "unobserved"

    measured = state == "measured"
    return {
        "id": sample_id,
        "hit_id": hit_id if measured else None,
        "player_id": player_id if measured else None,
        "stroke": stroke if measured else None,
        "class": speed_class,
        "kmh": {
            "state": state,
            "confidence": 0.0 if state == "abstain" else float(confidence),
            "source": "physics",
            "value": float(kmh) if measured else None,
        },
        "withheld_reason": reason,
    }
