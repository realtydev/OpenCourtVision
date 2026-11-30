"""The storage backend contract: byte blobs under relative keys ("matches/<id>/result.json").

Every backend behaves the same way so callers never branch on where bytes live:
  * put_bytes overwrites; get_bytes raises FileNotFoundError for a missing key;
  * list_keys returns sorted keys under a prefix ("" lists everything);
  * delete of a missing key is a no-op.
Keys are relative, forward-slash paths; absolute paths and ".." are rejected everywhere.
"""
from __future__ import annotations

import abc


class StorageError(RuntimeError):
    """A backend could not be built or reached (missing optional dependency, no credentials...)."""


def validate_key(key):
    if not isinstance(key, str) or not key or key.startswith(("/", "\\")) or "\\" in key:
        raise ValueError(f"bad storage key {key!r}: keys are relative forward-slash paths")
    parts = key.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"bad storage key {key!r}: no empty, '.' or '..' segments")
    return key


class StorageBackend(abc.ABC):
    """Bytes in, bytes out, under relative keys. Implementations: LocalStorage, S3Storage."""

    name = "abstract"

    @abc.abstractmethod
    def put_bytes(self, key, data: bytes):
        """Store `data` under `key`, overwriting any existing blob."""

    @abc.abstractmethod
    def get_bytes(self, key) -> bytes:
        """Return the blob under `key`; FileNotFoundError when absent."""

    @abc.abstractmethod
    def exists(self, key) -> bool:
        """True when a blob lives under `key`."""

    @abc.abstractmethod
    def delete(self, key):
        """Remove the blob under `key`; missing keys are a no-op."""

    @abc.abstractmethod
    def list_keys(self, prefix=""):
        """Sorted list of keys starting with `prefix`."""

    # -- conveniences shared by every backend ---------------------------------

    def put_text(self, key, text: str):
        self.put_bytes(key, text.encode("utf-8"))

    def get_text(self, key) -> str:
        return self.get_bytes(key).decode("utf-8")
