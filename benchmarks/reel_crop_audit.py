"""Audit source-frame ball labels against a continuous reel crop."""

import argparse
import csv
import hashlib
import io
import json
from math import ceil, hypot, isfinite
from pathlib import Path

ROUNDING_SLACK = 2.


def pan_conflict(frame, x, retained, max_width, max_pan_px_per_frame):
    """Return the strongest pairwise conflict under relaxed horizontal pan and width limits."""
    strongest = None
    for anchor, anchor_x in retained:
        distance = abs(x - anchor_x)
        # Allow two source pixels of crop-render rounding at each endpoint.
        limit = max_width + abs(frame - anchor) * max_pan_px_per_frame + 2 * ROUNDING_SLACK
        excess = distance - limit
        if excess > 1e-6 and (strongest is None or excess > strongest["excess_px"]):
            strongest = dict(anchor=anchor, anchor_x=anchor_x, distance_px=distance, limit_px=limit, excess_px=excess)
    return strongest


def reachable_edge(frame, side, retained, n, source_width, max_width, pan_step, acceleration_step):
    """Bound the reachable edge while allowing the widest viewport at every frame."""
    import numpy as np
    from scipy.optimize import linprog
    from scipy.sparse import diags, vstack

    velocity = diags((-1, 1), (0, 1), shape=(n - 1, n), dtype=float)
    acceleration = diags((1, -2, 1), (0, 1, 2), shape=(n - 2, n), dtype=float)
    limits = np.repeat([pan_step, acceleration_step], [2 * (n - 1), 2 * (n - 2)])
    half = max_width / 2 + ROUNDING_SLACK
    # Wider viewports and relaxed source bounds can only increase reachability.
    bounds = [(0, source_width)] * n
    for i, x in retained:
        bounds[i] = (max(0, x - half), min(source_width, x + half))
    objective = np.zeros(n)
    objective[frame] = -side
    solution = linprog(objective, A_ub=vstack((velocity, -velocity, acceleration, -acceleration)), b_ub=limits,
                       bounds=bounds, method="highs")
    if not solution.success:
        return dict(status="retained_labels_infeasible" if solution.status == 2 else "solver_unresolved")
    return dict(status="bounded", source_x=float(solution.x[frame] + side * half))



def horizontal_retention_bound(labels, n, source_width, max_width, pan_step, acceleration_step):
    """Upper-bound retention over all paths, relaxing individual widths and player constraints."""
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp
    from scipy.sparse import csr_matrix, diags, hstack, vstack

    count = len(labels)
    if count < 2:
        return dict(status="optimal", max_retained=count, relaxed_omitted_frames=[])
    velocity = diags((-1, 1), (0, 1), shape=(n - 1, n), dtype=float)
    motion = [velocity, -velocity]
    limits = [np.full(2 * (n - 1), pan_step)]
    if n > 2:
        acceleration = diags((1, -2, 1), (0, 1, 2), shape=(n - 2, n), dtype=float)
        motion.extend((acceleration, -acceleration))
        limits.append(np.full(2 * (n - 2), acceleration_step))
    caps = vstack(motion)
    frames = [frame for frame, _ in labels]
    x = np.array([x for _, x in labels])
    sample = csr_matrix((np.ones(count), (np.arange(count), frames)), shape=(count, n))
    # A binary one waives the visibility constraint. The coordinate domain is
    # relaxed to the entire source, so exclusion proves a loss under real bounds.
    waive = diags(np.full(count, -source_width, dtype=float))
    matrix = vstack((hstack((caps, csr_matrix((caps.shape[0], count)))),
                     hstack((sample, waive)), hstack((-sample, waive))))
    half = max_width / 2 + ROUNDING_SLACK
    objective = np.r_[np.zeros(n), np.ones(count)]
    solution = milp(objective, integrality=objective,
                    bounds=Bounds(0, np.r_[np.full(n, source_width), np.ones(count)]),
                    constraints=LinearConstraint(matrix, -np.inf, np.concatenate((*limits, x + half, half - x))),
                    options={"time_limit": 10.0, "mip_rel_gap": 0.0})
    relax_omissions = None
    if solution.x is not None:
        relax_omissions = [frame for frame, waived in zip(frames, solution.x[n:], strict=True) if waived > .5]
    if solution.status == 0:
        return dict(status="optimal", max_retained=count - len(relax_omissions),
                    relaxed_omitted_frames=relax_omissions)
    dual = getattr(solution, "mip_dual_bound", None)
    if dual is None or not isfinite(dual):
        return dict(status="unresolved", max_retained=count, relaxed_omitted_frames=relax_omissions)
    # An integer omission count can be rounded up from the solver's lower bound.
    proven_omissions = min(count, max(0, ceil(dual - 1e-6)))
    return dict(status="bounded", max_retained=count - proven_omissions, relaxed_omitted_frames=relax_omissions)

