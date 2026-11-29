"""Opt-in hand inference and grip/switch cues on synthetic player tracks."""

import json

import numpy as np
import pytest

from opencourtvision.cli import pose as pose_cli
from opencourtvision.events import Event, caption
from opencourtvision.pose import strokes as S
from opencourtvision.pose import synthetic as syn
from opencourtvision.pose.analyze import analyze
from opencourtvision.pose.estimate import save_keypoints
from opencourtvision.pose.skeleton import J
from opencourtvision.stages import StageCache

PLAN = [
    dict(t=2.0, kind="serve"),
    dict(t=4.5, kind="serve"),
    dict(t=7.0, kind="backhand", contact=70),
    dict(t=9.5, kind="backhand", contact=70),
    dict(t=12.0, kind="forehand"),
]


def _wrist_pair(hand):
    return (J["r_wrist"], J["l_wrist"]) if hand == "right" else (J["l_wrist"], J["r_wrist"])


def _coordinate_other_wrist(scene, hand, index, separation):
    kp, fps = scene["kp"], scene["fps"]
    wrist, other = _wrist_pair(hand)
    frame = round(scene["hits"][index] * fps)
    around = np.arange(frame - 7, frame + 8)
    side = 1 if hand == "right" else -1
    kp[around, other] = kp[around, wrist] + np.c_[side * (separation + 12 * (around - frame)), np.zeros(len(around))]
    return frame


def _analyze(scene, hand="right", **kwargs):
    return analyze(scene["kp"], scene["fps"], scene["hits"], hand=hand, do_syllables=False, **kwargs)


@pytest.mark.parametrize("hand", ["left", "right"])
def test_auto_prefers_serve_cues_and_never_votes_on_the_faster_wrist_of_a_two_hander(hand):
    scene = syn.rally(PLAN, hand=hand)
    other_hand = "right" if hand == "left" else "left"
    other = syn.rally(PLAN, hand=other_hand)
    switch_frame = round(scene["hits"][-1] * scene["fps"])
    scene["kp"][switch_frame - 20:switch_frame + 20] = other["kp"][switch_frame - 20:switch_frame + 20]
    both = _coordinate_other_wrist(scene, hand, 2, 3)
    active = S.wrist_speed(scene["kp"], scene["fps"], hand)
    opposite = S.wrist_speed(scene["kp"], scene["fps"], other_hand)
    assert max(opposite[both - 7:both + 8]) > 1.35 * max(active[both - 7:both + 8])

    result = _analyze(scene, "auto")
    assert result["hand"] == hand
    assert result["handedness"] == dict(hand=hand, source="inferred", confidence=1.0,
                                        votes={hand: 3, other_hand: 1}, serve_like_votes={hand: 2, other_hand: 0})
    two, one, switched = result["strokes"][2:]
    assert (two["kind"], two["backhand_style"], two["switch_hand"]) == ("backhand", "two_handed", False)
    assert (one["kind"], one["backhand_style"], one["switch_hand"]) == ("backhand", "one_handed", False)
    assert switched["kind"] == "unknown" and switched["switch_hand"] and switched["hitting_hand"] == other_hand
    assert switched["confidence"] == 0 and switched["contact_cm"] is None
    assert not result["events"][-1]["verified"]


def test_repeated_serve_cues_take_precedence_over_more_ordinary_votes():
    scene = syn.rally(PLAN)
    other = syn.rally(PLAN, hand="left")
    first_ground = round(6.15 * scene["fps"])
    scene["kp"][first_ground:] = other["kp"][first_ground:]
    result = _analyze(scene, "auto")

    assert result["hand"] == "right"
    assert result["handedness"]["votes"] == {"right": 2, "left": 3}
    assert result["handedness"]["serve_like_votes"] == {"right": 2, "left": 0}
    assert all(stroke["switch_hand"] for stroke in result["strokes"][2:])


def test_match_settings_select_player_and_take_precedence_over_auto():
    hands = {"near": "right", "far": "left"}
    near = _analyze(syn.rally(PLAN, hand="right"), "auto", match_hands=hands)
    far = _analyze(syn.rally(PLAN, hand="left"), "right", player="far", match_hands=hands)
    assert near["handedness"] == dict(hand="right", source="match", confidence=1.0)
    assert far["handedness"] == dict(hand="left", source="match", confidence=1.0)
    assert all(event["player"] == "far" and event["label"]["hand"] == "left" for event in far["events"])
    assert all(event["verified"] for event in far["events"])
    fallback = _analyze(syn.rally(PLAN, hand="left"), "auto", player="far", match_hands={"near": "right"})
    assert fallback["hand"] == "left" and fallback["handedness"]["source"] == "inferred"


def test_switch_only_contact_is_included_but_never_verified_even_at_zero_minimum():
    scene = syn.rally([dict(t=2.0, kind="forehand")], hand="left")
    assert not _analyze(scene)["strokes"]
    result = _analyze(scene, hand_diagnostics=True, min_confidence=0.0)
    assert result["handedness"] == dict(hand="right", source="selection", confidence=1.0)
    stroke, = result["strokes"]
    event, = result["events"]
    assert (stroke["kind"], stroke["hitting_hand"], stroke["switch_hand"]) == ("unknown", "left", True)
    assert "hand" not in event["label"] and "side" not in event["label"]
    assert not event["verified"] and caption(Event.from_dict(event)) is None


