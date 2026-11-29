"""Synthetic checks for #112's shared coordinates and video net measurement."""

from dataclasses import replace

import numpy as np
import pytest

from opencourtvision.research.unconstrained import physics3d
from opencourtvision.research.unconstrained.court_calibration import COURT_LANDMARKS, CourtPose, fit_view_timeline
from opencourtvision.research.unconstrained.court_observations import (
    PlayerBoxFrame,
    ViewObservation,
    infer_tennis_format,
    measure_centre_net,
    tennis_format,
    triangulate,
)

CENTRE = (5.485, 11.885, 0.0)
SIZE = (1280, 720)


@pytest.fixture
def cameras():
    return (
        physics3d.Camera.look_at([2, -12, 6], CENTRE, 950, SIZE),
        physics3d.Camera.look_at([19.5, 13, 5.6], [6.485, 13.885, 0.2], 900, SIZE),
    )


def observation(camera, point, *, t_s=1.0, fitted_at_s=0.0):
    return ViewObservation(t_s, tuple(camera.project(point)), CourtPose(camera, fitted_at_s, 0.2))


@pytest.mark.parametrize(("count", "setting", "expected"), [
    (2, "doubles", "singles"), (4, "singles", "doubles"), (3, None, None),
    (3, "singles", "singles"), (None, "doubles", "doubles"), (1, None, None),
])
def test_tennis_format_uses_reliable_players_and_an_explicit_fallback(count, setting, expected):
    assert tennis_format(count, configured=setting) == expected


@pytest.fixture
def player_frame():
    camera = physics3d.Camera.look_at([5.485, -25, 14], CENTRE, 850, SIZE)
    players = [(3, -1), (7, 24), (8, 5), (2, 18)]
    bench = (-2, CENTRE[1] - 1)
    spectator = (-5, 5)

    def make(t_s, count=2, *, camera=camera, people=None):
        feet = camera.ground_to_image((players[:count] if people is None else people) + [bench, spectator])
        boxes = np.column_stack((feet[:, 0] - 6, feet[:, 1] - 24, feet[:, 0] + 6, feet[:, 1]))
        return PlayerBoxFrame(t_s, CourtPose(camera, t_s, 0.2), boxes)

    return make


@pytest.mark.parametrize(("count", "expected"), [(2, "singles"), (4, "doubles")])
def test_infer_format_from_players_on_both_sides_ignores_bench_and_spectator(player_frame, count, expected):
    frames = [player_frame(t, count) for t in (1.0, 1.5, 2.0)]
    assert infer_tennis_format(reversed(frames)) == expected


def test_infer_format_abstains_on_ambiguous_or_conflicting_counts(player_frame):
    singles = [player_frame(t) for t in (1.0, 1.5, 2.0)]
    for count in (3, 4):
        assert infer_tennis_format([*singles, player_frame(2.5, count)]) is None
    three = [player_frame(t, 3) for t in (1.0, 1.5, 2.0)]
    assert infer_tennis_format(three, configured="doubles") == "doubles"
    same_side = [player_frame(t, people=[(3, 3), (8, 2)]) for t in (1.0, 1.5, 2.0)]
    assert infer_tennis_format(same_side) is None


def test_infer_format_needs_distinct_times_and_sustained_support(player_frame):
    first = player_frame(1.0)
    assert infer_tennis_format([first, first, player_frame(2.0)]) is None
    assert infer_tennis_format([first, player_frame(1.1), player_frame(1.2)]) is None


def test_infer_format_skips_unavailable_calibration_and_cropped_court(player_frame):
    first, middle, last = [player_frame(t) for t in (1.0, 1.5, 2.0)]
    crop = physics3d.Camera.look_at([5.485, -25, 14], CENTRE, 1800, SIZE)
    unusable = [
        replace(middle, pose=None),
        replace(middle, pose=replace(middle.pose, fitted_at_s=-10)),
        replace(middle, pose=replace(middle.pose, max_reprojection_px=4.0)),
        replace(middle, boxes_px=None),
        player_frame(1.5, camera=crop),
    ]
    for bad in unusable:
        assert infer_tennis_format([first, bad, last]) is None
        assert infer_tennis_format([first, bad, middle, last]) == "singles"


