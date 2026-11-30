"""Run the native ball tracker and holdout scorer on local, calibrated footage."""

import argparse
import hashlib
import json
import subprocess
from math import isfinite
from pathlib import Path

from benchmarks.eval_amateur_holdout import ANNOTATION_SCHEMA, _index, score_holdout
from benchmarks.export_amateur_holdout_predictions import TRACKS_SCHEMA, export_predictions
from opencourtvision.ball.physics3d import Camera, Config
from opencourtvision.labels.amateur_holdout import SPLITS
from opencourtvision.labels.export_amateur_holdout import export_annotations
from opencourtvision.labels.index_amateur_holdout import probe_holdout_clock
from opencourtvision.research.unconstrained.court_ball import _native_far_roi, track_native
from opencourtvision.research.unconstrained.court_video import decode_native_context


def _asset_identity(path):
    status = path.stat()
    return status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns, status.st_ctime_ns


def _open_asset(asset, view):
    if not isinstance(asset, dict) or asset.keys() != {"video", "camera", "fps"}:
        raise ValueError("asset needs video, camera, and fps")
    path = Path(asset["video"]).resolve()
    if not path.is_file():
        raise ValueError("video must be a local file")
    identity = _asset_identity(path)
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != view["source"]["sha256"] or _asset_identity(path) != identity:
        raise ValueError("local video checksum differs from the holdout asset or file changed")
    try:
        actual_clock = probe_holdout_clock(path)
    except subprocess.CalledProcessError as exc:
        raise ValueError("FFprobe could not read the local video clock") from exc
    if actual_clock != (view["image_size"], view["time_base"], view["media_zero_pts"]):
        raise ValueError("local video clock differs from the holdout asset")
    camera = Camera(**asset["camera"])
    if camera.image_size != tuple(view["image_size"]):
        raise ValueError("calibration image size differs from the holdout view")
    fps = asset["fps"]
    if type(fps) not in (int, float) or not isfinite(fps) or fps <= 0:
        raise ValueError("asset fps must be finite and positive")
    return path, identity, camera, Config(fps=fps)


def run_holdout(manifest, decoded_index, annotations, assets, tracker, *, split="test", include_secondary=False,
                far_pass=False, max_samples=240):
    """Decode the selected windows, run the tracker, and return aggregate and scoped scores."""
    if decoded_index is None:
        raise ValueError("runner requires a decoded frame index")
    expected_annotations = export_annotations(manifest, (), decoded_index=decoded_index)
    if split not in SPLITS:
        raise ValueError("unknown holdout split")
    if type(max_samples) is not int or max_samples < 1:
        raise ValueError("max_samples must be a positive integer")
    if (not isinstance(annotations, dict) or annotations.get("schema") != ANNOTATION_SCHEMA
            or annotations.get("dataset_revision") != manifest["dataset_revision"]):
        raise ValueError("expected a holdout annotation export for the same dataset revision")
    references = _index(annotations, ANNOTATION_SCHEMA)
    for expected in expected_annotations["windows"]:
        if expected["split"] != split or not (include_secondary or expected["primary"]):
            continue
        window_id = expected["window_id"]
        reference = references.get(window_id, {})
        if any(reference.get(key) != value for key, value in expected.items() if key != "ball"):
            raise ValueError(f"window {window_id}: annotation export differs from the manifest")
    options = {"split": split, "include_secondary": include_secondary}
    tracks = {"schema": TRACKS_SCHEMA, "dataset_revision": manifest["dataset_revision"], "windows": []}
    selected = [view for match in manifest["matches"] if match["split"] == split
                for view in match["views"] if include_secondary or view["primary"]]
    if not selected:
        raise ValueError("no views in the selected split and scope")

    for view in selected:
        view_id = view["view_id"]
        try:
            path, identity, camera, config = _open_asset(assets.get(view_id), view)
            if far_pass and _native_far_roi(camera) is None:
                raise ValueError("calibrated view has no usable far-court crop")
            for window in view["windows"]:
                try:
                    ticks, times, frames = decode_native_context(path, view, window, max_samples=max_samples)
                    result = track_native(tracker, frames, times, camera, config, far_pass=far_pass, include_raw=True)
                    del frames
                except (ValueError, subprocess.CalledProcessError) as exc:
                    raise ValueError(f"window {window['window_id']}: {exc}") from exc
                tracks["windows"].append({
                    **result, "window_id": window["window_id"], "pts": list(ticks),
                    "sha256": view["source"]["sha256"], "time_base": view["time_base"],
                    "media_zero_pts": view["media_zero_pts"],
                })
            if _asset_identity(path) != identity:
                raise ValueError("local video changed during evaluation")
        except (OSError, TypeError, ValueError) as exc:
            raise ValueError(f"view {view_id}: {exc}") from exc

    predictions = export_predictions(manifest, decoded_index, tracks, **options)
    return score_holdout(annotations, predictions, **options)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("annotations", type=Path, help="reviewed holdout JSON exported by #220")
    parser.add_argument("--decoded-index", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True, help="local video and calibration JSON keyed by view ID")
    parser.add_argument("--weights", type=Path, required=True, help="local HeatNet checkpoint")
    parser.add_argument("--device")
    parser.add_argument("--split", choices=SPLITS, default="test")
    parser.add_argument("--include-secondary", action="store_true")
    parser.add_argument("--far-pass", action="store_true")
    parser.add_argument("--max-samples", type=int, default=240)
    args = parser.parse_args(argv)
    try:
        manifest, annotations, decoded, assets = (
            json.loads(path.read_text(encoding="utf-8"))
            for path in (args.manifest, args.annotations, args.decoded_index, args.assets)
        )
        if not isinstance(assets, dict):
            raise ValueError("assets must be keyed by view ID")
        from opencourtvision.ball.own.heatnet import HeatNetTracker

        tracker = HeatNetTracker(args.weights, device=args.device)
        report = run_holdout(manifest, decoded, annotations, assets, tracker, split=args.split,
                             include_secondary=args.include_secondary, far_pass=args.far_pass, max_samples=args.max_samples)
    except (OSError, ImportError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
