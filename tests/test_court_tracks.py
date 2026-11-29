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
    a, b = [sample(camera, time) for camera, time in zip(cameras, (1.0, 2.0))]
    got = triangulate_tracks([a], [b], first_offset_s=0, second_offset_s=-1, sync_error_bound_s=0)
    assert got[0].t_s == pytest.approx(1.0)
    assert got[0].xyz_m == pytest.approx((5, 9, 2))
    with pytest.raises(ValueError, match="strictly increasing"):
        triangulate_tracks([a, a], [b], first_offset_s=0, second_offset_s=-1, sync_error_bound_s=0)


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
