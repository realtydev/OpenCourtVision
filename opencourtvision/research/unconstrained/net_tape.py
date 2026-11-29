"""Read a well-supported centre tape candidate from a calibrated tennis frame."""

from dataclasses import dataclass
from math import isfinite

import numpy as np

from ...framing.check import LINES
from . import physics3d
from .court_calibration import MAX_FIT_AGE_S, MAX_REPROJECTION_PX

_HEIGHTS_M = np.linspace(0.55, 1.30, 76)
_CONTRAST_OFFSET_M = 0.05
_MIN_CONTRAST = 20
_MIN_SUPPORT = 0.55
_COMPETING_HEIGHT_M = 0.04
_COMPETING_SCORE = 0.85
_NET_X_M = physics3d.COURT_W / 2 + np.linspace(-0.85, 0.85, 48)

# Sample each candidate height and its lower and upper shoulders.
_SAMPLE_POINTS = np.empty((3, len(_HEIGHTS_M), len(_NET_X_M), 3))
_SAMPLE_POINTS[..., 0] = _NET_X_M
_SAMPLE_POINTS[..., 1] = physics3d.NET_Y
_SAMPLE_POINTS[..., 2] = _HEIGHTS_M[:, None] + np.array([0, -_CONTRAST_OFFSET_M, _CONTRAST_OFFSET_M])[:, None, None]


@dataclass(frozen=True)
class NetTapeEstimate:
    t_s: float
    height_m: float
    support_fraction: float


def _near_painted_lines(camera, points, radius_px):
    excluded = np.zeros(points.shape[:-1], dtype=bool)
    for line in LINES.values():
        world = np.c_[line, np.zeros(2)]
        if not (camera.depth(world) > 0).all():
            continue
        a, b = camera.project(world)
        ab = b - a
        length_sq = ab @ ab
        if length_sq <= 0:
            continue
        delta = points - a
        fraction = np.clip((delta @ ab) / length_sq, 0.0, 1.0)
        distance_sq = np.sum((delta - fraction[..., None] * ab) ** 2, axis=-1)
        excluded |= distance_sq <= radius_px ** 2
    return excluded


def detect_centre_tape(gray, pose, *, t_s, max_fit_age_s=MAX_FIT_AGE_S):
    """Estimate centre tape height from one undistorted grayscale uint8 frame.

    With a fresh pose, search 0.55–1.30 m in 1 cm steps. Compare a candidate
    band with its upper and lower shoulders and require image support on
    both sides of centre. Samples outside the frame or near projected court
    paint contribute no support. A missing, weak, or competing band yields
    no measurement. The support fraction uses the full band on each side.
    """
    if not 0 < max_fit_age_s < np.inf:
        raise ValueError("maximum fit age must be finite and positive")
    if pose is None or not isfinite(t_s) or not 0 <= t_s - pose.fitted_at_s <= max_fit_age_s:
        return None
    if not 0 <= pose.max_reprojection_px <= MAX_REPROJECTION_PX:
        return None
    camera = pose.camera
    width, height = camera.image_size
    gray = np.asarray(gray)
    if gray.shape != (height, width) or gray.dtype != np.uint8:
        raise ValueError("frame must be grayscale uint8 in the calibrated image size")

    if not (camera.depth(_SAMPLE_POINTS) > 0).all():
        return None
    pixels = camera.project(_SAMPLE_POINTS)
    # Bilinear sampling needs the band and both shoulders inside the crop.
    x, y = pixels[..., 0], pixels[..., 1]
    visible = ((x >= 0) & (x <= width - 1) & (y >= 0) & (y <= height - 1)).all(axis=0)
    if not visible.all():
        visible_support = visible.reshape(len(_HEIGHTS_M), 2, -1).mean(axis=2).min(axis=1)
        if not (visible_support >= _MIN_SUPPORT).any():
            return None

    import cv2

    bands = [cv2.remap(gray, uv[..., 0].astype(np.float32), uv[..., 1].astype(np.float32), cv2.INTER_LINEAR)
             for uv in pixels]
    contrast = bands[0].astype(np.int16) - np.maximum(bands[1], bands[2])
    excluded = _near_painted_lines(camera, pixels[0], radius_px=max(2.0, width / 320))
    contrast[~visible | excluded] = 0

    support = (contrast > _MIN_CONTRAST).reshape(len(_HEIGHTS_M), 2, -1).mean(axis=2).min(axis=1)
    score = np.median(np.maximum(contrast, 0), axis=1) * support
    best = int(np.argmax(score))
    if support[best] < _MIN_SUPPORT:
        return None
    competing = (np.abs(_HEIGHTS_M - _HEIGHTS_M[best]) > _COMPETING_HEIGHT_M) & (support >= _MIN_SUPPORT)
    if np.any(score[competing] >= _COMPETING_SCORE * score[best]):
        return None
    return NetTapeEstimate(float(t_s), float(_HEIGHTS_M[best]), float(support[best]))
