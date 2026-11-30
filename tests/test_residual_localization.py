import cv2
import numpy as np

from opencourtvision.ball._fixed_camera.residual_localization import bridge_transient_positions, refine_streak_centers


def moving_target(streak):
    frames, positions = [], []
    for i in range(14):
        frame = np.full((100, 960, 3), 30, dtype=np.uint8)
        x = 60 + i * 22
        cv2.line(frame, (0, 56), (959, 56), (230, 230, 230), 2)
        if streak:
            cv2.line(frame, (x - 7, 48), (x + 7, 48), (155, 155, 155), 2)
        else:
            cv2.circle(frame, (x, 48), 1, (155, 155, 155), -1)
        frames.append(frame)
        positions.append((x + 7 if streak else x, 48))
    return frames, np.asarray(positions, dtype=float)


def test_recentres_leading_edge_of_fast_streak_and_preserves_missing_frames():
    frames, positions = moving_target(True)
    positions[9] = np.nan
    refined, changed = refine_streak_centers(frames, positions, 25)
    assert changed[6]
    assert abs(refined[6, 0] - (60 + 6 * 22)) < 4
    assert abs(refined[6, 1] - 48) < 1
    assert np.isnan(refined[9]).all()
    assert not changed[9]


def test_compact_ball_and_fixed_line_produce_no_streak_correction():
    frames, positions = moving_target(False)
    refined, changed = refine_streak_centers(frames, positions, 25)
    assert not changed.any()
    np.testing.assert_array_equal(positions, refined)


def test_pixel_bridge_crosses_a_distractor_only_when_the_ball_rejoins_the_detector():
    frames, truth = [], []
    for i in range(18):
        x, y = 60 + 3 * i, 80 - i
        frame = np.full((110, 960, 3), 30, np.uint8)
        cv2.circle(frame, (x, y), 1, (190, 190, 190), -1)
        frames.append(frame)
        truth.append((x, y))
    track = np.array(truth, dtype=float)
    track[6:9] = np.nan
    track[9:12] += (30, -18)
    refined, changed = bridge_transient_positions(frames, track, 25)
    assert changed[6:12].all()
    np.testing.assert_allclose(refined[6:12], truth[6:12], atol=1)
    track[12:] = np.nan
    unconfirmed, changed = bridge_transient_positions(frames, track, 25)
    assert not changed.any()
    np.testing.assert_equal(unconfirmed, track)
