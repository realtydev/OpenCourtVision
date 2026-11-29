"""Opt-in stereo tennis reconstruction from sampled, undistorted camera views."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

import numpy as np

from ...multi_angle.timeline import to_match_time
from ...robust import camera_motion
from .court_calibration import CourtPose, fit_view_timeline
from .court_observations import CourtPoint, PlayerBoxFrame, ViewObservation, infer_tennis_format, tennis_format
from .court_tracks import triangulate_tracks
from .net_tape import NetTapeEstimate, detect_centre_tape


@dataclass(frozen=True)
class CourtSample:
    """One source-clock exposure. All pixels refer to the same undistorted image."""

    t_s: float
    ball_px: tuple[float, float] | None = None
    landmarks: Mapping[str, tuple[float, float]] | None = None
    paint_frame: np.ndarray | None = None
    net_supports: Mapping[str, tuple[float, float]] | None = None
    net_frame: np.ndarray | None = None
    player_boxes_px: np.ndarray | None = None


@dataclass(frozen=True)
class CourtView:
    """One calibrated-image geometry and its source-clock inputs.

    Supply motion proxies of the same full image as the samples. Label
    landmarks and supports in the common court coordinates. Player boxes
    should cover one caller-selected active-play window.
    """

    samples: Sequence[CourtSample]
    motion_frames: np.ndarray
    intrinsics: np.ndarray
    image_size: tuple[int, int]
    offset_s: float


@dataclass(frozen=True)
class ViewCalibration:
    """Poses use source seconds. Tape measurements use match seconds."""

    poses: tuple[CourtPose | None, ...]
    net_heights: tuple[NetTapeEstimate, ...]
    observed_format: Literal["singles", "doubles"] | None


@dataclass(frozen=True)
class CourtReconstruction:
    """Per-view evidence in input order and checked 3D points on the match clock."""

    first: ViewCalibration
    second: ViewCalibration
    points: tuple[CourtPoint, ...]
    tennis_format: Literal["singles", "doubles"] | None


def _calibrate_view(view):
    samples = view.samples
    times = np.asarray([sample.t_s for sample in samples], dtype=float)
    if not times.size or not np.isfinite(times).all() or not (np.diff(times) > 0).all():
        raise ValueError("court view times must be nonempty, finite and strictly increasing")
    to_match_time(0, view.offset_s)
    proxies = np.asarray(view.motion_frames, dtype=np.float32)
    if proxies.ndim != 3 or len(proxies) != len(times) or min(proxies.shape[1:]) < 2 or not np.isfinite(proxies).all():
        raise ValueError("motion frames must be same-size finite grayscale proxies, one per exposure")
    motion = camera_motion.analyze(proxies, times)
    poses = fit_view_timeline(
        times, [sample.landmarks for sample in samples], motion,
        intrinsics=view.intrinsics, image_size=view.image_size,
        paint_frames=[sample.paint_frame for sample in samples], motion_image_size=(proxies.shape[2], proxies.shape[1]),
        net_supports=[sample.net_supports for sample in samples],
    )
    ball_track, players, net_heights = [], [], []
    for sample, pose in zip(samples, poses):
        ball_track.append(ViewObservation(sample.t_s, sample.ball_px, pose))
        if sample.player_boxes_px is not None:
            players.append(PlayerBoxFrame(sample.t_s, pose, sample.player_boxes_px))
        if sample.net_frame is not None:
            height = detect_centre_tape(sample.net_frame, pose, t_s=sample.t_s)
            if height is not None:
                net_heights.append(replace(height, t_s=to_match_time(height.t_s, view.offset_s)))
    return ViewCalibration(tuple(poses), tuple(net_heights), infer_tennis_format(players)), ball_track


def reconstruct_court(
    first: CourtView, second: CourtView, *, sync_error_bound_s: float | None,
    configured_format: Literal["singles", "doubles"] | None = None,
) -> CourtReconstruction:
    """Measure each view and reconstruct simultaneous ball observations.

    Supply an independently verified clock-error bound for the paired interval.
    Pass None to withhold stereo points while retaining per-view measurements.
    Net measurements remain separate by view. Format evidence must agree when
    both views resolve it, or the configured format is used.
    """
    fallback = tennis_format(None, configured=configured_format)
    a, first_track = _calibrate_view(first)
    b, second_track = _calibrate_view(second)
    observed = {format_ for format_ in (a.observed_format, b.observed_format) if format_ is not None}
    points = triangulate_tracks(
        first_track, second_track, first_offset_s=first.offset_s, second_offset_s=second.offset_s,
        sync_error_bound_s=sync_error_bound_s,
    )
    return CourtReconstruction(a, b, tuple(points), observed.pop() if len(observed) == 1 else fallback)
