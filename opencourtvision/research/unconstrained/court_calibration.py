"""Fit per-view tennis camera poses from labelled landmarks and motion samples."""

from dataclasses import dataclass
from types import MappingProxyType

import numpy as np

from opencourtvision.robust import camera_motion

from . import physics3d

SINGLES_WIDTH_M = 8.23
SERVICE_LINE_M = 6.40
NET_SUPPORT_HEIGHT_M = 1.07
NET_SUPPORT_OFFSET_M = 0.914
MIN_LANDMARKS = 6
MIN_COURT_SPREAD_M = 1.0
MIN_IMAGE_SPREAD_FRAC = 0.02
MAX_REPROJECTION_PX = 3.0
MIN_PLANAR_SOLUTION_GAP_PX = 1.0
MAX_PLANAR_ROTATION_DEG = 45.0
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


def _fit_inputs(observations, intrinsics, image_size, t_s, max_reprojection_px):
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
    return K, size, np.asarray(world).reshape(-1, 3), np.asarray(image).reshape(-1, 2)


def _well_spread(xyz, uv, size):
    court_xy = xyz[xyz[:, 2] == 0, :2]
    if len(xyz) < MIN_LANDMARKS or len(court_xy) < 4:
        return False
    court_spread = np.linalg.svd(court_xy - court_xy.mean(axis=0), compute_uv=False)[1]
    image_spread = np.linalg.svd(uv - uv.mean(axis=0), compute_uv=False)[1]
    return bool(court_spread >= MIN_COURT_SPREAD_M and image_spread >= MIN_IMAGE_SPREAD_FRAC * np.linalg.norm(size))


def _candidate_pose(K, size, xyz, uv, rvec, tvec):
    import cv2

    rotation, _ = cv2.Rodrigues(rvec)
    if not np.isfinite(rotation).all() or not np.isfinite(tvec).all():
        return None
    camera = physics3d.Camera(K.copy(), rotation, tvec, tuple(map(int, size)))
    if camera.centre[2] <= 0 or not (camera.depth(xyz) > 0).all():
        return None
    error = np.linalg.norm(camera.project(xyz) - uv, axis=1)
    if not np.isfinite(error).all():
        return None
    return camera, error


def fit_court_pose(observations, *, intrinsics, image_size, t_s, max_reprojection_px=MAX_REPROJECTION_PX):
    """Fit from landmark names mapped to undistorted (x, y) pixels or None.

    Net-support labels name the point supporting the cord at 1.07 m. Both
    support layouts share the doubles-alley court frame. Return None when
    visible evidence or the reprojection check cannot support the pose.
    """
    K, size, xyz, uv = _fit_inputs(observations, intrinsics, image_size, t_s, max_reprojection_px)
    if not (xyz[:, 2] > 0).any() or not _well_spread(xyz, uv, size):
        return None

    import cv2

    try:
        ok, rvec, tvec = cv2.solvePnP(xyz, uv, K, None, flags=cv2.SOLVEPNP_SQPNP)
        candidate = _candidate_pose(K, size, xyz, uv, rvec, tvec) if ok else None
    except cv2.error:
        return None
    if candidate is None:
        return None
    camera, errors = candidate
    error = float(errors.max())
    return CourtPose(camera, float(t_s), error) if error <= max_reprojection_px else None


