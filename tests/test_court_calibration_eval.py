"""Invented inputs for the private reference-match calibration benchmark."""

import json

import numpy as np
import pytest

from benchmarks.eval_court_calibration import Sample, evaluate, main, summarize
from opencourtvision.research.unconstrained import physics3d
from opencourtvision.research.unconstrained.court_calibration import COURT_LANDMARKS, CourtPose

IMAGE_SIZE = (320, 180)
LABEL = "far_centre_service"


def _camera():
    return physics3d.Camera.look_at([2.0, -15.0, 6.0], [5.485, 11.885, 0], 225.0, IMAGE_SIZE)


def _pose(camera, shift_px=0):
    K = camera.K.copy()
    K[0, 2] += shift_px
    return CourtPose(physics3d.Camera(K, camera.R, camera.t, IMAGE_SIZE), 0.0, 0.0)


def test_summarize_reports_common_and_separate_coverage_and_error(tmp_path):
    camera = _camera()
    uv = camera.project(COURT_LANDMARKS[LABEL])
    exact = _pose(camera)
    path = tmp_path / "unused.png"
    samples = [
        Sample(0.0, path, None, {LABEL: uv}, "steady", False),
        Sample(1.0, path, None, {LABEL: uv}, "moved", False),
        Sample(2.0, path, None, {LABEL: uv}, None, False),
        Sample(3.0, path, None, {}, "moved", True),
    ]
    looking_away = _pose(physics3d.Camera.look_at([2, -15, 6], [2, -30, 6], 225, IMAGE_SIZE))
    report = summarize(
        samples, [_pose(camera, 2), None, exact, exact], [_pose(camera, 1), _pose(camera, 5), looking_away, None],
    )
    overall = report["all"]
    assert overall["eligible_samples"] == overall["eligible_landmarks"] == 3
    assert overall["unobservable_samples"] == 1
    assert overall["without_paint"]["coverage"] == overall["with_paint"]["coverage"] == pytest.approx(2 / 3)
    assert overall["without_paint"]["p50_px"] == pytest.approx(1.0)
    assert overall["without_paint"]["p95_px"] == pytest.approx(1.9)
    assert overall["with_paint"]["p50_px"] == pytest.approx(3.0)
    assert overall["without_paint"]["poses_on_unobservable"] == 1
    assert overall["with_paint"]["poses_on_unobservable"] == 0
    assert overall["with_paint"]["unusable_poses"] == 1
    assert overall["common"]["covered_samples"] == overall["common"]["covered_landmarks"] == 1
    assert overall["common"]["without_paint"]["p95_px"] == pytest.approx(2.0)
    assert overall["common"]["with_paint"]["p95_px"] == pytest.approx(1.0)
    assert report["moved"]["without_paint"]["p50_px"] is None
    assert report["moved"]["common"]["covered_samples"] == 0
    assert report["steady"]["eligible_samples"] == 1


def _manifest():
    camera = _camera()
    labelled = {name: camera.project(xyz).tolist() for name, xyz in COURT_LANDMARKS.items() if "singles" not in name}
    held = labelled.pop(LABEL)
    return {
        "intrinsics": camera.K.tolist(),
        "image_size": list(IMAGE_SIZE),
        "motion_image_size": [80, 45],
        "samples": [
            {"t_s": 0, "gray": "court.png", "fit": labelled},
            {"t_s": 1, "gray": "court.png", "held_out": {LABEL: held}},
            {"t_s": 2, "gray": "court.png", "unobservable": True},
        ],
    }


def test_rejects_same_sample_fit_and_heldout_overlap_before_reading_frames(tmp_path):
    doc = _manifest()
    doc["samples"][1]["fit"] = doc["samples"][1]["held_out"]
    manifest = tmp_path / "view.json"
    manifest.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="sample 2 reuses fit landmarks"):
        evaluate(manifest)


def test_rejects_missing_motion_samples_before_reading_frames(tmp_path):
    doc = _manifest()
    doc["samples"][-1]["t_s"] = 10.0
    manifest = tmp_path / "view.json"
    manifest.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="regular frame cadence"):
        evaluate(manifest)


