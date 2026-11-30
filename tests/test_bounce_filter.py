import numpy as np
import pytest

from opencourtvision.ball._fixed_camera.bounce_filter import filter_bounces


def _contact(fps, before, after):
    frame = round(fps / 2)
    t = np.arange(-frame, frame + 1)[:, None] / fps
    pos = [350, 250] + t * np.where(t < 0, before, after)
    return pos, {"frame": frame, "source": "detector"}


@pytest.mark.parametrize("fps", [25, 30, 60])
def test_keeps_ground_rebound_with_small_lateral_shift(fps):
    pos, event = _contact(fps, [20, 80], [-14, -150])
    # One missing point on either side still leaves observable motion.
    pos[[event["frame"] - 1, event["frame"] + 1]] = np.nan
    assert filter_bounces(pos, [event], fps) == ([event], [])


@pytest.mark.parametrize(("before", "after", "reason"), [
    ([60, 80], [-65, -110], "lateral_reversal"),
    ([60, 80], [200, -110], "lateral_acceleration"),
    ([60, 80], [60, -4], "weak_vertical_rebound"),
])
def test_rejects_contact_or_jitter_without_changing_events(before, after, reason):
    pos, event = _contact(60, before, after)
    accepted, rejected = filter_bounces(pos, [event], 60)
    assert accepted == []
    assert rejected == [{**event, "reason": reason}]
    assert "reason" not in event


def test_requires_observations_at_contact_and_on_both_sides():
    pos, event = _contact(30, [30, 80], [30, -50])
    frame = event["frame"]
    pos[frame + 1:frame + 4] = np.nan
    _, rejected = filter_bounces(pos, [event], 30)
    assert rejected[0]["reason"] == "insufficient_side_observations"
    pos[frame] = np.nan
    _, rejected = filter_bounces(pos, [event], 30)
    assert rejected[0]["reason"] == "missing_contact_observation"
