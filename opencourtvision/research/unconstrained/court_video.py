"""Decode native presentation samples for opt-in stereo court research."""

import os
import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from fractions import Fraction
from math import ceil, floor, isfinite

import numpy as np

from ...ffmpeg import ffmpeg_bin
from .court_sequence import CourtSample, CourtView

_TIME_BASE = re.compile(r"\[Parsed_showinfo_\d+ @ [^\]]+\] config in time_base: (\d+/\d+),")
_FRAME = re.compile(
    r"\[Parsed_showinfo_\d+ @ [^\]]+\] n:\s*(\d+) pts:\s*(-?\d+) pts_time:[^\n]+? fmt:(\S+) [^\n]+? s:(\d+)x(\d+) "
)


BallDetector = Callable[[tuple[float, ...], np.ndarray], Sequence[tuple[float, float] | None] | np.ndarray]
PlayerDetector = Callable[[tuple[float, ...], np.ndarray], Sequence[np.ndarray | None]]


def _player_boxes(row):
    boxes = np.asarray(row, dtype=float)
    if boxes.shape == (0,):
        return boxes.reshape(0, 4)
    if boxes.ndim != 2 or boxes.shape[1] not in (4, 5):
        raise ValueError("player boxes must have four coordinates and optional confidence")
    xyxy = boxes[:, :4]
    valid = np.isfinite(xyxy).all(axis=1) & (xyxy[:, :2] < xyxy[:, 2:]).all(axis=1)
    return boxes[valid]


def _decode_presentation(path, image_size, window_s, stride, max_samples, pixel_format):
    start, end = map(float, window_s)
    if not (isfinite(start) and isfinite(end) and 0 <= start < end):
        raise ValueError("video window must be finite, increasing and nonnegative")
    if type(stride) is not int or type(max_samples) is not int or min(stride, max_samples) < 1:
        raise ValueError("stride and max_samples must be positive integers")

    # Parse showinfo's integer PTS and filter time base before muxer conversion.
    # Seek to an earlier whole second and allow for trim's tick rounding.
    format_filter = f",format={pixel_format}" if pixel_format else ""
    filters = (
        f"trim=end={ceil(end) + 1},select='gte(t,{start})*lt(t,{end})',"
        f"select='not(mod(n,{stride}))'{format_filter},showinfo=checksum=0"
    )
    seek = ["-ss", str(floor(start))] if start >= 1 else []
    ticks, time_base, pixels = _decode_frames(
        path, image_size, filters, max_samples, pixel_format, seek, normalized_clock=True,
    )
    times = tuple(tick * float(time_base) for tick in ticks)
    if not (start <= times[0] <= times[-1] < end) or any(a >= b for a, b in zip(times, times[1:])):
        raise ValueError("video presentation times must be strictly increasing within the source window")
    return times, pixels


def _decode_frames(path, image_size, filters, max_samples, pixel_format, seek, *, normalized_clock):
    width, height = image_size
    clock = ["-start_at_zero"] if normalized_clock else []
    if not normalized_clock:
        protocols = ["-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,avi,mpegts"]
    else:
        protocols = [] if pixel_format else ["-protocol_whitelist", "file"]
    stream = "0:v:0" if normalized_clock else "0:V:0"
    output = (["-c:v", "rawvideo", "-threads:v", "1", "-f", "rawvideo", "pipe:1"]
              if pixel_format else ["-f", "null", "-"])
    decoded = subprocess.run([
        ffmpeg_bin(), "-nostdin", "-hide_banner", "-loglevel", "info", "-xerror",
        "-copyts", *clock, "-noautorotate", *seek, *protocols, "-i", os.fspath(path),
        "-map", stream,
        "-vf", filters, "-fps_mode", "passthrough", "-frames:v", str(max_samples + 1), *output,
    ], check=True, capture_output=True)
    log = decoded.stderr.decode(errors="replace")
    bases = _TIME_BASE.findall(log)
    records = _FRAME.findall(log)
    if len(bases) != 1 or bases[0].endswith("/0"):
        raise ValueError("video samples must share a single presentation time base")
    count = len(records)
    if count > max_samples:
        raise ValueError("video window exceeds max_samples")
    if not count:
        raise ValueError("video window contains no presentation samples")
    bytes_per_pixel = {"bgr24": 3, "gray": 1, None: 0}[pixel_format]
    if len(decoded.stdout) != count * width * height * bytes_per_pixel or any(
        (int(index), int(w), int(h)) != (i, width, height) or (pixel_format is not None and fmt != pixel_format)
        for i, (index, _, fmt, w, h) in enumerate(records)
    ):
        raise ValueError("decoded video pixels and presentation samples must match the calibrated image size")
    return tuple(int(pts) for _, pts, _, _, _ in records), Fraction(bases[0]), decoded.stdout


def decode_native_context(path, view, window, *, max_samples):
    """Read one validated holdout context as BGR and check absolute integer ticks."""
    start, end = window["context_pts"]
    expected = tuple(pts for _, pts in window["exposures"])
    if len(expected) > max_samples:
        raise ValueError("video window exceeds max_samples")
    width, height = view["image_size"]
    base = Fraction(*view["time_base"])
    origin = view["media_zero_pts"]
    # Seek a full second before the context. Exact trim bounds and showinfo
    # stay on the unshifted stream clock regardless of the seek offset.
    before = floor((start - origin) * base) - 1
    seek = ["-ss", str(before)] if before > 0 else []
    filters = f"trim=start_pts={start}:end_pts={end},format=bgr24,showinfo=checksum=0"
    def decode_exact(input_seek):
        ticks, decoded_base, pixels = _decode_frames(
            path, (width, height), filters, len(expected), "bgr24", input_seek, normalized_clock=False,
        )
        if decoded_base != base or ticks != expected:
            raise ValueError("decoded integer PTS or time base differs from the holdout context")
        return ticks, pixels

    if seek:
        try:
            ticks, pixels = decode_exact(seek)
        except (ValueError, subprocess.CalledProcessError):
            # Some demuxers seek beyond the keyframe needed by the exact trim.
            ticks, pixels = decode_exact([])
    else:
        ticks, pixels = decode_exact([])
    times = tuple(float((tick - origin) * base) for tick in ticks)
    return ticks, times, np.frombuffer(pixels, dtype=np.uint8).reshape(len(ticks), height, width, 3)


