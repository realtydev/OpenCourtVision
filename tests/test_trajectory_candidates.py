import numpy as np
import pytest

from opencourtvision.ball._fixed_camera.trajectory_candidates import reselect_trajectory, trajectory_peaks
from opencourtvision.ball._fixed_camera.weak_candidates import WeakCandidateTrackNet


def test_bright_moving_weak_peak_replaces_stronger_stationary_clutter():
    frames, peaks = [], []
    expected = []
    for i in range(28):
        frame = np.zeros((100, 960, 3), dtype=np.uint8)
        x = 50 + 5 * i
        frame[66:69, x - 1:x + 2] = 245
        frame[19:22, 299:302] = 245
        frames.append(frame)
        peaks.append(np.array([[300, 20, 0.65], [x, 67, 0.18]]))
        expected.append((x, 67))
    prior = np.tile([300.0, 20.0], (len(frames), 1))
    protected = np.zeros(len(frames), dtype=bool)
    protected[10] = True
    prior[20] = np.nan
    positions, changed = reselect_trajectory(frames, peaks, prior, 30, protected=protected)
    np.testing.assert_array_equal(positions[~protected], np.asarray(expected)[~protected])
    np.testing.assert_array_equal(positions[protected], prior[protected])
    np.testing.assert_array_equal(changed, ~protected)
    assert np.isnan(prior[20]).all()


def test_absent_rows_and_isolated_weak_peak_do_not_invent_observations():
    frames = [np.zeros((80, 160, 3), dtype=np.uint8)] * 8
    peaks = [[] for _ in frames]
    peaks[3] = [(30, 22, 0.05)]
    prior = np.full((len(frames), 2), np.nan)
    prior[1] = [10, 13]
    positions, changed = reselect_trajectory(frames, peaks, prior, 30)
    np.testing.assert_equal(positions, prior)
    assert not changed.any()
    with pytest.raises(ValueError):
        reselect_trajectory(frames, peaks[:-1], prior, 30)


def test_long_distractor_does_not_overwrite_locally_supported_motion():
    frames = [np.zeros((100, 960, 3), dtype=np.uint8) for _ in range(18)]
    peaks = [np.array([[300, 22, 0.9]]) for _ in frames]
    prior = np.full((len(frames), 2), np.nan)
    prior[4:8] = [(40, 60), (46, 62), (52, 64), (58, 66)]
    for frame in frames:
        frame[21:24, 299:302] = 245
    positions, changed = reselect_trajectory(frames, peaks, prior, 60)
    np.testing.assert_array_equal(positions[7], prior[7])
    assert not changed[7]


def test_scaled_peaks_and_collection_reuse_the_detector_call():
    heatmap = np.zeros((30, 50), dtype=np.float32)
    heatmap[3, 8] = 0.77
    heatmap[8, 9] = 0.06
    np.testing.assert_allclose(trajectory_peaks(heatmap, (2, 3)), [[16, 9, 0.77], [18, 24, 0.06]])

    class Model:
        windows_run = 0

        def set_background(self, frames):
            pass

        def heatmaps(self, frames):
            self.windows_run += 1
            return np.stack([heatmap] * len(frames))

    frames = [np.zeros((90, 100, 3), dtype=np.uint8)]
    wrapper = WeakCandidateTrackNet(Model(), collect_peaks=True)
    wrapper.detect_with_weak_peaks(frames)
    np.testing.assert_allclose(wrapper.peak_rows[0], [[16, 9, 0.77], [18, 24, 0.06]])
    assert len(wrapper.component_rows[0]) == 1
    assert wrapper.windows_run == 1
    wrapper.set_background(frames)
    assert wrapper.component_rows == wrapper.peak_rows == []
    default = WeakCandidateTrackNet(Model())
    default.detect_with_weak_peaks(frames)
    assert default.component_rows == default.peak_rows == []
