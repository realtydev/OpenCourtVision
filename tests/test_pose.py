import json

import numpy as np
import pytest

from opencourtvision.pose import compare as C
from opencourtvision.pose import metrics as M
from opencourtvision.pose import strokes as S
from opencourtvision.pose import syllables as SY
from opencourtvision.pose import synthetic as syn
from opencourtvision.pose.analyze import analyze
from opencourtvision.pose.court import Court, homography
from opencourtvision.pose.estimate import PoseEstimator, extract, load_keypoints, pick_player, save_keypoints
from opencourtvision.pose.skeleton import COCO17, JOINTS, J, from_layout, interpolate_gaps


def _rally(**kw):
    return syn.rally([dict(t=1.5, kind="serve", lean=kw.get("lean", 25)), dict(t=4.0, kind="forehand", stance=kw.get("stance", 50),
                      contact=kw.get("contact", 55), finish=kw.get("finish", -15)), dict(t=6.5, kind="backhand", stance=20)],
                     noise_px=kw.get("noise", 0.0), seed=kw.get("seed", 0))


def test_homography_roundtrip_and_scale():
    court = Court(syn.synthetic_court())
    p = syn.court_to_px(300, 700)
    assert np.allclose(court.to_court(p), [3.0, 7.0], atol=1e-6)
    assert np.isclose(court.cm_per_px(p[None])[0], 1 / syn.S, rtol=1e-6)
    H = homography([(0, 0), (1, 0), (1, 1), (0, 1)], [(0, 0), (2, 0), (2, 2), (0, 2)])
    assert np.allclose(H @ [1, 1, 1] / (H @ [1, 1, 1])[2], [2, 2, 1])
    with pytest.raises(ValueError):
        Court.parse("1,2,3")


def test_layout_mapping_and_gap_fill():
    coco = np.random.default_rng(0).random((5, 17, 2)); conf = np.ones((5, 17)); conf[2, 9] = 0.1
    kp, c = from_layout(coco, conf, "coco17")
    assert kp.shape == (5, len(JOINTS), 2) and np.isnan(kp[:, JOINTS.index("l_heel")]).all()
    assert np.allclose(kp[0, JOINTS.index("l_wrist")], coco[0, COCO17["l_wrist"]]) and np.isnan(kp[2, JOINTS.index("l_wrist")]).all()
    filled = interpolate_gaps(kp, 2)
    assert np.isfinite(filled[2, JOINTS.index("l_wrist")]).all()


def test_gap_fill_preserves_edge_runs_long_runs_and_original_input():
    values = np.asfortranarray([
        [np.nan, 10], [2, np.nan], [np.nan, 14], [np.nan, np.nan],
        [8, np.nan], [np.nan, np.nan], [np.nan, 22], [np.nan, np.nan],
        [16, 26], [np.nan, np.nan],
    ])
    original = values.copy()
    filled = interpolate_gaps(values, 2)
    np.testing.assert_array_equal(filled, [
        [np.nan, 10], [2, 12], [4, 14], [6, np.nan],
        [8, np.nan], [np.nan, np.nan], [np.nan, 22], [np.nan, 24],
        [16, 26], [np.nan, np.nan],
    ])
    np.testing.assert_array_equal(values, original)


def test_gap_fill_accepts_an_empty_pose_track():
    empty = np.empty((0, len(JOINTS), 2), dtype=np.float32)
    result = interpolate_gaps(empty)
    assert result.shape == empty.shape
    assert result.dtype == np.float64


def test_stroke_classification_with_audio_hits():
    r = _rally(noise=1.0)
    st = S.strokes(r["kp"], r["fps"], r["hits"] + [8.5])           # 8.5 s: a hit with no swing (the other player)
    assert [s["kind"] for s in st] == r["kinds"]
    assert all(s["confidence"] >= 0.6 for s in st)


@pytest.mark.parametrize("hand", ["right", "left"])
def test_stroke_side_is_invariant_to_translation_scale_and_reflection(hand):
    r = syn.rally([dict(t=2.0, kind="forehand"), dict(t=4.5, kind="backhand")], hand=hand)
    kp = r["kp"]
    reflected = kp * [-1, 1] + [1000, 0]  # a far-end proxy with anatomical joint IDs unchanged
    base = S.strokes(kp, r["fps"], r["hits"], hand)
    assert [s["kind"] for s in base] == ["forehand", "backhand"]
    for transformed in (kp + [2000, -600], kp * 0.38 + [2000, -600], reflected):
        assert S.strokes(transformed, r["fps"], r["hits"], hand) == base


