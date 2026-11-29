"""Court paint observations from rendered tennis frames."""

import numpy as np
import pytest

from opencourtvision.framing.check import LINES
from opencourtvision.research.unconstrained import physics3d
from opencourtvision.research.unconstrained.court_calibration import COURT_LANDMARKS, fit_view_timeline
from opencourtvision.research.unconstrained.court_paint import initialize_court_pose_from_paint, observe_court_paint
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


class PaintFrames(list):
    """Observe indexing the same way a caller supplying lazy images can."""

    def __init__(self, frames):
        super().__init__(frames)
        self.reads = []

    def __getitem__(self, index):
        self.reads.append(index)
        return super().__getitem__(index)


def test_timeline_recovers_pose_from_visible_paint_after_real_motion_event():
    from opencourtvision.research.unconstrained.court_calibration import CourtPose
    from opencourtvision.research.unconstrained.court_observations import ViewObservation
    from opencourtvision.research.unconstrained.court_tracks import triangulate_tracks

    eye = (2, -15, 6)
    fixed = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    moved = physics3d.Camera.look_at(eye, np.array(TARGET) + [2, 0, 0], 900, SIZE)
    fixed_frame, moved_frame = map(render_markings, (fixed, moved))
    motion_size = (160, 90)
    a, b = (cv2.resize(frame, motion_size, interpolation=cv2.INTER_AREA) for frame in (fixed_frame, moved_frame))
    times = np.arange(120) / 6
    source_delay = 3.0
    source_times = times + source_delay
    motion = camera_motion.analyze([a] * 60 + [b] * 60, source_times)
    assert motion["events"][0][1] == "bump"

    observations = [None] * len(times)
    initial_labels = {name: fixed.project(xyz) for name, xyz in COURT_LANDMARKS.items()}
    observations[0] = observations[30] = initial_labels
    frames = PaintFrames([None] * len(times))
    frames[84] = np.full_like(moved_frame, 85)
    frames[90] = moved_frame
    frames[100] = np.full_like(moved_frame, 85)

    poses = fit_view_timeline(source_times, observations, motion, intrinsics=fixed.K, image_size=SIZE,
                              paint_frames=frames, motion_image_size=motion_size)
    assert frames.reads.count(90) == 1
    assert poses[59] is not None
    assert all(pose is None for pose in poses[60:90])
    recovered = poses[90]
    assert recovered is not None and recovered.fitted_at_s == source_times[90]
    assert poses[99] is recovered
    assert all(pose is None for pose in poses[100:])
    held_out = [[5, 4, 1], [6, 5, 2], [3, 20, 2.5]]
    np.testing.assert_allclose(recovered.camera.project(held_out), moved.project(held_out), atol=0.4)

    oblique = physics3d.Camera.look_at([19.5, 13, 5.6], TARGET, 900, SIZE)
    selected = (59, 60, 84, 89, 90, 99, 100)
    ball = [5, 8, 2]
    first = [
        ViewObservation(times[i], oblique.project(ball), CourtPose(oblique, times[i], 0.0))
        for i in selected
    ]
    second = [
        ViewObservation(source_times[i], (fixed if i < 60 else moved).project(ball), poses[i])
        for i in selected
    ]
    points = triangulate_tracks(first, second, first_offset_s=0, second_offset_s=-source_delay,
                                sync_error_bound_s=0.001)
    np.testing.assert_allclose([point.t_s for point in points], times[[59, 90, 99]], atol=1e-12)
    np.testing.assert_allclose([point.xyz_m for point in points], [ball] * 3, atol=0.02)


def test_timeline_does_not_make_first_pose_from_paint_alone():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    motion = {"offset": [[0, 0]], "unstable": [False], "reliable": [True], "events": []}
    frames = PaintFrames([render_markings(camera)])

    assert fit_view_timeline([0], [None], motion, intrinsics=camera.K, image_size=SIZE,
                             paint_frames=frames, motion_image_size=SIZE) == [None]
    assert frames.reads == []
    with pytest.raises(ValueError, match="motion image size"):
        fit_view_timeline([0], [None], motion, intrinsics=camera.K, image_size=SIZE, paint_frames=frames)


