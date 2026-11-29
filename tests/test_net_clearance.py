"""Net clearance uses checked match-clock points and actual tape evidence."""

import pytest

from opencourtvision.ball.physics3d import COURT_W, NET_Y
from opencourtvision.research.unconstrained.court_observations import CourtPoint
from opencourtvision.research.unconstrained.court_sequence import CourtReconstruction, ViewCalibration
from opencourtvision.research.unconstrained.net_clearance import centre_net_clearances
from opencourtvision.research.unconstrained.net_tape import NetTapeEstimate


def _reconstruction(longitudinal_offsets, *, times=None, first=None, second=()):
    if times is None:
        times = tuple(.98 + .02 * i for i in range(len(longitudinal_offsets)))
    if first is None:
        first = (NetTapeEstimate(1., .9, .8),)
    points = tuple(
        CourtPoint(time, (COURT_W / 2, NET_Y + offset, .96), 20, .1)
        for time, offset in zip(times, longitudinal_offsets, strict=True)
    )
    return CourtReconstruction(ViewCalibration((), first, None), ViewCalibration((), second, None), points, None)


def test_exact_net_plane_point_is_used_once_in_either_direction():
    for direction in (-1, 1):
        result = _reconstruction((-direction, 0., direction))
        clearance, = centre_net_clearances(result)
        assert clearance.t_s == 1.
        assert clearance.sample_window_s == (.98, 1.02)
        assert clearance.clearance_m == pytest.approx(.0265)


@pytest.mark.parametrize("offsets", [
    (0., 1.), (-1., 0.), (-1., 0., -1.), (-1., 0., 0., 1.),
])
def test_touch_reverse_or_ambiguous_on_plane_run_is_not_a_crossing(offsets):
    assert centre_net_clearances(_reconstruction(offsets)) == ()


def test_nearest_fresh_tape_per_view_and_radius_override():
    result = _reconstruction(
        (-1., 1.), times=(.98, 1.02),
        first=(NetTapeEstimate(.95, .9, .8), NetTapeEstimate(1.01, .92, .9)),
        second=(NetTapeEstimate(.3, 1.1, 1.), NetTapeEstimate(1.02, .91, .7)),
    )
    clearance, = centre_net_clearances(result, ball_radius_m=.035)
    assert clearance.first_tape is result.first.net_heights[1]
    assert clearance.second_tape is result.second.net_heights[1]
    assert clearance.tape_height_m == pytest.approx(.915)
    assert clearance.clearance_m == pytest.approx(.01)


def test_conflicting_or_missing_tape_and_an_overlong_sample_gap_withhold():
    conflicting = (NetTapeEstimate(.98, .83, .9), NetTapeEstimate(1.02, 1.03, .9))
    assert centre_net_clearances(_reconstruction((-1, 1), first=conflicting)) == ()
    assert centre_net_clearances(_reconstruction((-1, 1), first=())) == ()
    assert centre_net_clearances(_reconstruction((-1, 1), times=(.9, 1.1))) == ()


def test_malformed_times_and_options_are_rejected():
    with pytest.raises(ValueError, match="strictly increasing"):
        centre_net_clearances(_reconstruction((-1, 1), times=(1., 1.)))
    with pytest.raises(ValueError, match="strictly increasing"):
        heights = (NetTapeEstimate(1., .9, .8), NetTapeEstimate(.9, .91, .9))
        centre_net_clearances(_reconstruction((-1, 1), first=heights))
    with pytest.raises(ValueError, match="finite and positive"):
        centre_net_clearances(_reconstruction((-1, 1)), max_sample_gap_s=float("nan"))
