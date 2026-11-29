"""Court paint observations from rendered tennis frames."""

import numpy as np
import pytest

from opencourtvision.framing.check import LINES
from opencourtvision.research.unconstrained import court_calibration, physics3d
from opencourtvision.research.unconstrained.court_calibration import COURT_LANDMARKS, fit_view_timeline
from opencourtvision.research.unconstrained.court_paint import observe_court_paint
from opencourtvision.robust import camera_motion

cv2 = pytest.importorskip("cv2")
SIZE = (1280, 720)
TARGET = (5.485, 11.885, 0.0)


def render_markings(camera, lines=LINES.values()):
    rng = np.random.default_rng(112)
    gray = np.clip(rng.normal(85, 3, SIZE[::-1]), 0, 255).astype(np.uint8)
    for a, b in lines:
        a, b = map(np.asarray, (a, b))
        axis = b - a
        side = 0.025 * np.array([-axis[1], axis[0]]) / np.linalg.norm(axis)
        polygon = camera.ground_to_image([a - side, a + side, b + side, b - side])
        cv2.fillConvexPoly(gray, np.round(polygon * 16).astype(np.int32), 215, cv2.LINE_AA, 4)
    return gray


@pytest.mark.parametrize(("eye", "minimum"), [((2, -15, 6), 10), ((19.5, 12, 6.5), 6)])
def test_paint_recovers_visible_junctions_after_pan(eye, minimum):
    before = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    moved = physics3d.Camera.look_at(eye, np.array(TARGET) + [.17, .09, .015], 900, SIZE)
    observed = observe_court_paint(render_markings(moved), before.P[:, (0, 1, 3)])

    assert len(observed) >= minimum
    expected = np.array([moved.project(COURT_LANDMARKS[name]) for name in observed])
    initial = np.array([before.project(COURT_LANDMARKS[name]) for name in observed])
    assert np.median(np.linalg.norm(expected - initial, axis=1)) > 4
    np.testing.assert_allclose(list(observed.values()), expected, atol=1.25)


def test_clipped_markings_and_paint_free_image_are_not_observations():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    seed = camera.P[:, (0, 1, 3)]
    service_only = [LINES[key] for key in ("near_service", "far_service", "centre_service")]

    assert set(observe_court_paint(render_markings(camera, service_only), seed)) == {
        "near_centre_service", "far_centre_service",
    }
    assert observe_court_paint(render_markings(camera, []), seed) == {}
    cropped = render_markings(camera)
    cropped[:, :640] = 85
    observed = observe_court_paint(cropped, seed)
    assert all(x > 640 for x, _ in observed.values())
    assert len(observed) < len(observe_court_paint(render_markings(camera), seed))


def test_unrelated_stripes_outside_the_reference_court_do_not_complete_a_pose():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    gray = render_markings(camera, [])
    cv2.line(gray, (0, 110), (SIZE[0] - 1, 110), 245, 4)
    cv2.line(gray, (0, 640), (SIZE[0] - 1, 640), 245, 3)
    assert observe_court_paint(gray, camera.P[:, (0, 1, 3)]) == {}


def test_competing_near_baseline_removes_only_ambiguous_junctions():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    extra_baseline = ((0.0, 0.30), (10.97, 0.30))
    gray = render_markings(camera, [*LINES.values(), extra_baseline])
    observed = observe_court_paint(gray, camera.P[:, (0, 1, 3)])

    assert "far_left_doubles_corner" in observed
    assert "near_centre_service" in observed
    assert not any(name.startswith("near_") and name.endswith("_corner") for name in observed)


def test_seed_homography_is_scale_invariant_and_must_be_invertible():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    gray = render_markings(camera)
    seed = camera.P[:, (0, 1, 3)]
    reference = observe_court_paint(gray, seed)
    assert reference
    assert observe_court_paint(gray, -seed * 1e-220) == reference
    with pytest.raises(ValueError, match="invertible"):
        observe_court_paint(gray, np.zeros((3, 3)))


