#!/usr/bin/env python3
"""Compare court-pose coverage and held-out reprojection on a local view manifest."""

import argparse
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opencourtvision.research.unconstrained.court_calibration import (  # noqa: E402
    COURT_LANDMARKS,
    analyze_court_motion,
    fit_view_timeline,
)
from opencourtvision.research.unconstrained.court_orientation import _opposite_camera  # noqa: E402


@dataclass(frozen=True)
class Sample:
    t_s: float
    gray: Path
    fit: dict | None
    held_out: dict
    cohort: str | None
    unobservable: bool


def _size(doc, field):
    size = doc.get(field)
    if not isinstance(size, list) or len(size) != 2 or any(type(n) is not int or n < 1 for n in size):
        raise ValueError(f"{field} must contain positive integer width and height")
    return tuple(size)


def _landmarks(value, size, field):
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object mapping court landmark labels to pixels")
    landmarks = {}
    for label, xy in value.items():
        if label not in COURT_LANDMARKS:
            raise ValueError(f"{field} has an unknown court landmark: {label}")
        pixel = np.asarray(xy, dtype=float)
        if pixel.shape != (2,) or not ((pixel >= 0) & (pixel < size)).all():
            raise ValueError(f"{field} must have visible in-frame [x, y] pixels")
        landmarks[label] = pixel
    return landmarks


def _samples(rows, size, root):
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError("samples must contain an ordered frame sequence")
    samples = []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"sample {i} must be an object")
        t_s, gray = row.get("t_s"), row.get("gray")
        if not isinstance(t_s, (int, float)) or isinstance(t_s, bool) or not np.isfinite(t_s):
            raise ValueError(f"sample {i} requires a finite t_s")
        if not isinstance(gray, str) or not gray:
            raise ValueError(f"sample {i} requires a grayscale frame path")
        fit = _landmarks(row.get("fit", {}), size, f"sample {i} fit")
        held = _landmarks(row.get("held_out", {}), size, f"sample {i} held_out")
        if fit.keys() & held.keys():
            raise ValueError(f"sample {i} reuses fit landmarks as held_out")
        cohort, unobservable = row.get("cohort"), row.get("unobservable", False)
        if cohort not in (None, "steady", "moved") or type(unobservable) is not bool:
            raise ValueError(f"sample {i} has an invalid cohort or unobservable value")
        if unobservable and (fit or held):
            raise ValueError(f"sample {i} cannot carry fit or held_out landmarks when unobservable")
        samples.append(Sample(float(t_s), root / gray, fit or None, held, cohort, unobservable))
    times = np.array([sample.t_s for sample in samples])
    intervals = np.diff(times)
    if not (intervals > 0).all():
        raise ValueError("sample times must be strictly increasing")
    step = np.median(intervals)
    # The motion smoother converts its window from seconds to samples using this cadence.
    if np.any(np.abs(intervals - step) > 0.25 * step):
        raise ValueError("samples must use a regular frame cadence within 25% of the median interval")
    if len(times) * step < 2:
        raise ValueError("motion analysis needs approximately two seconds of samples at the supplied cadence")
    if not any(sample.fit for sample in samples):
        raise ValueError("provide initial support-backed fit landmarks")
    if not any(sample.held_out for sample in samples):
        raise ValueError("provide at least one held_out landmark")
    return samples, times


class GrayFrames:
    """Load full-resolution frames by index without retaining them in memory."""

    def __init__(self, samples, size):
        self.samples = samples
        self.size = size

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, i):
        import cv2

        path = self.samples[i].gray
        if not path.is_file():
            raise ValueError(f"sample {i + 1} frame is missing")
        frame = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE | cv2.IMREAD_IGNORE_ORIENTATION)
        if frame is None or frame.shape != self.size[::-1]:
            raise ValueError(f"sample {i + 1} needs a decodable frame at image_size")
        return frame


def _errors(pose, held):
    if pose is None:
        return None
    xyz = np.array([COURT_LANDMARKS[label] for label in held])
    if not (pose.camera.depth(xyz) > 0).all():
        return None
    errors = np.linalg.norm(pose.camera.project(xyz) - list(held.values()), axis=1)
    return errors if np.isfinite(errors).all() else None


