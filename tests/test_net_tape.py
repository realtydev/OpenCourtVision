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


def crop_view(frame, pose, *, x0=0, y0=0, x1=SIZE[0]):
    camera = pose.camera
    intrinsics = camera.K.copy()
    intrinsics[:2, 2] -= [x0, y0]
    cropped = np.ascontiguousarray(frame[y0:, x0:x1])
    cropped_camera = physics3d.Camera(intrinsics, camera.R, camera.t, cropped.shape[::-1])
    return cropped, CourtPose(cropped_camera, pose.fitted_at_s, pose.max_reprojection_px)


@pytest.mark.parametrize("axis", ["vertical", "horizontal"])
def test_reads_visible_centre_when_the_search_grid_crosses_the_crop(axis):
    pose = scene()
    height = 0.99
    frame = render(pose, [height], paint=True)
    if axis == "vertical":
        # The observed cord fits, but the upper search band extends past the crop.
        clip_top = int(pose.camera.project([*CENTRE[:2], 1.17])[1])
        frame, pose = crop_view(frame, pose, y0=clip_top)
    else:
        # Clip the end of one sampling band while keeping both sides of the cord.
        clip_left = int(pose.camera.project([CENTRE[0] - 0.65, CENTRE[1], height])[0])
        frame, pose = crop_view(frame, pose, x0=clip_left)

    estimate = detect_centre_tape(frame, pose, t_s=1.0)

    assert estimate is not None
    assert estimate.height_m == pytest.approx(height, abs=0.015)
    if axis == "horizontal":
        assert 0.55 <= estimate.support_fraction < 1.0


def test_border_and_one_sided_tape_cannot_provide_centre_height():
    pose = scene()
    clip_left = int(np.ceil(pose.camera.project([*CENTRE[:2], 0.99])[0]))
    frame, cropped_pose = crop_view(render(pose, [0.99], paint=True), pose, x0=clip_left)
    assert detect_centre_tape(frame, cropped_pose, t_s=1.0) is None

    clip_top = int(pose.camera.project([*CENTRE[:2], 1.17])[1])
    frame, cropped_pose = crop_view(render(pose, paint=True), pose, y0=clip_top)
    assert detect_centre_tape(frame, cropped_pose, t_s=1.0) is None


def test_tape_at_the_crop_edge_needs_visible_shoulders():
    pose = scene()
    height = 0.99
    clip_top = int(np.ceil(pose.camera.project([*CENTRE[:2], height])[1]))
    frame, pose = crop_view(render(pose, [height]), pose, y0=clip_top)
    assert detect_centre_tape(frame, pose, t_s=1.0) is None
