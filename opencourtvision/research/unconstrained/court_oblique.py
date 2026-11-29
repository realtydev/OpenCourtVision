"""Initialize an oblique tennis view from calibrated line directions and net evidence."""

from dataclasses import replace
from itertools import combinations

import numpy as np

from ...ball.physics3d import Camera
from ...framing.check import CORNERS, LINES
from .court_calibration import MAX_REPROJECTION_PX, NET_SUPPORT_HEIGHT_M, _fit_inputs
from .net_posts import initialize_court_pose_from_oriented_paint

# Cap both the line search and the number of full pose fits on cluttered frames.
_MAX_SEGMENTS = 72
_MAX_DIRECTIONS = 48
_MAX_AXIS_PAIRS = 4
_MAX_FAMILY_LINES = 7
_MAX_REFINEMENTS = 12
_DIRECTION_INLIER = 0.012
_MIN_FAMILY_SUPPORT = 0.12
_DIRECTION_SEPARATION_COS = 0.9996
_MAX_AXIS_DOT = 0.04
_MIN_RECTIFIED_LINE_GAP = 0.055
_MIN_CAMERA_HEIGHT_M = 1.5
_MAX_CAMERA_HEIGHT_M = 30.0
_MAX_HEIGHT_DISAGREEMENT = 0.16
_SAMPLES_PER_LINE = 28
_SCORE_BATCH = 128
_COARSE_DIST_PX = 3
_SEED_SEPARATION_PX = 4
_REFINE_SEARCH_PX = 8

# A single 2× retry on a small initialization frame. Bound both its image
# size and the work spent on competing court locations.
_RETRY_MAX_SHORT_SIDE = 360
_RETRY_MAX_PIXELS = 640 * 360
_RETRY_MAX_REFINEMENTS = 24
_RETRY_SEED_POOL = 1000
_RETRY_MAX_LOCATIONS = 8
_RETRY_SCALE = 2

