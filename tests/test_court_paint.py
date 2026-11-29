"""Court paint observations from rendered tennis frames."""

from dataclasses import replace

import numpy as np
import pytest

from opencourtvision.framing.check import LINES
from opencourtvision.research.unconstrained import court_calibration, net_posts, physics3d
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


def _check_oblique_projection(frame, camera, layout):
    from opencourtvision.research.unconstrained.court_oblique import initialize_court_pose_from_oblique_frame
    from opencourtvision.research.unconstrained.court_orientation import _opposite_camera

    pose = initialize_court_pose_from_oblique_frame(frame, intrinsics=camera.K, t_s=2.5, support_layout=layout)
    assert pose is not None and pose.fitted_at_s == 2.5
    probes = np.array([[2, 4, .5], [4, 12, 2], [8, 19, 2.5]])
    expected = camera.project(probes)
    err = min(np.linalg.norm(fitted.project(probes) - expected, axis=1).max()
              for fitted in (pose.camera, _opposite_camera(pose.camera)))
    assert err < 0.8
    return pose


@pytest.mark.parametrize("eye", [(-9, 13.4, 7), (22, 4, 7), (-12, 3, 7), (19.5, 12, 6.5)])
@pytest.mark.parametrize("layout", ["singles", "doubles"])
def test_oblique_court_initializes_from_both_line_families_and_net_support(eye, layout):
    camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    _check_oblique_projection(render_cord_scene(camera, layout), camera, layout)


@pytest.mark.parametrize("scene", ["no tape", "paint only", "wrong layout", "side on without tape"])
def test_oblique_court_withholds_without_verified_net_evidence(scene):
    from opencourtvision.research.unconstrained.court_oblique import initialize_court_pose_from_oblique_frame

    eye = (19.5, 12, 6.5) if scene == "side on without tape" else (-9, 13.4, 7)
    camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    frame = render_cord_scene(camera, "doubles", tape=scene not in ("no tape", "paint only", "side on without tape"),
                              posts=() if scene == "paint only" else (0, 1))
    assert initialize_court_pose_from_oblique_frame(
        frame, intrinsics=camera.K, t_s=0, support_layout="singles" if scene == "wrong layout" else "doubles",
    ) is None


def test_oblique_court_handles_roll_and_crop_with_matching_intrinsics():
    camera = physics3d.Camera.look_at((22, 4, 7), TARGET, 900, SIZE)
    frame = render_cord_scene(camera, "doubles")[30:-100, 180:-180].copy()
    intrinsics = camera.K.copy()
    intrinsics[:2, 2] -= (180, 30)
    cropped = physics3d.Camera(intrinsics, camera.R, camera.t, frame.shape[::-1])
    _check_oblique_projection(frame, cropped, "doubles")

    angle = np.deg2rad(-20)
    c, s = np.cos(angle), np.sin(angle)
    roll = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    rolled = physics3d.Camera(camera.K, roll @ camera.R, roll @ camera.t, SIZE)
    _check_oblique_projection(render_cord_scene(rolled, "doubles"), rolled, "doubles")


@pytest.mark.parametrize("focal", [700, 850])
def test_oblique_court_withholds_two_distinct_supported_courts(focal):
    from opencourtvision.research.unconstrained.court_oblique import initialize_court_pose_from_oblique_frame

    primary = physics3d.Camera.look_at((11, -22, 9), (11, 10, 0), focal, SIZE)
    alternate = physics3d.Camera(primary.K, primary.R, primary.t + primary.R @ [13.5, 0, 0], SIZE)
    court = render_cord_scene(primary, "doubles")
    other_court = render_cord_scene(alternate, "doubles")
    background = render_markings(alternate, [])
    frame = np.where(other_court != background, other_court, court)
    _check_oblique_projection(court, primary, "doubles")
    _check_oblique_projection(other_court, alternate, "doubles")
    assert initialize_court_pose_from_oblique_frame(frame, intrinsics=primary.K, t_s=0, support_layout="doubles") is None


@pytest.mark.parametrize(("eye", "height"), [
    ((2, -12, 6), 1.03),
    ((22, 4, 7), .83),
])
def test_low_resolution_oblique_retry_returns_native_camera(eye, height, monkeypatch):
    from opencourtvision.research.unconstrained import court_oblique

    high = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    size = (640, 360)
    native = physics3d.Camera.look_at(eye, TARGET, 450, size)
    native_k = native.K
    frame = cv2.resize(render_cord_scene(high, "doubles", height=height), size, interpolation=cv2.INTER_AREA)
    # Include the ball from the first decoded frame of the failing video fixture.
    px = tuple(np.rint(native.project((3.059, 4, 1.04))).astype(int))
    cv2.circle(frame, px, 3, 226, -1)
    searched = []
    refine = court_oblique._refine_candidates

    def record_search(gray, intrinsics, *args):
        searched.append((gray.shape, intrinsics))
        return refine(gray, intrinsics, *args)

    monkeypatch.setattr(court_oblique, "_refine_candidates", record_search)
    pose = _check_oblique_projection(frame, native, "doubles")
    assert [shape for shape, _ in searched] == [(360, 640), (720, 1280)]
    transform = np.array([[2, 0, .5], [0, 2, .5], [0, 0, 1.]])
    np.testing.assert_array_equal(searched[1][1], transform @ native_k)
    assert pose.camera.image_size == size
    np.testing.assert_array_equal(pose.camera.K, native_k)
    assert pose.max_reprojection_px <= 1.5


@pytest.mark.parametrize("focal", [700, 775, 825, 850])
def test_low_resolution_retry_withholds_two_competing_courts(focal):
    from opencourtvision.research.unconstrained.court_oblique import initialize_court_pose_from_oblique_frame

    primary = physics3d.Camera.look_at((11, -22, 9), (11, 10, 0), focal, SIZE)
    alternate = physics3d.Camera(primary.K, primary.R, primary.t + primary.R @ [13.5, 0, 0], SIZE)
    court = render_cord_scene(primary, "doubles")
    other_court = render_cord_scene(alternate, "doubles")
    composite = np.where(other_court != render_markings(alternate, []), other_court, court)
    resize = np.array([[.5, 0, -.25], [0, .5, -.25], [0, 0, 1.]])
    size = (640, 360)
    for frame, camera in ((court, primary), (other_court, alternate)):
        native = physics3d.Camera(resize @ camera.K, camera.R, camera.t, size)
        _check_oblique_projection(cv2.resize(frame, size, interpolation=cv2.INTER_AREA), native, "doubles")

    low_res = cv2.resize(composite, size, interpolation=cv2.INTER_AREA)
    assert initialize_court_pose_from_oblique_frame(
        low_res, intrinsics=resize @ primary.K, t_s=0, support_layout="doubles",
    ) is None


def test_low_resolution_does_not_retry_an_already_ambiguous_fit(monkeypatch):
    from opencourtvision.research.unconstrained import court_oblique

    calls = []

    def ambiguous(gray, *args):
        calls.append(gray.shape)
        return None, True

    monkeypatch.setattr(court_oblique, "_refine_candidates", ambiguous)
    image = np.zeros((360, 640), dtype=np.uint8)
    assert court_oblique.initialize_court_pose_from_oblique_frame(
        image, intrinsics=np.eye(3), t_s=0, support_layout="doubles",
    ) is None
    assert calls == [image.shape]


def test_oblique_initial_pose_supports_stereo_without_clicked_pixels():
    from opencourtvision.research.unconstrained.court_observations import ViewObservation
    from opencourtvision.research.unconstrained.court_orientation import resolve_court_orientation

    times = np.arange(30) / 30
    truth = np.column_stack((3 + 3 * times, 6 + 8 * times, 2 + .4 * np.sin(times)))
    tracks = []
    for eye, delay in (((2, -12, 6), 2.5), ((22, 4, 7), 3.5)):
        camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
        pose = _check_oblique_projection(render_cord_scene(camera, "doubles"), camera, "doubles")
        # Shift both the fitted pose and observations to this camera's source clock.
        pose = replace(pose, fitted_at_s=delay)
        tracks.append([ViewObservation(t + delay, tuple(camera.project(xyz)), pose) for t, xyz in zip(times, truth)])
    result = resolve_court_orientation(*tracks, first_offset_s=-2.5, second_offset_s=-3.5, sync_error_bound_s=.001)
    assert result is not None and len(result.points) == len(times)
    half_turn = np.array([physics3d.COURT_W, physics3d.COURT_L, 0]) + truth * [-1, -1, 1]
    points = np.array([point.xyz_m for point in result.points])
    assert min(np.linalg.norm(points - expected, axis=1).max() for expected in (truth, half_turn)) < 0.03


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


