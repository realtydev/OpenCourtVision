import numpy as np
import pytest

from opencourtvision.ball._fixed_camera.offscreen_lobs import suppress_offscreen_lobs


def _lob():
    positions = np.full((28, 2), np.nan)
    for i in range(6):
        positions[i] = [100 + 2 * i, 29 - 5 * i]
    for i in range(19, 28):
        positions[i] = [100 + 2 * i, 3 + 5 * (i - 19)]
    positions[10:16] = [[290 + 2 * i, 180] for i in range(6)]
    return positions


def test_offscreen_lob_removes_interior_track_and_retains_boundary_observations():
    positions = _lob()
    positions[7] = [113, 1]
    positions[2] = np.nan
    out, removed = suppress_offscreen_lobs(positions, (960, 540), 25)
    np.testing.assert_array_equal(np.flatnonzero(removed), np.arange(10, 16))
    np.testing.assert_allclose(out[~removed], positions[~removed], equal_nan=True)
    assert np.isnan(out[removed]).all()
    assert np.isfinite(positions[removed]).all()


@pytest.mark.parametrize("cause", ["missing_entry", "incompatible_drift", "visible_apex", "long_gap"])
def test_ambiguous_or_continuously_visible_flight_is_preserved(cause):
    positions = _lob()
    if cause == "missing_entry":
        positions[19:] = np.nan
    elif cause == "incompatible_drift":
        positions[19:, 0] += 130
    elif cause == "visible_apex":
        positions[6:19] = np.column_stack((100 + np.arange(6, 19) * 2, np.ones(13)))
    else:
        positions = np.insert(positions, 18, np.full((80, 2), np.nan), axis=0)
    out, removed = suppress_offscreen_lobs(positions, (960, 540), 25)
    np.testing.assert_allclose(out, positions, equal_nan=True)
    assert not removed.any()


@pytest.mark.parametrize("fps, size", [(0, (960, 540)), (25, (0, 540))])
def test_validates_camera_dimensions_and_frame_rate(fps, size):
    with pytest.raises(ValueError, match="positive"):
        suppress_offscreen_lobs(_lob(), size, fps)


def test_fast_lob_crosses_between_exposures_with_the_last_center_short_of_edge():
    positions = _lob()
    positions[:6, 1] = 16 + 20 * np.arange(5, -1, -1)
    baseline, removed = suppress_offscreen_lobs(positions, (960, 540), 25)
    assert not removed.any()
    out, removed = suppress_offscreen_lobs(positions, (960, 540), 25, project_exit=True)
    np.testing.assert_equal(np.flatnonzero(removed), np.arange(10, 16))
    np.testing.assert_equal(out[~removed], baseline[~removed])
