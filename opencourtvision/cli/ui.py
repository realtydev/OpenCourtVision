"""`ocv ui`: serve the local OCV web UI (phase 1).

Starts a local-only HTTP server on 127.0.0.1, opens it in the browser,
and serves until Ctrl-C. Import a match video, auto-run the existing
pipeline, review points on the score timeline, correct them, and save
labels in the repo's existing formats. No accounts, no upload anywhere,
no telemetry.
"""
import argparse
import os

from ..ui.server import serve


def add_arguments(ap):
    ap.add_argument("--port", type=int, default=8766, help="local port (0 = pick one)")
    ap.add_argument("--host", default="127.0.0.1", help="must stay 127.0.0.1 (local-only)")
    ap.add_argument("--data", default=None,
                    help="data dir (default: $OCV_DATA or ./.ocv-ui-data)")
    ap.add_argument("--allow-root", action="append", default=[],
                    help="extra root under which path-registered videos may live (repeatable)")
    ap.add_argument("--engine", choices=["real", "stub", "auto"], default="real",
                    help="pipeline engine (stub = synthetic demo, no video processing)")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ocv ui", description=__doc__)
    add_arguments(ap)
    a = ap.parse_args(argv)
    if a.host != "127.0.0.1":
        ap.error("--host must be 127.0.0.1 (local-only)")
    data_dir = a.data or os.environ.get("OCV_DATA") or os.path.join(os.getcwd(), ".ocv-ui-data")
    serve(host=a.host, port=a.port, data_dir=data_dir, allow_roots=a.allow_root,
          engine=a.engine, no_open=a.no_open)


if __name__ == "__main__":
    main()
