import numpy as np
import pytest

from opencourtvision.ball._fixed_camera.peak_consensus import reconcile_peak_choices


def straight_flight(dx):
    positions = np.column_stack((100 + dx * np.arange(15), np.full(15, 60.)))
    rows = [np.array([[x, y, .6]]) for x, y in positions]
    return positions, rows, np.zeros(len(rows), dtype=bool)


def test_alternate_peak_at_a_turn_can_follow_the_outgoing_ball():
    positions, rows, rejected = straight_flight(4)
    frame = 7
    positions[:frame, 1] += 4 * np.arange(frame, 0, -1)
    ball = positions[frame].copy()
    positions[frame] += (11, -6)
    rows[frame] = np.array([[*positions[frame], .7], [*ball, .5]])
    refined, changed = reconcile_peak_choices(positions, rows, 960, 25, rejected)
    assert np.flatnonzero(changed).tolist() == [frame]
    np.testing.assert_equal(refined[frame], ball)
    np.testing.assert_equal(positions[frame], ball + (11, -6))


def test_missing_measurement_requires_a_peak_and_honors_background_rejection():
    positions, rows, rejected = straight_flight(9)
    center = positions[7].copy()
    positions[7] = np.nan
    rows[7] = np.array([[*(center + (3, 0)), .12]])
    refined, changed = reconcile_peak_choices(positions, rows, 960, 25, rejected)
    assert changed[7]
    np.testing.assert_allclose(refined[7], center + (1.5, 0))
    rejected[7] = True
    ignored, changed = reconcile_peak_choices(positions, rows, 960, 25, rejected)
    assert not changed.any() and np.isnan(ignored[7]).all()
    rejected[7] = False
    rows[7] = np.empty((0, 3))
    missing, changed = reconcile_peak_choices(positions, rows, 960, 25, rejected)
    assert not changed.any() and np.isnan(missing[7]).all()


@pytest.mark.parametrize("direction", [1, -1])
def test_distant_peak_requires_continued_flight_evidence(direction):
    positions, rows, rejected = straight_flight(22)
    expected = positions[7].copy()
    positions[4:8] = (70, 40)
    refined, changed = reconcile_peak_choices(positions[::direction], rows[::direction], 960, 25, rejected)
    assert changed[7]
    np.testing.assert_equal(refined[7], expected)
    for i in (5, 6, 10, 11):
        rows[i] = np.empty((0, 3))
    unsupported, changed = reconcile_peak_choices(positions[::direction], rows[::direction], 960, 25, rejected)
    assert not changed[7]
    np.testing.assert_equal(unsupported[7], (70, 40))
