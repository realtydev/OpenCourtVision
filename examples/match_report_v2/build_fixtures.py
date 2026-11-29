#!/usr/bin/env python3
"""Write invented MatchReport v2 fixtures. No footage, no real players, no names.

The score lines for the EU fixtures are replayed through opencourtvision.scoring, so a published
winner sequence is a legal tennis or padel score. Numbers are made up.

    python examples/match_report_v2/build_fixtures.py
"""
import json
import math
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from opencourtvision.api import match_report  # noqa: E402
from opencourtvision.scoring.formats import game_point_state, get_format  # noqa: E402
from opencourtvision.scoring.rules import ScoreState, advance, initial_state, score_call, serve_side  # noqa: E402

OUT = Path(__file__).resolve().parent
W, H = 1920, 1080
CREATED = "2026-11-26T00:00:00Z"
MODELS = [
    {"name": "court-keypoint-net", "version": "0.0.0-synthetic", "role": "court"},
    {"name": "ball-heatmap-net", "version": "0.0.0-synthetic", "role": "ball"},
    {"name": "player-slot-net", "version": "0.0.0-synthetic", "role": "player"},
    {"name": "shot-classifier", "version": "0.0.0-synthetic", "role": "shot"},
    {"name": "segment-audio", "version": "0.0.0-synthetic", "role": "segment"},
    {"name": "highlight-ranker", "version": "0.0.0-synthetic", "role": "highlight"},
]


def r4(x):
    return round(float(x), 4)


def homography(length_m, width_m, dx_px=0):
    """Image pixels -> court metres. The court sits in the central 80% of the frame, so a pixel can fall outside it."""
    cw, cl = width_m, length_m
    return [
        [round(cw / (0.8 * W), 8), 0.0, round(-0.125 * cw - dx_px * cw / (0.8 * W), 8)],
        [0.0, round(-cl / (0.84 * H), 8), round((0.92 / 0.84) * cl, 8)],
        [0.0, 0.0, 1.0],
    ]


def apply_h(matrix, x_px, y_px):
    x = matrix[0][0] * x_px + matrix[0][1] * y_px + matrix[0][2]
    y = matrix[1][0] * x_px + matrix[1][1] * y_px + matrix[1][2]
    z = matrix[2][0] * x_px + matrix[2][1] * y_px + matrix[2][2]
    return r4(x / z), r4(y / z)


def image_of(x_m, y_m, length_m, width_m):
    x_px = (0.1 + 0.8 * (x_m / width_m)) * W
    y_px = (0.08 + 0.84 * (1 - y_m / length_m)) * H
    return r4(x_px), r4(y_px)


def obs(value, state="measured", confidence=0.9, source="model"):
    if state != "measured":
        value = None
        confidence = 0.0 if state == "abstain" else min(confidence, 0.45)
    return {"state": state, "confidence": r4(confidence), "source": source, "value": value}


def score_cell(value, state="measured", confidence=0.9, source="model"):
    cell = obs(value, state, confidence, source)
    cell["locked"] = source == "user"
    if source == "user" and state == "measured":
        cell["confidence"] = 1.0
    return cell


def blank_snapshot(state, confidence=None):
    if confidence is None:
        confidence = 0.0 if state == "abstain" else 0.4
    out = {k: None for k in (
        "sets", "games", "points", "call", "server_team", "serve_side", "tiebreak", "deciding_point",
        "deuce_index", "advantage_team", "game_point", "break_point", "set_point", "match_point", "done",
    )}
    out.update(state=state, confidence=r4(confidence), source="model", locked=False)
    return out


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


def describe(st, fmt, source="model", confidence=0.92):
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
    body.update(state="measured", confidence=r4(confidence), source=source, locked=source == "user")
    return body


def as_user(snapshot):
    out = json.loads(json.dumps(snapshot))
    out["source"] = "user"
    out["locked"] = True
    out["confidence"] = 1.0
    return out


def replay(fmt, steps):
    """steps: ('play', 'A'|'B') | ('unsure', None) | ('abstain', None). Skip does not advance."""
    st = initial_state(fmt, "A")
    rows = []
    for kind, winner in steps:
        before = st
        after = advance(st, winner, fmt) if kind == "play" else None
        rows.append({"kind": kind, "winner": winner, "before": before, "after": after})
        if kind == "play":
            st = after
    return rows


def padel_steps():
    """Star-point game that has already shown advantage for both teams. The star point is the last played point.

    The search remembers which advantages the path has visited. The score state alone is not enough: the first
    route into a state may not have seen both of them.
    """
    fmt = get_format("padel", "fip_star_point")
    start = initial_state(fmt, "A")
    queue = deque([(start, 0, [])])
    seen = {(start, 0)}
    while queue:
        st, mask, path = queue.popleft()
        if len(path) > 18 or st.done:
            continue
        snap = describe(st, fmt)
        if snap["deciding_point"] == "star_point" and mask == 3:
            return [("play", w) for w in path + ["B"]] + [("unsure", None), ("abstain", None)]
        bit = 1 if snap["advantage_team"] == "A" else 2 if snap["advantage_team"] == "B" else 0
        for winner in ("A", "B"):
            nxt = advance(st, winner, fmt)
            key = (nxt, mask | bit)
            if key in seen:
                continue
            seen.add(key)
            queue.append((nxt, mask | bit, path + [winner]))
    raise RuntimeError("no padel star-point sequence")


def server_player(team, side, doubles):
    if not doubles:
        return team
    return f"{team}_{side or 'deuce'}"


def roster(doubles):
    if not doubles:
        return [{"id": "A", "team": "A", "slot": "singles"}, {"id": "B", "team": "B", "slot": "singles"}]
    return [
        {"id": "A_deuce", "team": "A", "slot": "deuce"},
        {"id": "A_ad", "team": "A", "slot": "ad"},
        {"id": "B_deuce", "team": "B", "slot": "deuce"},
        {"id": "B_ad", "team": "B", "slot": "ad"},
    ]