@pytest.mark.parametrize("height_m", [0.83, 0.99, 1.03])
def test_measure_the_actual_centre_cord_height(cameras, height_m):
    for camera in cameras:
        view = observation(camera, (*CENTRE[:2], height_m))
        net = measure_centre_net(view)

        assert net.height_m == pytest.approx(height_m)
        assert net.reprojection_px < 1e-9
        assert net.t_s == view.t_s
        assert measure_centre_net(replace(view, xy_px=None)) is None

    off_centre = observation(cameras[0], (CENTRE[0] + 0.6, CENTRE[1], height_m))
    assert measure_centre_net(off_centre) is None


def test_stereo_with_moved_camera_recovers_a_flight_anchor(cameras):
    lead, moved = cameras
    t_rel = np.array([0.0, 0.05, 0.1, 0.15, 0.2])
    position = np.array([5.0, 9.0, 2.0])
    velocity = np.array([4.0, 12.0, 1.0])
    truth = position + np.outer(t_rel, velocity) + 0.5 * np.outer(t_rel**2, physics3d.G)
    first = observation(lead, truth[2], t_s=16.1, fitted_at_s=16.0)
    second = observation(moved, truth[2], t_s=16.1, fitted_at_s=16.1)

    assert triangulate(first, replace(second, pose=None)) is None
    sample = triangulate(first, second)
    assert sample.t_s == pytest.approx(16.1)
    assert sample.ray_angle_deg > 30
    assert sample.xyz_m == pytest.approx(truth[2], abs=1e-8)
    theta = physics3d.ballistic_dlt(
        lead, t_rel, lead.project(truth), anchor=sample.flight_anchor(reference_t_s=16.0, weight=50),
    )
    np.testing.assert_allclose(theta, np.r_[position, velocity], atol=1e-8)


def test_unaligned_stale_and_bad_fit_views_abstain(cameras):
    point = (5, 9, 2)
    first, second = [observation(camera, point) for camera in cameras]

    assert triangulate(first, replace(second, t_s=1.02)) is None
    assert triangulate(first, replace(second, pose=replace(second.pose, fitted_at_s=1.1))) is None
    assert triangulate(first, replace(second, pose=replace(second.pose, fitted_at_s=-5.0))) is None
    assert triangulate(first, replace(second, pose=replace(second.pose, max_reprojection_px=4.0))) is None
    assert triangulate(first, replace(second, xy_px=(second.xy_px[0], second.xy_px[1] + 30))) is None
    assert measure_centre_net(replace(first, pose=None)) is None


def test_narrow_baseline_is_rejected_with_perfect_pixels(cameras):
    first = cameras[0]
    close = physics3d.Camera.look_at(first.centre + [0.07, 0.0, 0.0], CENTRE, first.f, SIZE)
    point = (5, 9, 2)
    a, b = [observation(camera, point) for camera in (first, close)]

    assert triangulate(a, b) is None
    assert triangulate(a, b, min_ray_angle_deg=0.01).xyz_m == pytest.approx(point, abs=1e-6)


def test_no_net_measurement_when_view_is_looking_down_the_vertical():
    above = physics3d.Camera.look_at([CENTRE[0], CENTRE[1], 10], [CENTRE[0] + 0.05, CENTRE[1], 0], 950, SIZE)
    assert measure_centre_net(observation(above, (*CENTRE[:2], 0.99))) is None


def test_stereo_only_resumes_after_timeline_refreshes_moved_view(cameras):
    primary, moved = cameras
    original = physics3d.Camera.look_at(moved.centre, CENTRE, moved.f, SIZE)
    times = (0.0, 1.0, 1.2)

    def project_landmarks(camera):
        return {name: camera.project(xyz) for name, xyz in COURT_LANDMARKS.items()}

    poses = fit_view_timeline(
        times, [project_landmarks(original), None, project_landmarks(moved)],
        {"offset": [(0, 0), (8, 0), (8, 0)], "unstable": [False, False, False],
         "reliable": [True, True, True], "events": [(1.0, "bump", 8.0)]},
        intrinsics=moved.K, image_size=SIZE,
    )
    xyz = (5.0, 9.0, 2.0)
    before = observation(primary, xyz, t_s=0.0)
    now = observation(primary, xyz, t_s=1.0)
    after = observation(primary, xyz, t_s=1.2)
    assert triangulate(before, ViewObservation(0.0, tuple(original.project(xyz)), poses[0])).xyz_m == pytest.approx(xyz)
    assert triangulate(now, ViewObservation(1.0, tuple(moved.project(xyz)), poses[1])) is None
    recovered = triangulate(after, ViewObservation(1.2, tuple(moved.project(xyz)), poses[2]))
    assert recovered.xyz_m == pytest.approx(xyz)
    assert recovered.t_s == 1.2
