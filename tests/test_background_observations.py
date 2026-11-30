import cv2
import numpy as np
import pytest

from opencourtvision.ball._fixed_camera.background_observations import reject_background_observations


def _at_middle(frames, point, confidence):
    middle = len(frames) // 2
    positions = np.full((len(frames), 2), np.nan)
    positions[middle] = point
    peaks = [[] for _ in frames]
    peaks[middle] = [[*point, confidence]]
    return reject_background_observations(frames, positions, peaks)


@pytest.mark.parametrize("confidence, stays", [(.25, False), (.75, True)])
def test_registers_the_background_on_both_sides_of_a_pan(confidence, stays):
    rng = np.random.default_rng(18)
    scene = rng.integers(40, 200, (90, 960, 3), dtype=np.uint8)
    frames = [np.roll(scene, shift, axis=1) for shift in range(15)]

    positions, removed = _at_middle(frames, (200, 45), confidence)

    assert np.isfinite(positions[7]).all() == stays
    assert removed.sum() == int(not stays)


@pytest.mark.parametrize("brightness", [5, 240])
def test_preserves_a_transient_light_or_dark_ball(brightness):
    rng = np.random.default_rng(3)
    scene = rng.integers(85, 145, (90, 960, 3), dtype=np.uint8)
    frames = [np.roll(scene, shift, axis=1) for shift in range(15)]
    cv2.circle(frames[7], (200, 45), 2, (brightness,) * 3, -1)

    positions, removed = _at_middle(frames, (200, 45), .04)

    np.testing.assert_equal(positions[7], [200, 45])
    assert not removed.any()


@pytest.mark.parametrize("separate_spot", [False, True])
def test_faint_peak_overlaps_large_moving_object(separate_spot):
    rng = np.random.default_rng(42)
    scene = rng.integers(15, 60, (90, 960, 3), dtype=np.uint8)
    frames = [scene.copy() for _ in range(15)]
    for i, frame in enumerate(frames):
        x = 200 + 7 * (i - 7)
        cv2.rectangle(frame, (x + 1, 32), (x + 12, 56), (200, 200, 200), -1)
    if separate_spot:
        cv2.circle(frames[7], (197, 45), 1, (235, 235, 235), -1)

    positions, removed = _at_middle(frames, (200, 45), .04)

    assert np.isfinite(positions[7]).all() == separate_spot
    assert removed.sum() == int(not separate_spot)


def test_ambiguous_flat_scene_and_incomplete_inputs():
    frames = [np.zeros((90, 960, 3), dtype=np.uint8)] * 15
    positions, removed = _at_middle(frames, (200, 45), .04)
    assert np.isfinite(positions[7]).all()
    assert not removed.any()
    with pytest.raises(ValueError, match="one position and peak row"):
        reject_background_observations(frames, positions[:-1], [[]] * len(frames))


def test_very_small_frame_can_skip_the_foreground_window_at_the_edge():
    frames = [np.zeros((24, 48, 3), dtype=np.uint8)] * 15
    positions, removed = _at_middle(frames, (6, 6), .04)
    np.testing.assert_equal(positions[7], [6, 6])
    assert not removed.any()
