"""Initialize a local tennis camera pose from visible court and net evidence."""

import numpy as np

from ...framing.court_fit import fit_court
from .court_calibration import MAX_REPROJECTION_PX, _fit_inputs
from .court_oblique import initialize_court_pose_from_oblique_frame
from .court_paint import NEAR_SEED_SEARCH_PX
from .net_posts import initialize_court_pose_from_oriented_paint


def initialize_court_pose_from_frame(gray, *, intrinsics, t_s, support_layout):
    """Fit one undistorted frame with known intrinsics and visible support layout.

    Try the coarse end-on court finder first. Use calibrated line families
    if that candidate cannot be verified. Fresh paint, the cord at a post
    or stick, and its visible foot must pass the existing geometric checks.
    A successful pose uses this camera's local court end.
    """
    gray = np.asarray(gray)
    if gray.ndim != 2 or min(gray.shape) < 2 or gray.dtype != np.uint8:
        raise ValueError("court initialization requires a uint8 grayscale frame")
    if support_layout not in ("singles", "doubles"):
        raise ValueError("support layout must be singles or doubles")
    intrinsics, _, _, _ = _fit_inputs({}, intrinsics, gray.shape[::-1], t_s, MAX_REPROJECTION_PX)
    report, _ = fit_court([gray], "tennis", render_overlay=False)
    if report["detected"]:
        seed_h = np.linalg.inv(report["H_img2court"])
        pose = initialize_court_pose_from_oriented_paint(
            gray, seed_h, intrinsics=intrinsics, t_s=t_s, support_layout=support_layout, search_px=NEAR_SEED_SEARCH_PX,
        )
        if pose is not None:
            return pose
    return initialize_court_pose_from_oblique_frame(gray, intrinsics=intrinsics, t_s=t_s, support_layout=support_layout)