@pytest.mark.parametrize("reversed_seed", [False, True])
@pytest.mark.parametrize("support_count", [1, 2])
@pytest.mark.parametrize("layout", ["doubles", "singles"])
def test_initialize_pose_resolves_shared_orientation_from_labelled_supports(reversed_seed, support_count, layout):
    camera = physics3d.Camera.look_at([5.485, 40, 6], TARGET, 900, SIZE)
    gray = render_markings(camera)
    seed = camera.P[:, (0, 1, 3)]
    if reversed_seed:
        seed = seed @ [[-1, 0, physics3d.COURT_W], [0, -1, physics3d.COURT_L], [0, 0, 1]]
    seed = np.array([[1, 0, 3], [0, 1, -2], [0, 0, 1]]) @ seed
    names = (f"net_left_{layout}_support", f"net_right_{layout}_support")
    supports = {name: camera.project(COURT_LANDMARKS[name]) for name in names[:support_count]}

    pose = initialize_court_pose_from_paint(gray, seed, supports, intrinsics=camera.K, t_s=4.2)

    assert pose is not None and pose.fitted_at_s == 4.2
    held_out = [[2, 4, 0.5], [4, 12, 2], [8, 19, 2.5]]
    np.testing.assert_allclose(pose.camera.project(held_out), camera.project(held_out), atol=0.4)


def test_initialize_pose_abstains_without_measured_paint_or_usable_supports():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    seed = camera.P[:, (0, 1, 3)]
    gray = render_markings(camera)
    name = "net_left_doubles_support"
    support = {name: camera.project(COURT_LANDMARKS[name])}

    reflected_seed = seed @ [[-1, 0, physics3d.COURT_W], [0, 1, 0], [0, 0, 1]]
    assert initialize_court_pose_from_paint(gray, reflected_seed, support, intrinsics=camera.K, t_s=0) is None
    assert initialize_court_pose_from_paint(gray, seed, {}, intrinsics=camera.K, t_s=0) is None
    assert initialize_court_pose_from_paint(render_markings(camera, []), seed, support, intrinsics=camera.K, t_s=0) is None
    assert initialize_court_pose_from_paint(gray, seed, {name: (1, 1)}, intrinsics=camera.K, t_s=0) is None
    with pytest.raises(ValueError, match="net cord supports"):
        initialize_court_pose_from_paint(gray, seed, {"near_left_doubles_corner": (10, 10)}, intrinsics=camera.K, t_s=0)


def test_initialize_pose_searches_paint_once_and_abstains_if_both_fits_pass(monkeypatch):
    from opencourtvision.research.unconstrained import court_paint

    camera = physics3d.Camera.look_at([5.485, 40, 6], TARGET, 900, SIZE)
    name = "net_left_doubles_support"
    support = {name: camera.project(COURT_LANDMARKS[name])}
    searches = []
    fits = []
    observe = court_paint.observe_court_paint
    fit = court_paint.fit_court_pose

    def observe_paint(*args, **kwargs):
        searches.append(kwargs["search_px"])
        return observe(*args, **kwargs)

    def fit_pose(*args, **kwargs):
        pose = fit(*args, **kwargs)
        fits.append(pose)
        return pose

    monkeypatch.setattr(court_paint, "observe_court_paint", observe_paint)
    monkeypatch.setattr(court_paint, "fit_court_pose", fit_pose)

    # An intentionally loose threshold lets both shared-frame orientations pass.
    pose = initialize_court_pose_from_paint(
        render_markings(camera), camera.P[:, (0, 1, 3)], support,
        intrinsics=camera.K, t_s=0, max_reprojection_px=1000,
    )

    assert searches == [10]
    assert len(fits) == 2 and all(fit is not None for fit in fits)
    assert pose is None
