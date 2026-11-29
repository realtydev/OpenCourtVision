"""Opt-in relative end assignment for cameras calibrated to a symmetric tennis court."""

from collections.abc import Iterable
from dataclasses import dataclass, replace

import numpy as np

from . import physics3d
from .court_calibration import MAX_FIT_AGE_S, MAX_REPROJECTION_PX
from .court_observations import MAX_SYNC_ERROR_S, CourtPoint, ViewObservation, _usable, triangulate
from .court_tracks import _paired_views

_HALF_TURN = np.diag([-1.0, -1.0, 1.0])
_OPPOSITE_CORNER = np.array([physics3d.COURT_W, physics3d.COURT_L, 0.0])
_MIN_PAIRS = 6
_MIN_AGREEMENT = 0.80
_MAX_ALTERNATE_AGREEMENT = 0.20
_MIN_HORIZONTAL_SPAN_M = 2.0
# Sampson error estimates the joint two-image displacement. Allow 3 px in
# each image when checking whether an orientation can still be plausible.
_MAX_SAMPSON_ERROR_SQ = 2 * MAX_REPROJECTION_PX ** 2


@dataclass(frozen=True)
class CourtOrientation:
    """Relative assignment for the second view over the supplied interval."""

    second_rotated: bool
    eligible_pairs: int
    alternate_compatible_pairs: int
    points: tuple[CourtPoint, ...]


def _opposite_camera(camera: physics3d.Camera) -> physics3d.Camera:
    # Rotate about court centre. The world-to-camera transform is composed
    # with (x, y, z) -> (court_width - x, court_length - y, z).
    return physics3d.Camera(
        camera.K, camera.R @ _HALF_TURN, camera.t + camera.R @ _OPPOSITE_CORNER,
        camera.image_size, f_std=camera.f_std, centre_std=camera.centre_std,
    )


def _fundamental(first: physics3d.Camera, second: physics3d.Camera) -> np.ndarray | None:
    rotation = second.R @ first.R.T
    tx, ty, tz = second.t - rotation @ first.t
    if np.linalg.norm((tx, ty, tz)) < 1e-9:
        return None
    cross = np.array([[0.0, -tz, ty], [tz, 0.0, -tx], [-ty, tx, 0.0]])
    essential = cross @ rotation
    try:
        fundamental = np.linalg.solve(second.K.T, essential) @ np.linalg.inv(first.K)
    except np.linalg.LinAlgError:
        return None
    scale = np.linalg.norm(fundamental)
    return fundamental / scale if np.isfinite(scale) and scale > 0 else None


def _compatible(fundamental: np.ndarray | None, first: np.ndarray, second: np.ndarray) -> bool:
    if fundamental is None:
        return True
    line_in_second = fundamental @ first
    line_in_first = second @ fundamental
    denominator = line_in_second[:2] @ line_in_second[:2] + line_in_first[:2] @ line_in_first[:2]
    if denominator < 1e-18:
        return True  # A poorly determined line cannot disprove an orientation.
    residual = second @ line_in_second
    return residual ** 2 <= _MAX_SAMPSON_ERROR_SQ * denominator


def resolve_court_orientation(
    first: Iterable[ViewObservation], second: Iterable[ViewObservation], *,
    first_offset_s: float, second_offset_s: float, sync_error_bound_s: float | None,
) -> CourtOrientation | None:
    """Use motion-supported stereo observations to assign a relative court end.

    The first view defines the shared court orientation. Each supplied track
    must be internally consistent and describe the same ball. Poses must be
    valid for their respective exposures. Use a verified clock-error bound;
    capture timestamps or the size of a chirp correction alone cannot supply it.

    Compare both possible second-view orientations on the same fresh, uniquely
    paired exposures. Require six accepted stereo points, checked reconstruction
    on at least 80% of pairs for the winner, and at most 20% epipolar compatibility
    for the alternate. Require two metres of horizontal spread between the 10th
    and 90th percentiles. A narrow viewing angle can withhold a 3D point while
    leaving that orientation plausible.
    """
    reconstructions: tuple[list[CourtPoint], list[CourtPoint]] = ([], [])
    compatibility = [0, 0]
    cameras = {}
    fundamental = {}
    eligible = 0
    for a, b in _paired_views(
        first, second, first_offset_s=first_offset_s, second_offset_s=second_offset_s,
        sync_error_bound_s=sync_error_bound_s, max_sync_error_s=MAX_SYNC_ERROR_S,
    ):
        if not all(_usable(sample, MAX_FIT_AGE_S, MAX_REPROJECTION_PX) for sample in (a, b)):
            continue
        eligible += 1
        second_camera = b.pose.camera
        if second_camera not in cameras:
            cameras[second_camera] = _opposite_camera(second_camera)
        opposite = replace(b, pose=replace(b.pose, camera=cameras[second_camera]))
        ua = np.array([*a.xy_px, 1.0])
        ub = np.array([*b.xy_px, 1.0])
        for index, view in enumerate((b, opposite)):
            key = a.pose.camera, view.pose.camera
            if key not in fundamental:
                fundamental[key] = _fundamental(*key)
            matrix = fundamental[key]
            if not _compatible(matrix, ua, ub):
                continue
            compatibility[index] += 1
            if matrix is not None and (point := triangulate(a, view)) is not None:
                reconstructions[index].append(point)

    chosen = int(len(reconstructions[1]) > len(reconstructions[0]))
    best = reconstructions[chosen]
    alternate = compatibility[1 - chosen]
    if len(best) < _MIN_PAIRS or len(best) < _MIN_AGREEMENT * eligible or alternate > _MAX_ALTERNATE_AGREEMENT * eligible:
        return None
    xy = np.array([point.xyz_m[:2] for point in best])
    low, high = np.percentile(xy, [10, 90], axis=0)
    if np.linalg.norm(high - low) < _MIN_HORIZONTAL_SPAN_M:
        return None
    return CourtOrientation(bool(chosen), eligible, alternate, tuple(best))
