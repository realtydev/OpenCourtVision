import numpy as np

from opencourtvision.ball._fixed_camera.faint_flight import recover_neutral_flights


def test_neutral_ball_recovery_requires_multiple_bracketing_observations():
    truth = np.column_stack((np.arange(12) * 6. + 40, np.arange(12) * 3. + 15))
    frames = []
    for x, y in truth.astype(int):
        image = np.full((72, 960, 3), 60, np.uint8)
        image[30:33, 63:66] = (225, 230, 230)  # Fixed bright sponsor logo.
        image[y-1:y+2, x-1:x+2] = (220, 230, 228)
        frames.append(image)
    observed = truth.copy()
    observed[5:7] = np.nan
    out, changed = recover_neutral_flights(frames, observed, 25)
    np.testing.assert_array_equal(np.flatnonzero(changed), [5, 6])
    np.testing.assert_allclose(out, truth)

    sparse = np.full_like(observed, np.nan)
    sparse[[2, 9]] = truth[[2, 9]]
    out, changed = recover_neutral_flights(frames, sparse, 25)
    np.testing.assert_equal(out, sparse)
    assert not changed.any()
