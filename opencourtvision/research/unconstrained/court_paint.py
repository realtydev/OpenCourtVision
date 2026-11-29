"""Identify painted ground landmarks close to a labelled court estimate."""

import numpy as np

from ...framing.check import LINES
from .court_calibration import COURT_LANDMARKS, MAX_REPROJECTION_PX, fit_court_pose

# A nearby seed allows a tighter search when image ridges compete.
NEAR_SEED_SEARCH_PX = 4

_ENDPOINTS = {name: np.asarray(segment) for name, segment in LINES.items()}
# Leave each line's own endpoints out of the fit.
_SAMPLES = np.linspace(0.08, 0.92, 48)[:, None]
_SEGMENTS = {name: (1 - _SAMPLES) * a + _SAMPLES * b for name, (a, b) in _ENDPOINTS.items()}
_JUNCTIONS = {
    name: tuple(key for key, (a, b) in _ENDPOINTS.items()
                if ((np.minimum(a, b) - 1e-6 <= (x, y)) & ((x, y) <= np.maximum(a, b) + 1e-6)).all())
    for name, (x, y, z) in COURT_LANDMARKS.items() if z == 0
}
_FLANK_PX = 4
_MIN_CONTRAST = 16


def _observe_line(gray, points, search_px):
    import cv2

    tangent = points[-1] - points[0]
    length = np.linalg.norm(tangent)
    if length < 24:
        return None
    normal = np.array([-tangent[1], tangent[0]]) / length
    offsets = np.arange(-search_px - _FLANK_PX, search_px + _FLANK_PX + 1)
    strips = (points[:, None, :] + offsets[None, :, None] * normal).astype(np.float32)
    h, w = gray.shape
    visible = ((strips[..., 0] >= 1) & (strips[..., 0] < w - 1)
               & (strips[..., 1] >= 1) & (strips[..., 1] < h - 1)).all(axis=1)
    if visible.sum() < len(points) // 2:
        return None

    pixels = cv2.remap(gray, strips[..., 0], strips[..., 1], cv2.INTER_LINEAR).astype(float)
    centre = pixels[:, _FLANK_PX:-_FLANK_PX]
    contrast = centre - np.maximum(pixels[:, :-2 * _FLANK_PX], pixels[:, 2 * _FLANK_PX:])
    # The contrast peak must have a background flank on each side and
    # cannot lie at the end of the allowable search.
    rows = np.arange(len(points))
    peaks = contrast.argmax(axis=1)
    best = contrast[rows, peaks]
    separated = np.abs(np.arange(contrast.shape[1]) - peaks[:, None]) > _FLANK_PX
    competing = (separated & (contrast >= 0.85 * best[:, None])).any(axis=1)
    valid = visible & (best >= _MIN_CONTRAST) & ~competing & (peaks > 0) & (peaks < 2 * search_px)
    if valid.sum() < max(12, 0.6 * visible.sum()):
        return None

    # Quadratic peak interpolation recovers a subpixel ridge centre from
    # three contrast samples; flat plateaus retain the integer estimate.
    rows, peaks = rows[valid], peaks[valid]
    before, middle, after = contrast[rows, peaks - 1], contrast[rows, peaks], contrast[rows, peaks + 1]
    curvature = before + after - 2 * middle
    delta = np.divide(0.5 * (before - after), curvature, out=np.zeros_like(middle), where=curvature < 0)
    ridges = points[valid] + (peaks - search_px + delta)[:, None] * normal
    vx, vy, x, y = (float(v) for v in cv2.fitLine(ridges, cv2.DIST_HUBER, 0, 0.01, 0.01).flat)
    fitted_normal = np.array([-vy, vx])
    supported = np.abs((ridges - [x, y]) @ fitted_normal) <= 1.2
    # Require support distributed over the strip, so a crossing line or a
    # short visible sliver cannot provide a long extrapolated marking.
    if supported.sum() < 0.75 * visible.sum() or np.ptp(rows[supported]) < len(points) / 2:
        return None
    return fitted_normal, float(fitted_normal @ [x, y])