_COURT_CORNERS = np.array(list(CORNERS.values()))
_COURT_FOOTPRINT = np.column_stack((np.vstack((_COURT_CORNERS, _COURT_CORNERS.mean(axis=0))), np.ones(5)))
# Opposite corners are two indices apart. Include elevated corners when
# comparing full poses so agreement on the ground alone is insufficient.
_POSE_PROBES = np.concatenate([
    np.column_stack((_COURT_CORNERS, np.full(len(_COURT_CORNERS), height)))
    for height in (0, NET_SUPPORT_HEIGHT_M)
])
_MODEL_LINES = np.asarray([np.linspace(a, b, _SAMPLES_PER_LINE) for a, b in LINES.values()])
_MODEL_POINTS = np.column_stack((_MODEL_LINES.reshape(-1, 2), np.ones(_MODEL_LINES.size // 2)))
_MODEL_OFFSETS = tuple(
    np.unique(_MODEL_LINES[np.ptp(_MODEL_LINES[..., axis], axis=1) == 0, 0, axis])
    for axis in (0, 1)
)


def _axis_pairs(normals, lengths):
    """Find two independent vanishing directions on the calibrated unit sphere."""
    first, second = np.triu_indices(len(normals), k=1)
    directions = np.cross(normals[first], normals[second])
    norms = np.linalg.norm(directions, axis=1)
    distinct_lines = norms > 0.025
    directions = directions[distinct_lines] / norms[distinct_lines, None]
    support = np.abs(directions @ normals.T) < _DIRECTION_INLIER
    scores = support @ lengths

    # Suppress repeated or antipodal hypotheses before capping the shortlist.
    # Otherwise the longer lines can crowd out the weaker of the two axes.
    selected = []
    for index in np.argsort(-scores, kind="stable"):
        if not selected or np.max(np.abs(directions[selected] @ directions[index])) < _DIRECTION_SEPARATION_COS:
            selected.append(index)
        if len(selected) == _MAX_DIRECTIONS:
            break
    pairs = []
    for first, second in combinations(selected, 2):
        if abs(directions[first] @ directions[second]) > _MAX_AXIS_DOT:
            continue
        union_support = (support[first] | support[second]) @ lengths
        if min(scores[first], scores[second]) >= _MIN_FAMILY_SUPPORT * union_support:
            pairs.append((union_support, first, second))
    return [(directions[i], directions[j]) for _, i, j in sorted(pairs, reverse=True)[:_MAX_AXIS_PAIRS]]


def _rectified_matches(rectified_normals, axis, lengths):
    # For a world line X_axis = a and camera centre C, n^T R(X-C) = 0.
    # Rectification gives q = (a-C_axis)/C_z, so a pair proposes C_z.
    normal = rectified_normals[:, axis]
    aligned = (np.abs(rectified_normals[:, 1 - axis]) < 0.015) & (np.abs(normal) > 0.20)
    candidates = np.flatnonzero(aligned)
    offsets = rectified_normals[candidates, 2] / normal[candidates]
    ranked = np.argsort(-lengths[candidates], kind="stable")
    distinct = []
    for index in ranked:
        if not distinct or np.min(np.abs(offsets[distinct] - offsets[index])) > _MIN_RECTIFIED_LINE_GAP:
            distinct.append(index)
        if len(distinct) == _MAX_FAMILY_LINES:
            break

    matches = []
    order = sorted(distinct, key=offsets.__getitem__)
    model_pairs = list(combinations(_MODEL_OFFSETS[axis], 2))
    for low, high in combinations(order, 2):
        gap = offsets[high] - offsets[low]
        if gap <= 0.14:
            continue
        for start, end in model_pairs:
            height = (end - start) / gap
            if _MIN_CAMERA_HEIGHT_M < height < _MAX_CAMERA_HEIGHT_M:
                matches.append((height, start, end, candidates[low], candidates[high]))
    return np.asarray(matches, dtype=float).reshape(-1, 5)


def _ground_homographies(pair, normals, image_lines, lengths, image_size):
    import cv2

    for x_axis, y_axis in (pair, pair[::-1]):
        for y_sign in (1, -1):
            # Polar decomposition gives the nearest orthogonal plane axes.
            u, _, vh = np.linalg.svd(np.column_stack((x_axis, y_sign * y_axis)), full_matrices=False)
            axes = u @ vh
            rotation = np.column_stack((axes, np.cross(*axes.T)))
            rectified = normals @ rotation
            across, along = (_rectified_matches(rectified, axis, lengths) for axis in (0, 1))
            x_idx, y_idx = np.nonzero(
                np.abs(across[:, 0, None] - along[None, :, 0]) < _MAX_HEIGHT_DISAGREEMENT * across[:, 0, None]
            )
            if not len(x_idx):
                continue
            x, y = across[x_idx], along[y_idx]
            left, right = image_lines[x[:, 3:].astype(int)].transpose(1, 0, 2)
            near, far = image_lines[y[:, 3:].astype(int)].transpose(1, 0, 2)
            projected = np.stack(
                (np.cross(left, near), np.cross(right, near), np.cross(right, far), np.cross(left, far)), axis=1,
            )
            valid = (np.abs(projected[..., 2]) > 0.015).all(axis=1)
            corners = projected[valid, :, :2] / projected[valid, :, 2:3]
            valid_corners = (np.abs(corners) < 4 * max(image_size)).all(axis=(1, 2))
            for x_match, y_match, target in zip(x[valid][valid_corners], y[valid][valid_corners], corners[valid_corners]):
                _, x0, x1, *_ = x_match
                _, y0, y1, *_ = y_match
                world = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float32)
                yield cv2.getPerspectiveTransform(world, target.astype(np.float32))


def _score_homographies(seeds, distance, inverse_k):
    # Cheap physical checks before sampling the entire paint model.
    calibrated_axes = (inverse_k @ seeds)[..., :2]
    scales = np.linalg.norm(calibrated_axes, axis=1)
    metric = (scales > 1e-9).all(axis=1)
    seeds, calibrated_axes, scales = seeds[metric], calibrated_axes[metric], scales[metric]
    cosine = np.sum(calibrated_axes[..., 0] * calibrated_axes[..., 1], axis=1) / np.prod(scales, axis=1)
    seeds = seeds[(np.abs(cosine) < 0.14) & (np.abs(np.log(scales[:, 0] / scales[:, 1])) < 0.18)]

    projected = _MODEL_POINTS @ seeds.transpose(0, 2, 1)
    in_front = (projected[..., 2] > 1e-9).all(axis=1)
    seeds, projected = seeds[in_front], projected[in_front]
    pixels = projected[..., :2] / projected[..., 2:3]
    height, width = distance.shape
    rounded = np.rint(pixels)
    visible = ((rounded >= 0) & (rounded < (width, height))).all(axis=-1)
    supported = np.zeros_like(visible)
    x, y = rounded[visible].astype(int).T
    supported[visible] = distance[y, x] < _COARSE_DIST_PX
    visible_count = visible.sum(axis=1)
    enough = (visible_count >= 0.4 * len(_MODEL_POINTS)) & (supported.sum(axis=1) >= 0.62 * visible_count)
    paths = pixels[enough].reshape(-1, len(LINES), _SAMPLES_PER_LINE, 2)
    supported = supported[enough].reshape(-1, len(LINES), _SAMPLES_PER_LINE)
    lengths = np.linalg.norm(np.diff(paths, axis=2), axis=-1)
    scores = (lengths * (supported[..., 1:] & supported[..., :-1])).sum(axis=(1, 2))
    return zip(scores, seeds[enough])


def _seed_candidates(gray, intrinsics):
    import cv2

    top_hat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15)))
    paint = ((top_hat > 20) & (gray > 110)).astype(np.uint8) * 255
    segments = cv2.HoughLinesP(
        paint, 1, np.pi / 360, 60, minLineLength=max(16, gray.shape[1] // 25), maxLineGap=12,
    )
    if segments is None or len(segments) < 4:
        return []
    segments = segments.reshape(-1, 4)
    lengths = np.linalg.norm(segments[:, :2] - segments[:, 2:], axis=1)
    take = np.argsort(-lengths, kind="stable")[:_MAX_SEGMENTS]
    p = np.column_stack((segments[take, :2], np.ones(len(take))))
    q = np.column_stack((segments[take, 2:], np.ones(len(take))))
    lengths = lengths[take]
    image_lines = np.cross(p, q) / lengths[:, None]
    normals = image_lines @ intrinsics
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)

    pairs = _axis_pairs(normals, lengths)
    if not pairs:
        return []
    inverse_k = np.linalg.inv(intrinsics)
    distance = cv2.distanceTransform(255 - paint, cv2.DIST_L2, 3)
    ranked = []
    batch = []
    for pair in pairs:
        for seed in _ground_homographies(pair, normals, image_lines, lengths, gray.shape[::-1]):
            batch.append(seed)
            if len(batch) == _SCORE_BATCH:
                ranked.extend(_score_homographies(np.asarray(batch), distance, inverse_k))
                batch.clear()
    if batch:
        ranked.extend(_score_homographies(np.asarray(batch), distance, inverse_k))
    ranked.sort(key=lambda entry: entry[0], reverse=True)
    return [seed for _, seed in ranked]