def point_roles(snapshot, doubles):
    side = snapshot["serve_side"] or "deuce"
    if not doubles:
        # One game, ends unchanged: team A started on the near baseline.
        return [
            {"player_id": "A", "end": "near", "court_side": side},
            {"player_id": "B", "end": "far", "court_side": side},
        ]
    # Ends stay put inside one game: team A started near (ends 0).
    return [
        {"player_id": "A_deuce", "end": "near", "court_side": "deuce"},
        {"player_id": "A_ad", "end": "near", "court_side": "ad"},
        {"player_id": "B_deuce", "end": "far", "court_side": "deuce"},
        {"player_id": "B_ad", "end": "far", "court_side": "ad"},
    ]


def img(x_px, y_px):
    return {"x_px": r4(x_px), "y_px": r4(y_px)}


def court_pt(x_m, y_m):
    return {"x_m": r4(x_m), "y_m": r4(y_m)}


def plane_from(matrix, x_px, y_px):
    x_m, y_m = apply_h(matrix, x_px, y_px)
    return img(x_px, y_px), court_pt(x_m, y_m)


def build_eu(spec):
    fmt = get_format(spec["sport"], spec["engine_preset"])
    model_rows = replay(fmt, spec["model_steps"])
    published_rows = replay(fmt, spec["published_steps"])
    doubles = spec["discipline"] == "doubles"
    length_m, width_m = (20, 10) if spec["sport"] == "padel" else (23.77, 10.97)
    base_h = homography(length_m, width_m)
    drift_h = homography(length_m, width_m, dx_px=12)
    drift_frac = r4(12 / math.hypot(W, H))
    n = len(published_rows)
    ids = [f"pt-{i:02d}" for i in range(1, n + 1)]
    measured_ids = [ids[i] for i, row in enumerate(published_rows) if row["kind"] == "play"]
    drift_point = measured_ids[1]
    user_index = spec["user_point"]

    points, fits = [], []
    for i, row in enumerate(published_rows):
        kind = row["kind"]
        state = "measured" if kind == "play" else kind
        t0 = r4(30 + i * 18) if state == "measured" else None
        t1 = r4(t0 + 8) if t0 is not None else None
        rally_id = f"rly-{i+1:02d}" if state == "measured" else None
        snap = describe(row["before"], fmt)
        points.append({
            "id": ids[i], "index": i + 1, "rally_id": rally_id, "t_start_s": t0, "t_end_s": t1,
            "state": state, "confidence": 0.9 if state == "measured" else (0.4 if state == "unsure" else 0.0),
            "source": "model", "roles": point_roles(snap, doubles) if state == "measured" else [],
        })
        if state != "measured":
            fits.append({
                "id": f"fit-{i+1:02d}", "point_id": ids[i], "t_s": None,
                "reason": "per_point", "homography": None, "reprojection_error_frac": None,
                "state": state, "confidence": 0.0 if state == "abstain" else 0.35, "source": "physics",
            })
        else:
            reason = "initial" if ids[i] == measured_ids[0] else "drift" if ids[i] == drift_point else "per_point"
            fits.append({
                "id": f"fit-{i+1:02d}", "point_id": ids[i], "t_s": t0, "reason": reason,
                "homography": drift_h if reason == "drift" else base_h,
                "reprojection_error_frac": {"initial": 0.004, "per_point": 0.006, "drift": 0.009}[reason],
                "state": "measured", "confidence": 0.95, "source": "physics",
            })

    def matrix_for(point_id):
        fit = next(f for f in fits if f["point_id"] == point_id and f["state"] == "measured")
        return fit["homography"]

    shots, hits, speeds, bounces, calls = [], [], [], [], []

    def add_shot(point_id, stroke, side, direction, player, state="measured", direction_state=None):
        sid = f"sh-{len(shots)+1:02d}"
        hid = f"hit-{len(hits)+1:02d}" if state == "measured" else None
        image = None
        foot = None
        if state == "measured":
            t0 = next(p["t_start_s"] for p in points if p["id"] == point_id)
            x_px, y_px = 640 + 80 * (len(shots) % 5), 420 + 30 * (len(shots) % 3)
            image, foot = plane_from(matrix_for(point_id), x_px, y_px)
            # The first measured hit keeps a court-plane foot point so that path is real. Later hits are in the air.
            keep_foot = not any(existing["court"] is not None for existing in hits)
            if not keep_foot:
                foot = None
            frame = int(round((t0 + 0.4 + 0.3 * (len(hits) % 4)) * spec["fps"]))
            t_s = r4(frame / spec["fps"])
            hits.append({
                "id": hid, "t_s": t_s, "frame": frame, "point_id": point_id, "player_id": player,
                "image": image, "court": foot, "state": "measured", "confidence": 0.88, "source": "model",
            })
        d_state = direction_state or state
        shots.append({
            "id": sid, "point_id": point_id, "hit_id": hid, "player_id": player if state == "measured" else None,
            "stroke": obs(stroke, state, 0.86, "model"),
            "side": obs(side, state, 0.84, "model"),
            "direction": obs(direction, d_state, 0.8, "model"),
            "image": image, "court": foot,
        })
        return hid

    def add_speed(hit_id, player, stroke, klass, kmh, *, unsure=False):
        speeds.append(match_report.make_ball_speed_sample(
            sample_id=f"spd-{len(speeds)+1:02d}", hit_id=hit_id, player_id=player, stroke=stroke,
            speed_class=klass, kmh=kmh, confidence=0.4 if unsure else 0.83, unsure=unsure,
        ))

    def add_bounce(point_id, surface, x_px, y_px, state="measured"):
        bid = f"bnc-{len(bounces)+1:02d}"
        if state != "measured":
            bounces.append({
                "id": bid, "t_s": None, "frame": None, "point_id": None, "surface": None,
                "image": None, "court": None, "state": state,
                "confidence": 0.0 if state == "abstain" else 0.4, "source": "physics",
            })
            return None
        image, court = plane_from(matrix_for(point_id), x_px, y_px)
        on_floor = surface in ("court", "net")
        t0 = next(p["t_start_s"] for p in points if p["id"] == point_id)
        frame = int(round((t0 + 1.2) * spec["fps"]))
        bounces.append({
            "id": bid, "t_s": r4(frame / spec["fps"]), "frame": frame, "point_id": point_id,
            "surface": surface, "image": image, "court": court if on_floor else None,
            "state": "measured", "confidence": 0.9, "source": "physics",
        })
        return bid

    def add_call(point_id, bounce_id, call, band, line, distance, x_px=None, y_px=None):
        image = court = None
        if call in ("in", "out"):
            image, court = plane_from(matrix_for(point_id), x_px, y_px)
        elif call == "unsure" and x_px is not None:
            image, court = plane_from(matrix_for(point_id), x_px, y_px)
        calls.append({
            "id": f"call-{len(calls)+1:02d}", "point_id": point_id, "bounce_id": bounce_id,
            "call": call, "band": band, "line": line,
            "distance_to_line_m": None if distance is None else r4(distance),
            "image": image, "court": court, "state": {"in": "measured", "out": "measured", "unsure": "unsure", "abstain": "abstain"}[call],
            "confidence": {"in": 0.94, "out": 0.91, "unsure": 0.4, "abstain": 0.0}[call],
            "source": "physics",
        })

    # Vocabulary shots. Point 1 carries the serve; the rest are spread across measured points.
    p1 = measured_ids[0]
    serve_player = "A" if not doubles else "A_deuce"
    return_player = "B" if not doubles else "B_deuce"
    for shot in spec["shots"]:
        target = measured_ids[shot.get("at", 0) % len(measured_ids)]
        hid = add_shot(target, shot["stroke"], shot["side"], shot["direction"], shot.get("player", serve_player),
                       shot.get("state", "measured"), shot.get("direction_state"))
        if "speed" in shot:
            add_speed(hid, shot.get("player", serve_player), shot["stroke"], shot.get("class", "rally"),
                      shot["speed"])
    unsure_id = ids[next(i for i, row in enumerate(published_rows) if row["kind"] == "unsure")]
    abstain_id = ids[next(i for i, row in enumerate(published_rows) if row["kind"] == "abstain")]
    add_shot(unsure_id, "forehand", "forehand", "cross_court", serve_player, "unsure")
    add_shot(abstain_id, "forehand", "forehand", "cross_court", serve_player, "abstain")
    add_speed(None, serve_player, "overhead", "rally", 220)
    add_speed(None, serve_player, "forehand", "rally", None, unsure=True)
    add_speed(None, return_player, "return", "rally", None)

    # Bounces and line calls. Coordinates are chosen so the homography lands near a line, then the
    # distance field states the call. The geometry test checks image <-> court, not the distance.
    floor = [
        ("in", "clear", "baseline", 0.42, 700, 860),
        ("out", "clear", "sideline", -0.28, 220, 500),
        ("in", "close", "service", 0.05, 960, 700),
        ("unsure", "unsure_band", "center_service", 0.02, 1000, 640),
    ]
    for call, band, line, dist, x_px, y_px in floor:
        bid = add_bounce(p1, "court", x_px, y_px)
        add_call(p1, bid, call, band, line, dist, x_px, y_px)
    if spec["sport"] == "padel":
        add_bounce(p1, "wall", 180, 400)
        add_bounce(p1, "glass", 200, 360)
        bid = add_bounce(measured_ids[min(3, len(measured_ids) - 1)], "court", 360, 800)
        add_call(measured_ids[min(3, len(measured_ids) - 1)], bid, "in", "clear", "wall", 0.35, 360, 800)
    else:
        bid = add_bounce(measured_ids[min(2, len(measured_ids) - 1)], "net", 960, 520)
        add_call(measured_ids[min(2, len(measured_ids) - 1)], bid, "unsure", "unsure_band", "net", 0.02, 960, 520)
    add_bounce(abstain_id, "court", 0, 0, "abstain")
    add_call(abstain_id, None, "abstain", "unobserved", "baseline", None)

    # Ball samples: in the air (no court point), on the plane, unsure, abstain.
    samples = []
    t0 = points[0]["t_start_s"]
    air_frame = int(round((t0 + 0.8) * spec["fps"]))
    samples.append({
        "id": "ball-air", "t_s": r4(air_frame / spec["fps"]), "frame": air_frame, "point_id": p1,
        "on_plane": False, "image": img(880, 280), "court": None, "state": "measured", "confidence": 0.86, "source": "model",
    })
    ground_image, ground_court = plane_from(base_h, 840, 780)
    ground_frame = int(round((t0 + 1.5) * spec["fps"]))
    samples.append({
        "id": "ball-floor", "t_s": r4(ground_frame / spec["fps"]), "frame": ground_frame, "point_id": p1,
        "on_plane": True, "image": ground_image, "court": ground_court, "state": "measured", "confidence": 0.9, "source": "physics",
    })
    samples.append({
        "id": "ball-unsure", "t_s": None, "frame": None, "point_id": None, "on_plane": False,
        "image": None, "court": None, "state": "unsure", "confidence": 0.33, "source": "model",
    })
    samples.append({
        "id": "ball-abstain", "t_s": None, "frame": None, "point_id": None, "on_plane": False,
        "image": None, "court": None, "state": "abstain", "confidence": 0.0, "source": "model",
    })

    rallies = []
    for i, point in enumerate(points):
        hid_list = [h["id"] for h in hits if h["point_id"] == point["id"]]
        if point["state"] == "measured":
            rallies.append({
                "id": point["rally_id"], "point_id": point["id"], "t_start_s": point["t_start_s"],
                "t_end_s": point["t_end_s"], "hit_ids": hid_list,
                "n_shots": obs(len(hid_list), "measured", 0.9, "model"),
                "state": "measured", "confidence": 0.9, "source": "model",
            })
    rallies.append({
        "id": "rly-unsure", "point_id": unsure_id, "t_start_s": None, "t_end_s": None, "hit_ids": [],
        "n_shots": obs(None, "unsure", 0.4, "model"), "state": "unsure", "confidence": 0.4, "source": "model",
    })
    rallies.append({
        "id": "rly-abstain", "point_id": abstain_id, "t_start_s": None, "t_end_s": None, "hit_ids": [],
        "n_shots": obs(None, "abstain", 0.0, "model"), "state": "abstain", "confidence": 0.0, "source": "model",
    })

    def score_rows(rows, user_at, source_for_user=False):
        out = []
        for i, row in enumerate(rows):
            pid = ids[i]
            snap_src = "user" if source_for_user and i == user_at else "model"
            if row["kind"] == "play":
                winner = score_cell(row["winner"], "measured", 0.8, snap_src)
                before = describe(row["before"], fmt, snap_src)
                after = describe(row["after"], fmt, snap_src)
                server = before["server_team"]
                side = before["serve_side"]
                server_team = score_cell(server, "measured", 0.9, snap_src)
                server_pid = score_cell(server_player(server, side, doubles), "measured", 0.88, snap_src)
            elif row["kind"] == "unsure":
                winner = score_cell(None, "unsure", 0.4, "model")
                before = describe(row["before"], fmt, "model")
                after = blank_snapshot("abstain")
                server = before["server_team"]
                server_team = score_cell(server, "measured", 0.9, "model")
                server_pid = score_cell(server_player(server, before["serve_side"], doubles), "measured", 0.88, "model")
            else:
                winner = score_cell(None, "abstain", 0.0, "model")
                before = blank_snapshot("abstain")
                after = blank_snapshot("abstain")
                server_team = score_cell(None, "abstain", 0.0, "model")
                server_pid = score_cell(None, "abstain", 0.0, "model")
            out.append({
                "point_id": pid, "winner": winner, "server_team": server_team,
                "server_player_id": server_pid, "before": before, "after": after,
            })
        return out

    published_points = score_rows(published_rows, user_index, source_for_user=True)
    model_points = score_rows(model_rows, user_index, source_for_user=False)
    # The model trace keeps its own winner on the locked point.
    model_winner = spec["model_steps"][user_index][1]
    model_points[user_index]["winner"] = score_cell(model_winner, "measured", 0.62, "model")

    if spec.get("server_override"):
        published_points[0]["server_player_id"] = score_cell(spec["server_override"]["value"], "measured", 1.0, "user")
        model_points[0]["server_player_id"] = score_cell(spec["server_override"]["model"], "measured", 0.55, "model")

    last_pub = next(row for row in reversed(published_rows) if row["kind"] == "play")
    last_model = next(row for row in reversed(model_rows) if row["kind"] == "play")
    pub_after = describe(last_pub["after"], fmt, "user")
    model_after = describe(last_model["after"], fmt, "model")
    published_final_sets = score_cell(pub_after["sets"], "measured", 1.0, "user")
    published_final_games = score_cell(pub_after["games"], "measured", 1.0, "user")
    model_final_sets = score_cell(model_after["sets"], "measured", 0.7, "model")
    model_final_games = score_cell(model_after["games"], "measured", 0.7, "model")

    overrides = [{
        "id": "ov-winner", "scope": "point_winner", "point_id": ids[user_index],
        "value": spec["published_steps"][user_index][1], "source": "user", "locked": True,
        "model_value_at_lock": model_winner,
    }]
    if spec.get("server_override"):
        overrides.append({
            "id": "ov-server", "scope": "server", "point_id": ids[0],
            "value": spec["server_override"]["value"], "source": "user", "locked": True,
            "model_value_at_lock": spec["server_override"]["model"],
        })
    if spec.get("lock_finals"):
        overrides.append({
            "id": "ov-sets", "scope": "final_sets", "point_id": None,
            "value": published_final_sets["value"], "source": "user", "locked": True,
            "model_value_at_lock": model_final_sets["value"],
        })
        overrides.append({
            "id": "ov-games", "scope": "final_games", "point_id": None,
            "value": published_final_games["value"], "source": "user", "locked": True,
            "model_value_at_lock": model_final_games["value"],
        })

    corners = {
        "near_left": (0.0, 0.0), "near_right": (width_m, 0.0),
        "far_left": (0.0, length_m), "far_right": (width_m, length_m),
    }
    keypoints = []
    for name, (x_m, y_m) in corners.items():
        x_px, y_px = image_of(x_m, y_m, length_m, width_m)
        keypoints.append({
            "name": name, "image": img(x_px, y_px), "court": court_pt(x_m, y_m),
            "state": "measured", "confidence": 0.97, "source": "model",
        })
    keypoints.append({"name": "net_left", "image": None, "court": None, "state": "unsure", "confidence": 0.3, "source": "model"})
    keypoints.append({"name": "net_right", "image": None, "court": None, "state": "abstain", "confidence": 0.0, "source": "model"})

    drift_events = []
    for kind in ("camera_moved", "court_cut_off", "corner_out", "far_team_missing"):
        drift_events.append({
            "id": f"drift-{kind}", "kind": kind, "t_start_s": points[measured_ids.index(drift_point)]["t_start_s"] if False else next(p["t_start_s"] for p in points if p["id"] == drift_point),
            "t_end_s": next(p["t_end_s"] for p in points if p["id"] == drift_point),
            "point_ids": [drift_point], "drift_frac": drift_frac,
            "refit_id": next(f["id"] for f in fits if f["point_id"] == drift_point),
            "state": "measured", "confidence": 0.98, "source": "model",
        })
    drift_events.append({
        "id": "drift-unsure", "kind": "camera_moved", "t_start_s": None, "t_end_s": None, "point_ids": [],
        "drift_frac": None, "refit_id": None, "state": "unsure", "confidence": 0.35, "source": "model",
    })
    drift_events.append({
        "id": "drift-abstain", "kind": "corner_out", "t_start_s": None, "t_end_s": None, "point_ids": [],
        "drift_frac": None, "refit_id": None, "state": "abstain", "confidence": 0.0, "source": "model",
    })

    winners_a = sum(1 for row in published_rows if row["winner"] == "A")
    player_ids = [p["id"] for p in roster(doubles)]
    stat_players = []
    for n_i, pid in enumerate(player_ids):
        stat_players.append({
            "player_id": pid,
            "winners": obs(winners_a if pid.startswith("A") else sum(1 for row in published_rows if row["winner"] == "B"), "measured", 0.8, "model"),
            "errors": obs(None, "unsure" if n_i % 2 == 0 else "abstain", 0.4, "model"),
            "shots": obs(sum(1 for s in shots if s["player_id"] == pid and s["stroke"]["state"] == "measured"), "measured" if n_i == 0 else "unsure", 0.75, "model"),
            "distance_m": obs(12.5 if n_i == 0 else None, "measured" if n_i == 0 else "abstain", 0.7, "physics"),
            "first_serve_in_rate": obs(0.67 if n_i == 0 else None, "measured" if n_i == 0 else "abstain", 0.6, "model"),
        })
    # Guarantee every honesty state appears on the stat block even for a two-player roster.
    stat_players[0]["errors"] = obs(None, "unsure", 0.4, "model")
    stat_players[1]["distance_m"] = obs(None, "abstain", 0.0, "physics")

    cells = [
        {"kind": "bounce", "player_id": None, "ix": 3, "iy": 8, "count": 2, "state": "measured", "confidence": 0.9, "source": "physics"},
        {"kind": "shot_origin", "player_id": player_ids[0], "ix": 4, "iy": 2, "count": 1, "state": "measured", "confidence": 0.8, "source": "model"},
        {"kind": "player_path", "player_id": player_ids[1], "ix": 5, "iy": 6, "count": 4, "state": "measured", "confidence": 0.7, "source": "physics"},
        {"kind": "bounce", "player_id": None, "ix": 1, "iy": 1, "count": None, "state": "unsure", "confidence": 0.3, "source": "model"},
        {"kind": "player_path", "player_id": None, "ix": 0, "iy": 0, "count": None, "state": "abstain", "confidence": 0.0, "source": "model"},
    ]
    hl_point = measured_ids[0]
    hl_t0 = next(p["t_start_s"] for p in points if p["id"] == hl_point)
    hl_t1 = next(p["t_end_s"] for p in points if p["id"] == hl_point)
    highlights = []
    for n_i, (reason, aspect) in enumerate(spec["highlights"]):
        highlights.append({
            "id": f"hl-{n_i+1:02d}", "point_id": hl_point, "t_start_s": hl_t0, "t_end_s": hl_t1,
            "rank": n_i + 1, "aspect": aspect, "reason": reason,
            "score": obs(0.8 - 0.05 * n_i, "measured", 0.77, "model"),
        })
    highlights.append({
        "id": "hl-unsure", "point_id": None, "t_start_s": None, "t_end_s": None, "rank": None,
        "aspect": None, "reason": None, "score": obs(None, "unsure", 0.3, "model"),
    })
    highlights.append({
        "id": "hl-abstain", "point_id": None, "t_start_s": None, "t_end_s": None, "rank": None,
        "aspect": None, "reason": None, "score": obs(None, "abstain", 0.0, "model"),
    })

    duration = r4(max(p["t_end_s"] or 0 for p in points) + 25)
    report = {
        "schema": "vamos.match_report.v2",
        "schema_version": "2.0.0",
        "report_id": spec["report_id"],
        "created_at": CREATED,
        "sport": spec["sport"],
        "discipline": spec["discipline"],
        "compat": {"match_result_schema": "vamos.match_result.v1.1", "relationship": "sibling"},
        "models": MODELS,
        "region": {"code": "ES"},
        "video": {
            "synthetic": True, "label": spec["label"], "width_px": W, "height_px": H,
            "fps": spec["fps"], "duration_s": duration,
        },
        "players": roster(doubles),
        "court": {
            "status": "enabled", "surface": spec["surface"],
            "dimensions_m": {"length_m": length_m, "width_m": width_m},
            "keypoints": keypoints, "fits": fits, "drift_events": drift_events,
        },
        "points": {"status": "enabled", "items": points},
        "rallies": {"status": "enabled", "items": rallies},
        "ball": {"status": "enabled", "samples": samples, "hits": hits, "bounces": bounces},
        "shots": {"status": "enabled", "items": shots},
        "line_calls": {"status": "enabled", "calls": calls},
        "ball_speed": {"status": "enabled", "caps": {"serve_kmh": 260, "rally_kmh": 200}, "samples": speeds},
        "scoring": {
            "format": {
                "preset": spec["preset"], "deuce_rule": fmt.deuce_rule, "sets_to_win": 2,
                "games_per_set": 6, "tiebreak_at": 6, "tiebreak_to": spec["tiebreak_to"],
            },
            "automatic": {
                "status": "enabled", "final_sets": model_final_sets, "final_games": model_final_games, "points": model_points,
            },
            "user_overrides": overrides,
            "published": {"final_sets": published_final_sets, "final_games": published_final_games, "points": published_points},
        },
        "stats": {
            "status": "enabled",
            "rally": {
                "count": obs(sum(1 for r in rallies if r["state"] == "measured"), "measured", 0.9, "model"),
                "mean_shots": obs(None, "unsure", 0.4, "model"),
                "longest_shots": obs(None, "abstain", 0.0, "model"),
            },
            "players": stat_players,
        },
        "heatmaps": {"status": "enabled", "plane": "court", "bin_m": {"x_m": 1.0, "y_m": 1.0}, "cells": cells},
        "highlights": {"status": "enabled", "items": highlights},
    }
    return report


