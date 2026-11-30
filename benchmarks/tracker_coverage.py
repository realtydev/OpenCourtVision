"""Frame-level coverage and external tracker imports for the fixed-camera benchmark."""

import csv
import json
from collections import Counter

import numpy as np

BALL_OUTCOMES = ("correct", "mislocalized", "missed", "false_detection", "correctly_absent")


def ball_coverage(positions, labels, tolerance_px):
    reviewed = []
    for frame, expected in sorted(labels.items()):
        detected = positions[frame] if np.isfinite(positions[frame]).all() else None
        error = float(np.hypot(*(detected - expected))) if detected is not None and expected is not None else None
        if expected is None:
            outcome = "correctly_absent" if detected is None else "false_detection"
        elif detected is None:
            outcome = "missed"
        else:
            outcome = "correct" if error <= tolerance_px else "mislocalized"
        reviewed.append(dict(frame=frame, outcome=outcome, reference_xy=expected,
                             detection_xy=detected.tolist() if detected is not None else None, error_px=error))
    counts = Counter(dict.fromkeys(BALL_OUTCOMES, 0))
    counts.update(row["outcome"] for row in reviewed)
    return dict(counts=dict(counts), reviewed=reviewed)


def compare_coverage(reference, candidate):
    """List the same-label outcomes each candidate gained or lost against the reference."""
    ball = dict(gained_frames=[], lost_frames=[])
    for old, new in zip(reference["coverage"]["reviewed"], candidate["coverage"]["reviewed"], strict=True):
        if new["outcome"] == "correct" and old["outcome"] != "correct":
            ball["gained_frames"].append(new["frame"])
        if old["outcome"] == "correct" and new["outcome"] != "correct":
            ball["lost_frames"].append(new["frame"])
    if reference["bounce"] is None or candidate["bounce"] is None:
        return dict(ball=ball, bounce=None)
    old = {match["reference_frame"] for match in reference["bounce"]["matches"]}
    new = {match["reference_frame"] for match in candidate["bounce"]["matches"]}
    return dict(ball=ball, bounce=dict(gained_frames=sorted(new - old), lost_frames=sorted(old - new)))


def _fps_matches(fps, clip):
    return np.isclose(float(fps), clip["fps"], atol=0.001, rtol=0)


def load_external(folder, clip, size, source_size, rallyvision=False):
    """Load one complete clip export. A missing bounce file means timing was unavailable."""
    shape = (clip["frames"], 2)
    if rallyvision:
        path = folder / "analysis.npz"
        with np.load(path, allow_pickle=False) as archive:
            if not {"fps", "ball"}.issubset(archive.files) or not _fps_matches(archive["fps"].item(), clip):
                raise ValueError(f"{path}: missing ball data or FPS disagrees with manifest")
            positions = np.asarray(archive["ball"], dtype=float)
        if positions.shape != shape:
            raise ValueError(f"{path}: expected ball shape {shape}, got {positions.shape}")
        export_size = (640, 360)
    else:
        path = folder / "track.csv"
        positions = np.full(shape, np.nan)
        export_size = size
        seen = set()
        with path.open(newline="") as stream:
            rows = csv.DictReader(stream)
            if not {"frame", "x", "y"}.issubset(rows.fieldnames or ()):
                raise ValueError(f"{path}: expected frame,x,y columns")
            for line, row in enumerate(rows, start=2):
                try:
                    frame = int(row["frame"])
                    xy = [float(row["x"]), float(row["y"])]
                    if not 0 <= frame < len(positions) or frame in seen or not np.isfinite(xy).all():
                        raise ValueError
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"{path}:{line}: invalid or duplicate detection") from exc
                seen.add(frame)
                positions[frame] = xy

    observed = np.isfinite(positions).all(axis=1)
    valid = (observed & (positions >= 0).all(axis=1) & (positions < export_size).all(axis=1)) | np.isnan(positions).all(axis=1)
    if not valid.all():
        raise ValueError(f"{path}: invalid ball coordinates at frame {np.flatnonzero(~valid)[0]}")
    if rallyvision:
        width, height = source_size
        pad = np.array([max(0, (round(height * 16 / 9) - width) // 2), max(0, (round(width * 9 / 16) - height) // 2)])
        # RallyVision's archive uses its padded 640×360 grid, even for the 1280-wide model.
        positions = (positions * ((width + 2 * pad[0]) / 640) - pad) * (np.asarray(size) / source_size)

    bounce_path = folder / "bounces.json"
    if not bounce_path.is_file():
        return positions, None
    raw = json.loads(bounce_path.read_text())
    if rallyvision:
        try:
            if not _fps_matches(raw["fps"], clip):
                raise ValueError
            raw = [record["video_frame"] for record in raw["bounces"]]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{bounce_path}: expected RallyVision bounce export with matching FPS") from exc
    if (not isinstance(raw, list) or any(type(frame) is not int or not 0 <= frame < clip["frames"] for frame in raw)
            or len(raw) != len(set(raw))):
        raise ValueError(f"{bounce_path}: expected distinct zero-based bounce frames in range")
    return positions, [dict(frame=frame) for frame in sorted(raw)]