def render_support_posts(gray, tops, feet, tones, *, fraction=1.0):
    for top, foot, tone in zip(tops, feet, tones):
        leg = foot - top
        width = max(3, 0.1 * np.linalg.norm(leg))
        normal = np.array([-leg[1], leg[0]]) * (width / (2 * np.linalg.norm(leg)))
        base = top + fraction * leg
        corners = [top - normal, top + normal, base + normal, base - normal]
        cv2.fillConvexPoly(gray, np.rint(np.array(corners) * 16).astype(np.int32), tone, cv2.LINE_AA, 4)


def render_cord_scene(camera, layout, *, tape=True, shaft_fraction=1.0, posts=(0, 1), height=0.93):
    """Draw court paint, a sagging cord, and shafts that extend above the cord."""
    gray = render_markings(camera)
    anchors = np.array([COURT_LANDMARKS[f"net_{side}_{layout}_support"] for side in ("left", "right")])
    shaft_world = anchors[list(posts)]
    render_support_posts(
        gray, camera.project(shaft_world + [0, 0, .025]), camera.project(shaft_world * [1, 1, 0]),
        [30, 225][:len(shaft_world)], fraction=shaft_fraction,
    )
    if tape:
        x = np.linspace(*anchors[:, 0], 100)
        z = height + (1.07 - height) * ((x - x.mean()) / (x.max() - x.mean()))**2
        pixels = camera.project(np.c_[x, np.full_like(x, anchors[0, 1]), z])
        cv2.polylines(gray, [np.rint(pixels).astype(np.int32)], False, 235, 2, cv2.LINE_AA)
    return gray


@pytest.mark.parametrize(("eye", "layout"), [
    ((2, -15, 6), "singles"),
    ((2, -12, 6), "doubles"),
    ((5.485, 40, 6), "doubles"),
])
def test_court_initializes_from_paint_and_visible_support_in_local_orientation(eye, layout):
    from opencourtvision.research.unconstrained.court_bootstrap import initialize_court_pose_from_frame

    camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    gray = render_cord_scene(camera, layout)
    pose = initialize_court_pose_from_frame(gray, intrinsics=camera.K, t_s=7.5, support_layout=layout)
    assert pose is not None and pose.fitted_at_s == 7.5
    points = np.array([[2, 4, .5], [4, 12, 2], [8, 19, 2.5]])
    local_points = points if eye[1] < 0 else np.array([physics3d.COURT_W, physics3d.COURT_L, 0]) + points * [-1, -1, 1]
    np.testing.assert_allclose(pose.camera.project(local_points), camera.project(points), atol=0.6)


@pytest.mark.parametrize("auto_initialize", [False, True])
def test_timeline_refits_far_service_line_with_bright_cord_nearby(auto_initialize):
    camera = physics3d.Camera.look_at((5.485, 40, 6), TARGET, 900, SIZE)
    frame = render_cord_scene(camera, "doubles")
    proxy_size = (160, 90)
    proxy = cv2.resize(frame, proxy_size, interpolation=cv2.INTER_AREA)
    times = np.array([0., 1., 2.])
    motion = camera_motion.analyze(np.repeat(proxy[None], len(times), axis=0), times)
    labels = {name: camera.project(xyz) for name, xyz in COURT_LANDMARKS.items() if "singles" not in name}
    poses = fit_view_timeline(
        times, [None if auto_initialize else labels, None, None], motion,
        intrinsics=camera.K, image_size=SIZE, motion_image_size=proxy_size, paint_frames=[frame] * len(times),
        support_layout="doubles", auto_initialize=auto_initialize,
    )
    # The automatic initializer puts this view's camera end at the near baseline.
    probes = np.array([[3., 2., 1.], [8., 10., 2.], [4., 21., 1.]])
    local_probes = probes
    if auto_initialize:
        local_probes = np.array([physics3d.COURT_W, physics3d.COURT_L, 0.]) + probes * [-1, -1, 1]
    for t_s, pose in zip(times, poses, strict=True):
        assert pose is not None and pose.fitted_at_s == t_s
        np.testing.assert_allclose(pose.camera.project(local_probes), camera.project(probes), atol=1.)

@pytest.mark.parametrize("scene", ["paint only", "no shafts", "short shafts", "wrong layout", "side-on without tape"])
def test_court_initialization_withholds_pose_without_compelling_geometry(scene):
    from opencourtvision.research.unconstrained.court_bootstrap import initialize_court_pose_from_frame

    eye = (19.5, 12, 6.5) if scene == "side-on without tape" else (2, -12, 6)
    camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    gray = render_cord_scene(
        camera, "doubles",
        tape=scene not in ("paint only", "side-on without tape"),
        posts=() if scene in ("paint only", "no shafts") else (0, 1),
        shaft_fraction=0.32 if scene == "short shafts" else 1.0,
    )
    layout = "singles" if scene == "wrong layout" else "doubles"
    assert initialize_court_pose_from_frame(gray, intrinsics=camera.K, t_s=0, support_layout=layout) is None


def test_grayscale_coarse_fit_matches_neutral_bgr_without_rendering_overlay():
    from opencourtvision.framing.court_fit import fit_court

    camera = physics3d.Camera.look_at([2, -12, 6], TARGET, 900, SIZE)
    gray = render_cord_scene(camera, "doubles")
    old_report, old_overlay = fit_court([cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)], "tennis")
    report, overlay = fit_court([gray], "tennis", render_overlay=False)
    assert old_report["detected"]
    assert old_overlay.shape == (*gray.shape, 3)
    assert (report, overlay) == (old_report, None)


def test_stereo_cold_starts_once_per_reliable_view_and_preserves_local_end(monkeypatch):
    from opencourtvision.research.unconstrained import court_bootstrap
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court

    observations = []
    initializer = court_bootstrap.initialize_court_pose_from_frame

    def count_initializations(frame, **kwargs):
        observations.append(kwargs["t_s"])
        return initializer(frame, **kwargs)

    monkeypatch.setattr(court_bootstrap, "initialize_court_pose_from_frame", count_initializations)

    # Reject the first exposure for motion, then hold the view steady.
    def motion(frames, times):
        reliability = np.arange(len(times)) > 0
        return dict(offset=np.zeros((len(times), 2)), reliable=reliability, unstable=~reliability, events=[])

    monkeypatch.setattr(camera_motion, "analyze", motion)
    times = np.arange(24) / 24
    truth = np.column_stack((3 + 3 * times, 6 + 8 * times, 2 + 0.4 * np.sin(times)))
    views = []
    for eye, delay in (((2, -12, 6), 0.), ((5.485, 40, 6), 3.0)):
        camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
        frame = render_cord_scene(camera, "doubles")
        proxy = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        paint = {0: frame, 1: frame}
        if delay == 0:
            paint.update({1: render_markings(camera), 2: frame, 12: frame})
        samples = [CourtSample(t + delay, tuple(camera.project(point)), paint_frame=paint.get(i))
                   for i, (t, point) in enumerate(zip(times, truth))]
        views.append(CourtView(samples, np.repeat(proxy[None], len(times), axis=0), camera.K, SIZE, -delay,
                               support_layout="doubles", auto_initialize=True))

    with pytest.raises(ValueError, match="orientation resolution"):
        reconstruct_court(*views, sync_error_bound_s=.001)
    with pytest.raises(ValueError, match="support layout"):
        reconstruct_court(replace(views[0], support_layout=None), views[1], sync_error_bound_s=.001, resolve_orientation=True)
    seeded = replace(views[0].samples[1], local_court_seed=np.eye(3))
    mixed = replace(views[0], samples=[views[0].samples[0], seeded, *views[0].samples[2:]])
    with pytest.raises(ValueError, match="independently oriented"):
        reconstruct_court(mixed, views[1], sync_error_bound_s=.001, resolve_orientation=True)
    assert observations == []

    result = reconstruct_court(*views, sync_error_bound_s=.001, resolve_orientation=True)
    assert observations == [times[1], times[2], times[1] + 3]
    assert result.orientation is not None and result.orientation.second_rotated
    assert result.first.poses[0] is result.second.poses[0] is result.first.poses[1] is None
    assert result.first.poses[12].fitted_at_s == times[12]
    assert result.second.poses[12] is result.second.poses[1]
    assert len(result.points) == len(times) - 2
    np.testing.assert_allclose([point.xyz_m for point in result.points], truth[2:], atol=.045)


