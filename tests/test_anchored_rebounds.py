import cv2
import numpy as np
import pytest

from opencourtvision.ball._fixed_camera.anchored_rebounds import recover_anchored_rebounds, recover_projected_rebounds


def _scene(*, confirm=True, bounce=True):
    frames, centers, rows = [], [], []
    for i in range(18):
        frame = np.full((100, 140, 3), 20, np.uint8)
        x = 16 + 5 * i
        y = 22 + 4 * min(i, 7) - 3 * max(0, i - 7) if bounce else 15 + 4 * i
        cv2.circle(frame, (x, y), 2, (30, 245, 230), -1)
        frames.append(frame)
        centers.append((x, y) if i <= 7 else (6, 6))
        row = [(6, 6, 0.9)]
        if i <= 7 or (confirm and i >= 11):
            row.append((x, y, 0.35))
        rows.append(row)
    return frames, np.array(centers, dtype=float), rows


@pytest.mark.parametrize("direction", [1, -1])
def test_recovers_image_observed_rebound_when_track_switches(direction):
    frames, observed, rows = _scene()
    events = recover_anchored_rebounds(frames[::direction], observed[::direction], rows[::direction], [], 25)
    expected = 7 if direction == 1 else len(frames) - 1 - 7
    assert events == [dict(frame=expected, t=expected / 25, x=51.0, y=50.0, source="anchored_rebound")]


def test_requires_neural_confirmation_after_rebound():
    frames, observed, rows = _scene(confirm=False)
    assert recover_anchored_rebounds(frames, observed, rows, [], 25) == []


def test_continued_descent_is_not_a_rebound():
    frames, observed, rows = _scene(bounce=False)
    assert recover_anchored_rebounds(frames, observed, rows, [], 25) == []


def test_existing_event_has_precedence():
    frames, observed, rows = _scene()
    existing = [dict(frame=8, source="original")]
    assert recover_anchored_rebounds(frames, observed, rows, existing, 25) == existing


def _shallow_flight(fps=25, *, lateral_turn=0, vertical_impulse=18):
    # A ball approaching the camera still moves down the image after ground contact.
    t = (np.arange(round(1.6 * fps)) / fps - 0.82) * 25
    x = 130 + 0.4 * t + lateral_turn * np.maximum(t, 0)
    y = 260 + 18 * t + 0.55 * t ** 2 - vertical_impulse * np.maximum(t, 0)
    observed = np.c_[x, y]
    return observed, [[(*point, 0.6)] for point in observed]


@pytest.mark.parametrize("fps", [25, 30, 60])
def test_detects_shallow_projected_ground_contact_between_observations(fps):
    observed, rows = _shallow_flight(fps)
    found = recover_projected_rebounds(observed, rows, [], fps)
    assert len(found) == 1
    assert found[0]["source"] == "projected_rebound"
    assert abs(found[0]["frame"] - 0.82 * fps) <= 1
    np.testing.assert_allclose([found[0]["x"], found[0]["y"]], [130, 260], atol=1)


def test_projected_rebound_requires_continued_horizontal_motion_and_vertical_impulse():
    for kwargs in ({"lateral_turn": 9}, {"vertical_impulse": 0}):
        observed, rows = _shallow_flight(**kwargs)
        assert recover_projected_rebounds(observed, rows, [], 25) == []


def test_projected_rebound_requires_measured_departure_and_keeps_existing_contact():
    observed, rows = _shallow_flight()
    existing = [dict(frame=21, source="original")]
    assert recover_projected_rebounds(observed, rows, existing, 25) == existing
    rows[20:] = [[] for _ in rows[20:]]
    assert recover_projected_rebounds(observed, rows, [], 25) == []


def test_projected_rebound_rejects_a_switch_to_a_parallel_track():
    observed, _ = _shallow_flight()
    observed[21:, 0] += 12
    rows = [[(*point, 0.7)] for point in observed]
    assert recover_projected_rebounds(observed, rows, [], 25) == []


def test_projected_rebound_requires_two_complete_measured_arcs():
    observed, rows = _shallow_flight()
    assert recover_projected_rebounds(observed[17:24], rows[17:24], [], 25) == []
    observed[19] = np.nan
    assert recover_projected_rebounds(observed, rows, [], 25) == []
