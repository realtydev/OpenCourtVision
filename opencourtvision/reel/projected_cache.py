"""Reusable positions for edits of the same projected reel moment."""

import json
import os
import platform
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from shutil import which
from tempfile import NamedTemporaryFile

import cv2
import numpy as np

from ..ball.tracknet3 import resolve_weights
from ..ffmpeg import ffmpeg_bin
from ..stages import StageCache, file_fingerprint

# Bump whenever frame sampling or projected-tracker output semantics change.
VERSION = "projected-reel-v1"


def _version(package):
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def _source_fingerprints():
    package = Path(__file__).resolve().parents[1]
    files = sorted((package / "ball").rglob("*.py"))
    files.extend((package / "reel" / "ball.py", package / "ffmpeg.py"))
    return [file_fingerprint(path, full=True) for path in files if path.is_file()]


class ProjectedTrackCache:
    """Cache only model positions. Player analysis and camera decisions still run for each edit."""

    def __init__(self, directory, source, weights, device, coreml_cache, hwaccel):
        self.cache = StageCache(directory)
        self.source = Path(source)
        self.weights = Path(resolve_weights(weights))
        self.identity = self._identity()
        executable = ffmpeg_bin()
        binary = Path(which(executable) or executable).resolve(strict=True)
        self.inputs = [file_fingerprint(path, full=True) for path in (self.source, self.weights)] + _source_fingerprints()
        self.backend = dict(device=device, coreml=bool(coreml_cache), hwaccel=hwaccel,
                            ffmpeg=(str(binary), binary.stat().st_mtime_ns), platform=platform.platform(),
                            opencv=cv2.__version__, numpy=np.__version__,
                            inference=_version("coremltools") if coreml_cache else _version("torch"))

    def _identity(self):
        return [(s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
                for s in (self.source.stat(), self.weights.stat())]

    def moment_path(self, start, end, fps):
        params = dict(self.backend, start=start, end=end, fps=fps)
        key = self.cache.key("track/ball", inputs=self.inputs, params=params, version=VERSION)
        return Path(self.cache.path("track/ball", key))

    def read(self, path):
        if self._identity() != self.identity:
            return None
        try:
            rows = json.loads(path.read_text())
            positions = np.asarray([[np.nan, np.nan] if row is None else row for row in rows], dtype=float)
            if positions.ndim == 2 and positions.shape[1] == 2 and not np.isinf(positions).any():
                return positions
        except (OSError, ValueError, TypeError, OverflowError):
            pass
        return None

    def write(self, path, positions):
        if self._identity() != self.identity:
            return
        rows = [row.tolist() if np.isfinite(row).all() else None for row in positions]
        staged = None
        try:
            with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
                staged = Path(stream.name)
                json.dump(rows, stream, allow_nan=False)
            os.replace(staged, path)
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)