@pytest.mark.parametrize("case", ["occluded", "intermediate", "tied_speeds", "collapsed_torso"])
def test_unclear_pose_does_not_claim_a_backhand_grip(case):
    scene = syn.rally([dict(t=2.0, kind="backhand", contact=70)])
    kp, fps = scene["kp"], scene["fps"]
    frame = round(scene["hits"][0] * fps)
    if case == "occluded":
        kp[frame, J["l_wrist"]] = np.nan
    elif case == "intermediate":
        _coordinate_other_wrist(scene, "right", 0, 0.45 * S.body_scale(kp))
    elif case == "tied_speeds":
        kp[:, J["l_wrist"]] = kp[:, J["r_wrist"]] + [S.body_scale(kp), 0]
    else:
        kp[:, [J["l_shoulder"], J["r_shoulder"]]] = kp[:, [J["l_hip"], J["r_hip"]]]
    result = _analyze(scene, hand_diagnostics=True)
    if case == "collapsed_torso":
        assert result["strokes"] == []
        assert result["footwork"]["distance_m"] is None
    else:
        stroke, = result["strokes"]
        assert stroke["kind"] == "unknown" and stroke["backhand_style"] == "unknown"
        assert stroke["hitting_hand"] is None and stroke["switch_hand"] is None
    assert not any(event["verified"] for event in result["events"])
    json.dumps(result, allow_nan=False)


def test_auto_without_enough_votes_abstains_and_legacy_uses_only_one_wrist(monkeypatch):
    scene = syn.rally([dict(t=2.0, kind="serve")])
    speed = S._wrist_speed
    hands = []

    def counted(kp, fps, hand, scale):
        hands.append(hand)
        return speed(kp, fps, hand, scale)

    monkeypatch.setattr(S, "_wrist_speed", counted)
    legacy = _analyze(scene)
    assert hands == ["right"]
    assert set(legacy) == {"fps", "hand", "strokes", "events", "footwork"}
    assert set(legacy["strokes"][0]) == {"t", "kind", "confidence", "evidence", "stance_deg", "contact_cm", "finish_cm", "lean_cm"}
    assert legacy["events"][0]["verified"]

    hands.clear()
    result = _analyze(scene, "auto")
    assert hands == ["right", "left"]
    assert result["hand"] is None and result["handedness"]["source"] == "unknown" and result["handedness"]["confidence"] == 0
    assert result["strokes"][0]["kind"] == "unknown" and not result["events"][0]["verified"]

    hands.clear()
    unanchored = analyze(scene["kp"], scene["fps"], hand="auto", do_syllables=False)
    assert hands == [] and unanchored["hand"] is None and unanchored["strokes"] == []


def test_pose_cli_json_and_setting_file_cache_key(tmp_path, capsys):
    scene = syn.rally(PLAN, hand="left")
    kp_path, rally_path, settings_path, out = [tmp_path / filename for filename in ("kp.npz", "hits.json", "match_hands.json", "pose.json")]
    save_keypoints(kp_path, scene["kp"], scene["conf"], scene["fps"], (1000, 1400))
    rally_path.write_text(json.dumps(scene["hits"]))
    settings_path.write_text(json.dumps({"far": "left"}))
    work = tmp_path / "work"
    command = ["analyze", str(kp_path), "--rallies", str(rally_path), "--out", str(out), "--work", str(work), "--no-syllables"]

    def run(*options):
        pose_cli.main(command + list(options))
        return json.loads(capsys.readouterr().out), json.loads(out.read_text()), out.read_bytes()

    summary, baseline, baseline_bytes = run()
    assert "handedness" not in summary and "handedness" not in baseline
    legacy_params = dict(rallies=str(rally_path), court=None, hand="right", k=12, syllables=False)
    legacy_key = StageCache(work).key("pose", [str(kp_path), str(rally_path)], legacy_params)
    assert summary["cache"] == dict(key=legacy_key, hit=False)
    assert run("--hand", "right")[2] == baseline_bytes

    first, selected, _ = run("--player", "far", "--match-hands", str(settings_path), "--hand", "auto")
    assert selected["handedness"] == first["handedness"] == dict(hand="left", source="match", confidence=1.0)
    assert selected["events"][0]["player"] == "far"
    assert run("--player", "far", "--match-hands", str(settings_path), "--hand", "auto")[0]["cache"]["hit"]

    settings_path.write_text(json.dumps({"far": "right"}))
    second, selected, _ = run("--player", "far", "--match-hands", str(settings_path), "--hand", "auto")
    assert second["cache"]["key"] != first["cache"]["key"] and not second["cache"]["hit"]
    assert selected["handedness"]["hand"] == "right"
    assert not any(event["verified"] for event in selected["events"])

    summary, diagnosed, _ = run("--hand", "left", "--hand-diagnostics")
    assert summary["handedness"] == diagnosed["handedness"] == dict(hand="left", source="selection", confidence=1.0)
    assert summary["cache"]["key"] != legacy_key