@pytest.mark.parametrize(("second_eye", "decode"), [((22, 4, 7), False), ((19.5, 12, 6.5), True)])
def test_stereo_uses_oblique_fallback_only_on_selected_initialization_frame(second_eye, decode, monkeypatch, tmp_path):
    import shutil
    import subprocess

    from opencourtvision.ffmpeg import ffmpeg_bin
    from opencourtvision.research.unconstrained import court_bootstrap
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court
    from opencourtvision.research.unconstrained.court_video import court_view_from_video

    if decode and not shutil.which(ffmpeg_bin()):
        pytest.skip("requires FFmpeg")
    fallback_times = []
    fallback = court_bootstrap.initialize_court_pose_from_oblique_frame

    def record_fallback(frame, **kwargs):
        fallback_times.append(kwargs["t_s"])
        return fallback(frame, **kwargs)

    monkeypatch.setattr(court_bootstrap, "initialize_court_pose_from_oblique_frame", record_fallback)
    times = np.arange(24) / 24
    truth = np.column_stack((3 + 3 * times, 6 + 8 * times, 2 + 0.4 * np.sin(times)))
    views = []
    for eye, delay in (((2, -12, 6), 0.), (second_eye, 3.)):
        camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
        frame = render_cord_scene(camera, "doubles")
        if decode and delay:
            path = tmp_path / "side-on.mkv"
            subprocess.run([
                ffmpeg_bin(), "-nostdin", "-v", "error",
                "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono:d=4",
                "-itsoffset", str(delay), "-f", "rawvideo", "-pixel_format", "gray",
                "-video_size", "1280x720", "-framerate", "24", "-i", "pipe:0", "-map", "1:v", "-map", "0:a",
                "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-c:a", "pcm_s16le", str(path),
            ], check=True, input=frame.tobytes() * len(times))

            def observe(t_s, gray):
                index = round((t_s - delay) * 24)
                return CourtSample(t_s, tuple(camera.project(truth[index])), paint_frame=gray if index == 0 else None)

            views.append(court_view_from_video(
                path, intrinsics=camera.K, image_size=SIZE, window_s=(delay, delay + 1), offset_s=-delay,
                auto_initialize=True, support_layout="doubles", observe=observe,
            ))
            continue
        proxy = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        samples = [CourtSample(t + delay, tuple(camera.project(point)), paint_frame=frame if i == 0 else None)
                   for i, (t, point) in enumerate(zip(times, truth))]
        views.append(CourtView(samples, np.repeat(proxy[None], len(times), axis=0), camera.K, SIZE, -delay,
                               support_layout="doubles", auto_initialize=True))

    result = reconstruct_court(*views, sync_error_bound_s=.001, resolve_orientation=True)
    assert fallback_times == [3.]
    assert result.orientation is not None and len(result.points) == len(times)
    np.testing.assert_allclose([point.xyz_m for point in result.points], truth, atol=.03)


@pytest.mark.parametrize("eye", [(2, -12, 6), (22, 4, 7), (-12, 3, 7)])
@pytest.mark.parametrize("layout", ["singles", "doubles"])
def test_oriented_paint_finds_cord_supports_without_clicked_pixels(eye, layout):
    camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    seed = np.array([[1, 0, 3], [0, 1, -2], [0, 0, 1]]) @ camera.P[:, (0, 1, 3)]
    scene = render_cord_scene(camera, layout)
    fit = net_posts.initialize_court_pose_from_oriented_paint(scene, seed, intrinsics=camera.K, t_s=3, support_layout=layout)

    assert fit is not None and fit.fitted_at_s == 3
    held_out = [[2, 4, .5], [4, 12, 2], [8, 19, 2.5]]
    np.testing.assert_allclose(fit.camera.project(held_out), camera.project(held_out), atol=0.8)


def _side_on_pose(camera, frame, layout):
    return net_posts.initialize_court_pose_from_oriented_paint(
        frame, camera.P[:, (0, 1, 3)], intrinsics=camera.K, t_s=2.5, support_layout=layout,
    )


@pytest.mark.parametrize("layout", ["singles", "doubles"])
@pytest.mark.parametrize("y", [11.45, 12, 12.35])
def test_oriented_paint_verifies_side_on_court_with_visible_cap_foot_and_tape(y, layout, monkeypatch):
    camera = physics3d.Camera.look_at((19.5, y, 6.5), TARGET, 900, SIZE)
    frame = render_cord_scene(camera, layout, posts=(1,))

    def unexpected_cord_fit(*args, **kwargs):
        pytest.fail("side-on cap must not be treated as a labelled cord correspondence")

    monkeypatch.setattr(net_posts, "fit_court_pose", unexpected_cord_fit)
    pose = _side_on_pose(camera, frame, layout)
    assert pose is not None and pose.fitted_at_s == 2.5
    assert pose.max_reprojection_px <= 3
    held_out = [[2, 4, .5], [4, 12, 2], [8, 19, 2.5]]
    np.testing.assert_allclose(pose.camera.project(held_out), camera.project(held_out), atol=.4)


@pytest.mark.parametrize("case", ["no tape", "no shaft", "truncated", "occluded cap", "broken shaft"])
def test_side_on_court_withholds_without_separate_tape_and_continuous_shaft(case):
    camera = physics3d.Camera.look_at((19.5, 12, 6.5), TARGET, 900, SIZE)
    frame = render_cord_scene(camera, "doubles", tape=case != "no tape",
                              posts=() if case == "no shaft" else (1,),
                              shaft_fraction=.8 if case == "truncated" else 1.)
    if case == "occluded cap":
        support = COURT_LANDMARKS["net_right_doubles_support"]
        x, y = np.rint(camera.project(support)).astype(int)
        frame[y - 5:y + 4, x - 8:x + 9] = 85
    if case == "broken shaft":
        support = COURT_LANDMARKS["net_right_doubles_support"]
        x, y = np.rint(camera.project(np.asarray(support) * [1, 1, .5])).astype(int)
        frame[y - 4:y + 5, x - 8:x + 9] = 85
    assert _side_on_pose(camera, frame, "doubles") is None


@pytest.mark.parametrize("layout", ["singles", "doubles"])
def test_side_on_far_shaft_cannot_supply_the_tape_check(layout):
    camera = physics3d.Camera.look_at((19.5, 12, 6.5), TARGET, 900, SIZE)
    frame = render_markings(camera)
    far_shaft = np.asarray([COURT_LANDMARKS[f"net_left_{layout}_support"]])
    render_support_posts(
        frame, camera.project(far_shaft + [0, 0, .025]), camera.project(far_shaft * [1, 1, 0]), [225],
    )
    # The projected inward tape search overlaps this bright far shaft.
    assert _side_on_pose(camera, frame, layout) is None


@pytest.mark.parametrize(("height_offset", "support_shift", "accepted"), [
    (0, (0, 0, 0), True),
    (.025, (0, 0, 0), True),
    (-.04, (0, 0, 0), False),
    (.06, (0, 0, 0), False),
    (.025, (.25, 0, 0), False),
    (.025, (0, .25, 0), False),
])
def test_side_on_shaft_cap_obeys_height_interval_and_support_location(height_offset, support_shift, accepted):
    camera = physics3d.Camera.look_at((19.5, 12, 6.5), TARGET, 900, SIZE)
    frame = render_cord_scene(camera, "doubles", posts=())
    shaft = np.array([COURT_LANDMARKS["net_right_doubles_support"]]) + support_shift
    render_support_posts(
        frame, camera.project(shaft + [0, 0, height_offset]), camera.project(shaft * [1, 1, 0]), [225],
    )
    assert (_side_on_pose(camera, frame, "doubles") is not None) is accepted