def _duplicate_seed(corners, previous):
    return any(
        min(np.max(np.abs(corners - other)), np.max(np.abs(corners - np.roll(other, 2, axis=0))))
        < _SEED_SEPARATION_PX for other in previous
    )


def _distinct_seeds(ranked):
    import cv2

    seen = []
    for seed in ranked:
        corners = cv2.perspectiveTransform(_COURT_CORNERS[None], seed)[0]
        if _duplicate_seed(corners, seen):
            continue
        seen.append(corners)
        yield seed
        if len(seen) == _MAX_REFINEMENTS:
            return


def _seeds_by_location(ranked):
    """Share the refinement budget across separate court footprints."""
    if not ranked:
        return
    ranked = ranked[:_RETRY_SEED_POOL]
    projections = _COURT_FOOTPRINT @ np.asarray(ranked).transpose(0, 2, 1)
    footprints = projections[..., :2] / projections[..., 2:3]
    radii = np.maximum(36., 0.18 * np.linalg.norm(np.ptp(footprints[:, :4], axis=1), axis=1))

    groups = []
    for seed, footprint, radius in zip(ranked, footprints, radii):
        corners, centre = footprint[:4], footprint[4]
        group = next((entry for entry in groups if np.linalg.norm(centre - entry[0]) < max(radius, entry[1])), None)
        if group is None:
            if len(groups) >= _RETRY_MAX_LOCATIONS:
                continue
            group = (centre, radius, [], [])
            groups.append(group)
        _, _, seen, seeds = group
        if len(seeds) < _MAX_REFINEMENTS and not _duplicate_seed(corners, seen):
            seen.append(corners)
            seeds.append(seed)

    remaining = _RETRY_MAX_REFINEMENTS
    for i in range(_MAX_REFINEMENTS):
        for _, _, _, seeds in groups:
            if i < len(seeds):
                yield seeds[i]
                remaining -= 1
                if remaining == 0:
                    return


