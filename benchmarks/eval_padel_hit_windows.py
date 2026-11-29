#!/usr/bin/env python3
"""Compare padel audio candidates on local rallies with published hit windows."""

import argparse
import csv
import heapq
import json
import math
import subprocess
import sys
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opencourtvision.detection.audio import FRAME_RATE, detect_hits, load_audio, loudness  # noqa: E402
from opencourtvision.detection.padel_audio import detect_padel_hits  # noqa: E402


def load_hit_windows(labels, clip_name):
    """Read one clip's hit intervals from the authors' public hits.csv."""
    required = {"filename", "start", "end", "class"}
    windows = []
    with labels.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.DictReader(source)
        if not required.issubset(rows.fieldnames or ()):
            raise ValueError("hit CSV needs filename, start, end and class columns")
        for row in rows:
            if row["filename"] != clip_name or row["class"] != "hit":
                continue
            try:
                start, end = float(row["start"]), float(row["end"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"line {rows.line_num}: hit window needs finite nonnegative seconds") from exc
            if not 0 <= start < end < math.inf:
                raise ValueError(f"line {rows.line_num}: hit window needs finite nonnegative increasing seconds")
            windows.append((start, end))
    if not windows:
        raise ValueError(f"no hit windows for {clip_name}")
    return windows


def evaluate(candidates, windows):
    """Maximize one-to-one matches between onsets and half-open windows."""
    candidates = sorted(candidates)
    windows = sorted(windows)
    active_ends = []
    next_window = covered = 0
    for onset in candidates:
        while next_window < len(windows) and windows[next_window][0] <= onset:
            heapq.heappush(active_ends, windows[next_window][1])
            next_window += 1
        while active_ends and active_ends[0] <= onset:
            heapq.heappop(active_ends)
        if active_ends:
            # Assign the earliest deadline to leave longer windows available
            # to later onsets, including when annotations overlap.
            heapq.heappop(active_ends)
            covered += 1
    return {
        "hit_windows": len(windows),
        "covered_windows": covered,
        "window_coverage": covered / len(windows),
        "median_window_s": median(end - start for start, end in windows),
        "candidates": len(candidates),
        "unmatched_candidates": len(candidates) - covered,
    }


def analyze_clip(media, labels, min_distance_frames):
    """Decode once and reuse identical loudness features for both modes."""
    windows = load_hit_windows(labels, media.name)
    sr, samples = load_audio(str(media), local_only=True, preserve_media_clock=True)
    duration_s = len(samples) / sr
    if max(end for _, end in windows) > duration_s:
        raise ValueError("hit window extends beyond the decoded audio")
    band, background, _ = loudness(sr, samples)
    baseline, _ = detect_hits(band, background, min_dist=min_distance_frames)
    filtered, _ = detect_padel_hits(sr, samples, band, background, min_dist=min_distance_frames)
    return {
        "audio_s": duration_s,
        "candidate_min_distance_s": min_distance_frames / FRAME_RATE,
        "baseline": evaluate(baseline, windows),
        "rebound_filter": evaluate(filtered, windows),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path, help="one local rally from the dataset")
    parser.add_argument("labels", type=Path, help="the dataset's hits.csv")
    parser.add_argument("--min-distance-frames", type=int, default=30, help="minimum separation in 10 ms detector frames")
    args = parser.parse_args(argv)
    try:
        if not args.media.is_file() or args.min_distance_frames < 1:
            raise ValueError("provide a local media file and a positive minimum distance")
        result = analyze_clip(args.media, args.labels, args.min_distance_frames)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
