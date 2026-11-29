"""Prepare timestamp rows for the native far-court ball benchmark."""

import argparse
import json
from fractions import Fraction
from pathlib import Path
from subprocess import CalledProcessError

from opencourtvision.ball import physics3d
from opencourtvision.research.unconstrained.court_ball import _native_far_roi, _validate_native_cadence
from opencourtvision.research.unconstrained.court_video import video_presentation_times


def build_template(video, camera_data, *, fps, window_s, max_samples=120):
    camera = physics3d.Camera(**camera_data)
    if _native_far_roi(camera) is None:
        raise ValueError("calibrated view has no usable far-court crop")
    times = video_presentation_times(video, image_size=camera.image_size, window_s=window_s, max_samples=max_samples)
    _validate_native_cadence(times, fps, len(times))
    return {
        "camera": camera_data,
        "fps": fps,
        "window_s": window_s,
        "frames": [
            {"t_s": time, "side": "unknown", "xy_px": None, "visibility_reason": "unreviewed"} for time in times
        ],
        "far_bounces_s": None,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, help="local fixed-camera undistorted source video")
    parser.add_argument("camera", type=Path, help="JSON with K, R, t and image_size")
    parser.add_argument("--fps", required=True, help="source frame rate, such as 30000/1001")
    parser.add_argument("--start", type=float, required=True, help="inclusive source time in seconds")
    parser.add_argument("--end", type=float, required=True, help="exclusive source time in seconds")
    parser.add_argument("--max-samples", type=int, default=120)
    args = parser.parse_args(argv)
    if not args.video.is_file():
        parser.error("video must be a local file")
    try:
        fps = float(Fraction(args.fps))
    except (ValueError, OverflowError, ZeroDivisionError):
        parser.error("--fps must be a frame rate such as 30 or 30000/1001")
    try:
        camera_data = json.loads(args.camera.read_text(encoding="utf-8"))
        template = build_template(
            args.video, camera_data, fps=fps, window_s=(args.start, args.end), max_samples=args.max_samples,
        )
        output = json.dumps(template, indent=2, allow_nan=False)
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    except CalledProcessError:
        parser.error("FFmpeg could not decode the requested source window")
    print(output)


if __name__ == "__main__":
    main()