def _percentiles(indices, errors):
    values = [errors[i] for i in indices]
    if not values:
        return {"p50_px": None, "p95_px": None}
    p50, p95 = np.percentile(np.concatenate(values), [50, 95])
    return {"p50_px": float(p50), "p95_px": float(p95)}


_GROUND_LABELS = tuple(label for label, xyz in COURT_LANDMARKS.items() if xyz[2] == 0)
_GROUND_LANDMARKS = np.array([COURT_LANDMARKS[label] for label in _GROUND_LABELS])
_GROUND_HALVES = {
    "all": np.ones(len(_GROUND_LABELS), dtype=bool),
    "near": np.array([label.startswith("near_") for label in _GROUND_LABELS]),
    "far": np.array([label.startswith("far_") for label in _GROUND_LABELS]),
}


def _ground_errors(poses, pixels, eligible):
    errors = np.full(eligible.shape, np.nan)
    for i, pose in enumerate(poses):
        if pose is None or not eligible[i].any():
            continue
        camera = pose.camera
        observed = pixels[i, eligible[i]]
        known = _GROUND_LANDMARKS[eligible[i]]
        # Invert the z=0 projection. The homogeneous scale is proportional
        # to inverse depth, so a horizontal or upward ray has no valid hit.
        image_h = np.column_stack((observed, np.ones(len(observed))))
        try:
            ground = np.linalg.solve(camera.P[:, (0, 1, 3)], image_h.T).T
        except np.linalg.LinAlgError:
            continue
        scale = ground[:, 2]
        tolerance = np.finfo(float).eps * np.linalg.norm(ground, axis=1)
        valid = (scale > tolerance) & (camera.depth(known) > 0)
        distances = np.full(len(known), np.nan)
        xy = ground[valid, :2] / scale[valid, None]
        distances[valid] = 100 * np.linalg.norm(xy - known[valid, :2], axis=1)
        errors[i, eligible[i]] = distances
    return errors


def _ground_summary(eligible, errors):
    def stats(values):
        if not len(values):
            return {"p50_cm": None, "p95_cm": None}
        p50, p95 = np.percentile(values, [50, 95])
        return {"p50_cm": float(p50), "p95_cm": float(p95)}

    valid = {mode: np.isfinite(values) for mode, values in errors.items()}
    common = np.logical_and.reduce(list(valid.values()))
    report = {}
    for side, mask in _GROUND_HALVES.items():
        eligible_count = int(np.count_nonzero(eligible & mask))
        shared = common & mask
        result = {
            "eligible_landmarks": eligible_count,
            "common": {
                "covered_landmarks": int(np.count_nonzero(shared)),
                **{mode: stats(values[shared]) for mode, values in errors.items()},
            },
        }
        for mode, values in errors.items():
            covered = values[valid[mode] & mask]
            result[mode] = {
                "covered_landmarks": len(covered),
                "coverage": len(covered) / eligible_count if eligible_count else None,
                **stats(covered),
            }
        report[side] = result
    return report


