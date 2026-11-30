import numpy as np

from opencourtvision.ball._fixed_camera.faint_flight import recover_faint_flights


def test_disrupted_track_recovers_pale_moving_pixels_across_a_stationary_logo():
    frames = []
    truth = np.array([(160 + 6*i, 27 + .2*(i - 6)**2) for i in range(13)]).round()
    for x, y in truth.astype(int):
        image = np.full((72, 960, 3), 70, np.uint8)
        image[34:37, 183:186] = (170, 220, 205)
        image[y-1:y+2, x-1:x+2] = (170, 220, 205)
        frames.append(image)
    measured = truth.copy()
    measured[4:7] = np.nan
    measured[7] = (190, 36)
    out, recovered = recover_faint_flights(frames, measured, 25)
    np.testing.assert_array_equal(np.flatnonzero(recovered), [4, 5, 6, 7])
    np.testing.assert_allclose(out, truth)
    assert np.isnan(measured[4:7]).all()


def test_smooth_tracks_and_gaps_with_only_static_pixels_are_preserved():
    frames = [np.full((72, 960, 3), (160, 215, 210), np.uint8)] * 12
    observed = np.column_stack((np.arange(12) * 6. + 30., np.full(12, 40.)))
    observed[5:8] = np.nan
    out, recovered = recover_faint_flights(frames, observed, 25)
    np.testing.assert_equal(out, observed)
    assert not recovered.any()


def test_bridge_only_returns_independently_measured_exposures():
    frames = []
    positions = np.full((11, 2), np.nan)
    truth = np.array([(30 + 13 * i, 50 + .5 * i) for i in range(len(positions))]).round()
    for i, (x, y) in enumerate(truth.astype(int)):
        image = np.full((90, 960, 3), 70, np.uint8)
        if i in (2, 4, 5, 8):
            image[y - 1:y + 2, x - 1:x + 2] = (170, 220, 205)
        frames.append(image)
    positions[[2, 8, 10]] = truth[[2, 8, 10]]
    result, measured = recover_faint_flights(frames, positions, 25.)
    np.testing.assert_array_equal(np.flatnonzero(measured), [4, 5])
    np.testing.assert_allclose(result[measured], truth[measured])
    assert np.isnan(result[6:8]).all()
