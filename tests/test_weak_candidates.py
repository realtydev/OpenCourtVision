import numpy as np

from opencourtvision.ball._fixed_camera.weak_candidates import WeakCandidateTrackNet
from opencourtvision.ball.tracknet3 import TrackNetV3


class CachedDetector:
    def __init__(self, maps):
        self.maps = maps
        self.bg = None
        self.windows_run = 0

    def set_background(self, frames):
        self.bg = frames[0]

    def heatmaps(self, frames):
        self.windows_run += 1
        return self.maps[[frame[0, 0, 0] for frame in frames]]


def _frames(start, stop):
    return [np.broadcast_to(index, (540, 960, 3)) for index in range(start, stop)]


def test_moving_faint_track_overrides_stationary_strong_peak_across_windows():
    maps = np.zeros((10, 54, 96), np.float32)
    maps[:, 40, 20] = 0.8
    for i in range(6, 10):
        maps[i, 12, 20 + i] = 0.2
    detector = WeakCandidateTrackNet(CachedDetector(maps))
    first = detector.detect_with_weak_peaks(_frames(0, 8))
    # Two faint sightings cannot override a strong detection.
    assert first[-1][0][0][:2] == (200, 400)
    second = detector.detect_with_weak_peaks(_frames(8, 10))
    assert [anchors[0][:2] for anchors, _ in second] == [(280, 120), (290, 120)]
    assert detector.windows_run == 2
    detector.set_background(_frames(0, 1))
    assert detector.detect_with_weak_peaks(_frames(8, 10))[0][0][0][:2] == (200, 400)


def test_stationary_faint_and_isolated_peaks_cannot_create_observations():
    maps = np.zeros((8, 54, 96), np.float32)
    maps[:, 10, 25] = 0.2
    maps[2, 15, 30] = 0.4
    detector = WeakCandidateTrackNet(CachedDetector(maps))
    rows = detector.detect_with_weak_peaks(_frames(0, 8))
    assert all(not anchors for anchors, _ in rows)
    assert rows[2][1][0][:2] == (300, 150)
    assert all(not weak for index, (_, weak) in enumerate(rows) if index != 2)


def test_preserve_strong_center_and_every_measured_point_in_short_final_window():
    maps = np.zeros((5, 54, 96), np.float32)
    for i in range(5):
        maps[i, 10, 20 + i] = 0.65
        maps[i, 10, 21 + i] = 0.2
    detector = WeakCandidateTrackNet(CachedDetector(maps))
    rows = detector.detect_with_weak_peaks(_frames(0, 5))
    assert [strong[0][:2] for strong, _ in rows] == [(200 + 10 * i, 100) for i in range(5)]
    assert detector.windows_run == 1


def test_native_rows_replay_original_decoder_without_another_model_call():
    maps = np.zeros((4, 54, 96), np.float32)
    maps[0, 10, 20:23] = (0.2, 0.4, 0.8)
    maps[0, 12, 30] = 0.4
    maps[1, 25, 14] = 0.4
    maps[2, 10, 20] = 0.3
    model = CachedDetector(maps)
    detector = WeakCandidateTrackNet(model)
    frames = _frames(0, len(maps))
    detector.detect_with_weak_peaks(frames[:2])
    detector.detect_with_weak_peaks(frames[2:])
    assert detector.windows_run == 2
    expected = TrackNetV3.detect_with_weak_peaks(CachedDetector(maps), frames)
    assert detector.original_peaks == expected
    detector.set_background(frames)
    assert detector.original_peaks == []