@pytest.mark.filterwarnings("error::RuntimeWarning")
@pytest.mark.parametrize("geometry", ["missing", "zero", "nonfinite"])
def test_degenerate_torso_does_not_supply_contact_evidence(geometry):
    r = _rally()
    kp = r["kp"]
    shoulders = [J["l_shoulder"], J["r_shoulder"]]
    if geometry == "missing":
        kp[:, shoulders] = np.nan
    elif geometry == "zero":
        kp[:, shoulders] = kp[:, [J["l_hip"], J["r_hip"]]]
    else:
        kp[:, J["l_shoulder"]] = -np.inf
        kp[:, J["r_shoulder"]] = np.inf
    assert np.isnan(S.body_scale(kp))
    assert np.isnan(S.wrist_speed(kp, r["fps"])).all()
    assert S.strokes(kp, r["fps"], r["hits"]) == []
    assert S.classify(kp, r["fps"], r["hits"][1])[:2] == ("unknown", 0.0)


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_wrist_speed_recovers_after_a_missing_run_and_excludes_invalid_frames():
    r = _rally()
    kp, fps = r["kp"], r["fps"]
    wrist = J["r_wrist"]
    kp[65:80, wrist] = np.nan
    contact = round(r["hits"][1] * fps)
    kp[contact, wrist] = np.inf

    speed = S.wrist_speed(kp, fps)
    assert np.isnan(speed[65:80]).all()
    assert np.isnan(speed[contact])
    assert [s["kind"] for s in S.strokes(kp, fps, r["hits"])] == ["serve", "unknown", "backhand"]


@pytest.mark.filterwarnings("error::RuntimeWarning")
@pytest.mark.parametrize("span_px", [0.0, 1.0, np.nan])
def test_missing_or_foreshortened_shoulders_only_preclude_the_lateral_cue(span_px):
    r = _rally()
    kp, fps = r["kp"], r["fps"]
    for t in r["hits"][:2]:
        q = kp[round(t * fps)]
        q[J["r_shoulder"]] = q[J["l_shoulder"]] + [span_px, 0.0]

    assert S.classify(kp, fps, r["hits"][0])[0] == "serve"
    assert S.classify(kp, fps, r["hits"][1])[:2] == ("unknown", 0.0)
    assert S.classify(kp, fps, r["hits"][2])[0] == "backhand"


def test_missing_head_preserves_lateral_evidence_below_shoulders():
    r = _rally()
    kp, fps = r["kp"], r["fps"]
    for t in r["hits"][:2]:
        kp[round(t * fps), J["head"]] = np.nan
    assert S.classify(kp, fps, r["hits"][0])[:2] == ("unknown", 0.0)
    assert S.classify(kp, fps, r["hits"][1])[0] == "forehand"


@pytest.mark.parametrize("joint", ["l_shoulder", "l_hip"])
def test_missing_contact_geometry_leaves_the_analyzed_label_unverified(joint):
    r = _rally()
    kp, fps = r["kp"], r["fps"]
    kp[round(r["hits"][1] * fps), J[joint]] = np.nan
    result = analyze(kp, fps, r["hits"], Court(r["court"]), do_syllables=False)
    assert [s["kind"] for s in result["strokes"]] == ["serve", "unknown", "backhand"]
    assert [event["verified"] for event in result["events"]] == [True, False, True]
    assert "side" not in result["events"][1]["label"]


def test_metrics_recover_synthetic_parameters():
    r = _rally(stance=50, contact=60, finish=5, lean=30)
    court = Court(r["court"])
    st = {s["kind"]: M.stroke_metrics(r["kp"], r["fps"], s, court) for s in S.strokes(r["kp"], r["fps"], r["hits"])}
    fh = st["forehand"]
    assert abs(fh["stance_deg"] - 50) < 1 and abs(fh["contact_cm"] - 60) < 2 and abs(fh["finish_cm"] - 5) < 2
    assert abs(st["serve"]["lean_cm"] - 30) < 2 and fh["lean_cm"] is None
    fw = M.footwork(r["kp"], r["fps"], court)
    assert fw["distance_m"] > 1 and fw["coverage_m2"] >= 0
    # without a court, the torso-length fallback lands in the right ballpark
    fh2 = M.stroke_metrics(r["kp"], r["fps"], dict(t=4.0, kind="forehand"), None)
    assert 40 < fh2["contact_cm"] < 80


