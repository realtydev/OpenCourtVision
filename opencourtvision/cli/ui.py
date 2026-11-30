"""`ocv ui`: serve the local OCV web UI (phase 1).

Starts a local-first HTTP server on 127.0.0.1, opens it in the browser,
and serves until Ctrl-C. Import a match video, auto-run the existing
pipeline, review points on the score timeline, correct them, and save
labels in the repo's existing formats. No accounts, no telemetry. Match
data stays on this device unless you opt into a cloud storage backend
(--storage / the data dir's settings.json, issue #271); credentials for
it live in the device keychain, never in config. With --lan the server
also answers on the local network so a phone can open the installable
PWA (issue #270); the UI has no sign-in, so that stays opt-in.
"""
import argparse
import json
import os

from ..ui.server import serve


def add_arguments(ap):
    ap.add_argument("--port", type=int, default=8766, help="local port (0 = pick one)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="bind address (default 127.0.0.1; a network address requires --lan)")
    ap.add_argument("--lan", action="store_true",
                    help="allow devices on the same network (e.g. a phone) to open the UI: "
                         "binds 0.0.0.0 unless --host names an address. Off by default — "
                         "the UI has no sign-in, so anyone on the network can use it")
    ap.add_argument("--data", default=None,
                    help="data dir (default: $OCV_DATA or ./.ocv-ui-data)")
    ap.add_argument("--allow-root", action="append", default=[],
                    help="extra root under which path-registered videos may live (repeatable)")
    ap.add_argument("--engine", choices=["real", "stub", "auto"], default="real",
                    help="pipeline engine (stub = synthetic demo, no video processing)")
    ap.add_argument("--storage", default=None,
                    help="storage backend config as a JSON object, e.g. "
                         '\'{"backend": "s3", "bucket": "ocv", "endpoint_url": "https://..."}\' '
                         "(default: $OCV_STORAGE, else the \"storage\" entry of "
                         "<data>/settings.json, else local storage under the data dir; "
                         "credentials live in the device keychain, never in this config)")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ocv ui", description=__doc__)
    add_arguments(ap)
    a = ap.parse_args(argv)
    host = a.host
    if a.lan:
        if host == "127.0.0.1":
            host = "0.0.0.0"
    elif host != "127.0.0.1":
        ap.error("--host must be 127.0.0.1 (local-only; pass --lan to opt into network access)")
    storage_config = None
    if a.storage is not None:
        try:
            storage_config = json.loads(a.storage)
        except ValueError:
            ap.error("--storage must be a JSON object")
        if not isinstance(storage_config, dict):
            ap.error("--storage must be a JSON object")
    data_dir = a.data or os.environ.get("OCV_DATA") or os.path.join(os.getcwd(), ".ocv-ui-data")
    serve(host=host, port=a.port, data_dir=data_dir, allow_roots=a.allow_root,
          engine=a.engine, no_open=a.no_open, storage_config=storage_config,
          allow_lan=a.lan)


if __name__ == "__main__":
    main()
