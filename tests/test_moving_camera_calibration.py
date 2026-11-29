"""Calibration fixtures projected from synthetic pinhole cameras."""

import numpy as np
import pytest

from opencourtvision.research.unconstrained import court_calibration as calibration
from opencourtvision.research.unconstrained import physics3d
from opencourtvision.robust import camera_motion

cv2 = pytest.importorskip("cv2")

IMAGE_SIZE = (1280, 720)
COURT_CENTRE = np.array([5.485, 11.885, 0.0])
HELD_OUT = np.array([[2.0, 5.0, 0.0], [7.5, 19.0, 0.0], [8.0, 8.0, 3.0], [4.0, 13.0, 1.6]])
Camera = physics3d.Camera


@pytest.fixture
def cameras():
    centre = [2.0, -15.0, 6.0]
    fixed = Camera.look_at(centre, COURT_CENTRE, 900.0, IMAGE_SIZE)
    moved = Camera.look_at(centre, COURT_CENTRE + [2, 0, 0], 900.0, IMAGE_SIZE)
    return fixed, moved


def landmarks(camera, layout="doubles", *, noise_px=0.0):
    width, length, net_y = 10.97, 23.77, 11.885
    left, right = (0.0, width) if layout == "doubles" else (1.37, 9.60)
    names = [
        f"near_left_{layout}_corner", f"near_right_{layout}_corner",
        f"far_left_{layout}_corner", f"far_right_{layout}_corner",
        f"net_left_{layout}_support", f"net_right_{layout}_support",
        "near_centre_service", "far_centre_service",
    ]
    world = [
        (left, 0.0, 0.0), (right, 0.0, 0.0), (left, length, 0.0), (right, length, 0.0),
        (left - 0.914, net_y, 1.07), (right + 0.914, net_y, 1.07),
        (5.485, net_y - 6.40, 0.0), (5.485, net_y + 6.40, 0.0),
    ]
    projected = camera.project(world)
    projected += np.random.default_rng(112).normal(0, noise_px, projected.shape)
    return dict(zip(names, projected))


@pytest.mark.parametrize("layout", ["singles", "doubles"])
def test_fit_pose_from_court_lines_and_labelled_net_supports(cameras, layout):
    camera, _ = cameras
    fit = calibration.fit_court_pose(
        landmarks(camera, layout, noise_px=0.6), intrinsics=camera.K, image_size=IMAGE_SIZE, t_s=2.5,
    )
    assert fit is not None
    assert fit.fitted_at_s == 2.5
    assert fit.max_reprojection_px < 2.0
    np.testing.assert_allclose(fit.camera.centre, camera.centre, atol=0.08)
    np.testing.assert_allclose(fit.camera.project(HELD_OUT), camera.project(HELD_OUT), atol=1.5)


def test_singles_sticks_and_doubles_posts_can_supply_geometry_together(cameras):
    camera, _ = cameras
    observed = landmarks(camera) | landmarks(camera, "singles")
    fit = calibration.fit_court_pose(observed, intrinsics=camera.K, image_size=IMAGE_SIZE, t_s=0.0)
    assert fit is not None
    np.testing.assert_allclose(fit.camera.project(HELD_OUT), camera.project(HELD_OUT), atol=1e-6)


def test_one_elevated_support_can_supply_the_vertical_reference(cameras):
    camera, _ = cameras
    observed = landmarks(camera)
    del observed["net_right_doubles_support"]
    fit = calibration.fit_court_pose(observed, intrinsics=camera.K, image_size=IMAGE_SIZE, t_s=0.0)
    assert fit is not None
    np.testing.assert_allclose(fit.camera.project(HELD_OUT), camera.project(HELD_OUT), atol=1e-6)


def test_all_ground_landmarks_on_one_baseline_abstain(cameras):
    camera, _ = cameras
    observed = landmarks(camera) | landmarks(camera, "singles")
    observed = {name: uv for name, uv in observed.items() if name.startswith(("near_", "net_")) and name.endswith(("corner", "support"))}
    assert calibration.fit_court_pose(observed, intrinsics=camera.K, image_size=IMAGE_SIZE, t_s=0.0) is None


@pytest.mark.parametrize("case", ["missing_support", "out_of_frame_support", "collinear", "excess_error"])
def test_unsupported_observations_abstain(cameras, case):
    camera, _ = cameras
    observed = landmarks(camera)
    if case == "missing_support":
        observed = {name: uv for name, uv in observed.items() if not name.startswith("net_")}
    elif case == "out_of_frame_support":
        observed["net_left_doubles_support"] = [-1, 360]
        observed["net_right_doubles_support"] = [640, np.nan]
    elif case == "collinear":
        observed = {name: (400 + 20 * i, 300 + 15 * i) for i, name in enumerate(observed)}
    else:
        observed["net_right_doubles_support"] += [0, 30]
    assert calibration.fit_court_pose(observed, intrinsics=camera.K, image_size=IMAGE_SIZE, t_s=0.0) is None


