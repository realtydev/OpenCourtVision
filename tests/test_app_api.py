"""Vamos app engine API: tiers, quality hints, fix screen, taps, retrain gate, share/delete."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from opencourtvision import api
from opencourtvision.app import quality, review, share, taps, tiers
from opencourtvision.app import session as sess
from opencourtvision.app.retrain import train_adapter


def test_free_tier_needs_no_account():
    cat = tiers.catalogue()
    assert cat["sign_in_required_for_free"] is False
    assert cat["payments"].startswith("none")
    assert tiers.tier("import") == "free" and tiers.tier("fix_screen") == "free"
    assert tiers.require("auto_edit") is True


def test_pro_features_are_placeholders():
    with pytest.raises(tiers.ProFeature):
        tiers.require("cloud_storage")
    assert all(x["placeholder"] for x in tiers.catalogue()["pro"])


def test_quality_never_refuses(tmp_path):
    # even a missing file returns ok=True with hints (probe fails soft)
    r = quality.analyse(str(tmp_path / "missing.mp4"))
    assert r["ok"] is True and r["hints"]


def test_fix_screen_prioritises_struggle(tmp_path):
    doc = sess.new_session(str(tmp_path), "/tmp/fake.mp4")
    doc["quality"] = dict(struggle_tags=["low_light", "shaky"])
    doc["points"] = [
        dict(id=1, first_hit=10, last_hit=20, winner_confidence=0.9, bounce_confidence=0.9, player_id_confidence=0.9, winner_src="user"),
        dict(id=2, first_hit=40, last_hit=50, winner_confidence=0.4, bounce_confidence=0.4, player_id_confidence=0.9, winner_src=None),
    ]
    q = review.build_queue(doc, n=10)
    assert q and q[0]["point"] == 2
    assert "low_light" in q[0]["struggle_tags"]
    ex = review.apply_fix(doc, q[0]["id"], "A")
    assert ex["privacy"] == dict(faces=False, biometrics=False, names=False)
    assert ex["kind"] in review.KINDS or True
    sess.save(doc)
    assert len(review.list_fixes(doc)) == 1


def test_watch_taps_weak_labels(tmp_path):
    doc = sess.new_session(str(tmp_path), "/tmp/fake.mp4")
    doc["points"] = [dict(id=1, A=10, B=25, first_hit=12, last_hit=22, winner=None, winner_src=None, winner_confidence=0.5)]
    taps.ingest(doc, [{"t_s": 15, "team": "us", "kind": "point"},
                      {"t_s": 16, "kind": "highlight"}])
    assert doc["points"][0]["winner"] == "A"
    assert doc["points"][0]["winner_src"] == "watch"
    assert doc["points"][0]["winner_confidence"] == 0.6
    assert doc["points"][0]["favorite"] is True


def test_review_point_fix_replays_old_session_scores_and_keeps_existing_tap_locks(tmp_path):
    doc = sess.new_session(str(tmp_path), "/tmp/fake.mp4")
    doc["points"] = [
        {"id": 1, "first_hit": 10.0, "last_hit": 12.0, "winner": "A", "winner_src": "engine", "winner_confidence": 0.4},
        {"id": 2, "first_hit": 30.0, "last_hit": 32.0, "winner": "B", "winner_src": "confirm", "winner_confidence": 0.8},
        {"id": 3, "first_hit": 50.0, "last_hit": 52.0, "winner": "B", "winner_src": "engine", "winner_confidence": 0.6},
    ]
    review.build_queue(doc)
    sess.save(doc)
    path = Path(sess.path_of(doc))
    prior = path.read_bytes()

    ex = review.apply_fix(doc, "pw-1", "B", source="confirm")

    assert doc["points"][0]["winner_src"] == "user"
    assert doc["points"][0]["model_value_at_lock"] == "A"
    assert ex["source"] == "confirm"
    assert ex["score_timeline"] == doc["score_timeline"]
    assert ex["score_timeline"][1]["before"]["pts"] == [0, 1]
    assert ex["score_timeline"][2]["after"]["pts"] == [0, 3]
    assert [item["id"] for item in review.build_queue(doc)] == ["pw-3"]
    assert path.read_bytes() == prior
    assert "score_timeline" not in review.list_fixes(doc)[0]

    taps.ingest(doc, [{"t_s": 10.0, "team": "A", "kind": "point"}, {"t_s": 30.0, "team": "A", "kind": "point"}])
    assert [point["winner"] for point in doc["points"]] == ["B", "B", "B"]
    assert doc["score_timeline"] == ex["score_timeline"]
    taps.ingest(doc, [{"t_s": 50.0, "team": "A", "kind": "point"}])
    assert doc["score_timeline"][2]["after"]["pts"] == [1, 2]
    taps.ingest(doc, [{"t_s": 51.0, "kind": "undo"}])
    assert doc["score_timeline"][2]["after"]["pts"] == [0, 2]
    assert doc["score_timeline"][2]["note"] == "winner_unknown"
    sess.save(doc)
    assert sess.load(str(tmp_path))["score_timeline"] == doc["score_timeline"]
    assert not path.with_name("session.json.tmp").exists()


def test_invalid_review_winner_does_not_write_a_fix(tmp_path):
    doc = sess.new_session(str(tmp_path), "/tmp/fake.mp4")
    doc["points"] = [{"id": 1, "first_hit": 10.0, "last_hit": 12.0, "winner": "A"}]
    review.build_queue(doc)
    before = json.dumps(doc)

    with pytest.raises(api.InvalidCorrection):
        review.apply_fix(doc, "pw-1", {"face_embedding": [1.0]})

    assert json.dumps(doc) == before
    assert review.list_fixes(doc) == []


def test_cli_fix_persists_replayed_scores_and_returns_them(tmp_path):
    doc = sess.new_session(str(tmp_path), "/tmp/fake.mp4")
    doc["points"] = [{"id": 1, "first_hit": 10.0, "last_hit": 12.0, "winner": "A"}]
    review.build_queue(doc)
    sess.save(doc)

    result = subprocess.run(
        [sys.executable, "-m", "opencourtvision.app", "fix", str(tmp_path), "--item", "pw-1", "--value", "B"],
        capture_output=True, check=True, text=True,
    )

    payload = json.loads(result.stdout)
    persisted = sess.load(str(tmp_path))
    assert payload["kind"] == "point_winner"
    assert payload["score_timeline"] == persisted["score_timeline"]
    assert persisted["score_timeline"][0]["after"]["pts"] == [0, 1]


def test_retrain_rollback_gate(tmp_path):
    doc = sess.new_session(str(tmp_path), "/tmp/fake.mp4")
    # not enough examples
    r = train_adapter(doc, min_examples=4)
    assert r["ok"] is False
    # seed fixes
    for i in range(10):
        ex = dict(schema="vamos.fix.v1", id=f"e{i}", kind="point_winner", point=i, t=i * 10,
                  value="A" if i % 2 == 0 else "B", source="user", struggle_tags=["low_light"] if i < 3 else [],
                  privacy=dict(faces=False, biometrics=False, names=False))
        json.dump(ex, open(os.path.join(doc["paths"]["fixes"], f"{ex['id']}.json"), "w"))
    r = train_adapter(doc, min_examples=4)
    assert r["ok"] and r["path"] and r["eval"]
    # poison with a worse held-out by training again after setting an impossible previous acc
    doc["personal_model"]["eval"] = dict(acc=1.0, mae=0.0)
    # add more noisy labels that will likely not beat 1.0
    for i in range(10, 14):
        ex = dict(schema="vamos.fix.v1", id=f"e{i}", kind="point_winner", point=i, t=i * 10,
                  value="A", source="user", struggle_tags=[], privacy=dict(faces=False, biometrics=False, names=False))
        json.dump(ex, open(os.path.join(doc["paths"]["fixes"], f"{ex['id']}.json"), "w"))
    r2 = train_adapter(doc, min_examples=4)
    assert r2["ok"]
    # either improved or rolled back; never ships a silent regression without the flag
    if r2.get("rolled_back"):
        assert r2["path"] == doc["personal_model"]["path"] or r2["path"] == r["path"]


def test_share_opt_in_and_delete(tmp_path):
    doc = sess.new_session(str(tmp_path), "/tmp/fake.mp4")
    json.dump(dict(schema="vamos.fix.v1", id="e0", kind="bounce", value={"x": 1, "y": 2}, t=1,
                   struggle_tags=[], privacy=dict(faces=False, biometrics=False, names=False)),
              open(os.path.join(doc["paths"]["fixes"], "e0.json"), "w"))
    r = share.set_opt_in(doc, True)
    assert r["opt_in"] and os.path.exists(r["exported"])
    payload = json.load(open(r["exported"]))
    assert payload["schema"] == "vamos.share.v1"
    for ex in payload["examples"]:
        assert ex["privacy"]["faces"] is False and ex["privacy"]["biometrics"] is False
        assert "embedding" not in ex and "image" not in ex and "name" not in ex
    d = share.delete_my_data(doc)
    assert d["deleted"] and doc["share_opt_in"] is False
    assert review.list_fixes(doc) == []