@pytest.mark.parametrize("eye", [(19.5, 12, 6.5), (-9, 13.4, 7), (22, 4, 7), (-12, 3, 7)])
def test_two_net_supports_and_one_foot_seed_an_oblique_pose(eye):
    camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    supports = ("net_left_doubles_support", "net_right_doubles_support")
    xyz = np.array([COURT_LANDMARKS[name] for name in supports])
    feet = xyz * [1, 1, 0]
    foot_idx = int(np.argmax(np.linalg.norm(camera.project(xyz) - camera.project(feet), axis=1)))
    anchors = camera.project(np.vstack((xyz, feet[foot_idx])))
    anchors += np.random.default_rng(4).normal(0, 0.6, anchors.shape)

    pose = court_calibration.initialize_court_pose_from_net_anchors(
        render_markings(camera), dict(zip(supports, anchors[:2])), foot_support=supports[foot_idx],
        foot_pixel=anchors[2], intrinsics=camera.K, t_s=2.5,
    )

    assert pose is not None and pose.fitted_at_s == 2.5
    held_out = [[3, 4, 0], [7, 16, 0], [4, 12, 2], [5, 10, 1], [6, 19, 2.5]]
    np.testing.assert_allclose(pose.camera.project(held_out), camera.project(held_out), atol=1.25)


def test_net_anchor_pose_abstains_when_foot_or_paint_lacks_support():
    camera = physics3d.Camera.look_at([19.5, 12, 6.5], TARGET, 900, SIZE)
    names = ("net_left_doubles_support", "net_right_doubles_support")
    tops = {name: camera.project(COURT_LANDMARKS[name]) for name in names}
    feet = [camera.project([*COURT_LANDMARKS[name][:2], 0]) for name in names]
    options = dict(foot_support=names[1], intrinsics=camera.K, t_s=0)
    initialize = court_calibration.initialize_court_pose_from_net_anchors

    assert initialize(render_markings(camera, []), tops, foot_pixel=feet[1], **options) is None
    assert initialize(render_markings(camera), tops, foot_pixel=feet[0], **options) is None
    assert initialize(render_markings(camera), tops, foot_pixel=(-1, 40), **options) is None
    with pytest.raises(ValueError, match="measured support foot"):
        initialize(render_markings(camera), tops, foot_pixel=feet[1], **(options | {"foot_support": "near_left_doubles_corner"}))


class PaintFrames(list):
    """Observe indexing the same way a caller supplying lazy images can."""

    def __init__(self, frames):
        super().__init__(frames)
        self.reads = []

    def __getitem__(self, index):
        self.reads.append(index)
        return super().__getitem__(index)


def test_timeline_recovers_pose_from_visible_paint_after_real_motion_event():
    eye = (2, -15, 6)
    fixed = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    moved = physics3d.Camera.look_at(eye, np.array(TARGET) + [2, 0, 0], 900, SIZE)
    fixed_frame, moved_frame = map(render_markings, (fixed, moved))
    motion_size = (160, 90)
    a, b = (cv2.resize(frame, motion_size, interpolation=cv2.INTER_AREA) for frame in (fixed_frame, moved_frame))
    times = np.arange(120) / 6
    motion = camera_motion.analyze([a] * 60 + [b] * 60, times)
    assert motion["events"][0][1] == "bump"

    observations = [None] * len(times)
    initial_labels = {name: fixed.project(xyz) for name, xyz in COURT_LANDMARKS.items()}
    observations[0] = observations[30] = initial_labels
    frames = PaintFrames([None] * len(times))
    frames[84] = np.full_like(moved_frame, 85)
    frames[90] = moved_frame
    frames[100] = np.full_like(moved_frame, 85)

    poses = fit_view_timeline(times, observations, motion, intrinsics=fixed.K, image_size=SIZE,
                              paint_frames=frames, motion_image_size=motion_size)
    assert frames.reads.count(90) == 1
    assert poses[59] is not None
    assert all(pose is None for pose in poses[60:90])
    recovered = poses[90]
    assert recovered is not None and recovered.fitted_at_s == times[90]
    assert poses[99] is recovered
    assert all(pose is None for pose in poses[100:])
    held_out = [[5, 4, 1], [6, 5, 2], [3, 20, 2.5]]
    np.testing.assert_allclose(recovered.camera.project(held_out), moved.project(held_out), atol=0.4)


def test_timeline_does_not_make_first_pose_from_paint_alone():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    motion = {"offset": [[0, 0]], "unstable": [False], "reliable": [True], "events": []}
    frames = PaintFrames([render_markings(camera)])

    assert fit_view_timeline([0], [None], motion, intrinsics=camera.K, image_size=SIZE,
                             paint_frames=frames, motion_image_size=SIZE) == [None]
    assert frames.reads == []
    with pytest.raises(ValueError, match="motion image size"):
        fit_view_timeline([0], [None], motion, intrinsics=camera.K, image_size=SIZE, paint_frames=frames)
