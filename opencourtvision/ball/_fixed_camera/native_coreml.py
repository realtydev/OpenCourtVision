"""Use an explicitly selected, locally built Apple Core ML runtime."""

import ctypes
import hashlib
import json
import sys
import weakref
from pathlib import Path

import numpy as np

from ... import privacy
from ..tracknet3 import SEQ_LEN, _sha256
from .coreml_tracknet import CoreMLTrackNet

LIBRARY = "libOCVTrackNet.dylib"
SIZES = ((512, 288), (384, 216))


def model_name(size):
    return f"tracknet-{size[0]}x{size[1]}.mlmodelc"


def _tree_hash(directory):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"expected local compiled model directory: {directory}")
    digest = hashlib.sha256()
    for path in sorted(directory.rglob("*")):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"unexpected compiled model entry: {path}")
        if path.is_file():
            digest.update(path.relative_to(directory).as_posix().encode() + b"\0")
            digest.update(bytes.fromhex(_sha256(path)))
    return digest.hexdigest()


def bundle_contents(directory, checkpoint):
    library = directory / LIBRARY
    if library.is_symlink() or not library.is_file():
        raise ValueError(f"expected local native library: {library}")
    return dict(version=1, checkpoint_sha256=checkpoint, library_sha256=_sha256(library),
                models={model_name(size): _tree_hash(directory / model_name(size)) for size in SIZES})


class NativeRuntime:
    def __init__(self, manifest, weights):
        if sys.platform != "darwin":
            raise OSError("the native Core ML runtime requires macOS")
        manifest = Path(manifest)
        content = manifest.read_bytes()
        self.fingerprint = hashlib.sha256(content).hexdigest()
        if manifest.is_symlink() or manifest.name != f"runtime-{self.fingerprint}.json":
            raise ValueError("native runtime manifest does not match its selected SHA-256")
        self.directory = manifest.resolve().parent
        self.checkpoint = _sha256(privacy.require_local(weights, "TrackNetV3 ball tracker"))
        if json.loads(content) != bundle_contents(self.directory, self.checkpoint):
            raise ValueError("native runtime library, compiled model, or checkpoint differs from the manifest")
        lib = ctypes.CDLL(str(self.directory / LIBRARY))
        lib.ocv_tracknet_version.argtypes = []
        lib.ocv_tracknet_version.restype = ctypes.c_int
        if lib.ocv_tracknet_version() != 1:
            raise ValueError("unsupported native TrackNet runtime ABI")
        ptr, integer = ctypes.c_void_p, ctypes.c_ssize_t
        lib.ocv_tracknet_open.argtypes = [ctypes.c_char_p, ctypes.c_char_p, integer, integer]
        lib.ocv_tracknet_open.restype = ptr
        lib.ocv_tracknet_predict.argtypes = [ptr, ptr, integer, ptr, integer]
        lib.ocv_tracknet_predict.restype = ctypes.c_int
        lib.ocv_tracknet_close.argtypes = [ptr]
        lib.ocv_tracknet_close.restype = None
        self.library = lib


class NativeCoreMLTrackNet(CoreMLTrackNet):
    """Reuse Core ML window packing, padding, background and heatmap decoding."""

    def __init__(self, runtime, input_size):
        self.input_size = input_size
        self.bg = None
        self.windows_run = 0
        self._library = runtime.library
        model = runtime.directory / model_name(input_size)
        self._handle = self._library.ocv_tracknet_open(bytes(model), runtime.checkpoint.encode(), *input_size)
        if not self._handle:
            raise ValueError(f"Core ML could not load or validate the compiled model: {model}")
        self._close = weakref.finalize(self, self._library.ocv_tracknet_close, self._handle)

    def _forward_batch(self, batch):
        w, h = self.input_size
        images = np.ascontiguousarray(batch, dtype=np.float16)
        if images.shape != (1, 3 * (SEQ_LEN + 1), h, w):
            raise ValueError("unexpected native TrackNet input shape")
        heatmaps = np.empty((SEQ_LEN, h, w), np.float16)
        status = self._library.ocv_tracknet_predict(
            self._handle, images.ctypes.data, images.size, heatmaps.ctypes.data, heatmaps.size,
        )
        if status:
            raise RuntimeError(f"native Core ML prediction failed (status {status})")
        return heatmaps.astype(np.float32)
