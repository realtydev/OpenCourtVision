"""ocv-reel: ball-follow 9:16 reel (1080x1920) from a moments config JSON (work in progress).

Example:
  ocv-reel examples/reel_moments.example.json --work work/reel --out exports/reel.mp4
  ocv-reel examples/reel_moments.example.json --ball-tracker projected --tracknet-weights /path/to/TrackNet_best.pt
"""
import argparse
import json
import os

from ..reel.reel import build


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ocv-reel", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", help="moments config JSON (see examples/reel_moments.example.json)")
    ap.add_argument("--work", default="work/reel", help="scratch dir for crop commands, segments, debug sheet, stats")
    ap.add_argument("--out", help="output mp4 (overrides config 'output')")
    ap.add_argument("--tracknet", default=os.environ.get("OCV_TRACKNET_DIR"),
                    help="legacy TrackNet checkout with model.py + model_best.pt (optional; env OCV_TRACKNET_DIR)")
    ap.add_argument("--ball-tracker", choices=("legacy", "projected"), help="reel tracker (default: legacy)")
    ap.add_argument("--tracknet-weights", help="local TrackNetV3 checkpoint for the projected tracker")
    backend = ap.add_mutually_exclusive_group()
    backend.add_argument("--tracknet-device", help="PyTorch device for the projected tracker")
    backend.add_argument("--tracknet-coreml-cache", help="local model export cache for the optional Core ML backend")
    ap.add_argument("--tracknet-native-runtime", metavar="MANIFEST",
                    help="use a locally built Apple Core ML runtime manifest")
    ap.add_argument("--projected-track-cache", help="reuse local model positions when rebuilding the same source moment")
    ap.add_argument("--offline-switch-recovery", action="store_true", default=None,
                    help="export offline flight repairs without changing projected camera steering")
    ap.add_argument("--crop-trajectory", action="store_true", default=None,
                    help="synchronize analysis and render and write crop_trajectory.json (enabled for projected)")
    A = ap.parse_args(argv)
    with open(A.config) as f:
        cfg = json.load(f)
    for key in ("ball_tracker", "tracknet_weights", "tracknet_device", "tracknet_coreml_cache",
                "projected_track_cache", "offline_switch_recovery", "crop_trajectory"):
        value = getattr(A, key)
        if value is not None:
            cfg[key] = value
    if A.tracknet_native_runtime:
        build(cfg, A.work, A.out, A.tracknet, native_manifest=A.tracknet_native_runtime)
    else:
        build(cfg, A.work, A.out, A.tracknet)


if __name__ == "__main__":
    main()