@pytest.mark.parametrize("case", ["no tape", "no posts", "truncated shaft", "wrong layout"])
def test_oriented_paint_withholds_calibration_without_corroborating_net_evidence(case):
    camera = physics3d.Camera.look_at((22, 4, 7), TARGET, 900, SIZE)
    frame = render_cord_scene(
        camera, "doubles", tape=case != "no tape", posts=() if case == "no posts" else (0, 1),
        shaft_fraction=0.58 if case == "truncated shaft" else 1.0,
    )
    layout = "singles" if case == "wrong layout" else "doubles"
    pose = net_posts.initialize_court_pose_from_oriented_paint(
        frame, camera.P[:, (0, 1, 3)], intrinsics=camera.K, t_s=3, support_layout=layout,
    )
    assert pose is None


def test_paint_initializer_rejects_a_tape_like_stripe_detached_from_the_shaft():
    camera = physics3d.Camera.look_at([22, 4, 7], TARGET, 900, SIZE)
    frame = render_cord_scene(camera, "doubles", tape=False, posts=(1,))
    right_support = np.array(COURT_LANDMARKS["net_right_doubles_support"])
    stripe = right_support + np.array([0.75, 2.25])[:, None] * [-1, 0, -0.045]
    pixels = np.rint(camera.project(stripe)).astype(np.int32)
    cv2.line(frame, tuple(pixels[0]), tuple(pixels[1]), 235, 2, cv2.LINE_AA)

    assert net_posts.initialize_court_pose_from_oriented_paint(
        frame, camera.P[:, (0, 1, 3)], intrinsics=camera.K, t_s=3, support_layout="doubles",
    ) is None


def test_timeline_can_initialize_from_a_single_visible_shaft_and_an_oriented_seed():
    camera = physics3d.Camera.look_at([22, 4, 7], TARGET, 900, SIZE)
    image = render_cord_scene(camera, "doubles", posts=(0,))
    motion = dict(offset=[[0, 0]] * 4, reliable=[True] * 4, unstable=[False] * 4, events=[])
    poses = fit_view_timeline(
        [0, 1, 2, 3], [None] * 4, motion, intrinsics=camera.K, image_size=SIZE,
        paint_frames=[image, None, None, None], motion_image_size=SIZE,
        oriented_seeds=[camera.P[:, (0, 1, 3)], None, camera.P[:, (0, 1, 3)], None], support_layout="doubles",
    )

    assert poses[0] is not None and poses[1] is poses[0]
    assert poses[2:] == [None, None]


def test_stereo_uses_cameras_initialized_without_labelled_cord_pixels():
    from opencourtvision.research.unconstrained.court_observations import ViewObservation
    from opencourtvision.research.unconstrained.court_tracks import triangulate_tracks

    times = np.arange(24) / 60
    truth = np.c_[4 + 5 * times, 7 + 12 * times, 2 + times]
    track = []
    for eye, delay in [((2, -12, 6), 1.0), ((22, 4, 7), 3.0)]:
        camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
        frame = render_cord_scene(camera, "doubles")
        pose = net_posts.initialize_court_pose_from_oriented_paint(
            frame, camera.P[:, (0, 1, 3)], intrinsics=camera.K, t_s=delay, support_layout="doubles",
        )
        assert pose is not None
        track.append([ViewObservation(t + delay, tuple(uv), pose) for t, uv in zip(times, camera.project(truth))])

    points = triangulate_tracks(*track, first_offset_s=-1.0, second_offset_s=-3.0, sync_error_bound_s=0.001)
    np.testing.assert_allclose([point.t_s for point in points], times, atol=1e-12)
    np.testing.assert_allclose([point.xyz_m for point in points], truth, atol=0.02)

@pytest.mark.parametrize("eye", [(19.5, 12, 6.5), (-9, 13.4, 7), (22, 4, 7), (-12, 3, 7)])
@pytest.mark.parametrize("tones", [(30, 220), (195, 225)])
def test_visible_posts_propose_a_foot_for_oblique_calibration(eye, tones):
    camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    names = ("net_left_doubles_support", "net_right_doubles_support")
    world = np.array([COURT_LANDMARKS[name] for name in names])
    tops = camera.project(world)
    gray = render_markings(camera)
    render_support_posts(gray, tops, camera.project(world * [1, 1, 0]), tones)
    measured = tops + np.random.default_rng(4).normal(0, 0.6, tops.shape)

    pose = net_posts.initialize_court_pose_from_visible_posts(
        gray, dict(zip(names, measured)), intrinsics=camera.K, t_s=5,
    )

    assert pose is not None and pose.fitted_at_s == 5
    held_out = [[3, 4, 0], [7, 16, 0], [4, 12, 2], [5, 10, 1], [6, 19, 2.5]]
    np.testing.assert_allclose(pose.camera.project(held_out), camera.project(held_out), atol=1.25)


@pytest.mark.parametrize("visible_post", [None, 0, 1])
def test_visible_post_edges_can_be_traced_below_connected_net_tape(visible_post):
    camera = physics3d.Camera.look_at([22, 4, 7], TARGET, 900, SIZE)
    names = ("net_left_doubles_support", "net_right_doubles_support")
    world = np.array([COURT_LANDMARKS[name] for name in names])
    tops, feet = camera.project(world), camera.project(world * [1, 1, 0])
    gray = render_markings(camera)
    tape = np.linspace(world[0], world[1], 40)
    tape[:, 2] -= 0.16 * (1 - np.linspace(-1, 1, len(tape))**2)
    for point in tape[2:-2:3]:
        top, bottom = np.rint(camera.project([point, point * [1, 1, 0]])).astype(int)
        cv2.line(gray, tuple(top), tuple(bottom), 61, 1, cv2.LINE_AA)
    cv2.polylines(gray, [np.rint(camera.project(tape)).astype(np.int32)], False, 221, 3, cv2.LINE_AA)
    visible = [0, 1] if visible_post is None else [visible_post]
    tones = (30, 220)
    render_support_posts(gray, tops[visible], feet[visible], [tones[i] for i in visible])

    pose = net_posts.initialize_court_pose_from_visible_posts(gray, dict(zip(names, tops)), intrinsics=camera.K, t_s=0)

    assert pose is not None
    point = [5, 10, 1]
    np.testing.assert_allclose(pose.camera.project(point), camera.project(point), atol=1.25)


@pytest.mark.parametrize("case", ["truncated", "tape_only", "cropped"])
def test_visible_posts_abstain_when_the_shaft_cannot_support_a_pose(case):
    camera = physics3d.Camera.look_at([19.5, 12, 6.5], TARGET, 900, SIZE)
    names = ("net_left_doubles_support", "net_right_doubles_support")
    world = np.array([COURT_LANDMARKS[name] for name in names])
    tops, feet = camera.project(world), camera.project(world * [1, 1, 0])
    gray = render_markings(camera)
    if case == "tape_only":
        start, end = (tuple(point) for point in np.rint(tops).astype(int))
        cv2.line(gray, start, end, 215, 5, cv2.LINE_AA)
    else:
        render_support_posts(gray, tops, feet, [30, 220], fraction=0.65)
        if case == "cropped":
            gray = gray[:int(max(tops[:, 1])) + 7]

    pose = net_posts.initialize_court_pose_from_visible_posts(gray, dict(zip(names, tops)), intrinsics=camera.K, t_s=0)
    assert pose is None


def test_visible_posts_abstain_when_independent_foot_fits_disagree(monkeypatch):
    camera = physics3d.Camera.look_at([19.5, 12, 6.5], TARGET, 900, SIZE)
    displaced = physics3d.Camera.look_at([19.5, 15, 6.5], TARGET, 900, SIZE)
    names = ("net_left_doubles_support", "net_right_doubles_support")
    fits = dict(zip(names, (camera, displaced)))
    support_pixels = {name: camera.project(COURT_LANDMARKS[name]) for name in names}
    monkeypatch.setattr(net_posts, "_post_foot", lambda gray, top, detector: np.array([640., 600.]))
    monkeypatch.setattr(net_posts, "initialize_court_pose_from_net_anchors",
                        lambda *args, foot_support, **kwargs: court_calibration.CourtPose(fits[foot_support], 0, 0.2))

    pose = net_posts.initialize_court_pose_from_visible_posts(render_markings(camera), support_pixels, intrinsics=camera.K, t_s=0)
    assert pose is None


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


