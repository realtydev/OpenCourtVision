#!/usr/bin/env python3
"""Evaluate racket detection on reviewed windows of a local padel recording."""
import argparse
import json
import math
import subprocess
import sys
from bisect import bisect_left
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.run_eval import HIT_TOLERANCE_S, pair_hits  # noqa: E402
from opencourtvision.detection.audio import FRAME_RATE, detect_hits, loudness  # noqa: E402
from opencourtvision.detection.padel_audio import detect_padel_hits  # noqa: E402
from opencourtvision.ffmpeg import ffmpeg_bin, ffprobe_bin  # noqa: E402

SCHEMA = "ocv.padel_audio_labels.v1"
KINDS = frozenset({"racket", "glass", "wall", "other", "uncertain"})
SAMPLE_RATE = 16000


def _seconds(value):
    return type(value) in (float, int) and 0 <= value < math.inf


def load_reviewed_windows(path):
    """Load nonoverlapping, explicitly reviewed windows on the recording clock."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or set(document) != {"schema", "windows"} or document["schema"] != SCHEMA:
        raise ValueError(f"expected {SCHEMA} with reviewed windows")
    windows = document["windows"]
    if not isinstance(windows, list) or not windows:
        raise ValueError("at least one reviewed window is required")
    previous_end = 0.0
    for window in windows:
        if not isinstance(window, dict) or set(window) != {"start_s", "end_s", "events"}:
            raise ValueError("each window must contain start_s, end_s and events")
        start, end, events = window["start_s"], window["end_s"], window["events"]
        if not _seconds(start) or not _seconds(end) or not previous_end <= start < end:
            raise ValueError("reviewed windows must be sorted, nonnegative and nonoverlapping")
        if not isinstance(events, list):
            raise ValueError("window events must be a list")
        previous_end = end
        seen = set()
        for event in events:
            if not isinstance(event, dict) or set(event) != {"t_s", "kind"}:
                raise ValueError("each event must contain t_s and kind")
            time, kind = event["t_s"], event["kind"]
            if not _seconds(time) or not start <= time < end or not isinstance(kind, str) or kind not in KINDS:
                raise ValueError("events must have a known kind and lie within their reviewed window")
            if (time, kind) in seen:
                raise ValueError("duplicate event within a reviewed window")
            seen.add((time, kind))
    return windows


def _score_window(predictions, events):
    racket_times = [event["t_s"] for event in events if event["kind"] == "racket"]
    matched = {i for i, _ in pair_hits(predictions, racket_times, HIT_TOLERANCE_S)}
    tp = len(matched)
    counts = Counter(tp=tp, fn=len(racket_times) - tp)
    for i, prediction in enumerate(predictions):
        if i in matched:
            continue
        nearby = [(abs(prediction - event["t_s"]), event["kind"]) for event in events
                  if abs(prediction - event["t_s"]) <= HIT_TOLERANCE_S]
        # A duplicate at a known event is still a false positive. Uncertain
        # labels only mask a candidate when it has no known label nearby.
        known = [(error, kind) for error, kind in nearby if kind != "uncertain"]
        if nearby and not known:
            counts["uncertain_candidates"] += 1
            continue
        counts["fp"] += 1
        closest = min((error for error, _ in known), default=math.inf)
        kinds = {kind for error, kind in known if error == closest}
        if len(kinds) == 1:
            counts[f"{next(iter(kinds))}_fp"] += 1
        else:
            counts["unattributed_fp"] += 1
    return counts


def evaluate(predictions, windows, duration_s):
    """Grade candidates in fully reviewed [start, end) intervals only."""
    predictions = sorted(float(prediction) for prediction in predictions)
    counts = Counter()
    left = 0
    for window in windows:
        start, end = window["start_s"], window["end_s"]
        if end > duration_s:
            raise ValueError("reviewed window exceeds audio duration")
        first = bisect_left(predictions, start, lo=left)
        last = bisect_left(predictions, end, lo=first)
        counts.update(_score_window(predictions[first:last], window["events"]))
        counts["context_candidates_excluded"] += first - left
        left = last
    counts["context_candidates_excluded"] += len(predictions) - left
    reviewed = sum(window["end_s"] - window["start_s"] for window in windows)
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    return {
        "tolerance_s": HIT_TOLERANCE_S, "media_s": duration_s, "reviewed_s": reviewed, "reviewed_fraction": reviewed / duration_s,
        "tp": tp, "fp": fp, "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "false_positives": {kind: counts[f"{kind}_fp"] for kind in ("racket", "glass", "wall", "other", "unattributed")},
        "uncertain_candidates": counts["uncertain_candidates"], "context_candidates_excluded": counts["context_candidates_excluded"],
    }


def _decode_ranges(windows, duration_s, min_distance_frames):
    # Keep room for the 3 s median background and peak suppression. Align
    # seeks to the source detector grid so the candidate clock stays stable.
    context = 2.0 + min_distance_frames / FRAME_RATE
    ranges = []
    for window in windows:
        start, end = window["start_s"], window["end_s"]
        clip_start = max(0, math.floor((start - context) * FRAME_RATE) / FRAME_RATE)
        clip_end = min(duration_s, math.ceil((end + context) * FRAME_RATE) / FRAME_RATE)
        if ranges and clip_start <= ranges[-1][1]:
            first, _, _ = ranges[-1]
            ranges[-1] = first, clip_end, end
        else:
            ranges.append((clip_start, clip_end, end))
    return ranges


def _media_extent(media):
    probe = [ffprobe_bin(), "-v", "error", "-select_streams", "v:0", "-of", "json"]
    info = json.loads(subprocess.check_output([
        *probe, "-show_entries", "format=start_time,duration:stream=index", str(media),
    ], text=True))
    packets = []
    if info.get("streams"):
        packets = json.loads(subprocess.check_output([
            *probe, "-read_intervals", "%+#1", "-show_entries", "packet=pts_time", str(media),
        ], text=True)).get("packets", [])
    try:
        container = info["format"]
        duration_s = float(container["duration"])
        video_start = float(packets[0]["pts_time"]) - float(container.get("start_time", 0)) if packets else None
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("reviewed audio needs a finite media timeline") from exc
    if not 0 < duration_s < math.inf or (video_start is not None and not math.isfinite(video_start)):
        raise ValueError("reviewed audio needs a finite media timeline")
    return duration_s, video_start


def analyze_media(media, windows, min_distance_frames, *, rebound_filter=False):
    """Read reviewed regions plus audio context, keeping timestamps on the media clock."""
    duration_s, video_start = _media_extent(media)
    if windows[-1]["end_s"] > duration_s:
        raise ValueError("reviewed window exceeds media duration")
    candidates = []
    decoded_s = 0.0
    for start, end, reviewed_end in _decode_ranges(windows, duration_s, min_distance_frames):
        # A container seek can jump to its first video packet and discard earlier audio.
        seek = ["-ss", str(start)]
        if video_start is not None and start <= video_start:
            input_args = ["-i", str(media), *seek]
        else:
            input_args = [*seek, "-i", str(media)]
        raw = subprocess.run(
            [ffmpeg_bin(), "-nostdin", "-v", "error", *input_args,
             "-map", "0:a:0", "-t", str(end - start), "-ac", "1", "-ar", str(SAMPLE_RATE),
             "-af", "aresample=async=1:first_pts=0", "-f", "s16le", "pipe:1"],
            check=True, capture_output=True,
        ).stdout
        samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
        seconds = len(samples) / SAMPLE_RATE
        if not len(samples) or start + seconds + 1 / SAMPLE_RATE < reviewed_end:
            raise ValueError("decoded audio does not cover the reviewed window")
        decoded_s += seconds
        band, background, _ = loudness(SAMPLE_RATE, samples)
        if rebound_filter:
            detected, _ = detect_padel_hits(SAMPLE_RATE, samples, band, background, min_dist=min_distance_frames)
        else:
            detected, _ = detect_hits(band, background, min_dist=min_distance_frames)
        candidates.extend(detected + start)
    return evaluate(candidates, windows, duration_s) | {
        "decoded_audio_s": decoded_s, "candidate_min_distance_s": min_distance_frames / FRAME_RATE,
        "rebound_filter": rebound_filter,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path, help="local video or audio file")
    parser.add_argument("labels", type=Path, help="human-reviewed window labels")
    parser.add_argument("--min-distance-frames", type=int, default=30, help="minimum separation in 10 ms detector frames")
    parser.add_argument("--rebound-filter", action="store_true", help="evaluate the experimental padel candidate filter")
    args = parser.parse_args(argv)
    try:
        if not args.media.is_file() or args.min_distance_frames < 1:
            raise ValueError("provide a local media file and a positive minimum distance")
        windows = load_reviewed_windows(args.labels)
        result = analyze_media(args.media, windows, args.min_distance_frames, rebound_filter=args.rebound_filter)
    except subprocess.CalledProcessError as exc:
        parser.error(exc.stderr.decode("utf-8", errors="replace").strip() or "could not decode local audio")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