def build_us():
    fmt = get_format("tennis", "no_ad")
    st = ScoreState(sets=(1, 0), games=(6, 6), pts=(0, 0), server="A", tb=7, tb_first="A", ends=0)
    for winner in ["A", "B"] * 5 + ["A"]:
        st = advance(st, winner, fmt)
    after = advance(st, "A", fmt)
    before = describe(st, fmt, "user")
    after_snap = describe(after, fmt, "user")
    model_before = describe(st, fmt)
    model_after = describe(after, fmt)
    abstain = blank_snapshot("abstain")
    length_m, width_m = 23.77, 10.97
    base_h = homography(length_m, width_m)
    image, court = plane_from(base_h, 800, 760)
    in_image, in_court = plane_from(base_h, 700, 860)
    unsure_image, unsure_court = plane_from(base_h, 1000, 640)
    x_px, y_px = image_of(0.0, 0.0, length_m, width_m)
    return {
        "schema": "vamos.match_report.v2",
        "schema_version": "2.0.0",
        "report_id": "syn-tennis-singles-us",
        "created_at": CREATED,
        "sport": "tennis",
        "discipline": "singles",
        "compat": {"match_result_schema": "vamos.match_result.v1.1", "relationship": "sibling"},
        "models": MODELS,
        "region": {"code": "US"},
        "video": {"synthetic": True, "label": "synthetic-tennis-singles-us", "width_px": W, "height_px": H, "fps": 30, "duration_s": 180.0},
        "players": roster(False),
        "court": {
            "status": "enabled", "surface": "grass",
            "dimensions_m": {"length_m": length_m, "width_m": width_m},
            "keypoints": [
                {"name": "near_left", "image": img(x_px, y_px), "court": court_pt(0.0, 0.0), "state": "measured", "confidence": 0.9, "source": "model"},
                {"name": "net_left", "image": None, "court": None, "state": "unsure", "confidence": 0.2, "source": "model"},
                {"name": "net_right", "image": None, "court": None, "state": "abstain", "confidence": 0.0, "source": "model"},
            ],
            "fits": [
                {"id": "fit-01", "point_id": "pt-01", "t_s": 40.0, "reason": "initial", "homography": base_h, "reprojection_error_frac": 0.005, "state": "measured", "confidence": 0.93, "source": "physics"},
                {"id": "fit-02", "point_id": "pt-02", "t_s": None, "reason": "per_point", "homography": None, "reprojection_error_frac": None, "state": "abstain", "confidence": 0.0, "source": "physics"},
                {"id": "fit-03", "point_id": "pt-01", "t_s": None, "reason": "drift", "homography": None, "reprojection_error_frac": None, "state": "unsure", "confidence": 0.3, "source": "physics"},
            ],
            "drift_events": [{
                "id": "drift-far", "kind": "far_team_missing", "t_start_s": 40.0, "t_end_s": 48.0,
                "point_ids": ["pt-01"], "drift_frac": 0.012, "refit_id": "fit-01",
                "state": "measured", "confidence": 0.9, "source": "model",
            }],
        },
        "points": {"status": "enabled", "items": [
            {"id": "pt-01", "index": 1, "rally_id": "rly-01", "t_start_s": 40.0, "t_end_s": 48.0, "state": "measured", "confidence": 0.85, "source": "model",
             "roles": [{"player_id": "A", "end": "near", "court_side": "deuce"}, {"player_id": "B", "end": "far", "court_side": "ad"}]},
            {"id": "pt-02", "index": 2, "rally_id": None, "t_start_s": None, "t_end_s": None, "state": "abstain", "confidence": 0.0, "source": "model", "roles": []},
            {"id": "pt-03", "index": 3, "rally_id": None, "t_start_s": None, "t_end_s": None, "state": "unsure", "confidence": 0.35, "source": "model", "roles": []},
        ]},
        "rallies": {"status": "enabled", "items": [
            {"id": "rly-01", "point_id": "pt-01", "t_start_s": 40.0, "t_end_s": 48.0, "hit_ids": ["hit-01"], "n_shots": obs(1, "measured", 0.8, "model"), "state": "measured", "confidence": 0.8, "source": "model"},
            {"id": "rly-unsure", "point_id": "pt-03", "t_start_s": None, "t_end_s": None, "hit_ids": [], "n_shots": obs(None, "unsure", 0.3, "model"), "state": "unsure", "confidence": 0.3, "source": "model"},
            {"id": "rly-abstain", "point_id": "pt-02", "t_start_s": None, "t_end_s": None, "hit_ids": [], "n_shots": obs(None, "abstain"), "state": "abstain", "confidence": 0.0, "source": "model"},
        ]},
        "ball": {"status": "enabled", "samples": [
            {"id": "ball-air", "t_s": 41.0, "frame": 1230, "point_id": "pt-01", "on_plane": False, "image": img(900, 300), "court": None, "state": "measured", "confidence": 0.8, "source": "model"},
            {"id": "ball-floor", "t_s": 42.0, "frame": 1260, "point_id": "pt-01", "on_plane": True, "image": image, "court": court, "state": "measured", "confidence": 0.84, "source": "physics"},
            {"id": "ball-unsure", "t_s": None, "frame": None, "point_id": None, "on_plane": False, "image": None, "court": None, "state": "unsure", "confidence": 0.2, "source": "model"},
            {"id": "ball-abstain", "t_s": None, "frame": None, "point_id": None, "on_plane": False, "image": None, "court": None, "state": "abstain", "confidence": 0.0, "source": "model"},
        ], "hits": [
            {"id": "hit-01", "t_s": 40.4, "frame": 1212, "point_id": "pt-01", "player_id": "A", "image": img(700, 640), "court": None, "state": "measured", "confidence": 0.8, "source": "model"},
            {"id": "hit-unsure", "t_s": None, "frame": None, "point_id": None, "player_id": None, "image": None, "court": None, "state": "unsure", "confidence": 0.3, "source": "model"},
        ], "bounces": [
            {"id": "bnc-01", "t_s": 42.0, "frame": 1260, "point_id": "pt-01", "surface": "court", "image": image, "court": court, "state": "measured", "confidence": 0.86, "source": "physics"},
            {"id": "bnc-abstain", "t_s": None, "frame": None, "point_id": None, "surface": None, "image": None, "court": None, "state": "abstain", "confidence": 0.0, "source": "physics"},
        ]},
        "line_calls": {"status": "enabled", "calls": [
            {"id": "call-01", "point_id": "pt-01", "bounce_id": "bnc-01", "call": "in", "band": "clear", "line": "baseline",
             "distance_to_line_m": 0.42, "image": in_image, "court": in_court, "state": "measured", "confidence": 0.94, "source": "physics"},
            {"id": "call-02", "point_id": "pt-03", "bounce_id": None, "call": "unsure", "band": "unsure_band", "line": "center_service",
             "distance_to_line_m": 0.02, "image": unsure_image, "court": unsure_court, "state": "unsure", "confidence": 0.4, "source": "physics"},
            {"id": "call-03", "point_id": "pt-02", "bounce_id": None, "call": "abstain", "band": "unobserved", "line": "baseline",
             "distance_to_line_m": None, "image": None, "court": None, "state": "abstain", "confidence": 0.0, "source": "physics"},
        ]},
        "shots": {"status": "enabled", "items": [
            {"id": "sh-01", "point_id": "pt-01", "hit_id": "hit-01", "player_id": "A", "stroke": obs("forehand", "measured", 0.8, "model"), "side": obs("forehand", "measured", 0.8, "model"), "direction": obs("cross_court", "measured", 0.7, "model"), "image": img(700, 640), "court": None},
            {"id": "sh-unsure", "point_id": "pt-03", "hit_id": None, "player_id": None, "stroke": obs(None, "unsure", 0.3, "model"), "side": obs(None, "unsure", 0.3, "model"), "direction": obs(None, "unsure", 0.3, "model"), "image": None, "court": None},
            {"id": "sh-abstain", "point_id": "pt-02", "hit_id": None, "player_id": None, "stroke": obs(None, "abstain"), "side": obs(None, "abstain"), "direction": obs(None, "abstain"), "image": None, "court": None},
        ]},
        "ball_speed": {"status": "enabled", "caps": {"serve_kmh": 260, "rally_kmh": 200}, "samples": [
            match_report.make_ball_speed_sample(sample_id="spd-01", hit_id="hit-01", player_id="A", stroke="serve",
                                   speed_class="serve", kmh=168.0, confidence=0.83),
            match_report.make_ball_speed_sample(sample_id="spd-02", hit_id=None, player_id=None, stroke=None,
                                   speed_class="rally", kmh=None, confidence=0.4, unsure=True),
            match_report.make_ball_speed_sample(sample_id="spd-03", hit_id=None, player_id=None, stroke=None,
                                   speed_class="serve", kmh=270, confidence=0.83),
        ]},
        "scoring": {
            "format": {"preset": "golden_point", "deuce_rule": "golden_point", "sets_to_win": 2, "games_per_set": 6, "tiebreak_at": 6, "tiebreak_to": 7},
            "automatic": {
                "status": "enabled",
                "final_sets": score_cell(model_after["sets"], "measured", 0.7, "model"),
                "final_games": score_cell(model_after["games"], "measured", 0.7, "model"),
                "points": [
                    {"point_id": "pt-01", "winner": score_cell("A", "measured", 0.8, "model"),
                     "server_team": score_cell(model_before["server_team"], "measured", 0.9, "model"),
                     "server_player_id": score_cell("A", "measured", 0.88, "model"),
                     "before": model_before, "after": model_after},
                    {"point_id": "pt-02", "winner": score_cell(None, "abstain"), "server_team": score_cell(None, "abstain"),
                     "server_player_id": score_cell(None, "abstain"), "before": abstain, "after": abstain},
                ],
            },
            "user_overrides": [
                {"id": "ov-winner", "scope": "point_winner", "point_id": "pt-01", "value": "A", "source": "user", "locked": True, "model_value_at_lock": "A"},
                {"id": "ov-sets", "scope": "final_sets", "point_id": None, "value": after_snap["sets"], "source": "user", "locked": True,
                 "model_value_at_lock": model_after["sets"]},
            ],
            "published": {
                "final_sets": score_cell(after_snap["sets"], "measured", 1.0, "user"),
                "final_games": score_cell(after_snap["games"], "measured", 1.0, "user"),
                "points": [
                    {"point_id": "pt-01", "winner": score_cell("A", "measured", 1.0, "user"), "server_team": score_cell(before["server_team"], "measured", 1.0, "user"),
                     "server_player_id": score_cell("A", "measured", 1.0, "user"), "before": before, "after": after_snap},
                    {"point_id": "pt-02", "winner": score_cell(None, "abstain"), "server_team": score_cell(None, "abstain"), "server_player_id": score_cell(None, "abstain"),
                     "before": abstain, "after": abstain},
                ],
            },
        },
        "stats": {
            "status": "enabled",
            "rally": {"count": obs(1, "measured", 0.8, "model"), "mean_shots": obs(None, "unsure", 0.3, "model"), "longest_shots": obs(None, "abstain")},
            "players": [
                {"player_id": "A", "winners": obs(1, "measured", 0.8, "model"), "errors": obs(None, "unsure", 0.2, "model"), "shots": obs(1, "measured", 0.8, "model"), "distance_m": obs(None, "abstain"), "first_serve_in_rate": obs(None, "abstain")},
                {"player_id": "B", "winners": obs(0, "measured", 0.8, "model"), "errors": obs(None, "abstain"), "shots": obs(None, "unsure", 0.2, "model"), "distance_m": obs(4.0, "measured", 0.5, "physics"), "first_serve_in_rate": obs(0.5, "measured", 0.5, "model")},
            ],
        },
        "heatmaps": {"status": "enabled", "plane": "court", "bin_m": {"x_m": 1.0, "y_m": 1.0}, "cells": [
            {"kind": "bounce", "player_id": None, "ix": 2, "iy": 4, "count": 1, "state": "measured", "confidence": 0.8, "source": "physics"},
            {"kind": "shot_origin", "player_id": "A", "ix": 3, "iy": 2, "count": None, "state": "unsure", "confidence": 0.3, "source": "model"},
            {"kind": "player_path", "player_id": None, "ix": 0, "iy": 0, "count": None, "state": "abstain", "confidence": 0.0, "source": "model"},
        ]},
        "highlights": {"status": "enabled", "items": [
            {"id": "hl-01", "point_id": "pt-01", "t_start_s": 40.0, "t_end_s": 48.0, "rank": 1, "aspect": "9:16", "reason": "user_star", "score": obs(0.7, "measured", 0.7, "model")},
            {"id": "hl-unsure", "point_id": None, "t_start_s": None, "t_end_s": None, "rank": None, "aspect": None, "reason": None, "score": obs(None, "unsure", 0.2, "model")},
            {"id": "hl-abstain", "point_id": None, "t_start_s": None, "t_end_s": None, "rank": None, "aspect": None, "reason": None, "score": obs(None, "abstain")},
        ]},
    }


