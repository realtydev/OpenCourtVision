"""Recover bounce events after a moving detector track ends or jumps to a distractor."""

import cv2
import numpy as np


def _next_center(frames, index, point, velocity, rising, components):
    """Search a small velocity-gated tile for a moving yellow spot or neural peak."""
    x, y = point
    vx, vy = velocity
    height, width = frames[index].shape[:2]
    left = max(0, round(x + min(0.5 * vx, 1.45 * vx) - 4))
    right = min(width, round(x + max(0.5 * vx, 1.45 * vx) + 5))
    allow_rebound = vy > 0 and not rising
    y_steps = (-0.95 * vy, 1.6 * vy) if allow_rebound else (vy - 3, vy + 3)
    top = max(0, round(y + y_steps[0] - 4))
    bottom = min(height, round(y + y_steps[1] + 5))
    if left >= right or top >= bottom:
        return None

    def gray(i):
        return cv2.cvtColor(frames[i][top:bottom, left:right], cv2.COLOR_BGR2GRAY)

    current = gray(index)
    motion = np.minimum(cv2.subtract(current, gray(max(0, index - 3))),
                        cv2.subtract(current, gray(min(len(frames) - 1, index + 3))))
    tile = frames[index][top:bottom, left:right]
    green_excess = cv2.subtract(tile[:, :, 1], tile[:, :, 0])
    response = np.minimum(cv2.GaussianBlur(motion, (3, 3), 0.6), green_excess)
    ys, xs = np.where((response == cv2.dilate(response, None)) & (response >= 12))
    strengths = response[ys, xs].astype(float)
    xs, ys = xs + left, ys + top
    nearby = [(cx, cy, score) for cx, cy, score in components if left <= cx < right and top <= cy < bottom]
    if nearby:
        cx, cy, confidence = np.asarray(nearby).T
        xs, ys = np.r_[xs, cx], np.r_[ys, cy]
        strengths = np.r_[strengths, 90 * confidence]
    if not len(xs):
        return None

    x_error = abs(xs - x - vx)
    y_error = abs(ys - y - vy)
    if allow_rebound:
        y_error = np.minimum(y_error, abs(ys - y + 0.45 * vy) + 2)
    weights = strengths / (1 + 0.15 * x_error + 0.14 * y_error)
    best = np.argmax(weights)
    if weights[best] < 7:
        return None
    return np.array([xs[best], ys[best]], dtype=float)


def _anchors(positions):
    """Find four moving observations followed by a missing or inconsistent point."""
    for end in range(3, len(positions) - 2):
        tail = positions[end - 3:end + 1]
        if not np.isfinite(tail).all():
            continue
        steps = np.diff(tail, axis=0)
        velocity = np.median(steps, axis=0)
        vx, vy = velocity
        if not (1.6 <= abs(vx) <= 45 and -1.5 <= vy <= 42):
            continue
        speed = np.linalg.norm(velocity)
        if np.max(np.linalg.norm(steps - velocity, axis=1)) > max(4, 0.4 * speed):
            continue
        next_error = np.linalg.norm(positions[end + 1] - positions[end] - velocity)
        if not np.isfinite(next_error) or next_error >= max(6, 0.45 * speed):
            yield end, tail, velocity


def _contacts(chain, horizontal_speed):
    for i in range(3, len(chain) - 2):
        incoming = np.diff(chain[i - 3:i + 1], axis=0)
        outgoing = np.diff(chain[i:i + 3], axis=0)
        if incoming[:, 1].min() < 0.5 or outgoing[:, 1].max() > -0.5:
            continue
        if np.min(np.sign(horizontal_speed) * outgoing[:, 0]) <= 0:
            continue
        if not 0.4 <= np.median(outgoing[:, 0]) / horizontal_speed <= 1.6:
            continue
        if abs(np.median(outgoing[:, 1])) <= 3 * abs(np.median(incoming[:, 1])) + 3:
            yield i


def _confirmed_departure(chain, contact, rows, first_frame, fps):
    """Require the outgoing trace to rejoin neural observations on two frames."""
    matches = 0
    for i in range(contact + 1, min(len(chain), contact + 1 + round(0.4 * fps))):
        x, y = chain[i]
        if any((x - cx) ** 2 + (y - cy) ** 2 <= 4 ** 2 for cx, cy, _ in rows[first_frame + i]):
            matches += 1
            if matches == 2:
                return True
    return False


