import cv2
import numpy as np

from opencourtvision.ball._fixed_camera.fast_crop import recover_from_fast_crop


def _dropout(rebound=True):
    frames = []
    positions = np.full((48, 2), np.nan)
    for frame in range(len(positions)):
        x = 85 - frame
        y = 20 + (min(frame, 52 - frame) if rebound else frame)
        image = np.zeros((90, 110, 3), dtype=np.uint8)
        cv2.circle(image, (x, y), 1, (200, 200, 200), -1)
        frames.append(image)
        if frame < 16:
            positions[frame] = (x, y)
    return frames, positions


def test_motion_crop_recovers_observed_rebound_inside_dropout():
    frames, positions = _dropout()
    result, mask, events = recover_from_fast_crop(frames, positions, [], 60)
    assert [(e["frame"], e["source"]) for e in events] == [(26, "fast_crop")]
    np.testing.assert_allclose(result[26], (59, 46), atol=0.6)
    np.testing.assert_array_equal(mask[:16], False)
    assert mask[23:30].all()
    assert np.isnan(positions[26]).all()


def test_motion_crop_requires_a_rebound_and_skips_existing_calls():
    frames, positions = _dropout(rebound=False)
    _, mask, events = recover_from_fast_crop(frames, positions, [], 60)
    assert not mask.any()
    assert events == []

    frames, positions = _dropout()
    original = [{"frame": 25, "source": "detector"}]
    _, mask, events = recover_from_fast_crop(frames, positions, original, 60)
    assert events == original
    assert not mask.any()
