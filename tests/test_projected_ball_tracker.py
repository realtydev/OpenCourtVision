import numpy as np

from opencourtvision.ball import fixed_camera


def test_projected_tracker_returns_source_pixels_and_leaves_unobserved_frames_missing(monkeypatch):
    class StubTrackNet:
        def __init__(self, *, weights, device, fast_mps, input_size=(512, 288)):
            self.device = device
            self.input_size = input_size
            self.bg = None

        def set_background(self, frames):
            assert frames[0].shape == (540, 960, 3)
            self.bg = True

        def heatmaps(self, frames):
            maps = np.zeros((len(frames), 54, 96), dtype=np.float32)
            for heatmap, frame in zip(maps, frames):
                assert frame.shape == (540, 960, 3)
                index = int(frame[0, 0, 0])
                if index != 2:
                    heatmap[15, 20 + index] = 0.95
            return maps

    monkeypatch.setattr(fixed_camera, "TrackNetV3", StubTrackNet)
    tracker = fixed_camera.ProjectedBallTracker()
    frames = (np.full((270, 480, 3), index, dtype=np.uint8) for index in range(5))

    np.testing.assert_allclose(tracker.track(frames, fps=60), [
        (100, 75), (105, 75), (np.nan, np.nan), (115, 75), (120, 75),
    ])
    assert tracker.track(iter(()), fps=60).shape == (0, 2)
