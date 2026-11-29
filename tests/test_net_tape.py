"""Centre tape measurements from generated pixels, without match footage."""

import numpy as np
import pytest

from opencourtvision.research.unconstrained import physics3d
from opencourtvision.research.unconstrained.court_calibration import CourtPose
from opencourtvision.research.unconstrained.net_tape import detect_centre_tape

cv2 = pytest.importorskip("cv2")
SIZE = (1280, 720)
CENTRE = (5.485, 11.885, 0)


def scene(centre=(2, -12, 6)):
    cam = physics3d.Camera.look_at(centre, CENTRE, 950, SIZE)
    return CourtPose(cam, 0.0, 0.2)


def render(pose, heights=(), *, strap=False, occluder=False, paint=False):
    rng = np.random.default_rng(43)
    frame = np.clip(90 + rng.normal(0, 4, SIZE[::-1]), 0, 255).astype(np.uint8)
    camera = pose.camera

    def draw(world, value):
        uv = np.rint(camera.project(world)).astype(np.int32)
        cv2.polylines(frame, [uv], False, value, 2, cv2.LINE_AA)

    x = np.linspace(-0.91, 11.88, 100)
    for height in heights:
        z = height + 0.002 * (x - CENTRE[0]) ** 2
        draw(np.c_[x, np.full_like(x, CENTRE[1]), z], 230)
    if strap:
        draw([[*CENTRE[:2], 0.0], [*CENTRE[:2], heights[0]]], 215)
    if paint:
        draw([[1.37, 18.285, 0], [9.60, 18.285, 0]], 230)
    if occluder:
        u, v = np.rint(camera.project([*CENTRE[:2], heights[0]])).astype(int)
        frame[v - 10:v + 10, u - 15:u + 15] = 80
    return frame


@pytest.mark.parametrize("position", [(2, -12, 6), (14, 3, 4.8)])
@pytest.mark.parametrize(("height", "strap"), [(0.83, False), (0.99, False), (1.03, True)])
def test_reads_tape_with_or_without_strap_and_with_court_paint(position, height, strap):
    pose = scene(position)
    frame = render(pose, [height], paint=True, strap=strap)
    estimate = detect_centre_tape(frame, pose, t_s=1.0)

    assert estimate.t_s == 1.0
    assert estimate.height_m == pytest.approx(height, abs=0.015)
    assert estimate.support_fraction >= 0.55


def test_far_service_line_cannot_replace_the_tape():
    pose = scene()
    assert detect_centre_tape(render(pose, paint=True), pose, t_s=1.0) is None


def test_no_measurement_for_hidden_or_competing_tape_or_stale_pose():
    pose = scene()
    assert detect_centre_tape(render(pose, [0.99], occluder=True), pose, t_s=1.0) is None
    assert detect_centre_tape(render(pose, [0.85, 1.06]), pose, t_s=1.0) is None
    assert detect_centre_tape(render(pose, [0.99]), pose, t_s=5.1) is None
    assert detect_centre_tape(render(pose, [0.99]), None, t_s=1.0) is None


def test_foreshortened_side_view_abstains():
    pose = scene((19.5, 13, 5.6))
    assert detect_centre_tape(render(pose, [0.99]), pose, t_s=1.0) is None
