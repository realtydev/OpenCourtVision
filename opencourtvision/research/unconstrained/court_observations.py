"""Opt-in observations in the shared tennis court frame."""

from dataclasses import dataclass
from itertools import product
from math import isfinite

import numpy as np

from ...framing.check import CHECK, player_court_zone, players_by_side
from . import physics3d
from .court_calibration import MAX_FIT_AGE_S, MAX_REPROJECTION_PX, CourtPose

MIN_VIEW_ANGLE_DEG = 3.0
MAX_SYNC_ERROR_S = 0.005

_PLAYER_ZONE_CORNERS = np.array(list(product(CHECK["ZONE_X"], CHECK["ZONE_Y"], (0.0,))))


@dataclass(frozen=True)
class ViewObservation:
    """An undistorted image point with its valid pose on the same clock."""

    t_s: float
    xy_px: tuple[float, float] | None
    pose: CourtPose | None


@dataclass(frozen=True)
class PlayerBoxFrame:
    """Deduplicated player boxes in the undistorted frame of a match-clock pose."""

    t_s: float
    pose: CourtPose | None
    boxes_px: np.ndarray | None


@dataclass(frozen=True)
class CourtPoint:
    t_s: float
    xyz_m: tuple[float, float, float]
    ray_angle_deg: float
    max_reprojection_px: float

    def flight_anchor(self, *, reference_t_s, weight):
        """Return a relative-time anchor for physics3d.ballistic_dlt."""
        if not isfinite(reference_t_s) or not 0 < weight < np.inf:
            raise ValueError("flight reference time and positive anchor weight must be finite")
        return (self.t_s - reference_t_s, self.xyz_m, weight)


@dataclass(frozen=True)
class CentreNetHeight:
    t_s: float
    height_m: float
    reprojection_px: float


def tennis_format(reliable_player_count, *, configured=None):
    """Use the in-play count if known, with the explicit setting as fallback."""
    if configured not in (None, "singles", "doubles"):
        raise ValueError("configured tennis format must be singles or doubles")
    if reliable_player_count == 2:
        return "singles"
    if reliable_player_count == 4:
        return "doubles"
    return configured


def _fresh_pose(t_s, pose, max_fit_age_s, max_reprojection_px):
    return (
        pose is not None and isfinite(t_s)
        and 0 <= t_s - pose.fitted_at_s <= max_fit_age_s
        and 0 <= pose.max_reprojection_px <= max_reprojection_px
    )


def infer_tennis_format(frames, *, configured=None, player_court_margin_m=None):
    """Infer a format from one active-play window, or use the configured fallback.

    Supply distinct sample times on the match clock and post-NMS xyxy boxes
    from the same undistorted frame. Use no pose for an invalidated sample and
    no boxes if the detector did not run. The full ground play zone must be
    visible. Set player_court_margin_m to use measured run-off instead of
    the default play zone. Require three agreeing timestamps across at least one second.
    One-person and empty detections supply no evidence. An unbalanced count
    of two or more, or conflicting balanced counts, leaves the window unresolved.
    """
    fallback = tennis_format(None, configured=configured)
    zone_corners = _PLAYER_ZONE_CORNERS
    if player_court_margin_m is not None:
        zone = player_court_zone(player_court_margin_m)
        zone_corners = np.array(list(product(*zone, (0.0,))))
    player_options = {"PLAYER_COURT_MARGIN_M": player_court_margin_m}
    supporting_times = set()
    players_per_side = None
    for frame in frames:
        if frame.boxes_px is None or not _fresh_pose(frame.t_s, frame.pose, MAX_FIT_AGE_S, MAX_REPROJECTION_PX):
            continue
        camera = frame.pose.camera
        if not np.all(camera.depth(zone_corners) > 0):
            continue
        if not np.all(camera.in_image(camera.project(zone_corners))):
            continue
        counts = players_by_side(camera.P[:, (0, 1, 3)], frame.boxes_px, player_options)
        near, far = counts["near"], counts["far"]
        if near + far < 2:
            continue
        if near != far or near not in (1, 2) or players_per_side not in (None, near):
            return fallback
        players_per_side = near
        supporting_times.add(frame.t_s)
    if len(supporting_times) >= 3 and max(supporting_times) - min(supporting_times) >= 1.0:
        return tennis_format(2 * players_per_side, configured=configured)
    return fallback


