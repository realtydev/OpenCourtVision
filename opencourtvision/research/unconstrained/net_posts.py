"""Use a visible support shaft to propose a foot for net-anchor calibration."""

from dataclasses import replace
from itertools import combinations

import numpy as np

from .court_calibration import (
    COURT_LANDMARKS,
    MAX_REPROJECTION_PX,
    MIN_PLANAR_SOLUTION_GAP_PX,
    CourtPose,
    _candidate_pose,
    _fit_inputs,
    _planar_candidates,
    _well_spread,
    fit_court_pose,
    initialize_court_pose_from_net_anchors,
)

_MIN_SHAFT_PX = 12
_END_GAP_PX = 6
_MIN_CONTRAST = 16
_MAX_EDGES = 12
_MIN_CORD_CROSSING = 0.25
# ITF Rule 1 allows the post or stick cap to sit up to 2.5 cm above the cord.
_MAX_CAP_ABOVE_CORD_M = 0.025
_SIDE_ON_TAPE_OFFSETS_M = np.linspace(0.70, 3.30, 36)[:, None]
_CAP_ROWS = np.arange(-10, 12)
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


def _shaft_geometry(edges):
    # Express the two edges as x = slope * y + intercept relative to the support.
    delta = edges[:, 1] - edges[:, 0]
    slopes = delta[:, 0] / delta[:, 1]
    intercepts = edges[:, 0, 0] - slopes * edges[:, 0, 1]
    separation = float(np.ptp(intercepts))
    if not 2 <= separation <= 22 or np.ptp(slopes) > 0.10:
        return None
    return float(slopes.mean()), float(intercepts.mean()), separation


def _trace_foot(gray, top, rows, edges):
    import cv2

    shaft = _shaft_geometry(edges)
    if shaft is None:
        return None
    slope, centre, separation = shaft
    if abs(centre) > max(3, separation * 0.30):
        return None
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


def _foot_rows(height, top_y):
    return np.arange(1, min(int(height * 0.28), height - int(top_y)))


def _post_foot(gray, top, detector):
    rows = _foot_rows(gray.shape[0], top[1])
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


def _tape_meets_shaft(gray, pixel, inward, normal, slope, shaft_width):
    import cv2

    # Look for the ridge just inside the shaft, starting past the shaft edge.
    edge_distance = (shaft_width / 2) / abs(inward[0] - slope * inward[1])
    offsets = edge_distance + np.arange(2, 11)
    strip = pixel + offsets[None, :, None] * inward + np.array([-4, 0, 4])[:, None, None] * normal
    x, y = strip.astype(np.float32).transpose(2, 0, 1)
    h, w = gray.shape
    visible = ((x >= 1) & (x < w - 1) & (y >= 1) & (y < h - 1)).all(axis=0)
    lower, ridge, upper = cv2.remap(gray, x, y, cv2.INTER_LINEAR).astype(np.int16)
    contrast = ridge - np.maximum(lower, upper)
    return np.count_nonzero(visible & (contrast >= _MIN_CONTRAST)) >= 5


def _cord_support(gray, top, tape, detector, search_px):
    from .court_paint import _observe_line

    tape_line = _observe_line(gray, tape, search_px)
    edges = _edges_near_support(gray, top, detector)
    if tape_line is None or not 2 <= len(edges) <= _MAX_EDGES:
        return None
    normal, distance = tape_line
    inward = np.array([-normal[1], normal[0]])
    if inward @ (tape[-1] - tape[0]) < 0:
        inward *= -1
    pixels = []
    for pair in combinations(edges, 2):
        geometry = _shaft_geometry(np.asarray(pair))
        if geometry is None:
            continue
        slope, centre, width = geometry
        direction = np.array([slope, 1.0])
        shaft = top + [centre, 0.0]
        crossing = normal @ direction
        if abs(crossing) < _MIN_CORD_CROSSING:
            continue
        pixel = shaft + direction * ((distance - normal @ shaft) / crossing)
        if (np.linalg.norm(pixel - top) <= search_px
                and _tape_meets_shaft(gray, pixel, inward, normal, slope, width)):
            pixels.append(pixel)
    if not pixels or np.linalg.norm(np.asarray(pixels) - pixels[0], axis=1).max() > 2:
        return None
    return np.median(pixels, axis=0)