def test_cli_compares_the_production_timelines_and_outputs_only_aggregates(tmp_path, capsys):
    cv2 = pytest.importorskip("cv2")
    doc = _manifest()
    manifest = tmp_path / "view.json"
    doc["samples"][2]["gray"] = "blank.png"
    manifest.write_text(json.dumps(doc))
    # Low-contrast background texture supports motion tracking without paint.
    texture = np.random.default_rng(112).integers(60, 69, size=(45, 80), dtype=np.uint8)
    no_paint = texture.repeat(4, axis=0).repeat(4, axis=1)
    assert cv2.imwrite(str(tmp_path / "court.png"), no_paint)
    assert cv2.imwrite(str(tmp_path / "blank.png"), np.full_like(no_paint, 64))
    main([str(manifest)])
    output = capsys.readouterr().out
    report = json.loads(output)
    assert all(key not in output for key in ("view.json", "court.png", "blank.png", LABEL))
    assert report["image_size"] == list(IMAGE_SIZE)
    assert set(report["cohorts"]) == {"all"}
    overall = report["cohorts"]["all"]
    assert overall["eligible_samples"] == 1
    assert overall["without_paint"]["coverage"] == 1.0
    assert overall["without_paint"]["p95_px"] < 1e-6
    assert overall["ground_plane"]["far"]["without_paint"]["p95_cm"] < 1e-6
    assert overall["with_paint"]["coverage"] == 0.0
    assert overall["without_paint"]["poses_on_unobservable"] == 0
    assert overall["common"]["covered_samples"] == 0


def test_rejects_manifest_that_never_establishes_a_pose(tmp_path):
    cv2 = pytest.importorskip("cv2")
    doc = _manifest()
    sample = doc["samples"][0]
    label = "near_left_doubles_corner"
    sample["fit"] = {label: sample["fit"][label]}
    manifest = tmp_path / "view.json"
    manifest.write_text(json.dumps(doc))
    texture = np.random.default_rng(112).integers(60, 69, size=IMAGE_SIZE[::-1], dtype=np.uint8)
    assert cv2.imwrite(str(tmp_path / "court.png"), texture)
    with pytest.raises(ValueError, match="did not establish a support-backed pose"):
        evaluate(manifest)


def test_ground_plane_errors_use_centimetres_and_common_ground_landmarks(tmp_path):
    camera = _camera()
    near, far, elevated = "near_centre_service", LABEL, "net_left_doubles_support"
    path = tmp_path / "unused.png"

    def shifted_ground(label, metres):
        x, y, z = COURT_LANDMARKS[label]
        return camera.project((x, y + metres, z))

    samples = [
        Sample(0.0, path, {near: shifted_ground(near, 4)}, {
            far: shifted_ground(far, .22),
            elevated: camera.project(COURT_LANDMARKS[elevated]),
        }, "steady", False),
        Sample(1.0, path, None, {near: shifted_ground(near, .04)}, "moved", False),
        Sample(2.0, path, None, {elevated: camera.project(COURT_LANDMARKS[elevated])}, None, False),
    ]
    pose = _pose(camera)
    report = summarize(samples, [pose, pose, pose], [pose, None, pose])
    ground = report["all"]["ground_plane"]
    assert ground["all"]["eligible_landmarks"] == 2
    assert ground["all"]["without_paint"]["covered_landmarks"] == 2
    assert ground["all"]["without_paint"]["p50_cm"] == pytest.approx(13)
    assert ground["all"]["with_paint"]["coverage"] == .5
    assert ground["all"]["common"]["covered_landmarks"] == 1
    assert ground["all"]["common"]["without_paint"]["p95_cm"] == pytest.approx(22)
    assert ground["near"]["without_paint"]["p95_cm"] == pytest.approx(4)
    assert ground["far"]["without_paint"]["p95_cm"] == pytest.approx(22)
    assert ground["near"]["common"]["with_paint"]["p95_cm"] is None
    assert report["moved"]["ground_plane"]["far"]["without_paint"]["coverage"] is None
    assert report["all"]["eligible_landmarks"] == 4


def test_ground_plane_withholds_horizontal_and_upward_rays_only(tmp_path):
    camera = physics3d.Camera.look_at([5.485, -12, 6], [5.485, 12, 6], 220, IMAGE_SIZE)
    pose = _pose(camera)
    near = "near_centre_service"
    path = tmp_path / "unused.png"
    horizon_x, horizon_y = camera.K[:2, 2]
    samples = [
        Sample(0.0, path, None, {near: [horizon_x, horizon_y], LABEL: camera.project(COURT_LANDMARKS[LABEL])},
               None, False),
        Sample(1.0, path, None, {near: [horizon_x, horizon_y - 1]}, None, False),
    ]

    summary = summarize(samples, [pose, pose], [pose, pose])["all"]
    assert summary["without_paint"]["covered_landmarks"] == 3
    assert summary["ground_plane"]["near"]["without_paint"]["covered_landmarks"] == 0
    assert summary["ground_plane"]["near"]["without_paint"]["p95_cm"] is None
    assert summary["ground_plane"]["all"]["common"]["covered_landmarks"] == 1
    assert summary["ground_plane"]["far"]["without_paint"]["p95_cm"] == pytest.approx(0, abs=1e-10)