def test_visible_posts_initialize_and_restore_stereo_after_a_camera_bump():
    from opencourtvision.research.unconstrained.court_calibration import CourtPose
    from opencourtvision.research.unconstrained.court_observations import ViewObservation
    from opencourtvision.research.unconstrained.court_tracks import triangulate_tracks

    eye = (19.5, 12, 6.5)
    fixed = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    moved = physics3d.Camera.look_at(eye, np.array(TARGET) + [0, 1.5, 0], 900, SIZE)
    names = ("net_left_doubles_support", "net_right_doubles_support")
    world = np.array([COURT_LANDMARKS[name] for name in names])
    fixed_frame, moved_frame = map(render_markings, (fixed, moved))
    for image, camera in ((fixed_frame, fixed), (moved_frame, moved)):
        render_support_posts(image, camera.project(world), camera.project(world * [1, 1, 0]), (30, 220))

    motion_size = (160, 90)
    a, b = (cv2.resize(frame, motion_size, interpolation=cv2.INTER_AREA) for frame in (fixed_frame, moved_frame))
    times = np.arange(120) / 6
    source_times = times + 3
    motion = camera_motion.analyze([a] * 60 + [b] * 60, source_times)
    assert motion["events"][0][1] == "bump"

    frames = PaintFrames([None] * len(times))
    supports = [None] * len(times)
    for i, camera, image in (
        (0, fixed, fixed_frame), (30, fixed, fixed_frame), (60, moved, moved_frame),
        (84, moved, render_markings(moved)), (90, moved, moved_frame), (100, moved, None),
    ):
        frames[i] = image
        supports[i] = dict(zip(names, camera.project(world)))
    poses = fit_view_timeline(source_times, [None] * len(times), motion, intrinsics=fixed.K, image_size=SIZE,
                              paint_frames=frames, motion_image_size=motion_size, net_supports=supports)
    assert 60 not in frames.reads  # Unreliable exposures never seed a pose.
    assert frames.reads.count(90) == 1
    assert poses[0] is not None and poses[0].fitted_at_s == source_times[0]
    assert all(pose is None for pose in poses[60:90])
    assert poses[90] is not None and poses[90].fitted_at_s == source_times[90]
    assert poses[100] is None

    lead = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    ball = [5, 8, 2]
    selected = (59, 60, 84, 89, 90, 99, 100)
    first = [ViewObservation(times[i], lead.project(ball), CourtPose(lead, times[i], 0.0)) for i in selected]
    second = [
        ViewObservation(source_times[i], (fixed if i < 60 else moved).project(ball), poses[i])
        for i in selected
    ]
    points = triangulate_tracks(first, second, first_offset_s=0, second_offset_s=-3, sync_error_bound_s=0.001)
    np.testing.assert_allclose([point.t_s for point in points], times[[59, 90, 99]], atol=1e-12)
    np.testing.assert_allclose([point.xyz_m for point in points], [ball] * 3, atol=0.02)

    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court

    lead_proxy = cv2.resize(render_markings(lead), motion_size, interpolation=cv2.INTER_AREA)
    lead_labels = {name: tuple(lead.project(xyz)) for name, xyz in COURT_LANDMARKS.items()}
    lead_samples = [
        CourtSample(float(t), tuple(lead.project(ball)) if i in selected else None,
                    landmarks=lead_labels if i % 24 == 0 else None)
        for i, t in enumerate(times)
    ]
    side_samples = [
        CourtSample(
            float(t), tuple((fixed if i < 60 else moved).project(ball)) if i in selected else None,
            paint_frame=frame, net_supports=support,
        )
        for i, (t, frame, support) in enumerate(zip(source_times, frames, supports))
    ]
    result = reconstruct_court(
        CourtView(lead_samples, np.repeat(lead_proxy[None], len(times), axis=0), lead.K, SIZE, 0.0),
        CourtView(side_samples, np.array([a] * 60 + [b] * 60), fixed.K, SIZE, -3.0),
        sync_error_bound_s=0.001,
    )
    np.testing.assert_allclose([point.t_s for point in result.points], times[[59, 90, 99]], atol=1e-12)
    np.testing.assert_allclose([point.xyz_m for point in result.points], [ball] * 3, atol=0.02)


@pytest.mark.parametrize("use_verified_clock", [False, True])
def test_stereo_reconstruction_aligns_short_views_and_supplies_a_flight_anchor(use_verified_clock):
    from opencourtvision.research.unconstrained.clock_bound import VisualSyncEvent, bound_visual_sync
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court

    size = (160, 90)
    initial, velocity = np.array([5, 8, 2]), np.array([2, 14, 3])
    times = np.arange(4) / 60
    truth = initial + np.outer(times, velocity) + 0.5 * np.outer(times**2, physics3d.G)
    views = []
    for eye, delay in (((2, -15, 6), 1.0), ((19.5, 12, 6.5), 3.0)):
        camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
        proxy = cv2.resize(render_markings(camera), size, interpolation=cv2.INTER_AREA)
        labels = {name: camera.project(xyz) for name, xyz in COURT_LANDMARKS.items()}
        samples = [
            CourtSample(float(t + delay), tuple(camera.project(point)), landmarks=labels if i == 0 else None)
            for i, (t, point) in enumerate(zip(times, truth))
        ]
        views.append(CourtView(samples, np.repeat(proxy[None], len(times), axis=0), camera.K, SIZE, -delay))

    if use_verified_clock:
        second = replace(views[1], offset_s=9.0)  # Stale coarse offset.
        marker = VisualSyncEvent((1.9998, 2.0002), (4.9998, 5.0002))
        interval = (second.samples[0].t_s, second.samples[-1].t_s)
        clock = bound_visual_sync([marker], source_interval_s=interval, max_relative_drift=0)
        result = reconstruct_court(views[0], second, verified_clock=clock)
        assert result.verified_clock is clock
        assert second.offset_s == 9.0
        assert result.second.poses[0].fitted_at_s == 3.0
        wide = reconstruct_court(views[0], second, verified_clock=replace(clock, sync_error_bound_s=0.016))
        assert wide.points == () and wide.second.poses[0] is not None
    else:
        result = reconstruct_court(*views, sync_error_bound_s=0.001)
        assert result.verified_clock is None
    withheld = reconstruct_court(*views)
    np.testing.assert_allclose([point.t_s for point in result.points], times, atol=1e-12)
    np.testing.assert_allclose([point.xyz_m for point in result.points], truth, atol=1e-6)
    assert withheld.points == ()
    assert withheld.first.poses[-1].fitted_at_s == pytest.approx(1.0)

    camera = result.first.poses[0].camera
    uv = [sample.ball_px for sample in views[0].samples]
    anchor = result.points[2].flight_anchor(reference_t_s=0.0, weight=50)
    fitted = physics3d.ballistic_dlt(camera, times, np.array(uv), anchor=anchor)
    np.testing.assert_allclose(fitted, np.r_[initial, velocity], atol=1e-6)


@pytest.mark.parametrize("times", [(2.999, 4.0), (3.0, 4.001)])
def test_stereo_rejects_an_out_of_range_clock_before_fitting(times):
    from opencourtvision.research.unconstrained.clock_bound import VerifiedClockOffset
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court

    second = CourtView([CourtSample(t) for t in times], np.empty(0), np.eye(3), SIZE, -3)
    clock = VerifiedClockOffset(-3, 0.001, (3, 4))

    with pytest.raises(ValueError, match="cover every sample"):
        reconstruct_court(second, second, verified_clock=clock)
    with pytest.raises(ValueError, match="verified clock or a scalar"):
        reconstruct_court(second, second, verified_clock=clock, sync_error_bound_s=0.001)


