"""opencourtvision.api: analyze / reinfer / render contract, stub fixtures, real engine on a synthetic clip."""
import json

import pytest

from opencourtvision import api
from opencourtvision.api.engine import score_timeline
from opencourtvision.scoring.decoder import decode
from opencourtvision.scoring.formats import get_format
from opencourtvision.scoring.rules import PointEvidence


@pytest.fixture()
def stub():
    return api.analyze(None, {"engine": "stub", "n_points": 24, "seed": 7})


def test_stub_shape_and_honest_meta(stub):
    d = stub.to_dict()
    assert d["schema"] == api.SCHEMA and d["meta"]["engine"] == "stub"
    assert {"points", "players", "uncertain_queue_source"} <= set(d["meta"]["stubbed"])
    for k in ("points", "score_timeline", "uncertain_queue", "clips", "reel_plan", "players"):
        assert d[k], k
    assert len(d["score_timeline"]) == len(d["points"]) == 24
    assert d["reel_plan"]["schema"] == "vamos.reel_plan.v1"
    json.dumps(d)                                             # JSON-safe (ScoreState serialised)
    assert api.MatchResult.from_dict(json.loads(json.dumps(d))).to_dict() == d


def test_stub_is_deterministic():
    a = api.analyze(None, {"engine": "stub", "seed": 3}).to_dict()
    b = api.analyze(None, {"engine": "stub", "seed": 3}).to_dict()
    assert a == b


def test_players_are_roles_never_faces(stub):
    blob = json.dumps(stub.to_dict()).lower()
    for bad in ("face", "embedding", "biometric"):
        assert bad not in blob
    assert {p["identity"] for p in stub.players} == {"court_side_role"}


def test_score_timeline_is_rules_exact():
    pts = [dict(id=i, first_hit=float(i), last_hit=i + 1.0, winner="A") for i in range(1, 5)]
    tl, _ = score_timeline(pts, {"sport": "tennis"})
    assert [e["before"]["call"] for e in tl] == ["0-0", "15-0", "30-0", "40-0"]
    assert tl[-1]["after"]["games"] == [1, 0] and all(e["verified"] for e in tl)


def test_unknown_winner_marks_rest_unverified():
    pts = [dict(id=1, first_hit=1.0, last_hit=2.0, winner="A"), dict(id=2, first_hit=3.0, last_hit=4.0, winner=None),
           dict(id=3, first_hit=5.0, last_hit=6.0, winner="B")]
    tl, _ = score_timeline(pts, {"sport": "tennis"})
    assert [e["verified"] for e in tl] == [True, False, False]
    assert tl[1]["note"] == "winner_unknown"
    assert tl[2]["winner"] == "B" and tl[2]["note"] == "score_unknown_after_abstention"
    assert tl[2]["before"] == tl[2]["after"] == tl[0]["after"]
    assert tl[2]["after"]["pts"] == [1, 0]


def test_reinfer_point_winner_updates_score_and_queue(stub):
    item = next(x for x in stub.uncertain_queue if x["kind"] == "point_winner")
    p = next(p for p in stub.points if p["id"] == item["point"])
    flip = "B" if p["winner"] == "A" else "A"
    before = json.dumps(stub.to_dict())
    m2 = api.reinfer(stub, [{"item_id": item["id"], "value": flip}])
    assert json.dumps(stub.to_dict()) == before                       # pure: input untouched
    p2 = next(p for p in m2.points if p["id"] == item["point"])
    assert p2["winner"] == flip and p2["winner_confidence"] == 1.0 and p2["winner_src"] == "user"
    assert item["id"] not in {x["id"] for x in m2.uncertain_queue}
    assert m2.meta["n_corrections"] == 1 and item["id"] in m2.meta["fixed"]
    i = [e["point"] for e in m2.score_timeline].index(item["point"])
    assert m2.score_timeline[i]["after"] != stub.score_timeline[i]["after"] or m2.score_timeline[i]["winner"] == flip


