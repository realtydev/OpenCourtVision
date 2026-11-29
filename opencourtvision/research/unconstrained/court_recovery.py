"""Reacquire a local court pose after camera motion using a verified image."""

import numpy as np

from ...ball.geometry import _match_similarity
from . import physics3d
from .court_calibration import NET_SUPPORT_OFFSET_M, _keeps_court_orientation
from .net_posts import initialize_court_pose_from_oriented_paint

_MIN_INLIERS = 40
_MIN_INLIER_FRACTION = 0.30
_MIN_INLIER_AREA_FRACTION = 0.015
_MARGIN_M = 0.3
_PYRAMID_LEVELS = 4
# Reserve image-space room outside the court hull for a rotated ORB patch
# and its blur at the coarsest of four levels (default 1.2 scale factor).
_MASK_MARGIN_PX = 48
_COURT_VOLUME = np.array([
    [x, y, z]
    for x in (-NET_SUPPORT_OFFSET_M - _MARGIN_M, physics3d.COURT_W + NET_SUPPORT_OFFSET_M + _MARGIN_M)
    for y in (-_MARGIN_M, physics3d.COURT_L + _MARGIN_M)
    for z in (0, 1.2)
])


def _background_mask(image_size, polygon):
    import cv2

    mask = np.full(image_size[::-1], 255, np.uint8)
    cv2.fillConvexPoly(mask, cv2.convexHull(np.rint(polygon).astype(np.int32)), 0)
    width = 2 * _MASK_MARGIN_PX + 1
    return cv2.erode(mask, cv2.getStructuringElement(cv2.MORPH_RECT, (width, width)))


def _court_polygon(camera):
    if (camera.depth(_COURT_VOLUME) <= 0).any():
        return None
    pixels = camera.project(_COURT_VOLUME)
    if not np.isfinite(pixels).all() or np.abs(pixels).max() > 4 * max(camera.image_size):
        return None
    return pixels


def _well_supported(source, target, matches, image_size):
    import cv2

    if len(source) < max(_MIN_INLIERS, _MIN_INLIER_FRACTION * matches):
        return False
    min_area = np.prod(image_size) * _MIN_INLIER_AREA_FRACTION
    return all(cv2.contourArea(cv2.convexHull(points)) >= min_area for points in (source, target))


def recover_court_pose(reference_frame, frame, reference, *, shift_px, t_s, support_layout):
    """Verify a fresh paint and net fit using background evidence to carry the local end."""
    camera = reference.camera
    polygon = _court_polygon(camera)
    if polygon is None:
        return None

    reference_mask = _background_mask(camera.image_size, polygon)
    frame_mask = _background_mask(camera.image_size, polygon + shift_px)
    affine, source, target, info = _match_similarity(
        reference_frame, frame, reference_mask, frame_mask, _MIN_INLIERS, mutual=True, pyramid_levels=_PYRAMID_LEVELS,
    )
    if affine is None or not _well_supported(source, target, info["matches"], camera.image_size):
        return None

    seed = np.vstack((affine, [0, 0, 1])) @ camera.P[:, (0, 1, 3)]
    pose = initialize_court_pose_from_oriented_paint(
        frame, seed, intrinsics=camera.K, t_s=t_s, support_layout=support_layout,
    )
    if pose is None or not _keeps_court_orientation(pose.camera, camera):
        return None

    # The shifted mask was a prediction. Check the surviving matches against
    # the court's actual new projection before promoting this fit.
    recovered_polygon = _court_polygon(pose.camera)
    if recovered_polygon is None:
        return None
    x, y = target.astype(int).T
    outside = _background_mask(camera.image_size, recovered_polygon)[y, x] != 0
    if not _well_supported(source[outside], target[outside], info["matches"], camera.image_size):
        return None
    return pose