def test_compare_detects_era_change_and_ignores_noise():
    rng = np.random.default_rng(1); rows = []
    for g, mu in (("early", 54.0), ("late", 62.0)):
        for s in range(6):
            for _ in range(15):
                rows.append(dict(group=g, session=f"{g}{s}", contact_cm=rng.normal(mu, 6), finish_cm=rng.normal(0, 8), zoom=rng.random()))
    res = {r["metric"]: r for r in C.compare(rows, ["contact_cm", "finish_cm"], covariates=["zoom"])}
    assert res["contact_cm"]["changed"] and res["contact_cm"]["stars"]
    assert not res["finish_cm"]["changed"]
    assert np.allclose(C.holm([0.01, 0.04, 0.03]), [0.03, 0.06, 0.06])


def test_residualize_removes_covariate():
    x = np.linspace(0, 1, 50); y = 3 * x + 10
    assert np.std(C.residualize(y, x)) < 1e-9


def test_syllables_find_movement_types():
    kp, truth, names = syn.movement_sequence(seed=0)
    r = SY.fit(kp, 30.0, k=10)
    assert SY.purity(r["labels"], truth) >= 0.7
    inst = r["instances"]
    assert len(inst) >= len(names) and all(0 <= d["x"] <= 1 and 0 <= d["y"] <= 1 for d in inst)
    assert abs(sum(d["dur"] for d in inst) - len(kp) / 30) < 0.1


class _FakeEstimator(PoseEstimator):
    """Mock backend: returns the synthetic player plus a decoy higher up the image (the far player)."""
    def __init__(self, kp): self.kp, self.i = kp, 0
    def __call__(self, frame):
        p = self.kp[self.i]; self.i += 1; decoy = p.copy(); decoy[..., 1] -= 600
        return [(decoy, np.ones(17)), (p, np.ones(17))]


def test_extract_with_mock_backend_tracks_near_player(tmp_path):
    r = _rally()
    frames = (np.zeros((4, 4, 3), np.uint8) for _ in range(len(r["kp"])))
    kp, conf, fps = extract(frames, _FakeEstimator(r["kp"]), 30.0)
    assert np.allclose(kp, r["kp"]) and fps == 30.0
    f = tmp_path / "kp.npz"; save_keypoints(f, kp, conf, fps, (1000, 1400))
    d = load_keypoints(f); assert d["kp"].shape == kp.shape and d["size"] == (1000, 1400)
    assert pick_player([], None) is None


@pytest.mark.parametrize(
    ("crop", "message"),
    [((3, 0, 3, 4), "increasing pixel bounds"), ((0, 0, 5, 4), "exceeds the decoded frame size")],
)
def test_extract_rejects_invalid_crop_before_inference(crop, message):
    def estimate(_):
        pytest.fail("invalid crop reached the estimator")

    with pytest.raises(ValueError, match=message):
        extract([np.zeros((4, 4, 3), np.uint8)], estimate, 30, crop=crop)


def test_analyze_events_verified_only_with_audio(tmp_path):
    r = _rally()
    res = analyze(r["kp"], r["fps"], r["hits"], Court(r["court"]), do_syllables=False)
    assert len(res["events"]) == 3 and all(e["verified"] for e in res["events"])
    assert res["events"][0]["label"]["shot_type"] == "serve" and res["events"][1]["label"]["position"].startswith("near")
    res2 = analyze(r["kp"], r["fps"], None, None, do_syllables=False)        # pose-only: one source -> unverified
    assert res2["events"] and not any(e["verified"] for e in res2["events"])
    json.dumps(res, default=float)


def test_pose_story_movement_uses_calibrated_ankles_and_hides_missing_contact_frames():
    from opencourtvision.pose.skeleton import J

    r = syn.rally([dict(t=2.0, kind="forehand")])
    kp, fps = r["kp"], r["fps"]
    court = Court([(0, 0), (1097, 0), (1097, 2377), (0, 2377)])
    times = np.arange(len(kp)) / fps
    x = 500 + 240 * np.clip((times - 1.4) / 0.6, 0, 1)
    ankles = [J["l_ankle"], J["r_ankle"]]
    kp[:, ankles, 0] = x[:, None]
    kp[:, ankles, 1] = 500
    confidence = np.ones(kp.shape[:2])

    result = analyze(kp, fps, r["hits"], court, do_syllables=False, movement_confidence=confidence)
    assert result["events"][0]["verified"]
    assert result["events"][0]["attrs"]["precontact_displacement_m"] == pytest.approx(2.4, abs=0.02)

    confidence[round(1.65 * fps), ankles[0]] = 0.2
    result = analyze(kp, fps, r["hits"], court, do_syllables=False, movement_confidence=confidence)
    assert result["events"][0]["verified"]
    assert "attrs" not in result["events"][0]


def test_precontact_displacement_withholds_tracking_jumps():
    trajectory = np.zeros((30, 2))
    trajectory[15:, 0] = 3
    assert M.precontact_displacement(trajectory, 30, 0.8) is None
