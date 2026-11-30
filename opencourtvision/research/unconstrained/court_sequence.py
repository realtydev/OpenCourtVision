"""Opt-in stereo tennis reconstruction from sampled, undistorted camera views."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

import numpy as np

from ...multi_angle.timeline import to_match_time
from .clock_bound import VerifiedClockOffset
from .court_calibration import CourtPose, analyze_court_motion, fit_view_timeline
from .court_observations import CourtPoint, PlayerBoxFrame, ViewObservation, infer_tennis_format, tennis_format
from .court_orientation import CourtOrientation, _opposite_camera, resolve_court_orientation
from .court_tracks import triangulate_tracks
from .net_tape import NetTapeEstimate, detect_centre_tape


@dataclass(frozen=True)
class CourtSample:
    """One source-clock exposure. All pixels refer to the same undistorted image.

    A local_court_seed maps this view's court metres to that image. It seeds
    a fit from the matching paint_frame when explicit landmarks and supports
    are unavailable.
    """

    t_s: float
    ball_px: tuple[float, float] | None = None
    landmarks: Mapping[str, tuple[float, float]] | None = None
    paint_frame: np.ndarray | None = None
    net_supports: Mapping[str, tuple[float, float]] | None = None
    net_frame: np.ndarray | None = None
    player_boxes_px: np.ndarray | None = None
    local_court_seed: np.ndarray | None = None


@dataclass(frozen=True)
class CourtView:
    """One calibrated-image geometry and its source-clock inputs.

    Supply motion proxies of the same full image as the samples. Use one
    consistent end assignment within the view. For local court seeds, specify
    which support layout is visible, independently of match format. Player
    boxes should cover one caller-selected active-play window. Supply
    player_court_margin_m to bound ball-independent player counting to the
    calibrated court plus measured run-off. Set
    auto_initialize to acquire a local orientation from paint frames and
    the visible support layout. Local paint updates and background-assisted
    recovery preserve that orientation.
    """

    samples: Sequence[CourtSample]
    motion_frames: np.ndarray
    intrinsics: np.ndarray
    image_size: tuple[int, int]
    offset_s: float
    support_layout: Literal["singles", "doubles"] | None = None
    auto_initialize: bool = False
    player_court_margin_m: float | None = None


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
    orientation: CourtOrientation | None = None
    verified_clock: VerifiedClockOffset | None = None


def _calibrate_view(view):
    samples = view.samples
    times = np.asarray([sample.t_s for sample in samples], dtype=float)
    if not times.size or not np.isfinite(times).all() or not (np.diff(times) > 0).all():
        raise ValueError("court view times must be nonempty, finite and strictly increasing")
    to_match_time(0, view.offset_s)
    proxies = np.asarray(view.motion_frames, dtype=np.float32)
    if proxies.ndim != 3 or len(proxies) != len(times) or min(proxies.shape[1:]) < 2 or not np.isfinite(proxies).all():
        raise ValueError("motion frames must be same-size finite grayscale proxies, one per exposure")
    motion = analyze_court_motion(proxies, times)
    seeds = [sample.local_court_seed for sample in samples]
    poses = fit_view_timeline(
        times, [sample.landmarks for sample in samples], motion,
        intrinsics=view.intrinsics, image_size=view.image_size,
        paint_frames=[sample.paint_frame for sample in samples], motion_image_size=(proxies.shape[2], proxies.shape[1]),
        net_supports=[sample.net_supports for sample in samples],
        oriented_seeds=seeds if any(seed is not None for seed in seeds) else None, support_layout=view.support_layout,
        auto_initialize=view.auto_initialize,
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
    observed_format = infer_tennis_format(players, player_court_margin_m=view.player_court_margin_m)
    return ViewCalibration(tuple(poses), tuple(net_heights), observed_format), ball_track


def reconstruct_court(
    first: CourtView, second: CourtView, *, sync_error_bound_s: float | None = None,
    configured_format: Literal["singles", "doubles"] | None = None, resolve_orientation: bool = False,
    verified_clock: VerifiedClockOffset | None = None,
) -> CourtReconstruction:
    """Measure each view and reconstruct simultaneous ball observations.

    A verified_clock supplies the offset for the second view and must cover
    its full sample interval. Alternatively, supply the views' offsets and
    a verified scalar sync_error_bound_s for the paired interval. With neither
    timing input the result keeps per-view measurements and withholds stereo.
    Net measurements remain separate by view. Format evidence must agree when
    both views resolve it, or the configured format is used.

    By default the views must already use the same court orientation. Set
    resolve_orientation when they can differ by a half turn. The first
    view defines the 3D frame. A resolved assignment puts both pose timelines
    and the 3D points in that frame. An unresolved assignment withholds
    stereo points and returns the poses in their local court frames.
    """
    if verified_clock is not None:
        if sync_error_bound_s is not None:
            raise ValueError("supply a verified clock or a scalar sync error bound")
        start, end = verified_clock.source_interval_s
        if len(second.samples) and not start <= second.samples[0].t_s <= second.samples[-1].t_s <= end:
            raise ValueError("verified clock interval must cover every sample in the second view")
        second = replace(second, offset_s=verified_clock.offset_s)
        sync_error_bound_s = verified_clock.sync_error_bound_s

    fallback = tennis_format(None, configured=configured_format)
    if (first.auto_initialize or second.auto_initialize) and not resolve_orientation:
        raise ValueError("automatic court initialization requires stereo orientation resolution")
    a, first_track = _calibrate_view(first)
    b, second_track = _calibrate_view(second)
    observed = {format_ for format_ in (a.observed_format, b.observed_format) if format_ is not None}
    timing = dict(first_offset_s=first.offset_s, second_offset_s=second.offset_s, sync_error_bound_s=sync_error_bound_s)
    orientation = None
    if resolve_orientation:
        orientation = resolve_court_orientation(first_track, second_track, **timing)
        points = orientation.points if orientation is not None else ()
        if orientation is not None and orientation.second_rotated:
            rotated_poses = {
                pose: replace(pose, camera=_opposite_camera(pose.camera))
                for pose in set(b.poses) if pose is not None
            }
            b = replace(b, poses=tuple(rotated_poses.get(pose) for pose in b.poses))
    else:
        points = tuple(triangulate_tracks(first_track, second_track, **timing))
    return CourtReconstruction(
        a, b, points, observed.pop() if len(observed) == 1 else fallback, orientation, verified_clock,
    )
