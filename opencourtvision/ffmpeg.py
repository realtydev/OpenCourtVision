"""Locating ffmpeg/ffprobe/fonts and small ffprobe helpers.

Binary lookup order: $OCV_FFMPEG / $OCV_FFPROBE, then ~/bin/<name> (where a static build is
usually dropped), then PATH. For ffmpeg, a candidate only counts when it can run the pipeline:
new enough for the `-fps_mode` calls (ffmpeg 5+) and providing the filters it needs (see
REQUIRED_FILTERS). A candidate that fails either check falls through to the next one instead
of failing at the first overlay or decode pass.
"""
import os
import re
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path, PurePath

# Capability probes must use the real subprocess: tests monkeypatch subprocess.run with
# fakes that assert on the command shape, and a probe is not a pipeline command.
_run = subprocess.run

FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",  # macOS
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # Debian/Ubuntu
)

# The pipeline's `-fps_mode` calls need ffmpeg 5+; drawtext burns the overlays, loudnorm
# levels the audio, minterpolate smooths slow motion, sendcmd drives the broadcast camera.
# Not every binary provides all of it: the Ubuntu 22.04 system ffmpeg is 4.4 (no `-fps_mode`),
# and the johnvansickle 7.0.2 static build omits drawtext. The ffmpeg lookup skips a
# candidate that fails either check.
MIN_FFMPEG_MAJOR = 5
REQUIRED_FILTERS = ("drawtext", "loudnorm", "minterpolate", "sendcmd")
_VERSION_RE = re.compile(r"^ffmpeg version (?:N-|n?(\d+)\.)", re.MULTILINE)


def zero_based_fps_filter(fps):
    """Sample the video on a constant frame grid starting at time zero."""
    return f"fps={fps}:start_time=0"


@lru_cache(maxsize=None)
def _ffmpeg_major(binary):
    """Major version of `binary` (999 for a git snapshot), or None when undetermined.

    Version lines look like `ffmpeg version 7.0.2-static ...` (release), `ffmpeg version
    n8.1.3-1004-g...-20261129` (a BtbN versioned build) or `ffmpeg version N-129398-g...`
    (a git snapshot, newer than any release)."""
    try:
        result = _run([binary, "-hide_banner", "-version"],
                      capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = _VERSION_RE.search(result.stdout)
    if not match:
        return None
    return 999 if match.group(1) is None else int(match.group(1))


@lru_cache(maxsize=None)
def _has_required_filters(binary):
    """True when `binary -filters` lists every filter in REQUIRED_FILTERS."""
    try:
        result = _run([binary, "-hide_banner", "-filters"],
                      capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and all(f" {name} " in result.stdout for name in REQUIRED_FILTERS)


@lru_cache(maxsize=None)
def _ffmpeg_usable(binary):
    """True when `binary` can run the pipeline: ffmpeg 5+ with the required filters."""
    major = _ffmpeg_major(binary)
    return major is not None and major >= MIN_FFMPEG_MAJOR and _has_required_filters(binary)


def _find(name, env):
    v = os.environ.get(env)
    if v:
        return v
    local = os.path.expanduser(f"~/bin/{name}")
    if os.path.exists(local):
        return local
    return shutil.which(name) or name


def ffmpeg_bin():
    """First usable ffmpeg: $OCV_FFMPEG wins outright; otherwise the first candidate in
    lookup order that is usable, falling back to the first candidate at all when none of
    them is (so the failure still surfaces from ffmpeg itself)."""
    explicit = os.environ.get("OCV_FFMPEG")
    if explicit:
        return explicit
    candidates = []
    local = os.path.expanduser("~/bin/ffmpeg")
    if os.path.exists(local):
        candidates.append(local)
    on_path = shutil.which("ffmpeg")
    if on_path and on_path not in candidates:
        candidates.append(on_path)
    for candidate in candidates:
        if _ffmpeg_usable(candidate):
            return candidate
    return candidates[0] if candidates else "ffmpeg"


def ffmpeg_prefix(niceness: int) -> list[str]:
    """Run FFmpeg with Unix niceness, or directly on Windows."""
    executable = ffmpeg_bin()
    if sys.platform == "win32":
        return [executable]
    return ["nice", "-n", str(niceness), executable]


def ffprobe_bin():
    return _find("ffprobe", "OCV_FFPROBE")


def is_macos():
    return sys.platform == "darwin"


def default_font():
    """Font for drawtext: $OCV_FONT, else a known system bold font, else None (fontconfig default)."""
    v = os.environ.get("OCV_FONT")
    if v:
        return v
    return next((f for f in FONT_CANDIDATES if os.path.exists(f)), None)


def filter_path(path):
    """Escape a file path used as a filter option inside an FFmpeg graph."""
    path = (path if isinstance(path, PurePath) else Path(path)).as_posix()
    # The option-value parser sees the result of the outer filtergraph parser.
    value = "".join("\\" + char if char in "\\': \t\r\n" else char for char in path)
    return "".join("\\" + char if char in "\\'[],; \t\r\n" else char for char in value)


def fontfile_opt(font):
    return f"fontfile={filter_path(font)}:" if font else ""


def require_distinct_media_paths(source, output):
    """Reject direct paths, symlinks and hard links to the input."""
    source, output = Path(source), Path(output)
    same = source.resolve() == output.resolve()
    if not same:
        try:
            same = source.samefile(output)
        except FileNotFoundError:
            pass
    if same:
        raise ValueError("media output must differ from its source")


def duration(path):
    out = subprocess.run([ffprobe_bin(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout
    return float(out)


def video_codec(path):
    out = subprocess.run([ffprobe_bin(), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout
    return out.strip()


def keyframes(path, cache=None):
    """Keyframe (packet) timestamps of the first video stream; cached to `cache` if given."""
    if cache and os.path.exists(cache):
        return [float(v) for v in open(cache) if v.strip()]
    out = subprocess.run([ffprobe_bin(), "-v", "error", "-select_streams", "v", "-show_entries", "packet=pts_time,flags",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout
    kf = [line.split(",")[0] for line in out.splitlines() if ",K" in line]
    if cache:
        open(cache, "w").write("\n".join(kf))
    return [float(v) for v in kf if v.strip()]