def recover_anchored_rebounds(frames, observed, component_rows, bounces, fps):
    """Extend a moving track in either time direction and add measured rebounds.

    Inputs are BGR benchmark frames and unfilled weak-linked observations in
    960 × 540 coordinates. Pass all decoded neural components as (x, y, score)
    rows. Existing events have precedence within the normal 400 ms separation.
    """
    if not len(frames) == len(observed) == len(component_rows):
        raise ValueError("frames, observed and component_rows must have equal lengths")
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError("fps must be positive and finite")
    result = list(bounces)
    for direction in (1, -1):
        images = frames[::direction]
        rows = component_rows[::direction]
        for end, tail, velocity in _anchors(observed[::direction]):
            chain = list(tail)
            horizontal_speed = velocity[0]
            rising = False
            for j in range(end + 1, min(len(frames), end + 1 + int(0.52 * fps))):
                point = _next_center(images, j, chain[-1], velocity, rising, rows[j])
                if point is None:
                    break
                vx, vy = point - chain[-1]
                rising |= vy < -0.5
                velocity = (0.55 * velocity[0] + 0.45 * vx, vy)
                chain.append(point)
            for i in _contacts(chain, horizontal_speed):
                if not _confirmed_departure(chain, i, rows, end - 3, fps):
                    continue
                frame = end - 3 + i
                if direction < 0:
                    frame = len(frames) - 1 - frame
                if any(abs(frame - b["frame"]) < 0.4 * fps for b in result):
                    continue
                x, y = chain[i]
                result.append(dict(frame=frame, t=frame / fps, x=float(x), y=float(y), source="anchored_rebound"))
    return sorted(result, key=lambda b: b["frame"])


def recover_projected_rebounds(observed, component_rows, bounces, fps):
    """Recover shallow ground rebounds from two adjoining measured arcs at 960 × 540.

    A ball travelling towards a fixed camera can keep moving down the image
    after it bounces. Fit both sides independently, requiring a sudden loss of
    downward speed, continued lateral flight and acceleration on both sides.
    Report the first observed frame following the intersection of the two arcs.
    """
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError("fps must be positive and finite")
    if len(component_rows) != len(observed):
        raise ValueError("observed and component_rows must have equal lengths")

    result = list(bounces)
    span = max(5, round(0.24 * fps) + 1)
    if len(observed) < 2 * span:
        return result
    windows = np.lib.stride_tricks.sliding_window_view(observed, 2 * span, axis=0).transpose(0, 2, 1)
    # Center time halfway between the two observations bracketing a possible impact.
    times = (np.arange(2 * span) - span + 0.5) / fps
    basis = np.column_stack((times ** 2, times, np.ones_like(times)))

    def fit(section):
        design = basis[section]
        points = windows[:, section]
        coeff = np.linalg.pinv(design) @ points
        residual = np.linalg.norm(design @ coeff - points, axis=2).max(axis=1)
        return coeff, residual

    approach, before_error = fit(slice(None, span))
    departure, after_error = fit(slice(span, None))
    vx, vy = approach[:, 1].T
    ux, uy = departure[:, 1].T
    gravity_in = 2 * approach[:, 0, 1]
    gravity_out = 2 * departure[:, 0, 1]

    # Velocities are px/s, accelerations px/s². Shallow rebounds carry the
    # ball along much the same image column through a clear change in speed.
    plausible = ((vy >= 175) & (abs(vx) < 0.5 * vy)
                 & (abs(ux - vx) <= 75) & (uy >= -0.4 * vy) & (uy <= 0.2 * vy)
                 & (gravity_in >= 125) & (gravity_out >= 125)
                 & (gravity_out >= 0.35 * gravity_in) & (gravity_out <= 2.8 * gravity_in)
                 & (np.maximum(before_error, after_error) <= 2.5))

    for start in np.flatnonzero(plausible):
        frame = int(start + span)
        if any(abs(frame - event["frame"]) < 0.4 * fps for event in result):
            continue
        # The two fitted arcs must meet between the adjacent observed frames.
        # A discontinuity in the positions is evidence of a track switch.
        a, b = approach[start], departure[start]
        gap = basis[span - 1:span + 1] @ (a[:, 1] - b[:, 1])
        if not gap[0] <= 0 <= gap[1] or gap[1] <= gap[0]:
            continue
        t = times[span - 1] - gap[0] / (fps * (gap[1] - gap[0]))
        powers = np.array([t * t, t, 1.0])
        if abs(powers @ (a[:, 0] - b[:, 0])) > 3:
            continue
        # Verify the contact and its immediate support against actual detector
        # components so a filled trajectory cannot manufacture a contact.
        if not all(any((observed[i, 0] - x) ** 2 + (observed[i, 1] - y) ** 2 <= 4 ** 2
                       for x, y, _ in component_rows[i]) for i in range(frame - 2, frame + 2)):
            continue
        x, y = powers @ ((a + b) / 2)
        result.append(dict(frame=frame, t=frame / fps, x=float(x), y=float(y), source="projected_rebound"))
    return sorted(result, key=lambda event: event["frame"])
