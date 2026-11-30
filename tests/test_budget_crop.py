import numpy as np
import pytest

from opencourtvision.ball._fixed_camera import budget_crop


def _crossing():
    track = np.column_stack((310 + 2 * np.arange(40), np.full(40, 230.0)))
    track[10:23] = np.nan
    return track


def test_tiles_cover_a_gap_from_either_moving_boundary():
    height, width = 540, 960
    positions = _crossing()
    positions[:10] = (800, 450)  # The previous full-frame track switched to a stationary object.
    jobs = budget_crop._tile_jobs(positions, height, width, 30)
    for frame in range(10, 23):
        assert any(start <= frame < start + 8 and x + 7 <= 310 + 2 * frame < x + 121
                   and y + 7 <= 230 < y + 121 for start, x, y in jobs)
    assert all((x - 224) % 8 == 0 and (y - 126) % 8 == 0 for _, x, y in jobs)


def test_track_can_cross_old_center_crop_edge():
    positions = _crossing()
    positions[np.isfinite(positions[:, 0]), 1] = 120
    jobs = budget_crop._tile_jobs(positions, 540, 960, 30)
    assert any(start <= 15 < start + 8 and y + 7 <= 120 < y + 121 for start, _, y in jobs)


@pytest.mark.parametrize("moving, expected", [(False, 0), (True, 8)])
def test_only_observed_moving_runs_fill_missing_positions(monkeypatch, moving, expected):
    def predict(model, frames, jobs):
        assert jobs
        yield from ((i, 320 + 2 * i * moving, 230, 0.8) for i in range(7, 18))
        yield 20, 352, 230, 0.9

    monkeypatch.setattr(budget_crop, "_detect_tiles", predict)
    positions = _crossing()
    frames = [np.zeros((540, 960, 3), dtype=np.uint8)] * len(positions)
    result, mask = budget_crop.recover_from_budget_crop(None, frames, positions, 30)
    assert mask.sum() == expected
    assert not mask[:10].any()
    assert not mask[20]
    np.testing.assert_array_equal(result[~mask], positions[~mask])


def test_empty_or_unanchored_video_does_no_inference():
    for frames, positions in (([], np.empty((0, 2))), ([np.zeros((160, 200, 3))] * 8, np.full((8, 2), np.nan))):
        result, mask = budget_crop.recover_from_budget_crop(None, frames, positions, 30)
        np.testing.assert_array_equal(result, positions)
        assert not mask.any()
