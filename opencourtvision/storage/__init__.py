"""Storage backends (issue #271, plan in #198): where OCV keeps match data.

Local storage is the default and stays the default: nothing leaves the device unless the user
opts into a cloud backend. Backends are built in the approved #198 order -- S3-compatible
(R2 / B2 / S3) first, then Google Drive / Dropbox, then iCloud; this package ships the local
backend and the S3-compatible one.

Credentials never live in config files, environment dumps or the repo: a cloud backend resolves
them at runtime from the device's keychain (see credentials.py) and they are only ever sent to
the user's own bucket endpoint. Config dicts that try to carry raw credentials are rejected.

    storage = make_storage()                                   # local, under the data dir
    storage = make_storage({"backend": "s3", "bucket": "ocv",
                            "endpoint_url": "https://...r2.cloudflarestorage.com"})
    storage.put_bytes("matches/m1/result.json", b"{}")

The app (`ocv ui`) resolves its backend from config -- the data dir's
settings.json, $OCV_STORAGE, or the --storage flag -- via
storage.config.make_storage_for_data_dir; see config.py for the order.
"""
from .base import StorageBackend, StorageError, validate_key
from .config import describe_storage, make_storage_for_data_dir, read_storage_config
from .credentials import CredentialStore, EnvCredentialStore, KeyringCredentialStore, MemoryCredentialStore
from .local import LocalStorage
from .s3 import S3Storage

__all__ = ["CredentialStore", "EnvCredentialStore", "KeyringCredentialStore", "LocalStorage",
           "MemoryCredentialStore", "S3Storage", "StorageBackend", "StorageError",
           "describe_storage", "make_storage", "make_storage_for_data_dir",
           "read_storage_config", "validate_key"]

_CREDENTIAL_KEYS = ("access_key_id", "secret_access_key", "aws_access_key_id",
                    "aws_secret_access_key", "session_token", "password", "token")


def make_storage(config=None, *, credential_store=None):
    """Build a storage backend from a plain config dict (e.g. parsed settings JSON).

    No config (or {"backend": "local"}) -> LocalStorage under `root` (default: the OCV data
    dir, ~/.ocv). {"backend": "s3", "bucket": ..., "prefix": "", "endpoint_url": ...,
    "region": ..., "credentials": "<name>"} -> S3Storage, opt-in, credentials resolved from
    the device keychain entry <name> (default "s3").
    """
    config = dict(config or {})
    bad = [k for k in _CREDENTIAL_KEYS if k in config]
    if bad:
        raise ValueError(f"credentials must live in the device keychain, not in config: {bad}")
    backend = config.pop("backend", "local")
    if backend == "local":
        return LocalStorage(config.pop("root", None), **config)
    if backend == "s3":
        return S3Storage(credential_store=credential_store, **config)
    raise ValueError(f"unknown storage backend {backend!r} (have: local, s3)")
