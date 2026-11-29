"""Verified stereo clock bounds from synthetic exposure brackets."""

import numpy as np
import pytest

from opencourtvision.research.unconstrained.clock_bound import VerifiedClockOffset, VisualSyncEvent, bound_visual_sync


def test_visual_markers_tighten_the_bound_on_a_fixed_offset():
    events = [
        VisualSyncEvent((10.018, 10.023), (10.005, 10.018)),
        VisualSyncEvent((20.029, 20.033), (20.003, 20.015)),
    ]
    result = bound_visual_sync(reversed(events), source_interval_s=(0, 30), max_relative_drift=0)
    assert result.source_interval_s == (0.0, 30.0)
    assert result.offset_s == pytest.approx(0.016)
    assert result.sync_error_bound_s == pytest.approx(0.002)


def test_bound_includes_the_clock_excursion_between_two_good_markers():
    events = [
        VisualSyncEvent((0.1, 0.1), (0, 0)),
        VisualSyncEvent((10.1, 10.1), (10, 10)),
    ]
    interval = (0.0, 10.0)
    result = bound_visual_sync(events, source_interval_s=interval, max_relative_drift=0.001)
    assert result.offset_s == pytest.approx(0.1)
    assert result.sync_error_bound_s == pytest.approx(0.005)
    # The midpoint is the worst case. It is consistent with both markers.
    times = np.linspace(*interval, 101)
    excursion = 0.1 + np.minimum(times, 10 - times) * 0.001
    assert np.abs(excursion - result.offset_s).max() <= result.sync_error_bound_s


def test_bound_covers_nonlinear_clocks_with_uncertain_marker_times():
    rng = np.random.default_rng(112)
    drift = 0.0008
    knots = np.arange(21)
    times = np.linspace(0, 20, 1001)
    for _ in range(30):
        offsets = 0.02 + np.r_[0.0, rng.uniform(-drift, drift, 20).cumsum()]
        source = rng.choice(times, 8, replace=False)
        match = source + np.interp(source, knots, offsets)
        a, b, c, d = rng.uniform(0, 0.002, size=(4, len(source)))
        events = [VisualSyncEvent((lo, hi), (start, end))
                  for lo, hi, start, end in zip(match - a, match + b, source - c, source + d)]

        result = bound_visual_sync(events, source_interval_s=(0, 20), max_relative_drift=drift)

        assert result is not None
        actual = np.interp(times, knots, offsets)
        assert np.abs(actual - result.offset_s).max() <= result.sync_error_bound_s


def test_bound_covers_extrapolation_and_one_requested_instant():
    marker = VisualSyncEvent((1.002, 1.002), (1, 1))
    interval = (2, 5)
    result = bound_visual_sync([marker], source_interval_s=interval, max_relative_drift=0.001)
    assert result.offset_s == pytest.approx(0.002)
    assert result.sync_error_bound_s == pytest.approx(0.004)
    midpoint = bound_visual_sync([marker], source_interval_s=(1, 1), max_relative_drift=0.001)
    assert midpoint.sync_error_bound_s == pytest.approx(0, abs=1e-12)


def test_conflicting_marker_windows_cannot_prove_an_offset():
    events = [
        VisualSyncEvent((0.1, 0.1), (0, 0)),
        VisualSyncEvent((1.13, 1.13), (1, 1)),
    ]
    options = dict(source_interval_s=(-100, 100), max_relative_drift=0.001)
    assert bound_visual_sync(events, **options) is None
    assert bound_visual_sync([], **options) is None


def test_rounding_margin_cannot_hide_conflicting_markers_at_a_large_epoch():
    epoch = 1.7e9
    events = [
        VisualSyncEvent((epoch, epoch), (epoch, epoch)),
        VisualSyncEvent((epoch + 2e-6, epoch + 2e-6), (epoch, epoch)),
    ]
    assert bound_visual_sync(events, source_interval_s=(epoch - 1, epoch + 1), max_relative_drift=0) is None