def test_confirm_then_flip_replays_later_scores_and_watch_cannot_replace_lock():
    match = api.MatchResult(points=[
        {"id": 1, "first_hit": 10.0, "last_hit": 12.0, "hits": 2, "winner": "A", "winner_src": "engine", "winner_confidence": 0.5},
        {"id": 2, "first_hit": 30.0, "last_hit": 32.0, "hits": 2, "winner": "B", "winner_src": "engine", "winner_confidence": 0.4},
    ])
    before = match.to_dict()
    confirmed = api.reinfer(match, [api.Correction(kind="point_winner", point=1, value="A", source="confirm")])
    flipped = api.reinfer(confirmed, [{"item_id": "pw-1", "value": "B"}])
    watched = api.reinfer(flipped, [{"item_id": "pw-1", "value": "A", "source": "watch"}, {"item_id": "bc-2", "value": "none"}])

    assert match.to_dict() == before
    assert confirmed.points[0]["winner"] == "A"
    assert confirmed.points[0]["winner_src"] == "user"
    assert confirmed.score_timeline[1]["before"]["pts"] == [1, 0]
    assert flipped.points[0]["model_value_at_lock"] == "A"
    assert flipped.score_timeline[1]["before"]["pts"] == [0, 1]
    assert flipped.score_timeline[1]["after"]["pts"] == [0, 2]
    assert flipped.points[1]["winner_confidence"] == 0.4
    assert watched.points[0] == flipped.points[0]
    assert watched.points[1]["bounce"] == "none"
    assert watched.score_timeline == flipped.score_timeline
    assert [item["id"] for item in watched.uncertain_queue if item["kind"] == "point_winner"] == ["pw-2"]


def test_decoder_respects_live_confirmation_and_skip_keeps_score_unknown(stub):
    evidence = PointEvidence(p_a=0.01)
    fmt = get_format("tennis", "advantage")
    assert decode([evidence], fmt).winners == ["B"]
    locked = api.reinfer(stub, [{"item_id": "pw-1", "value": "A"}])
    confirmed = evidence.with_winner_lock(locked.points[0])

    assert confirmed.confirmed == "A" and confirmed.p_a == evidence.p_a
    assert decode([confirmed], fmt).winners == ["A"]
    assert evidence.confirmed is None

    skipped = api.reinfer(locked, [{"item_id": "pw-1", "value": "skip"}])
    assert skipped.points[0]["winner"] is None
    assert skipped.score_timeline[0]["before"] == skipped.score_timeline[0]["after"]
    assert skipped.score_timeline[0]["note"] == "winner_unknown"
    assert all(row["after"]["pts"] == [0, 0] for row in skipped.score_timeline)
    assert all(not row["verified"] for row in skipped.score_timeline)
    resolved = api.reinfer(skipped, [{"item_id": "pw-1", "value": "A"}])
    assert resolved.score_timeline == locked.score_timeline
    assert "pw-1" not in {item["id"] for item in skipped.uncertain_queue}
    assert evidence.with_winner_lock(skipped.points[0]).confirmed is None
    assert confirmed.with_winner_lock(skipped.points[0]).confirmed is None


def test_reinfer_by_kind_and_point_and_dict_input(stub):
    m2 = api.reinfer(stub.to_dict(), [{"kind": "bounce", "point": 2, "value": {"x": 0.4, "y": 0.9}},
                                      {"kind": "cut_off", "point": 3, "value": True}])
    assert next(p for p in m2.points if p["id"] == 2)["bounce"] == {"x": 0.4, "y": 0.9}
    assert 3 not in {c["point"] for c in m2.clips}


@pytest.mark.parametrize("bad", [
    {"item_id": "pw-1", "value": "C"},
    {"item_id": "zz-1", "value": "A"},
    {"kind": "point_winner", "point": 999, "value": "A"},
    {"kind": "point_winner", "point": 1, "value": "A", "face_embedding": [0.1]},
    {"kind": "point_winner", "point": 1, "value": "A", "player_name": "x"},
    {"kind": "point_winner", "point": 1},
    {"kind": "point_winner", "point": 1, "value": "A", "source": "server"},
    api.Correction(kind="point_winner", point=1, value="A", source="model"),
])
def test_reinfer_rejects_bad_corrections_atomically(stub, bad):
    before = stub.to_dict()
    with pytest.raises(api.InvalidCorrection):
        api.reinfer(stub, [{"kind": "point_winner", "point": 1, "value": "B"}, bad])
    assert stub.to_dict() == before


