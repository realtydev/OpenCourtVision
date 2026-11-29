"""Independent media clocks and one-to-one stereo exposure pairing."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from opencourtvision.multi_angle.sync import compute_sync_offset
from opencourtvision.research.unconstrained import physics3d
from opencourtvision.research.unconstrained.court_calibration import COURT_LANDMARKS, CourtPose, fit_view_timeline
from opencourtvision.research.unconstrained.court_observations import ViewObservation
from opencourtvision.research.unconstrained.court_tracks import triangulate_tracks

pytest.importorskip("cv2")


@pytest.fixture
def cameras():
    size = (1280, 720)
    return (
        physics3d.Camera.look_at([2, -12, 6], [5.485, 11.885, 0], 950, size),
        physics3d.Camera.look_at([19.5, 13, 5.6], [6.485, 13.885, 0.2], 900, size),
    )


def sample(camera, time, point=(5, 9, 2), *, fit_time=None):
    return ViewObservation(time, tuple(camera.project(point)),
                           CourtPose(camera, time if fit_time is None else fit_time, 0.2))


def test_chirp_aligned_tracks_skip_invalid_view_and_supply_flight_anchor(cameras):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    sync = compute_sync_offset(start, start + timedelta(seconds=2), primary_hit_s=3.25, source_hit_s=1.0)
    assert sync.offset_s == 2.25

    lead, side = cameras
    times = np.arange(5) * 0.05
    position, velocity = np.array([5, 9, 2]), np.array([4, 12, 1])
    points = position + np.outer(times, velocity) + 0.5 * np.outer(times**2, physics3d.G)
    # Local fit ages stay below the 5 s freshness limit after clock conversion.
    lead_track = [sample(lead, 9 + t, point, fit_time=8) for t, point in zip(times, points)]
    side_track = [sample(side, 9 + t - sync.offset_s, point, fit_time=9 - sync.offset_s)
                  for t, point in zip(times, points)]
    side_track[1] = replace(side_track[1], pose=None)
    side_track[3] = replace(side_track[3], pose=replace(side_track[3].pose, fitted_at_s=1.0))
    got = triangulate_tracks(lead_track, side_track, first_offset_s=0, second_offset_s=sync.offset_s,
                             sync_error_bound_s=0.001)

    np.testing.assert_allclose([x.t_s for x in got], 9 + times[[0, 2, 4]], atol=1e-12)
    np.testing.assert_allclose([x.xyz_m for x in got], points[[0, 2, 4]], atol=1e-8)
    anchor = got[1].flight_anchor(reference_t_s=9, weight=50)
    fitted = physics3d.ballistic_dlt(lead, times, lead.project(points), anchor=anchor)
    np.testing.assert_allclose(fitted, np.r_[position, velocity], atol=1e-8)


def test_relative_clock_bound_counts_against_the_exposure_budget(cameras):
    first, second = [sample(camera, time) for camera, time in zip(cameras, (1.0, 1.003))]
    kwargs = dict(first_offset_s=0, second_offset_s=0)
    assert triangulate_tracks([first], [second], sync_error_bound_s=0.001, **kwargs)
    for bound in (None, 0.003, 0.006):
        assert triangulate_tracks([first], [second], sync_error_bound_s=bound, **kwargs) == []


def test_ambiguous_counterpart_cannot_be_reused_or_disambiguated_by_a_bad_pose(cameras):
    a = sample(cameras[0], 1.0)
    b = sample(cameras[1], 1.0)
    b2 = sample(cameras[1], 1.0024)
    kwargs = dict(first_offset_s=0, second_offset_s=0, sync_error_bound_s=0.0015)
    # The allowed shift can make b2 the closer exposure. Either ordering must abstain.
    assert triangulate_tracks([a], [b, b2], **kwargs) == []
    assert triangulate_tracks([b, b2], [a], **kwargs) == []
    assert triangulate_tracks([a], [b, replace(b2, pose=None)], **kwargs) == []
    assert len(triangulate_tracks([a], [b, replace(b2, xy_px=None)], **kwargs)) == 1


def test_negative_media_offset_and_exposure_order(cameras):
    a, b = [sample(camera, time) for camera, time in zip(cameras, (1.0, 5.0))]
    got = triangulate_tracks([a], [b], first_offset_s=3, second_offset_s=-1, sync_error_bound_s=0)
    assert got[0].t_s == pytest.approx(4.0)
    assert got[0].xyz_m == pytest.approx((5, 9, 2))
    with pytest.raises(ValueError, match="strictly increasing"):
        triangulate_tracks([a, a], [b], first_offset_s=3, second_offset_s=-1, sync_error_bound_s=0)


def test_dense_tracks_keep_unique_matches_within_contiguous_time_windows(cameras):
    times = 1 + np.arange(8) / 240
    first, second = [[sample(camera, time) for time in times] for camera in cameras]
    kwargs = dict(first_offset_s=0, second_offset_s=0)

    accepted = triangulate_tracks(first, second, sync_error_bound_s=0.001, **kwargs)
    np.testing.assert_allclose([point.t_s for point in accepted], times, atol=1e-12)
    assert triangulate_tracks(first, second, sync_error_bound_s=0.0025, **kwargs) == []


def test_stereo_resumes_after_the_moved_view_gets_new_landmarks(cameras):
    lead, side = cameras
    moved = physics3d.Camera.look_at(side.centre, [7.3, 14.5, 0.2], 900, (1280, 720))
    times = np.arange(8) / 8
    offset = 3.0
    source_times = times + offset
    motion = {
        "offset": [[0, 0]] * 3 + [[12, 0]] * 5,
        "reliable": [True] * 8,
        "unstable": [False, False, False, True, False, False, False, False],
        "events": [(source_times[3], "bump", 12.0)],
    }
    first_labels = {name: side.project(xyz) for name, xyz in COURT_LANDMARKS.items()}
    new_labels = {name: moved.project(xyz) for name, xyz in COURT_LANDMARKS.items()}
    # Court paint alone cannot establish a new pose on this timeline.
    ground_only = {name: pixel for name, pixel in new_labels.items() if COURT_LANDMARKS[name][2] == 0}
    observations = [first_labels, None, None, None, ground_only, None, new_labels, None]
    side_poses = fit_view_timeline(source_times, observations, motion, intrinsics=side.K, image_size=(1280, 720))

    expected = np.column_stack([5 + times, 9 + 4 * times, 2 + times])
    first = [sample(lead, t, point, fit_time=0) for t, point in zip(times, expected)]
    second = [
        ViewObservation(t, tuple((side if i < 3 else moved).project(point)), pose)
        for i, (t, point, pose) in enumerate(zip(source_times, expected, side_poses))
    ]
    points = triangulate_tracks(first, second, first_offset_s=0, second_offset_s=-offset, sync_error_bound_s=0.001)

    valid = [0, 1, 2, 6, 7]
    np.testing.assert_allclose([point.t_s for point in points], times[valid], atol=1e-12)
    np.testing.assert_allclose([point.xyz_m for point in points], expected[valid], atol=1e-6)


def orientation_tracks(*, rotate_second=False, path="spanning"):
    times = np.arange(120) / 60
    truth = np.c_[3 + 1.7 * times, 6 + 7 * times, 2.0 + 0.5 * np.sin(times * 2)]
    if path == "centre":
        truth[:, :2] = [physics3d.COURT_W / 2, physics3d.COURT_L / 2]
    elif path == "short":
        truth[:, :2] = np.column_stack((3 + times / 5, 9 + times / 4))

    size = (1280, 720)
    target = [physics3d.COURT_W / 2, physics3d.COURT_L / 2, 0]
    first_camera = physics3d.Camera.look_at([2, -12, 6], target, 900, size)
    second_camera = physics3d.Camera.look_at([22, 4, 7], target, 900, size)
    # Build the synthetic reversed camera independently before projecting any observations.
    reversed_camera = physics3d.Camera.look_at(
        [physics3d.COURT_W - 22, physics3d.COURT_L - 4, 7], target, 900, size,
    )
    rng = np.random.default_rng(112)
    first_pixels = first_camera.project(truth) + rng.normal(0, .6, (120, 2))
    second_pixels = second_camera.project(truth) + rng.normal(0, .6, (120, 2))
    first_pose = CourtPose(first_camera, 1.0, 0.2)
    second_pose = CourtPose(reversed_camera if rotate_second else second_camera, 3.0, 0.2)
    first = [ViewObservation(t + 1, tuple(uv), first_pose) for t, uv in zip(times, first_pixels)]
    second = [ViewObservation(t + 3, tuple(uv), second_pose) for t, uv in zip(times, second_pixels)]
    return first, second, times, truth


@pytest.mark.parametrize("rotate_second", [False, True])
def test_stereo_resolves_either_relative_court_end(rotate_second):
    from opencourtvision.research.unconstrained.court_orientation import resolve_court_orientation

    first, second, times, truth = orientation_tracks(rotate_second=rotate_second)
    result = resolve_court_orientation(
        iter(first), iter(second), first_offset_s=-1, second_offset_s=-3, sync_error_bound_s=0.001,
    )

    assert result is not None and result.second_rotated is rotate_second
    assert result.eligible_pairs == len(result.points) == 120
    assert result.alternate_compatible_pairs <= 24
    np.testing.assert_allclose([point.t_s for point in result.points], times, atol=1e-12)
    position_error = np.linalg.norm(np.array([point.xyz_m for point in result.points]) - truth, axis=1)
    assert np.percentile(position_error, 95) < 0.06


@pytest.mark.parametrize("path", ["centre", "short"])
def test_stereo_withholds_orientation_without_independent_spatial_evidence(path):
    from opencourtvision.research.unconstrained.court_orientation import resolve_court_orientation

    first, second, _, _ = orientation_tracks(path=path)
    assert resolve_court_orientation(
        first, second, first_offset_s=-1, second_offset_s=-3, sync_error_bound_s=0.001,
    ) is None


def test_stereo_orientation_needs_fresh_geometry_and_verified_unique_exposures():
    from opencourtvision.research.unconstrained.court_orientation import resolve_court_orientation

    first, second, _, _ = orientation_tracks()
    offsets = dict(first_offset_s=-1, second_offset_s=-3)
    assert resolve_court_orientation(first, second, sync_error_bound_s=None, **offsets) is None
    assert resolve_court_orientation(first, second, sync_error_bound_s=0.006, **offsets) is None

    stale = [replace(s, pose=replace(s.pose, fitted_at_s=-5.0)) for s in second[5:]]
    assert resolve_court_orientation(first, second[:5] + stale, sync_error_bound_s=0.001, **offsets) is None
    ambiguous = [exposure for s in second for exposure in (s, replace(s, t_s=s.t_s + 0.002))]
    assert resolve_court_orientation(first, ambiguous, sync_error_bound_s=0.0015, **offsets) is None


def test_stereo_withholds_a_conflicted_court_assignment():
    from opencourtvision.research.unconstrained.court_orientation import resolve_court_orientation

    first, second, _, _ = orientation_tracks()
    _, other, _, _ = orientation_tracks(rotate_second=True)
    assert resolve_court_orientation(
        first, second[:60] + other[60:], first_offset_s=-1, second_offset_s=-3, sync_error_bound_s=0.001,
    ) is None


@pytest.mark.parametrize(("second_height", "min_false_points"), [(6.0, 1), (6.7, 60)])
def test_stereo_does_not_treat_weak_triangulation_as_disproof_of_an_orientation(second_height, min_false_points):
    from opencourtvision.research.unconstrained.court_orientation import resolve_court_orientation

    size = (1280, 720)
    x = physics3d.COURT_W / 2
    target = (x, physics3d.COURT_L / 2, 0)
    first_camera = physics3d.Camera.look_at((x, -12, 6), target, 900, size)
    second_camera = physics3d.Camera.look_at((x, -12, second_height), target, 900, size)
    times = np.arange(60) / 120
    lob = np.c_[np.full(60, x), 5 + 24 * times, 5.5 - 0.5 * 9.81 * (times - 0.25)**2]
    rng = np.random.default_rng(112)

    def track(camera, offset):
        pixels = camera.project(lob) + rng.normal(0, 0.6, (60, 2))
        pose = CourtPose(camera, offset, 0.2)
        return [ViewObservation(t + offset, tuple(uv), pose) for t, uv in zip(times, pixels)]

    first, second = track(first_camera, 1), track(second_camera, 3)
    kwargs = dict(first_offset_s=-1, second_offset_s=-3, sync_error_bound_s=0.001)
    assert triangulate_tracks(first, second, **kwargs) == []
    opposite = physics3d.Camera.look_at((x, physics3d.COURT_L + 12, second_height), target, 900, size)
    flipped = [replace(view, pose=replace(view.pose, camera=opposite)) for view in second]
    assert len(triangulate_tracks(first, flipped, **kwargs)) >= min_false_points
    assert resolve_court_orientation(first, second, **kwargs) is None
