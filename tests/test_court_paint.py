"""Court paint observations from rendered tennis frames."""

import numpy as np
import pytest

from opencourtvision.framing.check import LINES
from opencourtvision.research.unconstrained import physics3d
from opencourtvision.research.unconstrained.court_calibration import COURT_LANDMARKS
from opencourtvision.research.unconstrained.court_paint import observe_court_paint

cv2 = pytest.importorskip("cv2")
SIZE = (1280, 720)
TARGET = (5.485, 11.885, 0.0)


def render_markings(camera, lines=LINES.values()):
    rng = np.random.default_rng(112)
    gray = np.clip(rng.normal(85, 3, SIZE[::-1]), 0, 255).astype(np.uint8)
    for a, b in lines:
        a, b = map(np.asarray, (a, b))
        axis = b - a
        side = 0.025 * np.array([-axis[1], axis[0]]) / np.linalg.norm(axis)
        polygon = camera.ground_to_image([a - side, a + side, b + side, b - side])
        cv2.fillConvexPoly(gray, np.round(polygon * 16).astype(np.int32), 215, cv2.LINE_AA, 4)
    return gray


@pytest.mark.parametrize(("eye", "minimum"), [((2, -15, 6), 10), ((19.5, 12, 6.5), 6)])
def test_paint_recovers_visible_junctions_after_pan(eye, minimum):
    before = physics3d.Camera.look_at(eye, TARGET, 900, SIZE)
    moved = physics3d.Camera.look_at(eye, np.array(TARGET) + [.17, .09, .015], 900, SIZE)
    observed = observe_court_paint(render_markings(moved), before.P[:, (0, 1, 3)])

    assert len(observed) >= minimum
    expected = np.array([moved.project(COURT_LANDMARKS[name]) for name in observed])
    initial = np.array([before.project(COURT_LANDMARKS[name]) for name in observed])
    assert np.median(np.linalg.norm(expected - initial, axis=1)) > 4
    np.testing.assert_allclose(list(observed.values()), expected, atol=1.25)


def test_clipped_markings_and_paint_free_image_are_not_observations():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    seed = camera.P[:, (0, 1, 3)]
    service_only = [LINES[key] for key in ("near_service", "far_service", "centre_service")]

    assert set(observe_court_paint(render_markings(camera, service_only), seed)) == {
        "near_centre_service", "far_centre_service",
    }
    assert observe_court_paint(render_markings(camera, []), seed) == {}
    cropped = render_markings(camera)
    cropped[:, :640] = 85
    observed = observe_court_paint(cropped, seed)
    assert all(x > 640 for x, _ in observed.values())
    assert len(observed) < len(observe_court_paint(render_markings(camera), seed))


def test_unrelated_stripes_outside_the_reference_court_do_not_complete_a_pose():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    gray = render_markings(camera, [])
    cv2.line(gray, (0, 110), (SIZE[0] - 1, 110), 245, 4)
    cv2.line(gray, (0, 640), (SIZE[0] - 1, 640), 245, 3)
    assert observe_court_paint(gray, camera.P[:, (0, 1, 3)]) == {}


def test_competing_near_baseline_removes_only_ambiguous_junctions():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    extra_baseline = ((0.0, 0.30), (10.97, 0.30))
    gray = render_markings(camera, [*LINES.values(), extra_baseline])
    observed = observe_court_paint(gray, camera.P[:, (0, 1, 3)])

    assert "far_left_doubles_corner" in observed
    assert "near_centre_service" in observed
    assert not any(name.startswith("near_") and name.endswith("_corner") for name in observed)


def test_seed_homography_is_scale_invariant_and_must_be_invertible():
    camera = physics3d.Camera.look_at([2, -15, 6], TARGET, 900, SIZE)
    gray = render_markings(camera)
    seed = camera.P[:, (0, 1, 3)]
    reference = observe_court_paint(gray, seed)
    assert reference
    assert observe_court_paint(gray, -seed * 1e-220) == reference
    with pytest.raises(ValueError, match="invertible"):
        observe_court_paint(gray, np.zeros((3, 3)))