def audit(moment, source_size, output_size, labels, fps, pan_limit, position_tolerance,
          acceleration_limit=None, absent=(), *, retention_bound=False):
    """Score visible labels. Label frame numbers are zero-based on the moment's pre-ramp grid."""
    sw, sh = source_size
    ow, oh = output_size
    positions = moment["positions_source_px"]
    plan = moment["render_transform"]
    rows, retained = [], []
    sides = {}
    for frame, x, y in sorted(labels):
        if not (0 <= frame < len(positions) and 0 <= x < sw and 0 <= y < sh):
            raise ValueError(f"Invalid ball label at frame {frame}")
        detected = positions[frame]
        error = None if detected is None else hypot(detected[0] - x, detected[1] - y)
        if moment["wide"]:
            horizontal = vertical = True
        else:
            # The center of an integer source sample lies half a pixel inside its cell.
            scaled_x = (x + .5 - plan["win_x"][frame]) * plan["sw"][frame] / plan["cw0"] - plan["ox"][frame]
            scaled_y = (y + .5) * plan["sh"][frame] / sh - plan["oy"][frame]
            horizontal, vertical = 0 <= scaled_x < ow, 0 <= scaled_y < oh
            if not horizontal:
                sides[frame] = -1 if scaled_x < 0 else 1
        if horizontal and vertical:
            retained.append((frame, x))
        rows.append(dict(frame=frame, x=x, y=y, horizontal=horizontal, vertical=vertical,
                         detector_error_px=error, detector_matched=error is not None and error <= position_tolerance))
    for row in rows:
        if not row["horizontal"]:
            width = plan["cw0"]
            step = width * pan_limit / fps
            frame, x = row["frame"], row["x"]
            row["pan_conflict"] = pan_conflict(frame, x, retained, width, step)
            if acceleration_limit is not None and len(positions) >= 3 and retained:
                side = sides[frame]
                edge = reachable_edge(frame, side, retained, len(positions), sw, width, step,
                                      width * acceleration_limit / fps**2)
                if edge["status"] == "bounded":
                    edge["conflict"] = side * (x - edge["source_x"]) > 1e-6
                row["acceleration_bound"] = edge
    matched = sum(row["detector_matched"] for row in rows)
    if any(not 0 <= frame < len(positions) for frame in absent):
        raise ValueError("Absent label outside the exported moment")
    false_positions = sum(row["detector_error_px"] is not None and not row["detector_matched"] for row in rows)
    false_positives = false_positions + sum(positions[frame] is not None for frame in absent)
    false_negatives = len(rows) - matched
    denominator = 2 * matched + false_positives + false_negatives
    detector = dict(tp=matched, fp=false_positives, fn=false_negatives,
                    f1=2 * matched / denominator if denominator else None)
    report = dict(visible=len(rows), retained=len(retained), matched=matched, detector=detector,
                  proven_conflicts=sum(r.get("pan_conflict") is not None or r.get("acceleration_bound", {}).get("conflict", False)
                                       for r in rows), frames=rows)
    if retention_bound and acceleration_limit is None:
        raise ValueError("A retention bound requires an acceleration limit")
    if retention_bound and not moment["wide"]:
        width = plan["cw0"]
        report["horizontal_retention_bound"] = horizontal_retention_bound(
            [(row["frame"], row["x"]) for row in rows], len(positions), sw, width,
            width * pan_limit / fps, width * acceleration_limit / fps**2)
    return report


def audit_reference(path, trail, moment, pan_limit, position_tolerance, acceleration_limit, *, retention_bound=False):
    labels, absent, seen = [], [], set()
    contents = path.read_bytes()
    for row in csv.DictReader(io.StringIO(contents.decode("utf-8-sig"), newline="")):
        frame = int(row["Frame"])
        visibility = int(row["Visibility"])
        if frame in seen or visibility not in (0, 1):
            raise ValueError(f"{path}: invalid or repeated label at frame {frame}")
        seen.add(frame)
        if visibility:
            labels.append((frame, float(row["X"]), float(row["Y"])))
        else:
            absent.append(frame)
    result = audit(moment, trail["source_size"], trail["output_size"], labels, trail["fps"], pan_limit,
                   position_tolerance, acceleration_limit, absent=absent, retention_bound=retention_bound)
    result["reference_sha256"] = hashlib.sha256(contents).hexdigest()
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--trajectory", type=Path, required=True, help="crop_trajectory.json from ocv-reel")
    ap.add_argument("--moment", required=True)
    ap.add_argument("--labels", type=Path, required=True, help="Frame,Visibility,X,Y CSV, indexed on the moment grid")
    ap.add_argument("--reviewed-labels", type=Path, help="compare a separate adjudicated CSV against the frozen reference")
    ap.add_argument("--pan-limit", type=float, required=True,
                    help="upper bound across this continuous shot, in full-height crop widths per second")
    ap.add_argument("--acceleration-limit", type=float,
                    help="optional upper bound in full-height crop widths per second squared")
    ap.add_argument("--retention-bound", action="store_true",
                    help="upper-bound coverage for any continuous horizontal path at the supplied motion caps")
    ap.add_argument("--position-tolerance", type=float, default=20., help="matching tolerance in source pixels")
    args = ap.parse_args()
    if not isfinite(args.pan_limit) or args.pan_limit <= 0:
        ap.error("--pan-limit must be positive and finite")
    if args.acceleration_limit is not None and (not isfinite(args.acceleration_limit) or args.acceleration_limit <= 0):
        ap.error("--acceleration-limit must be positive and finite")
    if args.retention_bound and args.acceleration_limit is None:
        ap.error("--retention-bound requires --acceleration-limit")
    if not isfinite(args.position_tolerance) or args.position_tolerance < 0:
        ap.error("--position-tolerance must be nonnegative and finite")
    trail = json.loads(args.trajectory.read_text())
    if trail["schema"] != "ocv.reel_crop_trajectory.v1":
        ap.error("unsupported trajectory schema")
    selected = [m for m in trail["moments"] if m["name"] == args.moment]
    if len(selected) != 1:
        ap.error("--moment must name exactly one exported shot")
    def score(path):
        return audit_reference(path, trail, selected[0], args.pan_limit, args.position_tolerance,
                               args.acceleration_limit, retention_bound=args.retention_bound)

    try:
        frozen = score(args.labels)
        output = dict(frozen=frozen, reviewed=score(args.reviewed_labels)) if args.reviewed_labels else frozen
    except ValueError as exc:
        ap.error(str(exc))
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
