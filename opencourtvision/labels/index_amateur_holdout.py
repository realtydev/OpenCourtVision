"""Build a decoded amateur holdout frame index from local video assets."""

import argparse
import hashlib
import json
import subprocess
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryFile

from ..ffmpeg import ffprobe_bin
from .amateur_holdout import INDEX_SCHEMA, _id

# A digest identifies the whole input. Limit probing to self-contained video
# containers so a playlist or concat script cannot stand in for its media.
_FORMATS = "mov,matroska,avi,mpegts"


def _probe(path, *options):
    return [
        ffprobe_bin(), "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", _FORMATS,
        "-select_streams", "V:0", *options, "-i", str(path),
    ]


def probe_holdout_clock(path):
    """Read the selected video size, time base, and container origin in ticks."""
    result = subprocess.run(
        _probe(path, "-show_entries", "stream=width,height,time_base:format=start_time", "-of", "json"),
        check=True, capture_output=True,
    )
    if result.stderr:
        raise ValueError("FFprobe reported an error probing the asset")
    document = json.loads(result.stdout)
    try:
        stream, = document["streams"]
        image_size = [stream["width"], stream["height"]]
        time_base = Fraction(stream["time_base"])
        origin = Fraction(document["format"]["start_time"]) / time_base
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise ValueError("asset needs a video stream with dimensions, time base, and container start time") from exc
    if min(image_size) < 1 or time_base <= 0:
        raise ValueError("asset needs positive dimensions and a positive video time base")
    # Match FFmpeg's av_rescale_q convention: nearest tick, ties away from zero.
    zero = int(abs(origin) + Fraction(1, 2))
    return image_size, [time_base.numerator, time_base.denominator], zero if origin >= 0 else -zero


def _presentation_ticks(lines, image_size, media_zero_pts):
    pts = []
    expected_width, expected_height = map(str, image_size)
    for line in lines:
        if not line.startswith("frame|"):
            continue
        values = dict(field.split("=", 1) for field in line.strip().split("|")[1:] if "=" in field)
        try:
            tick = int(values["pts"])
        except (KeyError, ValueError) as exc:
            raise ValueError("every decoded frame needs an integer PTS") from exc
        if (values.get("width"), values.get("height")) != (expected_width, expected_height):
            raise ValueError("decoded frame dimensions differ from the video stream")
        if tick < media_zero_pts or (pts and tick <= pts[-1]):
            raise ValueError("decoded PTS must be strictly increasing on or after the media origin")
        pts.append(tick)
    if not pts:
        raise ValueError("no video frames decoded")
    return pts


def _decoded_pts(path, image_size, media_zero_pts):
    command = _probe(path, "-show_frames", "-show_entries", "frame=pts,width,height", "-of", "compact")
    # Read rows as they arrive. The diagnostic file keeps stderr from blocking
    # the child and preserves errors that some demuxers report with exit zero.
    with TemporaryFile() as errors, subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=errors, text=True, encoding="utf-8",
    ) as process:
        try:
            pts = _presentation_ticks(process.stdout, image_size, media_zero_pts)
        except ValueError:
            process.kill()
            raise
        status = process.wait()
        errors.seek(0)
        if status or errors.read(1):
            raise ValueError("FFprobe reported an error decoding the asset")
    return pts


def index_view(view_id, path):
    """Read integer PTS in display order and fingerprint the same local asset."""
    _id(view_id, "view_id")
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError("video must be a local file")
    before = path.stat()
    image_size, time_base, media_zero_pts = probe_holdout_clock(path)
    pts = _decoded_pts(path, image_size, media_zero_pts)
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    after = path.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns,
    ):
        raise ValueError("video changed while it was being indexed")
    return {
        "view_id": view_id, "sha256": digest.hexdigest(), "image_size": image_size, "time_base": time_base,
        "media_zero_pts": media_zero_pts, "pts": pts,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--view", action="append", nargs=2, required=True, metavar=("VIEW_ID", "VIDEO"))
    args = parser.parse_args(argv)
    seen = set()
    for view_id, _ in args.view:
        if view_id in seen:
            parser.error(f"duplicate view ID {view_id}")
        seen.add(view_id)
    views = []
    for view_id, path in args.view:
        try:
            views.append(index_view(view_id, path))
        except (OSError, ValueError) as exc:
            parser.error(f"{view_id}: {exc}")
        except subprocess.CalledProcessError:
            parser.error(f"{view_id}: FFprobe could not open the asset")
    print(json.dumps({"schema": INDEX_SCHEMA, "views": views}, separators=(",", ":")))


if __name__ == "__main__":
    main()
