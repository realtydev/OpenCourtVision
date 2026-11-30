"""App storage configuration (issue #271): how the app picks its storage backend.

The config is a plain dict in exactly the shape make_storage accepts. Resolution
order for `ocv ui` (first hit wins):

  1. an explicit config passed by the caller (the `ocv ui --storage` JSON flag),
  2. the OCV_STORAGE environment variable (a JSON object),
  3. the "storage" entry of <data dir>/settings.json,
  4. nothing configured -> the local backend under the data dir (the default).

Only non-secret settings live in config: backend, bucket, endpoint_url, region,
prefix, and the *name* of the keychain credential entry. Credentials themselves
are never read from config files or the environment here -- cloud backends
resolve them from the device keychain at runtime (credentials.py), and
make_storage rejects any config dict that tries to carry them.

    # <data dir>/settings.json -- self-hosted S3-compatible server (MinIO etc.)
    {"storage": {"backend": "s3", "bucket": "ocv",
                 "endpoint_url": "https://nas.local:9000", "region": "us-east-1",
                 "credentials": "nas"}}
"""
from __future__ import annotations

import json
import os

ENV_VAR = "OCV_STORAGE"
SETTINGS_FILE = "settings.json"


def read_storage_config(data_dir, environ=None):
    """The configured storage dict for a data dir, or None when nothing is configured.

    Raises ValueError on malformed config: a config the user wrote for this
    purpose must fail loudly, never silently fall back to a different backend.
    """
    env = os.environ if environ is None else environ
    raw = env.get(ENV_VAR)
    if raw:
        try:
            config = json.loads(raw)
        except ValueError:
            raise ValueError(f"${ENV_VAR} is not valid JSON") from None
        if not isinstance(config, dict):
            raise ValueError(f"${ENV_VAR} must be a JSON object")
        return config
    path = os.path.join(data_dir, SETTINGS_FILE)
    try:
        with open(path) as f:
            settings = json.load(f)
    except FileNotFoundError:
        return None
    except ValueError:
        raise ValueError(f"{path} is not valid JSON") from None
    if not isinstance(settings, dict):
        raise ValueError(f"{path} must contain a JSON object")
    config = settings.get("storage")
    if config is None:
        return None
    if not isinstance(config, dict):
        raise ValueError(f'"storage" in {path} must be a JSON object')
    return config


def make_storage_for_data_dir(data_dir, config=None, environ=None, credential_store=None):
    """Build the app's storage backend for a data dir, via make_storage.

    No config -> LocalStorage rooted at the data dir itself, so the default
    on-disk layout (<data>/matches/<id>/...) is exactly what the app has always
    used. A configured local backend without an explicit root also roots at the
    data dir. Cloud backends fail closed: missing keychain credentials raise
    StorageError on first use instead of falling back to local.
    """
    from . import make_storage

    if config is None:
        config = read_storage_config(data_dir, environ)
    if config is None:
        return make_storage({"backend": "local", "root": data_dir})
    config = dict(config)
    if config.get("backend", "local") == "local" and "root" not in config:
        config["root"] = data_dir
    return make_storage(config, credential_store=credential_store)


def describe_storage(storage):
    """Non-secret summary of a built backend, for status endpoints: which backend
    it is, and for S3 the bucket / endpoint / region. Never includes credentials."""
    out = {"backend": storage.name}
    if storage.name == "local":
        out["root"] = storage.root
    elif storage.name == "s3":
        out["bucket"] = storage.bucket
        out["endpoint_url"] = storage.endpoint_url
        out["region"] = storage.region
        if storage.prefix:
            out["prefix"] = storage.prefix
    return out