def initialize_court_pose_from_net_anchors(
    gray, support_pixels, *, foot_support, foot_pixel, intrinsics, t_s, search_px=16, max_reprojection_px=MAX_REPROJECTION_PX,
):
    """Propose a first pose from two opposite cord supports and one post foot.

    Supply independently labelled, undistorted pixels in the shared frame.
    Check each three-point pose against paint measured in this image, then
    recheck the foot against the refined pose. Ambiguous or unsupported views
    return None. The foot is the ground point directly beneath its support.
    """
    gray = np.asarray(gray)
    if gray.ndim != 2 or gray.dtype != np.uint8 or min(gray.shape) < 24:
        raise ValueError("court initialization requires a uint8 grayscale frame")
    if len(support_pixels) != 2 or foot_pixel is None:
        return None
    if foot_support not in support_pixels or any(
        name not in COURT_LANDMARKS or COURT_LANDMARKS[name][2] == 0 for name in support_pixels
    ):
        raise ValueError("use labelled net cord supports and name the measured support foot")
    K, size, xyz, uv = _fit_inputs(support_pixels, intrinsics, gray.shape[::-1], t_s, max_reprojection_px)
    if len(xyz) != 2 or np.prod(xyz[:, 0] - physics3d.COURT_W / 2) >= 0:
        return None
    foot = np.asarray(foot_pixel, dtype=float)
    if foot.shape != (2,):
        raise ValueError("support foot must contain x and y pixels")
    if not ((foot >= 0) & (foot < size)).all():
        return None
    foot_world = np.array([*COURT_LANDMARKS[foot_support][:2], 0.0])
    xyz, uv = np.vstack((xyz, foot_world)), np.vstack((uv, foot))

    import cv2

    from .court_paint import observe_court_paint

    try:
        solutions, rotations, translations = cv2.solveP3P(xyz, uv, K, None, flags=cv2.SOLVEPNP_AP3P)
    except cv2.error:
        return None
    if not solutions:
        return None
    fits = []
    for rotation, translation in zip(rotations, translations):
        candidate = _candidate_pose(K, size, xyz, uv, rotation, translation)
        if candidate is None or candidate[1].max() > max_reprojection_px:
            continue
        seed = candidate[0].P[:, (0, 1, 3)]
        ground = observe_court_paint(gray, seed, search_px=search_px)
        pose = fit_court_pose(ground | support_pixels, intrinsics=K, image_size=size,
                              t_s=t_s, max_reprojection_px=max_reprojection_px)
        if pose is None or pose.camera.depth(foot_world) <= 0:
            continue
        foot_error = float(np.linalg.norm(pose.camera.project(foot_world) - foot))
        if foot_error <= max_reprojection_px:
            fits.append(CourtPose(pose.camera, pose.fitted_at_s, max(pose.max_reprojection_px, foot_error)))
    return fits[0] if len(fits) == 1 else None


def _planar_candidates(K, size, xyz, uv):
    import cv2

    try:
        count, rvecs, tvecs, _ = cv2.solvePnPGeneric(xyz, uv, K, None, flags=cv2.SOLVEPNP_IPPE)
        if not count:
            return []
        candidates = []
        for rvec, tvec in zip(rvecs, tvecs):
            if (candidate := _candidate_pose(K, size, xyz, uv, rvec, tvec)) is not None:
                camera, errors = candidate
                candidates.append((float(np.sqrt(np.mean(errors**2))), float(errors.max()), camera))
    except cv2.error:
        return []
    return sorted(candidates, key=lambda row: row[0])


def refit_planar_court_pose(
    observations, *, reference: CourtPose, t_s, max_reprojection_px=MAX_REPROJECTION_PX,
    min_solution_gap_px=MIN_PLANAR_SOLUTION_GAP_PX,
):
    """Refit an already calibrated view from undistorted ground landmark pixels.

    Use a support-backed reference pose for the same camera with unchanged
    intrinsics and image size. The reference may be historical. A successful
    refit carries the new t_s. Call fit_court_pose if supports are visible.
    This opt-in fit needs a distinct IPPE solution. Its RMS pixel error must
    beat the next physical solution by min_solution_gap_px, and its largest
    residual must pass the same threshold as the initial fit. The reference
    limits orientation changes to 45 degrees after ambiguity is ruled out.
    """
    K, size, xyz, uv = _fit_inputs(
        observations, reference.camera.K, reference.camera.image_size, t_s, max_reprojection_px,
    )
    if not 0 < min_solution_gap_px < np.inf:
        raise ValueError("min_solution_gap_px must be finite and positive")
    if t_s < reference.fitted_at_s:
        raise ValueError("refit timestamp must not precede its reference")
    if (xyz[:, 2] != 0).any() or not _well_spread(xyz, uv, size):
        return None

    candidates = _planar_candidates(K, size, xyz, uv)
    if not candidates:
        return None
    rms, error, camera = candidates[0]
    if error > max_reprojection_px or (len(candidates) > 1 and candidates[1][0] - rms < min_solution_gap_px):
        return None
    if not _keeps_court_orientation(camera, reference.camera):
        return None
    return CourtPose(camera, float(t_s), error)


