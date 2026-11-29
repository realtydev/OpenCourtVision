"""Use a visible support shaft to propose a foot for net-anchor calibration."""

from itertools import combinations

import numpy as np

from .court_calibration import (
    COURT_LANDMARKS,
    MAX_REPROJECTION_PX,
    initialize_court_pose_from_net_anchors,
)

_MIN_SHAFT_PX = 12
_END_GAP_PX = 6
_MIN_CONTRAST = 16
_MAX_EDGES = 12
_COURT_CONTROLS = np.asarray(list(COURT_LANDMARKS.values()))


def _edges_near_support(gray, top, detector):
    height, width = gray.shape
    x, y = top
    x0 = max(0, round(x - height * 0.09))
    x1 = min(width, round(x + height * 0.09 + 1))
    y0 = max(0, round(y - 12))
    y1 = min(height, round(y + height * 0.10))
    if min(x1 - x0, y1 - y0) < _MIN_SHAFT_PX:
        return []
    found = detector.detect(np.ascontiguousarray(gray[y0:y1, x0:x1]))[0]
    if found is None:
        return []
    edges = found.reshape(-1, 2, 2) + [x0 - x, y0 - y]
    flip = edges[:, 0, 1] > edges[:, 1, 1]
    edges[flip] = edges[flip, ::-1]
    dx, dy = (edges[:, 1] - edges[:, 0]).T
    nearby = np.linalg.norm(edges[:, 0], axis=1) <= 11
    return edges[nearby & (dy >= _MIN_SHAFT_PX) & (abs(dx) < 0.66 * dy)]


def _trace_foot(gray, top, rows, edges):
    import cv2

    # Express the two edges as x = slope * y + intercept relative to the
    # cord support. The local segment search only proposes a shaft direction.
    delta = edges[:, 1] - edges[:, 0]
    slopes = delta[:, 0] / delta[:, 1]
    intercepts = edges[:, 0, 0] - slopes * edges[:, 0, 1]
    separation = float(np.ptp(intercepts))
    centre = float(intercepts.mean())
    if (not 2 <= separation <= 22 or np.ptp(slopes) > 0.10
            or abs(centre) > max(3, separation * 0.30)):
        return None
    slope = float(slopes.mean())
    flank = max(2.5, 0.85 * separation)
    x = (rows[:, None] * slope + centre + top[0] + [-flank, 0, flank]).astype(np.float32)
    y = np.broadcast_to((rows + top[1])[:, None], x.shape).astype(np.float32)
    height, width = gray.shape
    in_frame = ((x >= 1) & (x < width - 1) & (y < height - 1)).all(axis=1)
    scores = cv2.remap(gray, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(float)
    contrast = scores[:, 1:2] - scores[:, [0, 2]]
    bright = (contrast >= _MIN_CONTRAST).all(axis=1) & in_frame
    dark = (contrast <= -_MIN_CONTRAST).all(axis=1) & in_frame
    supported = bright if bright[:9].sum() > dark[:9].sum() else dark
    if supported[:9].sum() < 5:
        return None

    # Bridge short paint crossings. Require the shaft to end before the
    # border, with a whole run of unsupported samples visible below it.
    gaps = np.lib.stride_tricks.sliding_window_view(~supported, _END_GAP_PX)
    stops = np.flatnonzero(gaps.all(axis=1))
    if not len(stops):
        return None
    stop = int(stops[0])
    if stop < _MIN_SHAFT_PX or not in_frame[stop:stop + _END_GAP_PX].all():
        return None
    y_end = stop + 0.5
    return top + [slope * y_end + centre, y_end]


def _post_foot(gray, top, detector):
    height = gray.shape[0]
    rows = np.arange(1, min(int(height * 0.28), height - int(top[1])))
    if len(rows) < _MIN_SHAFT_PX + _END_GAP_PX:
        return None
    edges = _edges_near_support(gray, top, detector)
    if not 2 <= len(edges) <= _MAX_EDGES:
        return None
    candidates = [
        foot for pair in combinations(edges, 2)
        if (foot := _trace_foot(gray, top, rows, np.asarray(pair))) is not None
    ]
    if not candidates or np.linalg.norm(np.asarray(candidates) - candidates[0], axis=1).max() > 2:
        return None
    return np.median(candidates, axis=0)


def initialize_court_pose_from_visible_posts(
    gray, support_pixels, *, intrinsics, t_s, search_px=16, max_reprojection_px=MAX_REPROJECTION_PX,
):
    """Fit an oblique pose using two labelled cord supports and a visible post.

    Supply the two undistorted top pixels with their shared-frame labels. One
    visible shaft can propose a foot for the existing three-anchor calibration.
    When two feet independently produce a pose, require them to agree across
    the court. This opt-in initializer requires visible shaft edges and paint.
    """
    import cv2

    gray = np.asarray(gray)
    if gray.ndim != 2 or gray.dtype != np.uint8 or min(gray.shape) < 24:
        raise ValueError("net post initialization requires a uint8 grayscale frame")
    if len(support_pixels) != 2 or any(pixel is None for pixel in support_pixels.values()):
        return None
    if any(name not in COURT_LANDMARKS or COURT_LANDMARKS[name][2] == 0 for name in support_pixels):
        raise ValueError("use labelled net cord supports")
    tops = np.asarray(list(support_pixels.values()), dtype=float)
    if tops.shape != (2, 2):
        raise ValueError("net cord supports must contain x and y pixels")
    if not ((tops >= 0) & (tops < gray.shape[::-1])).all():
        return None

    detector = cv2.createLineSegmentDetector()
    poses = []
    for name, top in zip(support_pixels, tops, strict=True):
        foot = _post_foot(gray, top, detector)
        if foot is None:
            continue
        pose = initialize_court_pose_from_net_anchors(
            gray, support_pixels, foot_support=name, foot_pixel=foot, intrinsics=intrinsics,
            t_s=t_s, search_px=search_px, max_reprojection_px=max_reprojection_px,
        )
        if pose is not None:
            poses.append(pose)
    if not poses:
        return None
    if len(poses) == 2:
        first, second = (pose.camera for pose in poses)
        if not all((camera.depth(_COURT_CONTROLS) > 0).all() for camera in (first, second)):
            return None
        separation = np.linalg.norm(first.project(_COURT_CONTROLS) - second.project(_COURT_CONTROLS), axis=1)
        if separation.max() > max_reprojection_px:
            return None
    return min(poses, key=lambda pose: pose.max_reprojection_px)
