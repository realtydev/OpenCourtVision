import numpy as np

from opencourtvision.ball._fixed_camera.contact_observations import recover_contact_observations


def test_recovers_moving_ball_at_a_turn_and_preserves_background_and_long_gaps():
    x = np.array([40, 48, 56, 64, 72, 80, 72, 64, 56, 48, 40], float)
    actual = np.column_stack((x, np.full(len(x), 48.)))
    frames = []
    for px in x.astype(int):
        frame = np.zeros((80, 960, 3), np.uint8)
        frame[25:28, 64:67] = (12, 220, 190)  # stationary logo inside the search window
        frame[47:50, px-1:px+2] = (12, 220, 190)
        frames.append(frame)
    positions = actual.copy()
    positions[3] += [0., -10.]
    positions[4:7] = np.nan
    out, changed = recover_contact_observations(frames, positions, 25.)
    np.testing.assert_equal(np.flatnonzero(changed), [3, 4, 5, 6])
    np.testing.assert_allclose(out, actual)
    positions[1:-1] = np.nan
    out, changed = recover_contact_observations(frames, positions, 25.)
    np.testing.assert_equal(out, positions)
    assert not changed.any()


def test_contact_color_abstains_when_the_tracked_ball_has_no_reliable_yellow_sample():
    frames = []
    positions = np.column_stack((np.arange(8) * 4. + 30., np.full(8, 40.)))
    for x, y in positions.astype(int):
        frame = np.zeros((80, 960, 3), np.uint8)
        frame[y-1:y+2, x-1:x+2] = (235, 235, 235)
        frame[y+8:y+11, x-1:x+2] = (12, 220, 190)  # moving yellow distractor
        frames.append(frame)
    positions[3] = np.nan
    out, changed = recover_contact_observations(frames, positions, 25.)
    np.testing.assert_equal(out, positions)
    assert not changed.any()