def summarize(samples, baseline, paint, **additional_poses):
    """Report coverage and pixel or court-plane error on held-out landmarks."""
    poses = {"without_paint": baseline, "with_paint": paint, **additional_poses}
    errors = {
        mode: [_errors(pose, sample.held_out) if sample.held_out else None for sample, pose in zip(samples, seq, strict=True)]
        for mode, seq in poses.items()
    }
    ground_pixels = np.array([
        [sample.held_out.get(label, (np.nan, np.nan)) for label in _GROUND_LABELS] for sample in samples
    ]).reshape(len(samples), len(_GROUND_LABELS), 2)
    ground_eligible = np.isfinite(ground_pixels).all(axis=2)
    ground_errors = {mode: _ground_errors(seq, ground_pixels, ground_eligible) for mode, seq in poses.items()}
    groups = {"all": list(range(len(samples)))}
    for cohort in ("steady", "moved"):
        selected = [i for i, sample in enumerate(samples) if sample.cohort == cohort]
        if selected:
            groups[cohort] = selected

    def landmark_count(indices):
        return sum(len(samples[i].held_out) for i in indices)

    result = {}
    for group, indices in groups.items():
        eligible = [i for i in indices if samples[i].held_out]
        unobservable = [i for i in indices if samples[i].unobservable]
        common = [i for i in eligible if all(values[i] is not None for values in errors.values())]
        summary = {
            "eligible_samples": len(eligible),
            "eligible_landmarks": landmark_count(eligible),
            "unobservable_samples": len(unobservable),
            "common": {
                "covered_samples": len(common),
                "covered_landmarks": landmark_count(common),
                **{mode: _percentiles(common, values) for mode, values in errors.items()},
            },
        }
        for mode, values in errors.items():
            covered = [i for i in eligible if values[i] is not None]
            summary[mode] = {
                "covered_samples": len(covered),
                "covered_landmarks": landmark_count(covered),
                "coverage": len(covered) / len(eligible) if eligible else None,
                "unusable_poses": sum(poses[mode][i] is not None and values[i] is None for i in eligible),
                "poses_on_unobservable": sum(poses[mode][i] is not None for i in unobservable),
                **_percentiles(covered, values),
            }
        summary["ground_plane"] = _ground_summary(
            ground_eligible[indices], {mode: values[indices] for mode, values in ground_errors.items()},
        )
        result[group] = summary
    return result


def evaluate(manifest, *, support_layout=None):
    """Evaluate the production timeline with manual fits and optionally with no supplied landmarks."""
    import cv2

    doc = json.loads(manifest.read_text())
    if not isinstance(doc, dict):
        raise ValueError("manifest must be an object")
    intrinsics = np.asarray(doc.get("intrinsics"), dtype=float)
    if intrinsics.shape != (3, 3) or not np.isfinite(intrinsics).all():
        raise ValueError("intrinsics must be a finite 3x3 camera matrix")
    image_size = _size(doc, "image_size")
    proxy_size = _size(doc, "motion_image_size")
    if min(image_size) < 24:
        raise ValueError("image_size dimensions must be at least 24 pixels for court paint")
    if any(proxy > full for proxy, full in zip(proxy_size, image_size)):
        raise ValueError("motion_image_size must be no larger than image_size")
    samples, times = _samples(doc.get("samples"), image_size, manifest.parent)
    observed = [sample.fit for sample in samples]
    frames = GrayFrames(samples, image_size)
    proxy_frames = [cv2.resize(frames[i], proxy_size, interpolation=cv2.INTER_AREA) for i in range(len(frames))]
    motion = analyze_court_motion(proxy_frames, times)
    kwargs = dict(intrinsics=intrinsics, image_size=image_size)
    baseline = fit_view_timeline(times, observed, motion, **kwargs)
    if not any(pose is not None for pose in baseline):
        raise ValueError("manual fit samples did not establish a support-backed pose")
    paint = fit_view_timeline(times, observed, motion, paint_frames=frames, motion_image_size=proxy_size, **kwargs)
    automatic_modes = {}
    if support_layout is not None:
        automatic = fit_view_timeline(
            times, [None] * len(times), motion, paint_frames=frames, motion_image_size=proxy_size,
            support_layout=support_layout, auto_initialize=True, **kwargs,
        )
        automatic_modes = {
            "automatic_local": automatic,
            "automatic_half_turn": [
                replace(pose, camera=_opposite_camera(pose.camera)) if pose is not None else None for pose in automatic
            ],
        }
    return {
        "image_size": image_size,
        "sample_count": len(samples),
        "cohorts": summarize(samples, baseline, paint, **automatic_modes),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="local JSON describing one calibrated view and held-out landmarks")
    parser.add_argument("--support-layout", choices=("singles", "doubles"),
                        help="also evaluate automatic initialization using this visible net support layout")
    args = parser.parse_args(argv)
    try:
        report = evaluate(args.manifest, support_layout=args.support_layout)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
