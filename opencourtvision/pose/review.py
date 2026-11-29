"""Export audio-aligned stroke review clips for local human annotation."""

import csv
import json
import shutil
import subprocess
from contextlib import ExitStack
from math import isfinite
from pathlib import Path

from ..detection.strokes import contact_rows
from ..ffmpeg import ffmpeg_bin, ffprobe_bin


def _source_clock(video):
    metadata = json.loads(subprocess.check_output([
        ffprobe_bin(), "-v", "error", "-select_streams", "v:0", "-read_intervals", "%+#1",
        "-show_entries", "packet=pts_time:format=start_time,duration", "-of", "json", video,
    ], text=True))
    try:
        first_video = float(metadata["packets"][0]["pts_time"]) - float(metadata["format"]["start_time"])
        end = float(metadata["format"]["duration"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError("stroke review needs a video timestamp and media duration") from exc
    if not (isfinite(first_video) and isfinite(end) and end > 0):
        raise ValueError("stroke review needs a finite video timestamp and positive media duration")
    return first_video, end


def export_review(video, contacts, output, *, before, after):
    """Write one clip per contact and a blank time/label CSV in a new directory."""
    if not isinstance(contacts, list) or not contacts:
        raise ValueError("contacts JSON must be a nonempty array of contact records")
    rows = contact_rows(contacts)
    if not all(isfinite(x) and x > 0 for x in (before, after)):
        raise ValueError("clip context must be finite and positive")
    video = Path(video).resolve()
    if not video.is_file():
        raise ValueError("stroke review needs a local video file")
    first_video, end = _source_clock(str(video))
    if rows[-1][0] >= end:
        raise ValueError("all contacts must precede the end of the source video")

    binary = ffmpeg_bin()
    output.mkdir()
    with ExitStack() as cleanup:
        cleanup.callback(shutil.rmtree, output)
        with (output / "labels.csv").open("w", encoding="utf-8", newline="") as handle:
            sheet = csv.writer(handle)
            sheet.writerow(("time", "label", "clip", "contact_in_clip"))
            for i, (time, _, _) in enumerate(rows, 1):
                start = max(0.0, time - before)
                length = min(end, time + after) - start
                clip = f"hit-{i:04d}.mp4"
                # Keep audio before the first video packet, even on a delayed video track.
                seek = start - 2.0
                if seek <= max(0.0, first_video):
                    seek = 0.0
                input_seek = ["-ss", f"{seek:.6f}"] if seek else []
                subprocess.run([
                    binary, "-nostdin", "-v", "error", "-n", "-abort_on", "empty_output_stream",
                    *input_seek, "-i", str(video), "-ss", f"{start - seek:.6f}", "-t", f"{length:.6f}",
                    "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1",
                    # Keep source video timestamps. FFmpeg 7.0 picks CFR for MP4 by default,
                    # which back-fills a delayed first frame to the clip start.
                    "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-fps_mode", "vfr",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-movflags", "+faststart", str(output / clip),
                ], check=True)
                sheet.writerow((time, "", clip, f"{time - start:.6f}"))
        cleanup.pop_all()
    return len(rows)