def test_a_very_small_positive_drift_uses_segment_endpoints_without_overflow():
    events = [
        VisualSyncEvent((0.09, 0.12), (0, 0)),
        VisualSyncEvent((1.10, 1.13), (1, 1)),
    ]
    result = bound_visual_sync(events, source_interval_s=(0, 1), max_relative_drift=5e-324)
    assert result.offset_s == pytest.approx(0.11)
    assert result.sync_error_bound_s == pytest.approx(0.01)


@pytest.mark.parametrize("drift", [-0.01, 1.0, float("nan"), float("inf")])
def test_drift_limit_must_be_known_and_monotone(drift):
    with pytest.raises(ValueError, match="maximum relative drift"):
        bound_visual_sync([], source_interval_s=(0, 5), max_relative_drift=drift)


@pytest.mark.parametrize("interval", [(5, 0), (0, float("inf"))])
def test_rejects_an_invalid_source_interval(interval):
    with pytest.raises(ValueError, match="source interval"):
        bound_visual_sync([], source_interval_s=interval, max_relative_drift=0)


@pytest.mark.parametrize("windows", [((1, 0), (2, 3)), ((1, 2), (float("nan"), 3)), ((), ())])
def test_rejects_an_invalid_marker_bracket(windows):
    with pytest.raises(ValueError, match="visual marker windows"):
        bound_visual_sync([VisualSyncEvent(*windows)], source_interval_s=(0, 5), max_relative_drift=0)


def test_only_sufficiently_precise_visual_markers_unlock_stereo_pairing():
    pytest.importorskip("cv2")
    from opencourtvision.research.unconstrained import physics3d
    from opencourtvision.research.unconstrained.court_calibration import CourtPose
    from opencourtvision.research.unconstrained.court_observations import ViewObservation
    from opencourtvision.research.unconstrained.court_tracks import triangulate_tracks

    first_camera = physics3d.Camera.look_at((2, -12, 6), (5.5, 12, 0), 900, (1280, 720))
    second_camera = physics3d.Camera.look_at((22, 4, 7), (5.5, 12, 0), 900, (1280, 720))
    ball = (5, 8, 2)
    first = ViewObservation(2.016, tuple(first_camera.project(ball)), CourtPose(first_camera, 2.0, 0.2))
    second = ViewObservation(2.0, tuple(second_camera.project(ball)), CourtPose(second_camera, 2.0, 0.2))
    options = dict(source_interval_s=(1, 3), max_relative_drift=0)
    precise = bound_visual_sync([VisualSyncEvent((2.015, 2.017), (1.999, 2.001))], **options)
    coarse = bound_visual_sync([VisualSyncEvent((2.008, 2.024), (1.992, 2.008))], **options)

    accepted = triangulate_tracks(
        [first], [second], first_offset_s=0, second_offset_s=precise.offset_s, sync_error_bound_s=precise.sync_error_bound_s,
    )
    assert len(accepted) == 1
    assert accepted[0].xyz_m == pytest.approx(ball)
    assert triangulate_tracks(
        [first], [second], first_offset_s=0, second_offset_s=coarse.offset_s, sync_error_bound_s=coarse.sync_error_bound_s,
    ) == []


@pytest.mark.parametrize(
    ("offset", "error", "interval"),
    [(np.inf, 0, (1, 2)), (0, -1e-8, (1, 2)), (0, np.nan, (1, 2)), (0, 0, (2, 1)), (0, 0, (1, np.inf))],
)
def test_explicit_clock_calibrations_reject_invalid_evidence(offset, error, interval):
    with pytest.raises(ValueError, match="verified clock"):
        VerifiedClockOffset(offset, error, interval)


def test_explicit_clock_calibration_normalizes_its_interval_and_numbers():
    interval = [2, 3]
    clock = VerifiedClockOffset(np.float64(3.5), np.float64(0.002), interval)
    interval[1] = 4
    assert clock.source_interval_s == (2, 3)
    assert type(clock.offset_s) is type(clock.sync_error_bound_s) is float