def test_stereo_analysis_records_only_measured_net_height_and_in_play_format():
    from opencourtvision.research.unconstrained.clock_bound import VerifiedClockOffset
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court

    lead = physics3d.Camera.look_at([5.485, -25, 14], TARGET, 850, SIZE)
    side = physics3d.Camera.look_at([14, 3, 4.8], TARGET, 950, SIZE)
    height = 0.83
    net_frame = render_markings(side)
    x = np.linspace(-0.91, 11.88, 100)
    tape = np.c_[x, np.full_like(x, TARGET[1]), height + 0.002 * (x - TARGET[0]) ** 2]
    cv2.polylines(net_frame, [np.rint(side.project(tape)).astype(np.int32)], False, 230, 2, cv2.LINE_AA)
    feet = lead.ground_to_image([(3, -1), (7, 24), (-2, TARGET[1] - 1)])
    boxes = np.column_stack((feet[:, 0] - 6, feet[:, 1] - 24, feet[:, 0] + 6, feet[:, 1]))
    times = np.arange(7) * 0.5
    views = []
    for camera, delay in ((lead, 1.0), (side, 3.0)):
        paint = render_markings(camera)
        proxy = cv2.resize(paint, (160, 90), interpolation=cv2.INTER_AREA)
        labels = {name: camera.project(xyz) for name, xyz in COURT_LANDMARKS.items()}
        samples = [
            CourtSample(
                float(t + delay), landmarks=labels if i == 0 else None,
                net_frame=(net_frame if i == 2 else paint) if camera is side and i in (2, 3) else None,
                player_boxes_px=boxes if camera is lead else None,
            )
            for i, t in enumerate(times)
        ]
        views.append(CourtView(samples, np.repeat(proxy[None], len(times), axis=0), camera.K, SIZE, -delay))

    result = reconstruct_court(*views, sync_error_bound_s=None, configured_format="doubles")
    estimate, = result.second.net_heights
    assert (estimate.t_s, estimate.height_m) == pytest.approx((1.0, height), abs=0.015)
    clock = VerifiedClockOffset(-3.0, 0.001, (3.0, 6.0))
    verified = reconstruct_court(views[0], replace(views[1], offset_s=0.0), verified_clock=clock)
    assert verified.second.net_heights == result.second.net_heights
    assert result.first.net_heights == ()
    assert result.first.observed_format == result.tennis_format == "singles"
    assert result.second.observed_format is None
    assert result.points == ()


def _reconstruct_measured_net_crossing(heights, *, gap=False, stale=False, x_offset=.04):
    from opencourtvision.research.unconstrained.clock_bound import VerifiedClockOffset
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court

    times = np.array([.96, .98, 1.02, 1.04])
    if stale:
        times = np.r_[.2, times]
    truth = np.column_stack((TARGET[0] + x_offset + (times - 1) * .3, TARGET[1] + (times - 1) * 15, .94 - (times - 1) * .5))
    cameras = (
        physics3d.Camera.look_at([2, -12, 6], TARGET, 900, SIZE),
        physics3d.Camera.look_at([14, 3, 4.8], TARGET, 950, SIZE),
    )
    views = []
    for camera, delay, height in zip(cameras, (0., 3.), heights):
        frame = render_cord_scene(camera, "doubles", height=height)
        proxy = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        labels = {name: camera.project(xyz) for name, xyz in COURT_LANDMARKS.items()}
        samples = [
            CourtSample(
                t + delay, ball_px=tuple(camera.project(xyz)) if t > .9 and not (gap and t in (.98, 1.02)) else None,
                net_frame=frame if i == 0 else None, landmarks=labels if i == 0 else None,
            )
            for i, (t, xyz) in enumerate(zip(times, truth))
        ]
        views.append(CourtView(samples, np.repeat(proxy[None], len(times), axis=0), camera.K, SIZE, 0.))
    return reconstruct_court(*views, verified_clock=VerifiedClockOffset(-3., .001, (3., 5.)))


@pytest.mark.parametrize("height", [.83, 1.03])
def test_stereo_crossing_uses_rendered_tape_height_on_both_clocks(height):
    from opencourtvision.research.unconstrained.net_clearance import centre_net_clearances

    result = _reconstruct_measured_net_crossing((height, height))
    clearance, = centre_net_clearances(result)
    assert clearance.t_s == pytest.approx(1.)
    assert clearance.sample_window_s == pytest.approx((.98, 1.02))
    assert clearance.first_tape.t_s == pytest.approx(.96)
    assert clearance.second_tape.t_s == pytest.approx(.96)
    assert clearance.tape_height_m == pytest.approx(height, abs=.01)
    assert clearance.clearance_m == pytest.approx(.94 - physics3d.TENNIS.radius - height, abs=.01)


@pytest.mark.parametrize(("heights", "options"), [
    ((.83, 1.03), {}),
    ((.83, .83), {"stale": True}),
    ((.83, .83), {"gap": True}),
    ((.83, .83), {"x_offset": .6}),
])
def test_stereo_net_clearance_withholds_with_insufficient_crossing_evidence(heights, options):
    from opencourtvision.research.unconstrained.net_clearance import centre_net_clearances

    result = _reconstruct_measured_net_crossing(heights, **options)
    assert len(result.points) >= 2
    assert centre_net_clearances(result) == ()


def test_stereo_recovers_local_court_seeds_after_motion_and_resolves_second_end():
    from opencourtvision.research.unconstrained.clock_bound import VisualSyncEvent, bound_visual_sync
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court

    image_size = (160, 90)
    times = np.arange(120) / 6
    lead = physics3d.Camera.look_at([2, -12, 6], TARGET, 900, SIZE)
    side = physics3d.Camera.look_at([22, 4, 7], TARGET, 900, SIZE)
    moved = physics3d.Camera.look_at(side.centre, np.array(TARGET) + [0, 1.5, 0], 900, SIZE)
    half_turn = np.array([[-1., 0., physics3d.COURT_W], [0., -1., physics3d.COURT_L], [0., 0., 1.]])
    seed_shift = np.array([[1., 0., 2.], [0., 1., -1.], [0., 0., 1.]])
    fixtures = [render_cord_scene(camera, "doubles") for camera in (lead, side, moved)]
    first_frame, fixed_frame, moved_frame = fixtures
    a, b, c = (cv2.resize(frame, image_size, interpolation=cv2.INTER_AREA) for frame in fixtures)
    phase = (np.arange(len(times)) % 30) / 6
    truth = np.column_stack((3 + 0.45 * phase, 6 + 3.0 * phase, 2 + 0.4 * np.sin(phase)))
    selected = [*range(34, 46), 60, 84, *range(90, 105)]
    just_paint = render_markings(moved)
    seed_frames = {0: fixed_frame, 30: fixed_frame, 60: moved_frame, 84: just_paint, 90: moved_frame}
    first = []
    second = []
    for i, (t, point) in enumerate(zip(times, truth)):
        current = side if i < 60 else moved
        first_seed = seed_shift @ lead.P[:, (0, 1, 3)] if i % 24 == 0 else None
        second_frame = seed_frames.get(i)
        second_seed = seed_shift @ current.P[:, (0, 1, 3)] @ half_turn if second_frame is not None else None
        first.append(CourtSample(
            float(t + 1.25), tuple(lead.project(point)) if i in selected else None,
            paint_frame=first_frame if first_seed is not None else None, local_court_seed=first_seed,
        ))
        second.append(CourtSample(
            float(t + 3), tuple(current.project(point)) if i in selected else None,
            paint_frame=second_frame, local_court_seed=second_seed,
        ))

    host = CourtView(first, np.repeat(a[None], len(times), axis=0), lead.K, SIZE, -1.25, support_layout="doubles")
    guest = CourtView(second, np.array([b] * 60 + [c] * 60), side.K, SIZE, -3.0, support_layout="doubles")
    span = (second[0].t_s, second[-1].t_s)
    markers = [VisualSyncEvent((t - 3.0001, t - 2.9999), (t - 0.0001, t + 0.0001)) for t in span]
    clock = bound_visual_sync(markers, source_interval_s=span, max_relative_drift=0.00005)
    assert clock is not None and clock.sync_error_bound_s < 0.001

    result = reconstruct_court(host, replace(guest, offset_s=-1.7), verified_clock=clock, resolve_orientation=True)

    assert result.verified_clock is clock
    assert result.first.poses[0] is not None
    assert result.second.poses[0] is not None
    assert all(pose is None for pose in result.second.poses[60:90])
    assert result.second.poses[90].fitted_at_s == pytest.approx(times[90] + 3)
    assert result.orientation is not None and result.orientation.second_rotated
    assert result.second.observed_format is result.tennis_format is None  # Supports identify geometry only.
    wanted = [i for i in selected if i not in (60, 84)]
    assert result.orientation.eligible_pairs == len(wanted)
    np.testing.assert_allclose([point.t_s for point in result.points], times[wanted], atol=1e-12)
    np.testing.assert_allclose([point.xyz_m for point in result.points], truth[wanted], atol=0.04)

    # The corrected pose also projects directly from the returned 3D frame.
    test_point = truth[90]
    np.testing.assert_allclose(result.second.poses[90].camera.project(test_point), moved.project(test_point), atol=0.8)
    assert result.second.poses[91] is result.second.poses[90]