def _shaft_cap(gray, top, shaft):
    """Measure one silhouette onset with contrast on both sides of the same shaft."""
    import cv2

    slope, centre, width = shaft
    if abs(centre) > max(2, width * 0.25):
        return None
    path = top + [centre, 0] + _CAP_ROWS[:, None] * [slope, 1]
    flanks = [-width / 2 - 2, -width / 2 + 1, width / 2 - 1, width / 2 + 2]
    strips = path[:, None, :] + np.column_stack((flanks, np.zeros(len(flanks))))
    if not ((strips >= 1) & (strips < np.asarray(gray.shape[::-1]) - 1)).all():
        return None
    x, y = strips.astype(np.float32).transpose(2, 0, 1)
    samples = cv2.remap(gray, x, y, cv2.INTER_LINEAR).astype(float)
    contrasts = samples[:, [1, 2]] - samples[:, [0, 3]]
    steady = np.median(contrasts[-6:], axis=0)
    if steady[0] * steady[1] <= 0 or np.abs(steady).min() < 30:
        return None
    support = (contrasts / steady).min(axis=1)
    crossings = np.flatnonzero((support[:-1] < 0.5) & (support[1:] >= 0.5))
    if len(crossings) != 1 or support[-10:].min() < 0.5:
        return None
    onset = crossings[0]
    if onset < 2 or support[:onset - 1].max() > 0.30:
        return None
    fraction = (0.5 - support[onset]) / (support[onset + 1] - support[onset])
    return path[onset] + fraction * (path[onset + 1] - path[onset])


def _side_on_support_error(gray, camera, support, direction, detector, search_px, max_error):
    from .court_paint import _FLANK_PX, _observe_line

    foot_world = support * [1, 1, 0]
    cap_world = support + [0, 0, _MAX_CAP_ABOVE_CORD_M]
    tape_world = support + _SIDE_ON_TAPE_OFFSETS_M * [direction, 0, -0.045]
    if (camera.depth(np.vstack((support, foot_world, cap_world, tape_world))) <= 0).any():
        return None
    top, expected_foot, cap_limit = camera.project([support, foot_world, cap_world])
    tape = camera.project(tape_world)
    # The entire inward tape search must lie above the shaft's cap search.
    # Along the net, far-side tape can project onto the same shaft pixels.
    if tape[:, 1].max() + search_px + _FLANK_PX >= top[1] + _CAP_ROWS[0]:
        return None
    tape_line = _observe_line(gray, tape, search_px)
    if tape_line is None:
        return None
    normal, _ = tape_line

    edges = _edges_near_support(gray, top, detector)
    if not 2 <= len(edges) <= _MAX_EDGES:
        return None
    rows = _foot_rows(gray.shape[0], top[1])
    if len(rows) < _MIN_SHAFT_PX + _END_GAP_PX:
        return None
    cap_segment = cap_limit - top
    cap_length_sq = cap_segment @ cap_segment
    if cap_length_sq < 1e-9:
        return None

    observations = []
    for pair in combinations(edges, 2):
        pair = np.asarray(pair)
        shaft = _shaft_geometry(pair)
        if shaft is None or abs(normal @ [shaft[0], 1]) >= _MIN_CORD_CROSSING:
            continue
        cap = _shaft_cap(gray, top, shaft)
        if cap is None:
            continue
        fraction = np.clip(((cap - top) @ cap_segment) / cap_length_sq, 0, 1)
        cap_error = np.linalg.norm(cap - (top + fraction * cap_segment))
        if cap_error > min(1.5, max_error):
            continue
        foot = _trace_foot(gray, top, rows, pair)
        if foot is None:
            continue
        foot_error = np.linalg.norm(foot - expected_foot)
        if foot_error <= max_error:
            observations.append((cap, foot, max(cap_error, foot_error)))
    if not observations:
        return None
    cap, foot, _ = observations[0]
    if any(max(np.linalg.norm(c - cap), np.linalg.norm(f - foot)) > 2 for c, f, _ in observations[1:]):
        return None
    return float(max(error for _, _, error in observations))


