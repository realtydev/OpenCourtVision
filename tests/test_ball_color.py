import numpy as np
import pytest

from opencourtvision.ball._fixed_camera.ball_color import refine_with_ball_color


def test_verifies_peaks_against_colour_learned_from_this_clip():
    frames, peaks = [], []
    track = np.array([(160. + 4 * i, 20.) for i in range(40)])
    positions = track.copy()
    for i, (x, y) in enumerate(track.astype(int)):
        frame = np.zeros((40, 960, 3), np.uint8)
        frame[y - 1:y + 2, x - 1:x + 2] = (30, 190, 180)
        row = [[x, y, .8]]
        if 17 <= i <= 21:
            fake = (50 + 2 * i, 30)
            positions[i] = fake
            frame[29:32, fake[0] - 1:fake[0] + 2] = (215, 45, 205)
            row = [list(fake) + [.9]]
            if i != 20:
                row.append([x, y, .15])
        frames.append(frame)
        peaks.append(np.asarray(row))
    positions[28] = np.nan
    out, observed, removed = refine_with_ball_color(frames, positions, peaks)
    np.testing.assert_array_equal(np.flatnonzero(observed), [17, 18, 19, 21, 28])
    np.testing.assert_array_equal(np.flatnonzero(removed), [20])
    np.testing.assert_allclose(out[~removed], track[~removed])
    assert np.isnan(out[20]).all()
    assert np.isfinite(positions[20]).all()


def test_colour_verification_abstains_without_reference_measurements():
    frames = [np.zeros((30, 60, 3), np.uint8)] * 12
    positions = np.array([[10., 5.]] * len(frames))
    out, observed, removed = refine_with_ball_color(frames, positions, [np.empty((0, 3))] * len(frames))
    np.testing.assert_array_equal(out, positions)
    assert not (observed | removed).any()
    with pytest.raises(ValueError, match="span"):
        refine_with_ball_color(frames, positions, [])
