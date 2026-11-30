import cv2
import numpy as np
import pytest

from opencourtvision.ball._fixed_camera.flight_observations import recover_flight_observations


@pytest.mark.parametrize("direction", [1, -1])
def test_recovers_measured_flight_across_a_short_detector_dropout(direction):
    truth = np.array([(100. + 8 * i, 30.) for i in range(32)])
    positions = truth.copy()
    frames, peaks = [], []
    for i, (x, y) in enumerate(truth.astype(int)):
        frame = np.zeros((64, 960, 3), dtype=np.uint8)
        if i != 15:
            cv2.circle(frame, (x, y), 2, (20, 210, 180), -1)
        frames.append(frame)
        peaks.append([(x, y, .6)] if i != 15 else [])
    positions[13:17] = np.nan
    positions[17] = (800, 12)
    out, changed = recover_flight_observations(frames[::direction], positions[::direction], peaks[::direction])
    out, changed = out[::direction], changed[::direction]
    np.testing.assert_array_equal(np.flatnonzero(changed), [13, 14, 16, 17])
    np.testing.assert_allclose(out[changed], truth[changed], atol=1)
    assert np.isnan(out[15]).all()
    assert np.isnan(positions[13]).all()


def test_observations_require_nearby_neural_evidence_and_consistent_lengths():
    frames = [np.zeros((30, 96, 3), np.uint8) for _ in range(15)]
    positions = np.array([(20. + i, 12.) for i in range(len(frames))])
    for i, (x, y) in enumerate(positions.astype(int)):
        frames[i][y, x] = 250
    positions[8] = np.nan
    out, changed = recover_flight_observations(frames, positions, [[] for _ in frames])
    np.testing.assert_equal(out, positions)
    assert not changed.any()
    with pytest.raises(ValueError, match="matching lengths"):
        recover_flight_observations(frames, positions, [])
