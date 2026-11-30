import cv2
import numpy as np

from opencourtvision.ball._fixed_camera.switch_flights import recover_switch_flights


def test_recovers_a_measured_flight_over_a_baseline_switch():
    frames, truth = [], []
    for index in range(45):
        frame = np.full((540, 960, 3), (66, 86, 82), np.uint8)
        cv2.line(frame, (0, 391), (959, 391), (230, 230, 230), 2)
        ball = (80 + index * 9, 90 + index * 4)
        cv2.circle(frame, ball, 3, (80, 225, 205), -1)
        frames.append(frame)
        truth.append(ball)
    track = np.array(truth, dtype=float)
    track[14:29] = [(650 + i, 391) for i in range(14, 29)]
    repaired, measured, abstained = recover_switch_flights(frames, track)
    assert measured.sum() == 15 and not abstained.any()
    assert np.all(np.linalg.norm(repaired - truth, axis=1) < 2)


def test_abstains_on_an_isolated_object_without_inventing_positions():
    frame = np.zeros((540, 960, 3), np.uint8)
    track = np.tile((200., 200.), (20, 1))
    track[8:13] = (600., 400.)
    out, measured, abstained = recover_switch_flights([frame] * len(track), track)
    assert not measured.any()
    assert abstained.nonzero()[0].tolist() == list(range(8, 13))
    assert np.isnan(out[abstained]).all()
    np.testing.assert_array_equal(out[~abstained], track[~abstained])


def test_clean_trajectory_and_missing_positions_remain_unchanged():
    frame = np.zeros((540, 960, 3), np.uint8)
    track = np.tile((200., 200.), (10, 1))
    track[4] = np.nan
    out, measured, abstained = recover_switch_flights([frame] * len(track), track)
    np.testing.assert_equal(out, track)
    assert not measured.any() and not abstained.any()