def initialize_court_pose_from_oriented_paint(
    gray, seed_h, *, intrinsics, t_s, support_layout, search_px=10, max_reprojection_px=MAX_REPROJECTION_PX,
):
    """Measure elevated cord supports after registering a shared-frame ground estimate.

    The seed must already use the common court orientation. Paint alone has a
    half-turn symmetry. Select the visible support layout, singles sticks or
    doubles posts, independently of match format. A visible shaft/tape
    crossing and foot normally corroborate the pose. For an ill-conditioned
    side-on crossing, a separate tape segment and the same shaft's foot and
    cap interval can verify the paint pose without adding a cord observation.
    """
    import cv2

    from .court_paint import observe_court_paint

    if support_layout not in ("singles", "doubles"):
        raise ValueError("support layout must be singles or doubles")
    gray = np.asarray(gray)
    ground = observe_court_paint(gray, seed_h, search_px=search_px)
    K, size, xyz, uv = _fit_inputs(ground, intrinsics, gray.shape[::-1], t_s, max_reprojection_px)
    if not _well_spread(xyz, uv, size):
        return None
    candidates = _planar_candidates(K, size, xyz, uv)
    if not candidates:
        return None
    if len(candidates) > 1 and candidates[1][0] - candidates[0][0] < MIN_PLANAR_SOLUTION_GAP_PX:
        return None
    approximate = candidates[0][2]
    try:
        rvec, _ = cv2.Rodrigues(approximate.R)
        rvec, tvec = cv2.solvePnPRefineLM(xyz, uv, K, None, rvec, approximate.t.copy().reshape(3, 1))
        proposal = _candidate_pose(K, size, xyz, uv, rvec, tvec)
    except cv2.error:
        return None
    if proposal is None or proposal[1].max() > max_reprojection_px:
        return None
    camera = proposal[0]
    names = [f"net_{side}_{support_layout}_support" for side in ("left", "right")]
    # Search just inside the shaft, where sag is approximately linear.
    distance_m = np.linspace(0.24, 2.2, 36)[:, None]
    detector = cv2.createLineSegmentDetector()
    supports = {}
    feet = {}
    for name, direction in zip(names, (1, -1)):
        support_world = np.asarray(COURT_LANDMARKS[name])
        tape = support_world + distance_m * [direction, 0.0, -0.045]
        if not (camera.depth(np.vstack((support_world, tape))) > 0).all():
            continue
        top = _cord_support(gray, camera.project(support_world), camera.project(tape), detector, search_px)
        if top is None:
            continue
        foot = _post_foot(gray, top, detector)
        if foot is not None:
            supports[name] = tuple(top)
            feet[name] = foot
    if not supports:
        side_on_errors = [
            error for name, direction in zip(names, (1, -1))
            if (error := _side_on_support_error(
                gray, camera, np.asarray(COURT_LANDMARKS[name]), direction, detector, search_px, max_reprojection_px,
            )) is not None
        ]
        if not side_on_errors:
            return None
        return CourtPose(camera, float(t_s), max(float(proposal[1].max()), *side_on_errors))

    fit = fit_court_pose(ground | supports, intrinsics=K, image_size=size, t_s=t_s, max_reprojection_px=max_reprojection_px)
    if fit is None:
        return None
    foot_world = np.array([(*COURT_LANDMARKS[name][:2], 0.0) for name in feet])
    if not (fit.camera.depth(foot_world) > 0).all():
        return None
    foot_error = np.linalg.norm(fit.camera.project(foot_world) - list(feet.values()), axis=1).max()
    if foot_error > max_reprojection_px:
        return None
    return replace(fit, max_reprojection_px=max(fit.max_reprojection_px, float(foot_error)))