def test_local_seed_reconstruction_withholds_stereo_when_either_end_is_plausible():
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court

    times = np.arange(9) / 30
    truth = np.column_stack((np.full(len(times), TARGET[0]), np.full(len(times), TARGET[1]), 1.0 + times))
    views = []
    for eye, delay in (((2, -12, 6), 1.25), ((22, 4, 7), 3.0)):
        camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
        frame = render_cord_scene(camera, "doubles")
        proxy = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        samples = [
            CourtSample(float(t + delay), tuple(camera.project(point)),
                        paint_frame=frame if i == 0 else None,
                        local_court_seed=camera.P[:, (0, 1, 3)] if i == 0 else None)
            for i, (t, point) in enumerate(zip(times, truth))
        ]
        views.append(CourtView(samples, np.repeat(proxy[None], len(times), axis=0), camera.K, SIZE, -delay,
                               support_layout="doubles"))

    shared = reconstruct_court(*views, sync_error_bound_s=0.001)
    assert shared.orientation is None and len(shared.points) == len(times)
    with pytest.raises(ValueError, match="support layout"):
        reconstruct_court(views[0], replace(views[1], support_layout=None), sync_error_bound_s=0.001)

    either_end = reconstruct_court(*views, sync_error_bound_s=0.001, resolve_orientation=True)
    unknown_clock = reconstruct_court(*views, sync_error_bound_s=None, resolve_orientation=True)
    for result in (either_end, unknown_clock):
        assert result.orientation is None and result.points == ()
        assert result.first.poses[-1] is not None and result.second.poses[-1] is not None


def test_stereo_triangulates_ball_engine_observations_on_native_video_clock(tmp_path):
    import shutil
    import subprocess

    from opencourtvision.ball.tracker import BallEngine
    from opencourtvision.ffmpeg import ffmpeg_bin
    from opencourtvision.research.unconstrained.clock_bound import VerifiedClockOffset
    from opencourtvision.research.unconstrained.court_ball import ball_engine_positions
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, reconstruct_court
    from opencourtvision.research.unconstrained.court_video import court_view_from_video

    if not shutil.which(ffmpeg_bin()):
        pytest.skip("requires FFmpeg")
    fps = 30
    size = (640, 360)
    times = np.arange(36) / fps
    truth = np.column_stack((3.5 + 4.3 * times, 4 + 13 * times, 1.55 + 5 * times - 4.905 * times**2))
    views = []
    detector_clocks = []
    for eye, delay in (((2, -12, 6), 0.), ((22, 4, 7), 1.4)):
        camera = physics3d.Camera.look_at(eye, TARGET, 450, size)
        high_res = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
        gray = cv2.resize(render_cord_scene(high_res, "doubles"), size, interpolation=cv2.INTER_AREA)
        background = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        path = tmp_path / f"ball-{delay}.mkv"
        command = [
            ffmpeg_bin(), "-nostdin", "-v", "error",
            "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono:d=3", "-itsoffset", str(delay),
            "-f", "rawvideo", "-pixel_format", "bgr24", "-video_size", "640x360", "-framerate", str(fps),
            "-i", "pipe:0", "-map", "1:v", "-map", "0:a", "-c:v", "ffv1", "-c:a", "pcm_s16le", str(path),
        ]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
            for i, px in enumerate(camera.project(truth)):
                frame = background.copy()
                if delay == 0 or i not in (16, 17, 18):
                    cv2.circle(frame, tuple(np.rint(px).astype(int)), 3, (0, 255, 255), -1)
                proc.stdin.write(frame.tobytes())
            proc.stdin.close()
            assert proc.wait() == 0

        def observe(t_s, frame):
            return CourtSample(t_s, paint_frame=frame if abs(t_s - delay) < .001 else None)

        def detect(timestamps, frames):
            detector_clocks.append(timestamps)
            engine = BallEngine(reacquire="hsv_full", use_live_filter=False, fps=fps, t0=timestamps[0])
            return ball_engine_positions(engine, timestamps, frames)

        views.append(court_view_from_video(
            path, intrinsics=camera.K, image_size=size, window_s=(delay, delay + 1.2), offset_s=-delay,
            observe=observe, detect_balls=detect, support_layout="doubles", auto_initialize=True,
        ))

    assert [sum(s.ball_px is not None for s in view.samples) for view in views] == [34, 31]
    assert [clock[0] for clock in detector_clocks] == pytest.approx([0., 1.4])
    assert detector_clocks == [tuple(s.t_s for s in view.samples) for view in views]
    assert [views[1].samples[i].ball_px for i in (16, 17, 18)] == [None, None, None]

    clock = VerifiedClockOffset(-1.4, .001, (1.4, 2.6))
    result = reconstruct_court(*views, verified_clock=clock, resolve_orientation=True)
    wanted = [*range(2, 16), *range(19, 36)]
    assert result.verified_clock == clock
    assert result.orientation is not None
    assert result.first.poses[0] is not None and result.second.poses[0] is not None
    np.testing.assert_allclose([point.t_s for point in result.points], times[wanted], atol=.001)
    errors = np.linalg.norm(np.array([point.xyz_m for point in result.points]) - truth[wanted], axis=1)
    assert errors.max() < .08


def test_decoded_stereo_withholds_points_at_bump_until_fresh_paint(tmp_path):
    import shutil
    import subprocess

    from opencourtvision.ffmpeg import ffmpeg_bin
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court
    from opencourtvision.research.unconstrained.court_video import court_view_from_video

    if not shutil.which(ffmpeg_bin()):
        pytest.skip("requires FFmpeg")
    lead = physics3d.Camera.look_at([2, -12, 6], TARGET, 900, SIZE)
    side = physics3d.Camera.look_at([22, 4, 7], TARGET, 900, SIZE)
    moved = physics3d.Camera.look_at(side.centre, np.array(TARGET) + [0, 1.5, 0], 900, SIZE)
    fixed_frame, moved_frame = (render_cord_scene(camera, "doubles") for camera in (side, moved))
    path = tmp_path / "camera bump.mkv"
    frames = fixed_frame.tobytes() * 60 + moved_frame.tobytes() * 60
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error",
        "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono:d=23",
        "-itsoffset", "3", "-f", "rawvideo", "-pixel_format", "gray",
        "-video_size", "1280x720", "-framerate", "6", "-i", "pipe:0",
        "-map", "1:v", "-map", "0:a", "-c:v", "libx264", "-preset", "ultrafast",
        "-qp", "0", "-c:a", "pcm_s16le", str(path),
    ], check=True, input=frames)
    del frames

    ball = [5., 8., 2.]
    selected = {59, 60, 84, 90, 99}

    def observe(t_s, gray):
        i = round((t_s - 3) * 6)
        camera = side if i < 60 else moved
        seed = camera.P[:, (0, 1, 3)] if i in (0, 30, 60, 90) else None
        return CourtSample(
            t_s, tuple(camera.project(ball)) if i in selected else None,
            paint_frame=gray if seed is not None else None, local_court_seed=seed,
        )

    guest = court_view_from_video(path, intrinsics=side.K, image_size=SIZE, window_s=(3., 23.),
                                  offset_s=-3., support_layout="doubles", observe=observe)
    assert len(guest.samples) == 120
    np.testing.assert_allclose([s.t_s for s in guest.samples], np.arange(120) / 6 + 3, atol=.0005)
    lead_proxy = cv2.resize(render_markings(lead), (160, 90), interpolation=cv2.INTER_AREA)
    lead_labels = {name: tuple(lead.project(xyz)) for name, xyz in COURT_LANDMARKS.items()}
    host = CourtView(
        [CourtSample(i / 6, tuple(lead.project(ball)) if i in selected else None,
                     landmarks=lead_labels if i % 24 == 0 else None) for i in range(120)],
        np.repeat(lead_proxy[None], 120, axis=0), lead.K, SIZE, 0.,
    )
    result = reconstruct_court(host, guest, sync_error_bound_s=.001)
    assert all(pose is None for pose in result.second.poses[60:90])
    assert result.second.poses[90].fitted_at_s == 18.
    np.testing.assert_allclose([point.t_s for point in result.points], np.array([59, 90, 99]) / 6, atol=.0005)
    np.testing.assert_allclose([point.xyz_m for point in result.points], [ball] * 3, atol=.04)