def video_presentation_times(path, *, image_size, window_s, max_samples=120):
    """Return native exposure times in a half-open source window without exporting pixels."""
    if len(image_size) != 2 or any(type(value) is not int or value < 2 for value in image_size):
        raise ValueError("image size must contain two integer dimensions")
    times, _ = _decode_presentation(path, image_size, window_s, 1, max_samples, None)
    return times


def court_view_from_video(
    path, *, intrinsics, image_size, window_s, offset_s, motion_size=(160, 90), stride=1,
    max_samples=120, support_layout=None, auto_initialize=False,
    observe: Callable[[float, np.ndarray], CourtSample] | None = None,
    detect_balls: BallDetector | None = None,
    detect_players: PlayerDetector | None = None,
    player_court_margin_m: float | None = None,
):
    """Make one CourtView from an already-undistorted video and one source window.

    The half-open window is on the source media clock, including any video
    delay relative to audio. Keep every stride-th decoded frame inside it.
    Intrinsics describe the coded image orientation. The optional callback
    receives the native presentation time and full-size grayscale frame for
    same-frame cues. Only callback-selected paint and net images are retained
    as observations. With no callbacks the view contains motion proxies alone.
    To initialize from pixels, set auto_initialize, supply the visible support
    layout, and return paint frames at selected initialization exposures.

    Optional detect_balls receives the source timestamps and read-only BGR
    frames in decoded order. Return one ball pixel or None per frame. Invalid
    pixels are withheld. When using it, leave observe's ball_px unset.

    Optional detect_players receives the same source timestamps and BGR
    frames. Return one array of post-NMS xyxy player boxes (optional fifth
    confidence column) in full-size pixels per decoded frame. Return None
    outside the selected active-play window or when inference was skipped.
    Leave observe's player_boxes_px unset when using this callback. Invalid
    box geometry is dropped. Both detectors share the same color decode,
    which buffers three bytes per pixel instead of one. Optionally set
    player_court_margin_m for calibrated player counting during reconstruction.

    max_samples bounds the buffered output. Longer sections require an explicit
    larger limit or a shorter window. Presentation times still need an
    independently justified exposure and synchronization error bound.
    """
    import cv2

    width, height = image_size
    proxy_width, proxy_height = motion_size
    if (
        any(type(value) is not int or value < 2 for value in (*image_size, *motion_size))
        or proxy_width > width or proxy_height > height
    ):
        raise ValueError("image and motion sizes must be integer dimensions with no proxy upscaling")
    color = detect_balls is not None or detect_players is not None
    pixel_format = "bgr24" if color else "gray"
    times, pixels = _decode_presentation(path, image_size, window_s, stride, max_samples, pixel_format)
    count = len(times)

    shape = (count, height, width, 3) if color else (count, height, width)
    frames = np.frombuffer(pixels, dtype=np.uint8).reshape(shape)
    frames.flags.writeable = False
    detections = detect_balls(times, frames) if detect_balls is not None else (None,) * count
    if len(detections) != count:
        raise ValueError("ball detections must contain one row per decoded frame")

    player_rows = detect_players(times, frames) if detect_players is not None else (None,) * count
    if len(player_rows) != count:
        raise ValueError("player detections must contain one row per decoded frame")

    proxies = np.empty((count, proxy_height, proxy_width), dtype=np.float32)
    samples = []
    for i, (t_s, frame, position, boxes) in enumerate(zip(times, frames, detections, player_rows)):
        if color:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        proxies[i] = cv2.resize(frame, motion_size, interpolation=cv2.INTER_AREA)
        if observe is None:
            sample = CourtSample(t_s)
        else:
            # A callback may retain a frame. Give it independent storage so
            # keeping a selected paint/net image doesn't pin the decode buffer.
            sample = observe(t_s, frame if color else frame.copy())
            if not isinstance(sample, CourtSample) or sample.t_s != t_s:
                raise ValueError("observations must use their decoded presentation timestamp")
            if detect_balls is not None and sample.ball_px is not None:
                raise ValueError("leave observe's ball_px unset when using detect_balls")
            if detect_players is not None and sample.player_boxes_px is not None:
                raise ValueError("leave observe's player_boxes_px unset when using detect_players")
        if position is not None:
            xy = np.asarray(position, dtype=float)
            if xy.shape != (2,):
                raise ValueError("each ball detection must contain two pixel coordinates or None")
            if ((xy >= 0) & (xy < (width, height))).all():
                sample = replace(sample, ball_px=(float(xy[0]), float(xy[1])))
        if boxes is not None:
            sample = replace(sample, player_boxes_px=_player_boxes(boxes))
        samples.append(sample)
    return CourtView(tuple(samples), proxies, intrinsics, image_size, offset_s, support_layout,
                     auto_initialize=auto_initialize, player_court_margin_m=player_court_margin_m)