def _keeps_court_orientation(camera, reference):
    # The trace of the relative rotation is 1 + 2 cos(angle). This also
    # rejects a 180-degree relabeling of a symmetric court.
    rotation_cosine = (np.trace(camera.R @ reference.R.T) - 1.0) / 2.0
    return rotation_cosine >= np.cos(np.deg2rad(MAX_PLANAR_ROTATION_DEG))


def analyze_court_motion(proxies, times_s):
    """Screen spatially uniform proxies between scheduled motion checks."""
    proxies = np.asarray(proxies, dtype=np.float32)
    motion = camera_motion.analyze(proxies, times_s)
    # A flat proxy has no spatial signal for phase correlation. Its zero
    # shift can otherwise look like a still camera until the next NCC check.
    motion["reliable"] &= np.ptp(proxies, axis=(1, 2)) > 0
    return motion


def fit_view_timeline(
    times_s, observations, motion, *, intrinsics, image_size, max_offset_px=camera_motion.CAM["DRIFT_PX"],
    max_fit_age_s=MAX_FIT_AGE_S,
    paint_frames=None, motion_image_size=None, net_supports=None, oriented_seeds=None, support_layout=None,
    auto_initialize=False,
):
    """Return a fresh CourtPose or None for each sample on one view's timeline.

    Supply camera_motion.analyze output for the same samples. An absent
    observation row carries forward the current fit while motion stays
    reliable and within max_offset_px of the fit anchor, in motion proxy
    pixels. It also expires once its age exceeds max_fit_age_s.
    Movement events, unreliable samples, and failed fits clear the active
    pose until new landmarks support a fit.

    Optionally supply undistorted grayscale paint_frames at sample indices
    with no labelled observation, along with the (width, height) used for
    the camera-motion proxy. The last accepted pose and the measured proxy
    offset seed a local paint search. Fresh ground pixels may refit the view
    after a successful initial calibration with elevated support. If the
    normal search finds enough junctions but they fail the planar fit, retry
    close to the shifted seed to separate nearby ridges. A supplied frame
    that fails to support a pose clears the active fit. Use None at indices
    where no paint search is requested.

    Optionally supply a same-length net_supports sequence of labelled cord
    support pixel mappings or None alongside paint_frames. At a reliable
    sample without explicit landmarks, the matching image can supply a post
    foot and paint for a new support-backed fit. A requested post fit without
    an image or sufficient evidence clears the active pose.

    Or supply oriented_seeds, a same-length sequence of shared-frame
    ground-to-image homographies or None, and the support_layout to look
    for. At samples without explicit landmarks or support pixels, the
    initializer measures the cord and post from the supplied paint frame.

    With auto_initialize, reliable paint frames before the first accepted
    pose can initialize the local court from the image. Supply the visible
    support_layout. A failed local paint update may recover from a previous
    verified image's background matches and current net and paint evidence.
    Both updates preserve the original local court end.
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
    if (paint_frames is None) != (motion_image_size is None):
        raise ValueError("paint frames require the motion image size")
    if net_supports is not None:
        if paint_frames is None or len(net_supports) != len(times):
            raise ValueError("net supports require paint frames and must match the sample times")
        from .net_posts import initialize_court_pose_from_visible_posts

    if oriented_seeds is not None:
        if paint_frames is None or len(oriented_seeds) != len(times):
            raise ValueError("oriented seeds require paint frames and must match the sample times")
        if support_layout not in ("singles", "doubles"):
            raise ValueError("oriented seeds require a singles or doubles support layout")
        from .net_posts import initialize_court_pose_from_oriented_paint

    if auto_initialize:
        if paint_frames is None or support_layout not in ("singles", "doubles"):
            raise ValueError("automatic court initialization requires paint frames and a support layout")
        if any(row is not None for series in (observations, net_supports, oriented_seeds)
               if series is not None for row in series):
            raise ValueError("automatic court initialization cannot mix independently oriented observations")
        from .court_bootstrap import initialize_court_pose_from_frame
        from .court_recovery import recover_court_pose

    if paint_frames is not None:
        from .court_paint import NEAR_SEED_SEARCH_PX, observe_court_paint

        proxy_size = np.asarray(motion_image_size, dtype=float)
        if proxy_size.shape != (2,) or not np.isfinite(proxy_size).all() or (proxy_size <= 0).any():
            raise ValueError("motion image size must contain positive width and height")
        if len(paint_frames) != len(times):
            raise ValueError("paint frames must match the sample times")
        pixel_scale = np.asarray(image_size, dtype=float) / proxy_size
    moves = {int(np.searchsorted(times, t)) for t, _, _ in motion["events"]}

    results = []
    active = reference = seed_pose = anchor_offset = seed_frame = None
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
                if active is not None:
                    reference = seed_pose = active
                    anchor_offset = offset
            elif net_supports is not None and (supports := net_supports[i]) is not None:
                frame = paint_frames[i]
                active = None
                if frame is not None:
                    frame = np.asarray(frame)
                    if frame.shape != tuple(image_size)[::-1]:
                        raise ValueError("paint frame size must match the calibrated image size")
                    active = initialize_court_pose_from_visible_posts(
                        frame, supports, intrinsics=intrinsics, t_s=sample_time,
                    )
                if active is not None:
                    reference = seed_pose = active
                    anchor_offset = offset
            elif oriented_seeds is not None and (ground_seed := oriented_seeds[i]) is not None:
                frame = paint_frames[i]
                active = None
                if frame is not None:
                    frame = np.asarray(frame)
                    if frame.shape != tuple(image_size)[::-1]:
                        raise ValueError("paint frame size must match the calibrated image size")
                    active = initialize_court_pose_from_oriented_paint(
                        frame, ground_seed, intrinsics=intrinsics, t_s=sample_time, support_layout=support_layout,
                    )
                if active is not None:
                    reference = seed_pose = active
                    anchor_offset = offset
            elif auto_initialize and reference is None and (frame := paint_frames[i]) is not None:
                frame = np.asarray(frame)
                if frame.shape != tuple(image_size)[::-1]:
                    raise ValueError("paint frame size must match the calibrated image size")
                active = initialize_court_pose_from_frame(
                    frame, intrinsics=intrinsics, t_s=sample_time, support_layout=support_layout,
                )
                if active is not None:
                    reference = seed_pose = active
                    anchor_offset, seed_frame = offset, frame
            elif paint_frames is not None and reference is not None and (frame := paint_frames[i]) is not None:
                frame = np.asarray(frame)
                if frame.shape != reference.camera.image_size[::-1]:
                    raise ValueError("paint frame size must match the calibrated image size")
                seed_h = seed_pose.camera.P[:, (0, 1, 3)].copy()
                shift = (offset - anchor_offset) * pixel_scale
                seed_h[:2] += shift[:, None] * seed_h[2]
                observed = observe_court_paint(frame, seed_h)
                active = refit_planar_court_pose(observed, reference=reference, t_s=sample_time)
                if active is None and len(observed) >= MIN_LANDMARKS:
                    nearby = observe_court_paint(frame, seed_h, search_px=NEAR_SEED_SEARCH_PX)
                    active = refit_planar_court_pose(nearby, reference=reference, t_s=sample_time)
                if active is None and auto_initialize:
                    active = recover_court_pose(
                        seed_frame, frame, seed_pose, shift_px=shift, t_s=sample_time, support_layout=support_layout,
                    )
                    if active is not None:
                        reference = active
                if active is not None:
                    seed_pose, anchor_offset, seed_frame = active, offset, frame
        results.append(active)
    return results