def singles_steps():
    # Six splits reach deuce. A takes ad in. The user sends it back to deuce; the model would have closed the game.
    # B then takes ad out, and A returns it to deuce. Two withheld points follow.
    base = [("play", w) for w in ("A", "B", "A", "B", "A", "B", "A")]
    published = base + [("play", "B"), ("play", "B"), ("play", "A"), ("unsure", None), ("abstain", None)]
    model = base + [("play", "A"), ("play", "B"), ("play", "A"), ("unsure", None), ("abstain", None)]
    return published, model


def doubles_steps():
    base = [("play", w) for w in ("A", "B", "A", "B", "A", "B")]
    published = base + [("play", "B"), ("unsure", None), ("abstain", None)]
    model = base + [("play", "A"), ("unsure", None), ("abstain", None)]
    return published, model


SPECS = [
    {
        "file": "tennis_singles.json",
        "report_id": "syn-tennis-singles",
        "label": "synthetic-tennis-singles",
        "sport": "tennis",
        "discipline": "singles",
        "surface": "hard",
        "preset": "advantage",
        "engine_preset": "advantage",
        "tiebreak_to": 10,
        "fps": 30,
        "user_point": 7,
        "lock_finals": True,
        "shots": [
            {"stroke": "serve", "side": "forehand", "direction": "T", "class": "serve", "speed": 168.0, "player": "A"},
            {"stroke": "second_serve", "side": "forehand", "direction": "body", "class": "serve", "speed": 142.0, "player": "A", "at": 1},
            {"stroke": "return", "side": "backhand", "direction": "cross_court", "class": "rally", "speed": 110.0, "player": "B", "at": 2},
            {"stroke": "forehand", "side": "forehand", "direction": "inside_out", "player": "A", "at": 3},
            {"stroke": "backhand", "side": "backhand", "direction": "inside_in", "player": "B", "at": 4},
            {"stroke": "volley", "side": "forehand", "direction": "down_the_line", "player": "A", "at": 5},
            {"stroke": "overhead", "side": "forehand", "direction": "cross_court", "player": "A", "at": 6, "direction_state": "abstain"},
            {"stroke": "lob", "side": "backhand", "direction": "cross_court", "player": "B", "at": 6},
            {"stroke": "smash", "side": "forehand", "direction": "wide", "class": "rally", "speed": 125.0, "player": "A", "at": 7},
            {"stroke": "swing", "side": "backhand", "direction": "cross_court", "player": "B", "at": 8},
        ],
        "highlights": [("long_rally", "9:16"), ("break_point", "16:9"), ("user_star", "9:16")],
    },
]