def _usable(view, max_fit_age_s, max_reprojection_px):
    if view.xy_px is None or not _fresh_pose(view.t_s, view.pose, max_fit_age_s, max_reprojection_px):
        return False
    uv = np.asarray(view.xy_px, dtype=float)
    return uv.shape == (2,) and bool(view.pose.camera.in_image(uv))

def _limits(max_fit_age_s, max_reprojection_px, min_view_angle_deg):
    if not (0 < max_fit_age_s < np.inf and 0 < max_reprojection_px < np.inf and 0 < min_view_angle_deg <= 90):
        raise ValueError("fit age, reprojection limit, and view angle must be finite and positive")


def triangulate(
    first, second, *, max_sync_error_s=MAX_SYNC_ERROR_S, max_fit_age_s=MAX_FIT_AGE_S,
    min_ray_angle_deg=MIN_VIEW_ANGLE_DEG, max_reprojection_px=MAX_REPROJECTION_PX,
):
    """Reconstruct one paired ball observation, or abstain on weak geometry.

    Pair observations on the match clock before calling; the time tolerance
    rejects mismatches and does not compensate for motion between exposures.
    A pose invalidated by camera motion must be passed as None. The returned
    coordinate uses the metres and axes of physics3d.Camera.
    """
    _limits(max_fit_age_s, max_reprojection_px, min_ray_angle_deg)
    if not 0 <= max_sync_error_s < np.inf:
        raise ValueError("time tolerance must be finite and nonnegative")
    if not all(_usable(view, max_fit_age_s, max_reprojection_px) for view in (first, second)):
        return None
    if abs(first.t_s - second.t_s) > max_sync_error_s:
        return None

    import cv2

    a, b = first.pose.camera, second.pose.camera
    ua, ub = (np.asarray(view.xy_px, dtype=float).reshape(2, 1) for view in (first, second))
    h = cv2.triangulatePoints(a.P, b.P, ua, ub)[:, 0]
    if abs(h[3]) < 1e-12 or not np.isfinite(h).all():
        return None
    point = h[:3] / h[3]
    if min(a.depth(point), b.depth(point)) <= 0:
        return None
    ray_a, ray_b = point - a.centre, point - b.centre
    angle = float(np.degrees(np.arctan2(np.linalg.norm(np.cross(ray_a, ray_b)), abs(ray_a @ ray_b))))
    if angle < min_ray_angle_deg:
        return None
    error = max(float(np.linalg.norm(camera.project(point) - view.xy_px))
                for camera, view in ((a, first), (b, second)))
    if not error <= max_reprojection_px:
        return None
    return CourtPoint(first.t_s + (second.t_s - first.t_s) / 2, tuple(map(float, point)), angle, error)


def measure_centre_net(
    view, *, max_fit_age_s=MAX_FIT_AGE_S, max_reprojection_px=MAX_REPROJECTION_PX,
    min_view_angle_deg=MIN_VIEW_ANGLE_DEG,
):
    """Measure the observed top of the net at court centre, in metres.

    Supply only a visible observation of the centre cord, with or without a
    strap. Solve height on the known vertical through the centre of the net,
    and abstain when that line is too foreshortened or the fit is inconsistent.
    """
    _limits(max_fit_age_s, max_reprojection_px, min_view_angle_deg)
    if not _usable(view, max_fit_age_s, max_reprojection_px):
        return None
    camera = view.pose.camera
    point = np.array([physics3d.COURT_W / 2, physics3d.NET_Y, 0.0])
    ground = camera.P @ [*point, 1.0]
    vertical = camera.P[:, 2]
    uv = np.asarray(view.xy_px, dtype=float)
    direction = vertical[:2] - uv * vertical[2]
    norm_sq = direction @ direction
    if norm_sq <= 1e-12:
        return None
    height = float(direction @ (uv * ground[2] - ground[:2]) / norm_sq)
    if not 0 < height < np.inf:
        return None
    point[2] = height
    if camera.depth(point) <= 0:
        return None
    ray = point - camera.centre
    angle = float(np.degrees(np.arctan2(np.hypot(*ray[:2]), abs(ray[2]))))
    error = float(np.linalg.norm(camera.project(point) - uv))
    if angle < min_view_angle_deg or not error <= max_reprojection_px:
        return None
    return CentreNetHeight(view.t_s, height, error)