def test_below_court_camera_abstains():
    camera = Camera.look_at([2.0, -15.0, -2.0], COURT_CENTRE, 900.0, IMAGE_SIZE)
    assert calibration.fit_court_pose(landmarks(camera), intrinsics=camera.K, image_size=IMAGE_SIZE, t_s=0.0) is None


def test_invalid_intrinsics_rejected(cameras):
    camera, _ = cameras
    intrinsics = camera.K.copy()
    intrinsics[0, 1] = 5.0
    with pytest.raises(ValueError, match="zero-skew"):
        calibration.fit_court_pose(landmarks(camera), intrinsics=intrinsics, image_size=IMAGE_SIZE, t_s=0.0)


@pytest.fixture
def bump(cameras):
    fixed, moved = cameras
    proxy_size = (160, 90)
    rng = np.random.default_rng(112)
    texture = rng.normal(128, 45, proxy_size[::-1]).astype(np.float32)
    reference = cv2.GaussianBlur(texture, (5, 5), 0)
    scale = np.diag([proxy_size[0] / IMAGE_SIZE[0], proxy_size[1] / IMAGE_SIZE[1], 1.0])
    proxy_K = scale @ fixed.K
    transform = proxy_K @ moved.R @ fixed.R.T @ np.linalg.inv(proxy_K)
    shifted = cv2.warpPerspective(reference, transform, proxy_size)
    times = np.arange(120) / 6.0
    motion = camera_motion.analyze([reference] * 60 + [shifted] * 60, times)
    return times, motion


def test_moved_camera_abstains_until_new_landmarks_support_a_pose(cameras, bump):
    fixed, moved = cameras
    times, motion = bump
    assert motion["events"][0][1] == "bump"
    assert motion["reliable"][84]
    observed = [None] * len(times)
    observed[0] = landmarks(fixed)
    observed[30] = landmarks(fixed)
    observed[84] = {"near_left_doubles_corner": landmarks(moved)["near_left_doubles_corner"]}
    observed[86] = _planar_observations(moved)  # The timeline still needs support-backed landmarks.
    observed[90] = landmarks(moved)

    poses = calibration.fit_view_timeline(times, observed, motion, intrinsics=fixed.K, image_size=IMAGE_SIZE)
    assert poses[0] is not None
    assert poses[25] is poses[0]
    assert poses[30] is not None and poses[50] is poses[30]
    assert all(pose is None for pose in poses[60:90])
    assert poses[90] is not None and poses[90].fitted_at_s == times[90]
    assert poses[-1] is poses[90]
    assert np.linalg.norm(poses[50].camera.project(HELD_OUT) - moved.project(HELD_OUT), axis=1).min() > 40.0
    np.testing.assert_allclose(poses[-1].camera.project(HELD_OUT), moved.project(HELD_OUT), atol=1e-6)


def test_a_move_event_invalidates_even_if_proxy_offsets_stay_small(cameras):
    fixed, _ = cameras
    times = [0.0, 1.0, 2.0]
    motion = dict(
        offset=np.zeros((3, 2)), reliable=[True, True, True], unstable=[False, False, False],
        events=[(1.0, "pan", 0.0)],
    )
    poses = calibration.fit_view_timeline(
        times, [landmarks(fixed), None, None], motion, intrinsics=fixed.K, image_size=IMAGE_SIZE,
    )
    assert poses[0] is not None and poses[1:] == [None, None]


def test_unreliable_sample_cannot_refit_or_resurrect_previous_pose(cameras):
    fixed, _ = cameras
    motion = dict(
        offset=np.zeros((5, 2)), reliable=[True, False, True, True, True],
        unstable=[False, False, False, False, False], events=[],
    )
    measured = landmarks(fixed)
    poses = calibration.fit_view_timeline(
        np.arange(5), [measured, measured, None, measured, None], motion,
        intrinsics=fixed.K, image_size=IMAGE_SIZE,
    )
    assert poses[0] is not None and poses[1:3] == [None, None]
    assert poses[3] is not None and poses[3].fitted_at_s == 3.0
    assert poses[4] is poses[3]


