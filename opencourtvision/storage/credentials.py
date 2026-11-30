"""Credential stores: where cloud-backend secrets live on the device (issue #198: keychain only).

A credential entry is a small dict of fields (for S3: access_key_id, secret_access_key, optional
session_token) stored under a name the user chose ("s3", "b2", ...). Backends ask a store for the
entry when they build their client; the values are never written to config files, never logged,
and never sent anywhere except the user's own storage endpoint.

KeyringCredentialStore is the real one: it uses the OS keychain (macOS Keychain, Windows
Credential Locker, Linux Secret Service) through the `keyring` package (the `cloud` extra).
EnvCredentialStore and MemoryCredentialStore exist for tests, CI and headless runs.
"""
from __future__ import annotations

import json
import os

from .base import StorageError

SERVICE = "opencourtvision"


class CredentialStore:
    """get/set/delete a named credential entry (a dict of string fields)."""

    def get(self, name):
        raise NotImplementedError

    def set(self, name, fields):
        raise NotImplementedError

    def delete(self, name):
        raise NotImplementedError


class MemoryCredentialStore(CredentialStore):
    """In-process only; for tests and one-shot CLI runs."""

    def __init__(self):
        self._entries = {}

    def get(self, name):
        entry = self._entries.get(name)
        return dict(entry) if entry is not None else None

    def set(self, name, fields):
        self._entries[name] = dict(fields)

    def delete(self, name):
        self._entries.pop(name, None)


class EnvCredentialStore(CredentialStore):
    """Entries from environment variables: OCV_CRED_<NAME>_<FIELD>, upper-cased
    (e.g. OCV_CRED_S3_ACCESS_KEY_ID). Read-only: set/delete raise."""

    def __init__(self, environ=None):
        self._env = os.environ if environ is None else environ

    def _prefix(self, name):
        return f"OCV_CRED_{name.upper()}_"

    def get(self, name):
        prefix = self._prefix(name)
        entry = {k[len(prefix):].lower(): v for k, v in self._env.items() if k.startswith(prefix)}
        return entry or None

    def set(self, name, fields):
        raise StorageError("environment credential store is read-only")

    def delete(self, name):
        raise StorageError("environment credential store is read-only")


class KeyringCredentialStore(CredentialStore):
    """The OS keychain, via the `keyring` package. Entries are JSON-encoded into one keychain
    item per name under the `opencourtvision` service."""

    def __init__(self, keyring_module=None):
        if keyring_module is None:
            try:
                import keyring as keyring_module
            except ImportError:
                raise StorageError(
                    "the keychain credential store needs the `keyring` package: "
                    "install the cloud extra (pip install 'opencourtvision[cloud]')") from None
        self._keyring = keyring_module

    def get(self, name):
        raw = self._keyring.get_password(SERVICE, name)
        return json.loads(raw) if raw else None

    def set(self, name, fields):
        self._keyring.set_password(SERVICE, name, json.dumps(dict(fields)))

    def delete(self, name):
        try:
            self._keyring.delete_password(SERVICE, name)
        except Exception:
            pass            # already gone (keyring raises its own PasswordDeleteError)
