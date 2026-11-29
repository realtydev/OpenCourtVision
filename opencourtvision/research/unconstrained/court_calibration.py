"""Fit per-view tennis camera poses from labelled landmarks and motion samples."""

from dataclasses import dataclass
from types import MappingProxyType

import numpy as np

from opencourtvision.robust.camera_motion import CAM

from . import physics3d

SINGLES_WIDTH_M = 8.23
SERVICE_LINE_M = 6.40
NET_SUPPORT_HEIGHT_M = 1.07
NET_SUPPORT_OFFSET_M = 0.914
MIN_LANDMARKS = 6
MIN_COURT_SPREAD_M = 1.0
MIN_IMAGE_SPREAD_FRAC = 0.02
MAX_REPROJECTION_PX = 3.0
MAX_FIT_AGE_S = 5.0


def _landmarks():
    """Court in metres from the near-left doubles corner, with z up."""
    length, width = physics3d.COURT_L, physics3d.COURT_W
    centre_x, net_y = width / 2, length / 2
    singles_left = (width - SINGLES_WIDTH_M) / 2
    singles_right = width - singles_left
    sidelines = {"doubles": (0.0, width), "singles": (singles_left, singles_right)}
    points = {}
    for format_, (left_x, right_x) in sidelines.items():
        for side, x_m in (("left", left_x), ("right", right_x)):
            points[f"near_{side}_{format_}_corner"] = (x_m, 0.0, 0.0)
            points[f"far_{side}_{format_}_corner"] = (x_m, length, 0.0)
        points[f"net_left_{format_}_support"] = (left_x - NET_SUPPORT_OFFSET_M, net_y, NET_SUPPORT_HEIGHT_M)
        points[f"net_right_{format_}_support"] = (right_x + NET_SUPPORT_OFFSET_M, net_y, NET_SUPPORT_HEIGHT_M)
    for end, y_m in (("near", net_y - SERVICE_LINE_M), ("far", net_y + SERVICE_LINE_M)):
        for side, x_m in (("left", singles_left), ("centre", centre_x), ("right", singles_right)):
            points[f"{end}_{side}_service"] = (x_m, y_m, 0.0)
    return points


# See Rule 1 of the ITF Rules of Tennis for courts and net supports.
COURT_LANDMARKS = MappingProxyType(_landmarks())


@dataclass(frozen=True)
class CourtPose:
    camera: physics3d.Camera
    fitted_at_s: float
    max_reprojection_px: float


def fit_court_pose(observations, *, intrinsics, image_size, t_s, max_reprojection_px=MAX_REPROJECTION_PX):
    """Fit from landmark names mapped to undistorted (x, y) pixels or None.

    Net-support labels name the point supporting the cord at 1.07 m. Both
    support layouts share the doubles-alley court frame. Return None when
    visible evidence or the reprojection check cannot support the pose.
    """
    K = np.asarray(intrinsics, dtype=float)
    if (
        K.shape != (3, 3) or not np.isfinite(K).all()
        or not np.array_equal(K[2], [0, 0, 1])
        or K[0, 1] != 0 or K[1, 0] != 0 or min(K[0, 0], K[1, 1]) <= 0
    ):
        raise ValueError("intrinsics must be a finite zero-skew pinhole camera matrix")
    size = np.asarray(image_size, dtype=float)
    if size.shape != (2,) or not np.isfinite(size).all() or (size <= 0).any() or not np.equal(np.floor(size), size).all():
        raise ValueError("image_size must contain positive integer width and height")
    if not np.isfinite(t_s) or not 0 < max_reprojection_px < np.inf:
        raise ValueError("timestamp and reprojection threshold must be finite, with a positive threshold")

    world, image = [], []
    for label, value in observations.items():
        if label not in COURT_LANDMARKS:
            raise ValueError(f"unknown court landmark: {label}")
        if value is None:
            continue
        uv = np.asarray(value, dtype=float)
        if uv.shape != (2,):
            raise ValueError(f"landmark {label} must contain x and y pixels")
        if ((uv >= 0) & (uv < size)).all():
            world.append(COURT_LANDMARKS[label])
            image.append(uv)
    if len(world) < MIN_LANDMARKS:
        return None

    xyz, uv = np.array(world), np.array(image)
    ground = xyz[:, 2] == 0
    if ground.sum() < 4 or ground.all():
        return None
    court_xy = xyz[ground, :2]
    if np.linalg.svd(court_xy - court_xy.mean(axis=0), compute_uv=False)[1] < MIN_COURT_SPREAD_M:
        return None
    if np.linalg.svd(uv - uv.mean(axis=0), compute_uv=False)[1] < MIN_IMAGE_SPREAD_FRAC * np.linalg.norm(size):
        return None

    import cv2

    try:
        ok, rvec, tvec = cv2.solvePnP(xyz, uv, K, None, flags=cv2.SOLVEPNP_SQPNP)
        if not ok:
            return None
        rotation, _ = cv2.Rodrigues(rvec)
    except cv2.error:
        return None
    if not np.isfinite(rotation).all() or not np.isfinite(tvec).all():
        return None
    camera = physics3d.Camera(K.copy(), rotation, tvec, tuple(map(int, size)))
    if camera.centre[2] <= 0 or not (camera.depth(xyz) > 0).all():
        return None
    error = float(np.linalg.norm(camera.project(xyz) - uv, axis=1).max())
    if not error <= max_reprojection_px:
        return None
    return CourtPose(camera, float(t_s), error)


def fit_view_timeline(
    times_s, observations, motion, *, intrinsics, image_size, max_offset_px=CAM["DRIFT_PX"], max_fit_age_s=MAX_FIT_AGE_S,
):
    """Return a fresh CourtPose or None for each sample on one view's timeline.

    Supply camera_motion.analyze output for the same samples. An absent
    observation row carries forward the current fit while motion stays
    reliable and within max_offset_px of the fit anchor, in motion proxy
    pixels. It also expires once its age exceeds max_fit_age_s.
    Movement events, unreliable samples, and failed fits clear the active
    pose until new landmarks support a fit.
    """
    times = np.asarray(times_s, dtype=float)
    offsets = np.asarray(motion["offset"], dtype=float)
    reliable = np.asarray(motion["reliable"], dtype=bool)
    unstable = np.asarray(motion["unstable"], dtype=bool)
    if times.ndim != 1 or not np.isfinite(times).all() or not (np.diff(times) > 0).all():
        raise ValueError("sample times must be finite and strictly increasing")
    shape = times.shape
    if len(observations) != len(times) or offsets.shape != (len(times), 2) or reliable.shape != shape or unstable.shape != shape:
        raise ValueError("landmark and motion observations must match the sample times")
    if not 0 < max_offset_px < np.inf:
        raise ValueError("max_offset_px must be finite and positive")
    if not 0 < max_fit_age_s < np.inf:
        raise ValueError("max_fit_age_s must be finite and positive")
    moves = {int(np.searchsorted(times, t)) for t, _, _ in motion["events"]}

    results = []
    active = anchor_offset = None
    for i, (sample_time, landmarks, offset) in enumerate(zip(times, observations, offsets)):
        if unstable[i] or not reliable[i] or not np.isfinite(offset).all():
            active = None
        else:
            if active is not None and (
                i in moves or sample_time - active.fitted_at_s > max_fit_age_s
                or np.linalg.norm(offset - anchor_offset) > max_offset_px
            ):
                active = None
            if landmarks is not None:
                active = fit_court_pose(landmarks, intrinsics=intrinsics, image_size=image_size, t_s=sample_time)
                anchor_offset = offset
        results.append(active)
    return results