def test_render_stub_returns_plan_only_and_overlay_toggle(stub):
    on = api.render(stub, "vamos_clean_v1", {"score_overlay": True, "long_shot_mode": "receiver"})
    off = api.render(stub, "vamos_clean_v1", {"score_overlay": False})
    assert on["rendered"] is False and "encode" in on["stubbed"] and on["plan"]["long_shot_mode"] == "receiver"
    assert off["plan"]["bugs"] == [] and off["plan"]["captions"] == [] and off["plan"]["score_overlay"] is False
    with pytest.raises(ValueError):
        api.render(stub, "vamos_clean_v1", {"long_shot_mode": "drone"})


def test_auto_falls_back_to_stub_with_reason(tmp_path):
    m = api.analyze(str(tmp_path / "missing.mp4"), {"engine": "auto"})
    assert m.meta["engine"] == "stub" and m.meta["fallback_reason"] == "video not found"
    with pytest.raises(ValueError):
        api.analyze(None, {"engine": "cloud"})


def test_real_engine_on_synthetic_clip(clips, tmp_path):
    m = api.analyze(clips["match_sim"]["mp4"], {"engine": "real", "work": str(tmp_path / "w"), "mode": "rallies"})
    assert m.meta["engine"] == "real" and m.meta["stubbed"] == ["players"]
    assert m.points and len(m.score_timeline) == len(m.points)
    json.dumps(m.to_dict())
    if m.uncertain_queue:
        it = m.uncertain_queue[0]
        val = {"point_winner": "A", "bounce": "none", "player_id": {"near": "A"}}[it["kind"]]
        m2 = api.reinfer(m, [{"item_id": it["id"], "value": val}])
        assert it["id"] not in {x["id"] for x in m2.uncertain_queue}


def test_reinfer_uses_current_decoder_order_and_preserves_non_winner_slots():
    def point(id_, confidence, source="engine", **kwargs):
        return dict(id=id_, winner="A", winner_src=source, winner_confidence=confidence,
                    first_hit=float(id_), last_hit=float(id_) + 0.5, hits=2, **kwargs)

    match = api.MatchResult(points=[
        point(10, 0.30),
        point(20, 0.90),
        point(30, 0.15, "user", bounce_confidence=0.50),
        point(40, 0.99),
    ])
    fmt = get_format("tennis", "advantage")
    decoded = decode([PointEvidence(p_a=0.56), PointEvidence(confirmed="A"), PointEvidence(p_a=0.95)], fmt)
    ids = [20, 40, 10]
    assert decoded.confirmed_indices == (1,)
    assert decoded.ask_order(exclude=(i for i in decoded.confirmed_indices)) == [0, 2]
    baseline = api.reinfer(match, [])
    ranked = api.reinfer(match, [], decoded=decoded, decoded_point_ids=ids)
    assert [x["id"] for x in baseline.uncertain_queue] == ["pw-10", "bc-30", "pw-20", "pw-40"]
    assert [x["id"] for x in ranked.uncertain_queue] == ["pw-20", "bc-30", "pw-10"]
    assert ranked.score_timeline == baseline.score_timeline
    assert ranked.points == baseline.points
    assert json.dumps(ranked.to_dict())

    locked = api.reinfer(ranked, [{"item_id": "pw-20", "value": "B"}], decoded=decoded, decoded_point_ids=ids)
    assert "pw-20" not in {item["id"] for item in locked.uncertain_queue}
    assert locked.points[1]["winner_src"] == "user"


def test_reinfer_rejects_unaligned_instead_of_applying_ranks_to_the_wrong_points(stub):
    decoded = decode([PointEvidence(p_a=0.8), PointEvidence(p_a=0.55)], get_format("tennis", "advantage"))
    real_id = stub.points[0]["id"]
    inputs = (None, [real_id], [real_id, real_id], [real_id, "absent"])
    for ids in inputs:
        with pytest.raises(ValueError, match="decoder result|distinct point ID|current match"):
            api.reinfer(stub, [], decoded=decoded, decoded_point_ids=ids)