def _refine_candidates(gray, intrinsics, t_s, support_layout, seeds):
    accepted = None
    projections = []
    for seed in seeds:
        pose = initialize_court_pose_from_oriented_paint(
            gray, seed, intrinsics=intrinsics, t_s=t_s, support_layout=support_layout, search_px=_REFINE_SEARCH_PX,
        )
        if pose is None or (pose.camera.depth(_POSE_PROBES) <= 0).any():
            continue
        projected = pose.camera.project(_POSE_PROBES).reshape(2, -1, 2)
        opposite = np.roll(projected, 2, axis=1)
        for reference in projections:
            direct_error = np.linalg.norm(projected - reference, axis=2).max()
            opposite_error = np.linalg.norm(opposite - reference, axis=2).max()
            if min(direct_error, opposite_error) > MAX_REPROJECTION_PX:
                return None, True
        projections.append(projected)
        if accepted is None:
            accepted = pose
    return accepted, False


def initialize_court_pose_from_oblique_frame(gray, *, intrinsics, t_s, support_layout):
    """Return a checked local court pose from an undistorted grayscale frame.

    The pinhole intrinsics and the visible singles-stick or doubles-post
    layout must be known. Try bounded hypotheses from two painted line
    families, then require current paint, the cord and a visible support
    foot to confirm the pose. Withhold ambiguous or unsupported fits. The
    returned court end is local and may require a stereo half turn.
    Small frames with no verified native pose get one bounded 2× search.
    Incompatible verified poses withhold the fit at either scale.
    """
    gray = np.asarray(gray)
    if gray.ndim != 2 or min(gray.shape) < 2 or gray.dtype != np.uint8:
        raise ValueError("court initialization requires a uint8 grayscale frame")
    if support_layout not in ("singles", "doubles"):
        raise ValueError("support layout must be singles or doubles")
    intrinsics, _, _, _ = _fit_inputs({}, intrinsics, gray.shape[::-1], t_s, MAX_REPROJECTION_PX)
    seeds = _distinct_seeds(_seed_candidates(gray, intrinsics))
    pose, ambiguous = _refine_candidates(gray, intrinsics, t_s, support_layout, seeds)
    if pose is not None or ambiguous or min(gray.shape) > _RETRY_MAX_SHORT_SIDE or gray.size > _RETRY_MAX_PIXELS:
        return pose

    import cv2

    # OpenCV resize maps pixel centres by x' = s * (x + 0.5) - 0.5.
    scale = _RETRY_SCALE
    shift = (scale - 1) / 2
    resize = np.array([[scale, 0, shift], [0, scale, shift], [0, 0, 1]])
    enlarged = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
    scaled_intrinsics = resize @ intrinsics
    seeds = _seeds_by_location(_seed_candidates(enlarged, scaled_intrinsics))
    pose, _ = _refine_candidates(enlarged, scaled_intrinsics, t_s, support_layout, seeds)
    if pose is None:
        return None
    camera = pose.camera
    f_std = None if camera.f_std is None else camera.f_std / scale
    native = Camera(intrinsics, camera.R, camera.t, gray.shape[::-1], f_std=f_std, centre_std=camera.centre_std)
    return replace(pose, camera=native, max_reprojection_px=pose.max_reprojection_px / scale)