@pytest.mark.parametrize("max_fit_age_s", [0.0, -1.0, np.nan, np.inf])
def test_invalid_pose_age_limit_rejected(cameras, max_fit_age_s):
    fixed, _ = cameras
    motion = dict(offset=np.zeros((1, 2)), reliable=[True], unstable=[False], events=[])
    with pytest.raises(ValueError, match="max_fit_age_s"):
        calibration.fit_view_timeline(
            [0.0], [landmarks(fixed)], motion, intrinsics=fixed.K, image_size=IMAGE_SIZE,
            max_fit_age_s=max_fit_age_s,
        )


def test_pose_expires_even_when_motion_stays_reliable_and_stationary(cameras):
    fixed, _ = cameras
    times = [0.0, 5.0, 5.1, 6.0, 8.0]
    motion = dict(offset=np.zeros((5, 2)), reliable=[True] * 5, unstable=[False] * 5, events=[])
    measured = landmarks(fixed)
    poses = calibration.fit_view_timeline(
        times, [measured, None, None, measured, None], motion, intrinsics=fixed.K, image_size=IMAGE_SIZE,
    )
    assert poses[0] is not None and poses[1] is poses[0]
    assert poses[2] is None
    assert poses[3] is not None and poses[3].fitted_at_s == 6.0 and poses[4] is poses[3]


def _planar_observations(camera, layout="doubles", *, noise_px=0.0):
    return {name: uv for name, uv in landmarks(camera, layout, noise_px=noise_px).items() if not name.startswith("net_")}


def _support_fit(camera, layout="doubles"):
    fit = calibration.fit_court_pose(landmarks(camera, layout), intrinsics=camera.K, image_size=IMAGE_SIZE, t_s=0.0)
    assert fit is not None
    return fit


@pytest.mark.parametrize("layout", ["singles", "doubles"])
def test_planar_refit_recovers_a_moved_camera_from_noisy_ground_marks(cameras, layout):
    fixed, _ = cameras
    moved = Camera.look_at([2.35, -14.65, 6.15], COURT_CENTRE + [2, 0, 0], 900.0, IMAGE_SIZE)
    observed = _planar_observations(moved, layout, noise_px=0.85)
    reference = _support_fit(fixed, layout)
    assert calibration.fit_court_pose(observed, intrinsics=fixed.K, image_size=IMAGE_SIZE, t_s=0.5) is None
    fit = calibration.refit_planar_court_pose(observed, reference=reference, t_s=0.5)
    assert fit is not None
    assert fit.fitted_at_s == 0.5 and fit.max_reprojection_px < 2.0
    np.testing.assert_array_equal(fit.camera.K, reference.camera.K)
    assert fit.camera.image_size == reference.camera.image_size
    assert np.linalg.norm(fit.camera.centre - moved.centre) < 0.06
    # The held-out points include height above the plane used to fit the pose.
    assert np.linalg.norm(fit.camera.project(HELD_OUT) - moved.project(HELD_OUT), axis=1).max() < 1.6


def test_planar_refit_abstains_for_near_tied_positive_depth_solutions():
    camera = Camera.look_at(COURT_CENTRE + [0, -1, 100], COURT_CENTRE, 1600.0, IMAGE_SIZE)
    reference = _support_fit(camera)
    observed = _planar_observations(camera)
    # Even with a matching reference, another physical pose projects the
    # court within a fraction of a pixel. Lowering the gap isolates this guard.
    assert calibration.refit_planar_court_pose(observed, reference=reference, t_s=1.0) is None
    permissive = calibration.refit_planar_court_pose(observed, reference=reference, t_s=1.0, min_solution_gap_px=0.1)
    assert permissive is not None and permissive.max_reprojection_px < 1e-6


@pytest.mark.parametrize("case", ["cropped", "thin_image", "swapped_pair", "reversed_court", "visible_supports"])
def test_planar_refit_abstains_when_observations_cannot_support_the_same_view(cameras, case):
    fixed, moved = cameras
    reference = _support_fit(fixed)
    observed = _planar_observations(moved)
    if case == "cropped":
        observed = {name: uv - [455, 0] for name, uv in observed.items()}
    elif case == "thin_image":
        observed = {name: (uv[0], 360 + 0.005 * (uv[1] - 360)) for name, uv in observed.items()}
    elif case == "swapped_pair":
        left, right = "far_left_doubles_corner", "far_right_doubles_corner"
        observed[left], observed[right] = observed[right], observed[left]
    elif case == "reversed_court":
        # A 180-degree relabeling leaves residuals near zero but puts the
        # calibrated camera on the opposite side of the court frame.
        flip = {"near": "far", "far": "near", "left": "right", "right": "left"}
        observed = {"_".join(flip.get(token, token) for token in name.split("_")): uv for name, uv in observed.items()}
    else:
        observed = landmarks(moved)
    assert calibration.refit_planar_court_pose(observed, reference=reference, t_s=1.0) is None