def observe_court_paint(gray, seed_h, *, search_px=10):
    """Return observed ground intersections from an undistorted grayscale frame.

    The seed maps labelled court metres to this frame's pixels. Supply it
    from a nearby pose or registered reference frame. Paint is checked on the
    new image, and weak or cropped lines are omitted. This local search needs
    a recent seed within its pixel radius. Reinitialise after a larger move.
    """
    gray = np.asarray(gray)
    if gray.ndim != 2 or gray.dtype != np.uint8 or min(gray.shape) < 24:
        raise ValueError("court paint requires a uint8 grayscale frame")
    seed_h = np.asarray(seed_h, dtype=float)
    if seed_h.shape != (3, 3) or not np.isfinite(seed_h).all():
        raise ValueError("court paint seed must be a finite 3x3 homography")
    scale = np.abs(seed_h).max()
    if scale == 0 or np.linalg.matrix_rank(seed_h / scale) < 3:
        raise ValueError("court paint seed must be invertible")
    seed_h = seed_h / scale
    if not isinstance(search_px, int) or not 2 <= search_px <= 32:
        raise ValueError("court paint search radius must be an integer from 2 to 32 pixels")

    def project(xy):
        projected = xy @ seed_h[:, :2].T + seed_h[:, 2]
        depth = projected[..., 2]
        if depth.min() * depth.max() <= 0:
            return None
        return projected[..., :2] / depth[..., None]

    lines = {}
    for key, samples in _SEGMENTS.items():
        projected = project(samples)
        if projected is not None:
            line = _observe_line(gray, projected, search_px)
            if line is not None:
                lines[key] = line

    result = {}
    h, w = gray.shape
    for name, keys in _JUNCTIONS.items():
        if len(keys) != 2 or any(key not in lines for key in keys):
            continue
        normals, offsets = zip(*(lines[key] for key in keys))
        if abs(np.linalg.det(normals)) < 0.2:
            continue
        xy = np.linalg.solve(normals, offsets)
        expected = project(np.array(COURT_LANDMARKS[name][:2]))
        if (expected is not None and np.linalg.norm(xy - expected) <= 2 * search_px
                and 0 <= xy[0] < w and 0 <= xy[1] < h):
            result[name] = tuple(map(float, xy))
    return result


def _reverse_junction(name):
    end, side, kind = name.split("_", 2)
    opposite_end = {"near": "far", "far": "near"}
    opposite_side = {"left": "right", "right": "left", "centre": "centre"}
    return f"{opposite_end[end]}_{opposite_side[side]}_{kind}"


def initialize_court_pose_from_paint(
    gray, seed_h, support_pixels, *, intrinsics, t_s, search_px=10, max_reprojection_px=MAX_REPROJECTION_PX,
):
    """Fit the first pose using measured paint and independently labelled cord supports.

    The seed maps court metres to undistorted image pixels. Its court labels
    may differ from the shared court frame by a half turn. Support labels
    already use the shared frame, including which side and layout they name.
    Return a pose only when exactly one orientation supports a fit.
    """
    if not support_pixels:
        return None
    if any(name not in COURT_LANDMARKS or name in _JUNCTIONS for name in support_pixels):
        raise ValueError("initial court pose needs labelled net cord supports")
    gray = np.asarray(gray)
    ground = observe_court_paint(gray, seed_h, search_px=search_px)
    reversed_ground = {_reverse_junction(name): pixel for name, pixel in ground.items()}
    fits = [
        pose for paint in (ground, reversed_ground)
        if (pose := fit_court_pose(paint | support_pixels, intrinsics=intrinsics, image_size=gray.shape[::-1],
                                   t_s=t_s, max_reprojection_px=max_reprojection_px)) is not None
    ]
    return fits[0] if len(fits) == 1 else None