def main():
    published, model = singles_steps()
    specs = [
        {**SPECS[0], "published_steps": published, "model_steps": model},
        {
            "file": "tennis_doubles.json", "report_id": "syn-tennis-doubles", "label": "synthetic-tennis-doubles",
            "sport": "tennis", "discipline": "doubles", "surface": "clay", "preset": "no_ad", "engine_preset": "no_ad",
            "tiebreak_to": 7, "fps": 60, "user_point": 6, "lock_finals": False,
            "server_override": {"value": "A_deuce", "model": "B_deuce"},
            "published_steps": doubles_steps()[0], "model_steps": doubles_steps()[1],
            "shots": [
                {"stroke": "serve", "side": "forehand", "direction": "wide", "class": "serve", "speed": 155.0, "player": "A_deuce"},
                {"stroke": "return", "side": "backhand", "direction": "down_the_line", "player": "B_deuce", "at": 1},
                {"stroke": "volley", "side": "forehand", "direction": "cross_court", "class": "rally", "speed": 96.0, "player": "A_ad", "at": 2},
            ],
            "highlights": [("deciding_point", "9:16"), ("long_rally", "16:9")],
        },
        {
            "file": "padel_doubles.json", "report_id": "syn-padel-doubles", "label": "synthetic-padel-doubles",
            "sport": "padel", "discipline": "doubles", "surface": "padel_turf", "preset": "fip_star_point",
            "engine_preset": "fip_star_point", "tiebreak_to": 7, "fps": 30, "user_point": None,
            "lock_finals": False,
            "shots": [
                {"stroke": "serve", "side": "forehand", "direction": "body", "class": "serve", "speed": 72.0, "player": "A_deuce"},
                {"stroke": "bandeja", "side": "forehand", "direction": "cross_court", "class": "rally", "speed": 78.0, "player": "A_ad", "at": 2},
                {"stroke": "vibora", "side": "backhand", "direction": "down_the_line", "player": "B_deuce", "at": 3},
                {"stroke": "smash", "side": "forehand", "direction": "cross_court", "class": "rally", "speed": 95.0, "player": "A_deuce", "at": 4},
                {"stroke": "wall_exit", "side": "forehand", "direction": "wide", "player": "B_ad", "at": 5, "direction_state": "unsure"},
            ],
            "highlights": [("deciding_point", "16:9"), ("break_point", "9:16")],
        },
    ]
    padel = padel_steps()
    # Lock the star point (the last played step) to the other team in the model trace.
    star = next(i for i in range(len(padel) - 1, -1, -1) if padel[i][0] == "play")
    model_padel = list(padel)
    published_winner = padel[star][1]
    model_padel[star] = ("play", "A" if published_winner == "B" else "B")
    specs[2]["published_steps"] = padel
    specs[2]["model_steps"] = model_padel
    specs[2]["user_point"] = star

    from jsonschema import Draft202012Validator
    schema = json.loads((ROOT / "opencourtvision/api/schemas/match_report_v2.schema.json").read_text())
    validator = Draft202012Validator(schema)
    for spec in specs:
        report = build_eu(spec)
        errors = sorted(validator.iter_errors(report), key=lambda e: list(e.path))
        if errors:
            for err in errors[:12]:
                print(spec["file"], list(err.path), err.message)
            raise SystemExit(f"{spec['file']}: {len(errors)} schema errors")
        path = OUT / spec["file"]
        path.write_text(json.dumps(report, indent=2) + "\n")
        print(f"wrote {path.name} points={len(report['points']['items'])}")
    us = build_us()
    errors = sorted(validator.iter_errors(us), key=lambda e: list(e.path))
    if errors:
        for err in errors[:20]:
            print("us", list(err.path), err.message)
        raise SystemExit(f"us: {len(errors)} schema errors")
    (OUT / "tennis_singles_us.json").write_text(json.dumps(us, indent=2) + "\n")
    print("wrote tennis_singles_us.json")


if __name__ == "__main__":
    main()