def _render_recovery_scene(camera):
    frame = render_cord_scene(camera, "doubles")
    background = render_markings(camera, [])
    textured = background.copy()
    rng = np.random.default_rng(812)
    for _ in range(2800):
        x, y = rng.uniform((-12, -14), (25, 37))
        if (-0.6 < x < 11.57 and -0.6 < y < 24.37) or abs(y - 11.885) < 1.25:
            continue
        radius = rng.uniform(0.14, 0.37, 2)
        ground = [x, y] + radius * np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
        pixels = camera.ground_to_image(ground)
        tone = int(rng.integers(4, 45))
        if ((pixels >= 0) & (pixels < SIZE)).all():
            cv2.fillConvexPoly(textured, np.rint(pixels).astype(np.int32), tone, cv2.LINE_AA)
    return np.where(frame != background, frame, textured)


def test_stereo_recovers_camera_bump_with_shared_background_and_fresh_net_evidence(monkeypatch):
    from opencourtvision.research.unconstrained import court_recovery
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court

    recovery = court_recovery.recover_court_pose
    checked_times = []

    def record_recovery(*args, **kwargs):
        checked_times.append(kwargs["t_s"])
        return recovery(*args, **kwargs)

    monkeypatch.setattr(court_recovery, "recover_court_pose", record_recovery)
    host = physics3d.Camera.look_at((5.485, 36, 6), TARGET, 900, SIZE)
    reference = physics3d.Camera.look_at((2, -12, 6), TARGET, 900, SIZE)
    moved = physics3d.Camera.look_at((2, -13, 6), np.asarray(TARGET) + [.2, 0, 0], 900, SIZE)
    host_frame = render_cord_scene(host, "doubles")
    fixed_frame = _render_recovery_scene(reference)
    moved_frame = _render_recovery_scene(moved)
    paint_only = render_cord_scene(moved, "doubles")
    a, b, c, unavailable = (
        cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        for frame in (host_frame, fixed_frame, moved_frame, paint_only)
    )

    times = np.arange(150) / 6
    phase = np.arange(len(times)) % 24 / 6
    truth = np.column_stack((3 + phase * .65, 6 + phase * 3, 2 + .5 * np.sin(phase)))
    before_move = list(range(33, 49))
    after_recovery = list(range(120, 138))
    selected = {*before_move, 60, 114, *after_recovery}
    guest_paint = {0: fixed_frame, 24: fixed_frame, 48: fixed_frame, 60: moved_frame, 114: paint_only, 120: moved_frame}
    host_samples = [
        CourtSample(t, tuple(host.project(point)) if i in selected else None,
                    paint_frame=host_frame if i % 24 == 0 else None)
        for i, (t, point) in enumerate(zip(times, truth))
    ]
    guest_samples = [
        CourtSample(t + 3, tuple((reference if i < 60 else moved).project(point)) if i in selected else None,
                    paint_frame=guest_paint.get(i))
        for i, (t, point) in enumerate(zip(times, truth))
    ]
    guest_proxies = np.array([b] * 60 + [c] * 90)
    guest_proxies[114] = unavailable
    views = (
        CourtView(host_samples, np.repeat(a[None], len(times), axis=0), host.K, SIZE, 0,
                  support_layout="doubles", auto_initialize=True),
        CourtView(guest_samples, guest_proxies, reference.K, SIZE, -3, support_layout="doubles", auto_initialize=True),
    )

    result = reconstruct_court(*views, sync_error_bound_s=.001, resolve_orientation=True)
    assert checked_times == [23]
    assert all(pose is None for pose in result.second.poses[60:120])
    assert result.second.poses[120].fitted_at_s == 23
    assert result.orientation is not None and result.orientation.second_rotated
    expected = before_move + after_recovery
    np.testing.assert_allclose([point.t_s for point in result.points], times[expected], atol=1e-12)
    # The host, on the opposite end, defines the common coordinate frame.
    local_truth = np.array([physics3d.COURT_W, physics3d.COURT_L, 0]) + truth[expected] * [-1, -1, 1]
    error = np.linalg.norm(np.array([point.xyz_m for point in result.points]) - local_truth, axis=1)
    assert error.max() < .025


@pytest.mark.parametrize("scene", ["paint only", "opposite end"])
def test_court_recovery_requires_background_evidence_of_the_same_camera(scene):
    from opencourtvision.research.unconstrained.court_bootstrap import initialize_court_pose_from_frame
    from opencourtvision.research.unconstrained.court_recovery import recover_court_pose

    reference = physics3d.Camera.look_at((2, -12, 6), TARGET, 900, SIZE)
    opposite = physics3d.Camera.look_at((5.485, 36, 6), TARGET, 900, SIZE)
    fixed_frame = _render_recovery_scene(reference)
    other_frame = (_render_recovery_scene(opposite) if scene == "opposite end"
                   else render_cord_scene(reference, "doubles"))
    pose = initialize_court_pose_from_frame(fixed_frame, intrinsics=reference.K, t_s=0, support_layout="doubles")
    assert pose is not None
    assert recover_court_pose(fixed_frame, other_frame, pose, shift_px=(0, 0), t_s=4, support_layout="doubles") is None


def test_reference_evaluator_reports_both_fixed_automatic_end_assignments(tmp_path, capsys):
    import json

    from benchmarks.eval_court_calibration import main

    camera = physics3d.Camera.look_at((5.485, 40, 6), TARGET, 900, SIZE)
    assert cv2.imwrite(str(tmp_path / "court.png"), render_cord_scene(camera, "doubles"))
    fit = {name: camera.project(xyz).tolist() for name, xyz in COURT_LANDMARKS.items() if "singles" not in name}
    held = {"near_centre_service": fit.pop("near_centre_service")}
    manifest = tmp_path / "view.json"
    manifest.write_text(json.dumps({
        "intrinsics": camera.K.tolist(),
        "image_size": list(SIZE),
        "motion_image_size": [160, 90],
        "samples": [
            {"t_s": 0, "gray": "court.png", "fit": fit, "held_out": held},
            {"t_s": 1, "gray": "court.png", "held_out": held},
            {"t_s": 2, "gray": "court.png"},
        ],
    }))
    main([str(manifest), "--support-layout", "doubles"])
    output = capsys.readouterr().out
    report = json.loads(output)
    overall = report["cohorts"]["all"]
    coverage = overall["automatic_local"]["covered_samples"]
    assert 1 <= coverage <= 2
    assert coverage == overall["automatic_half_turn"]["covered_samples"]
    assert overall["automatic_local"]["p95_px"] > 50
    assert overall["automatic_half_turn"]["p95_px"] < 1.0
    assert overall["common"]["covered_samples"] >= 1
    assert "court.png" not in output and "near_centre_service" not in output


def test_stereo_requires_fresh_pose_after_a_blank_motion_proxy():
    from opencourtvision.research.unconstrained.court_sequence import CourtSample, CourtView, reconstruct_court

    times = np.arange(9) / 6
    xyz = [5., 8., 2.]
    views = []
    for index, eye in enumerate(((2, -12, 6), (22, 4, 7))):
        camera = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
        proxy = cv2.resize(render_markings(camera), (160, 90), interpolation=cv2.INTER_AREA)
        proxies = np.repeat(proxy[None], len(times), axis=0)
        labels = {name: tuple(camera.project(point)) for name, point in COURT_LANDMARKS.items()}
        if index:
            # Between two scheduled correlation checks. A supplied ball pixel
            # alone cannot establish that the camera pose still applies.
            proxies[4] = 64
        samples = [
            CourtSample(t, tuple(camera.project(xyz)), landmarks=labels if i in (0, 6) else None)
            for i, t in enumerate(times)
        ]
        views.append(CourtView(samples, proxies, camera.K, SIZE, 0.))

    result = reconstruct_court(*views, sync_error_bound_s=.001)
    assert all(pose is not None for pose in result.first.poses)
    assert [pose is None for pose in result.second.poses] == [False] * 4 + [True, True] + [False] * 3
    np.testing.assert_allclose([point.t_s for point in result.points], times[[0, 1, 2, 3, 6, 7, 8]])
    np.testing.assert_allclose([point.xyz_m for point in result.points], [xyz] * 7, atol=1e-6)
