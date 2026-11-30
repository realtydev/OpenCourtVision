"""Local storage: the default backend. Blobs are files under a root directory on this device.

Writes are atomic (write to a temp file in the same directory, then rename) so a crash mid-write
never leaves a torn blob behind. Nothing here touches the network.
"""
from __future__ import annotations

import os
import tempfile

from .base import StorageBackend, validate_key


def default_root():
    return os.environ.get("OCV_DATA") or os.path.join(os.path.expanduser("~"), ".ocv")


class LocalStorage(StorageBackend):
    name = "local"

    def __init__(self, root=None):
        self.root = os.path.abspath(root or default_root())

    def _path(self, key):
        return os.path.join(self.root, *validate_key(key).split("/"))

    def put_bytes(self, key, data: bytes):
        path = self._path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    def get_bytes(self, key) -> bytes:
        try:
            with open(self._path(key), "rb") as f:
                return f.read()
        except FileNotFoundError:
            raise FileNotFoundError(key) from None

    def exists(self, key) -> bool:
        return os.path.isfile(self._path(key))

    def delete(self, key):
        try:
            os.unlink(self._path(key))
        except FileNotFoundError:
            pass

    def list_keys(self, prefix=""):
        out = []
        for dirpath, _dirs, files in os.walk(self.root):
            for fn in files:
                rel = os.path.relpath(os.path.join(dirpath, fn), self.root).replace(os.sep, "/")
                if rel.startswith(prefix) and not fn.startswith(".tmp-"):
                    out.append(rel)
        return sorted(out)
