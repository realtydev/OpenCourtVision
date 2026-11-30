"""Local-first HTTP server for `ocv ui` (stdlib only).

Binds 127.0.0.1 only unless the user explicitly opts into same-network
access (allow_lan, issue #270), in which case it binds the requested
network address so a phone on the same network can open the installable
PWA. The UI has no sign-in: loopback stays the default because anyone who
can reach a network bind can use the UI. Serves the single-page UI, registers local videos
(upload or path), runs the existing pipeline as a background job, serves
points / score timeline / labels, and applies one-tap corrections via
opencourtvision.api.engine.reinfer. No accounts, no telemetry, no network
calls besides localhost. Match JSON blobs persist through the configured
storage backend (local by default; an S3-compatible backend is opt-in,
issue #271 -- see opencourtvision.storage.config).
"""
import json
import os
import re
import shutil
import socket
import subprocess
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from ..api import engine as api_engine
from ..api.types import Correction, InvalidCorrection
from ..storage.config import describe_storage, make_storage_for_data_dir
from .ai import AIHook
from .jobs import JobRunner
from .labels import probe_fps, to_event_export
from .store import MAX_UPLOAD_BYTES, MatchStore

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
STATIC_ALLOW = {"app.js": "text/javascript; charset=utf-8",
                "pages.js": "text/javascript; charset=utf-8",
                "pwa.js": "text/javascript; charset=utf-8",
                "sw.js": "text/javascript; charset=utf-8",
                "tokens.css": "text/css; charset=utf-8",
                "ocv-mark.svg": "image/svg+xml",
                "manifest.webmanifest": "application/manifest+json",
                "icon-192.png": "image/png",
                "icon-512.png": "image/png",
                "icon-maskable-512.png": "image/png",
                "apple-touch-icon.png": "image/png"}
CHUNK = 1 << 20
MAX_JSON_BYTES = 10 * 1024 * 1024
MAX_LABELS_BYTES = 50 * 1024 * 1024
SPORTS = ("tennis", "padel", "pickleball")
MODES = ("match", "rallies")
ENGINES = ("real", "stub", "auto")


class _Budget:
    """Byte-budgeted wrapper around rfile so a handler never reads past Content-Length."""

    def __init__(self, rfile, total):
        self.rfile = rfile
        self.left = total

    def read(self, n=-1):
        if self.left <= 0:
            return b""
        if n < 0 or n > self.left:
            n = self.left
        data = self.rfile.read(n)
        self.left -= len(data)
        return data

    def readline(self, limit=8192):
        if self.left <= 0:
            return b""
        line = self.rfile.readline(min(limit, self.left))
        self.left -= len(line)
        return line


def save_multipart_file(rfile, content_length, boundary, dest_path, max_bytes=MAX_UPLOAD_BYTES):
    """Stream the first file part of a multipart/form-data body to dest_path.

    Returns (field_name, filename, content_type, size). Raises ValueError on
    malformed input, missing file part, truncation, or over-limit uploads.
    The body is streamed in chunks; only a small tail is ever held in memory,
    so multi-gigabyte match videos upload without ballooning RAM.
    """
    if content_length <= 0 or content_length > max_bytes:
        raise ValueError("bad size")
    budget = _Budget(rfile, content_length)
    delim = b"--" + boundary
    first = budget.readline()
    if first.strip() != delim:
        raise ValueError("bad multipart preamble")
    headers = {}
    while True:
        line = budget.readline()
        if line in (b"\r\n", b"\n", b""):
            break
        if b":" in line:
            key, value = line.split(b":", 1)
            headers[key.strip().lower().decode()] = value.strip().decode()
    disp = headers.get("content-disposition", "")
    field = (re.search(r'name="([^"]*)"', disp) or [None, ""])[1]
    filename = (re.search(r'filename="([^"]*)"', disp) or [None, ""])[1]
    if not filename:
        raise ValueError("no file in upload")
    ctype = headers.get("content-type", "application/octet-stream")
    needle = b"\r\n" + delim
    keep = len(needle)
    pending = b""
    size = 0
    found = False
    with open(dest_path, "wb") as f:
        while True:
            chunk = budget.read(CHUNK)
            if not chunk:
                break
            data = pending + chunk
            idx = data.find(needle)
            if idx >= 0:
                f.write(data[:idx])
                size += idx
                found = True
                break
            if len(data) > keep:
                f.write(data[:-keep])
                size += len(data) - keep
                pending = data[-keep:]
            else:
                pending = data
            if size > max_bytes:
                raise ValueError("upload too large")
    if not found:
        if os.path.exists(dest_path):
            os.remove(dest_path)
        raise ValueError("truncated upload")
    if size > max_bytes:
        os.remove(dest_path)
        raise ValueError("upload too large")
    return field, filename, ctype, size


def make_handler(store, runner, static_dir, ai_hook):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        # -- helpers ------------------------------------------------------
        def _send(self, code, body, ctype="application/json", headers=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _err(self, code, msg):
            return self._send(code, {"error": msg})

        def _read_json(self, max_bytes=MAX_JSON_BYTES):
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > max_bytes:
                return None, "bad size"
            try:
                obj = json.loads(self.rfile.read(n))
            except Exception as e:  # noqa: BLE001 - malformed JSON is a 400
                return None, f"bad JSON: {e}"
            if not isinstance(obj, dict):
                return None, "expected a JSON object"
            return obj, None

        def _static(self, name, ctype, headers=None):
            path = os.path.join(static_dir, name)
            if not os.path.isfile(path):
                return self._err(404, "not found")
            with open(path, "rb") as f:
                return self._send(200, f.read(), ctype, headers=headers)

        def _load_result(self, match):
            return store.load_result(match["id"])

        def _match(self, match_id):
            match = store.get(match_id)
            if match is None:
                self._err(404, "no such match")
                return None
            return match

        def _video(self, path):
            size = os.path.getsize(path)
            ext = os.path.splitext(path)[1].lower()
            ctype = {".mov": "video/quicktime", ".m4v": "video/mp4"}.get(ext, "video/mp4")
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), size - 1)
                elif m.group(2):
                    start = max(0, size - int(m.group(2)))
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            try:
                with open(path, "rb") as f:
                    f.seek(start)
                    left = end - start + 1
                    while left > 0:
                        b = f.read(min(CHUNK, left))
                        if not b:
                            break
                        self.wfile.write(b)
                        left -= len(b)
            except (BrokenPipeError, ConnectionResetError):
                pass

        # -- GET ------------------------------------------------------------
        def do_GET(self):
            parts = [p for p in urlsplit(self.path).path.split("/") if p]
            if not parts or parts == ["index.html"]:
                return self._static("index.html", "text/html; charset=utf-8")
            if parts == ["manifest.webmanifest"]:
                return self._static("manifest.webmanifest", "application/manifest+json")
            if parts == ["sw.js"]:
                # Root path on purpose: a worker served from /static/ could
                # only control /static/, never the app itself.
                return self._static("sw.js", "text/javascript; charset=utf-8",
                                    headers={"Service-Worker-Allowed": "/"})
            if len(parts) == 2 and parts[0] == "static" and parts[1] in STATIC_ALLOW:
                return self._static(parts[1], STATIC_ALLOW[parts[1]])
            if parts == ["api", "health"]:
                return self._send(200, {"ok": True})
            if parts == ["api", "ai", "status"]:
                return self._send(200, ai_hook.status())
            if parts == ["api", "status"]:
                return self._send(200, {
                    "ok": True,
                    "data_dir": store.data_dir,
                    "engine": runner.default_engine,
                    "matches": len(store.list()),
                    "ai": ai_hook.status(),
                })
            if parts == ["api", "highlights"]:
                return self._send(200, self._agg_highlights())
            if parts == ["api", "trainer-queue"]:
                return self._send(200, self._agg_queue())
            if parts == ["api", "skills"]:
                return self._send(200, self._agg_skills())
            if parts == ["api", "storage"]:
                return self._send(200, describe_storage(store.storage))
            if parts == ["api", "matches"]:
                return self._send(200, [self._summary(m) for m in store.list()])
            if len(parts) >= 3 and parts[0] == "api" and parts[1] == "matches":
                match = self._match(parts[2])
                if match is None:
                    return
                if len(parts) == 3:
                    return self._send(200, self._detail(match))
                if len(parts) == 4 and parts[3] == "points":
                    result = self._load_result(match)
                    if result is None:
                        return self._err(404, "not analyzed yet")
                    return self._send(200, {"points": result.get("points") or []})
                if len(parts) == 4 and parts[3] == "labels":
                    raw = store.read_labels(match["id"], match["video_name"])
                    if raw is None:
                        return self._err(404, "no labels yet")
                    return self._send(200, raw)
                if len(parts) == 5 and parts[3] == "labels" and parts[4] == "export":
                    raw = store.read_labels(match["id"], match["video_name"])
                    if raw is None:
                        return self._err(404, "no labels yet")
                    try:
                        doc = json.loads(raw)
                        export = to_event_export(doc, match["video_name"], probe_fps(match["source"]))
                    except ValueError as e:
                        return self._err(400, f"invalid labels: {e}")
                    body = json.dumps(export, indent=1).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    stem = os.path.splitext(match["video_name"])[0]
                    self.send_header("Content-Disposition", f'attachment; filename="{stem}.events.json"')
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    try:
                        self.wfile.write(body)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    return
                if len(parts) == 4 and parts[3] == "video":
                    if not os.path.isfile(match["source"]):
                        return self._err(404, "video not found")
                    return self._video(match["source"])
            if len(parts) == 3 and parts[0] == "api" and parts[1] == "jobs":
                job = runner.get(parts[2])
                if job is None:
                    return self._err(404, "no such job")
                return self._send(200, job)
            return self._err(404, "not found")

        # -- POST -----------------------------------------------------------
        def do_POST(self):
            parts = [p for p in urlsplit(self.path).path.split("/") if p]
            if parts == ["api", "matches"]:
                return self._create_match()
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "matches" and parts[3] == "analyze":
                match = self._match(parts[2])
                if match is None:
                    return
                obj, err = self._read_json()
                if err:
                    return self._err(400, err)
                opts, err = self._analyze_opts(obj)
                if err:
                    return self._err(400, err)
                try:
                    job = runner.start(match, opts)
                except ValueError as e:
                    return self._err(409, str(e))
                return self._send(202, {"job_id": job["id"], "status": job["status"]})
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "matches" and parts[3] == "labels":
                match = self._match(parts[2])
                if match is None:
                    return
                obj, err = self._read_json(MAX_LABELS_BYTES)
                if err:
                    return self._err(400, err)
                try:
                    saved = store.write_labels(match["id"], match["video_name"], obj)
                except ValueError as e:
                    return self._err(400, f"invalid labels: {e}")
                confirmed = sum(1 for s in saved.get("points", [])
                                if s.get("kind") == "point" and s.get("winner") in ("A", "B"))
                store.update(match["id"], labels_confirmed=confirmed)
                path = store.labels_path(match["id"], match["video_name"])
                return self._send(200, {"ok": True, "path": os.path.basename(path)})
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "matches" and parts[3] == "reinfer":
                match = self._match(parts[2])
                if match is None:
                    return
                obj, err = self._read_json()
                if err:
                    return self._err(400, err)
                corrections = obj.get("corrections")
                if not isinstance(corrections, list):
                    return self._err(400, "corrections must be a list")
                result = self._load_result(match)
                if result is None:
                    return self._err(404, "not analyzed yet")
                try:
                    for c in corrections:
                        Correction.parse(c)
                    updated = api_engine.reinfer(result, corrections)
                except (InvalidCorrection, ValueError) as e:
                    return self._err(400, f"invalid correction: {e}")
                updated_dict = updated.to_dict()
                store.save_result(match["id"], updated_dict)
                return self._send(200, updated_dict)
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "cancel":
                job = runner.cancel(parts[2])
                if job is None:
                    return self._err(404, "no such job")
                return self._send(200, job)
            return self._err(404, "not found")

        # -- page aggregates (Library / Highlights / Trainer / Skills) --------
        def _all_results(self):
            """Yield (match, result dict) for every match with a result.json."""
            for match in store.list():
                result = self._load_result(match)
                if result is not None:
                    yield match, result

        def _agg_highlights(self):
            """Clips + reel plans across matches. Empty lists when nothing exists yet."""
            out = {"matches": [], "total_clips": 0, "total_reel_clips": 0}
            for match, result in self._all_results():
                clips = result.get("clips") or []
                reel = result.get("reel_plan")
                reel_clips = 0
                if isinstance(reel, dict) and isinstance(reel.get("clips"), list):
                    reel_clips = len(reel["clips"])
                out["matches"].append({
                    "match_id": match["id"],
                    "name": match.get("name") or match["id"],
                    "clips": clips,
                    "reel_plan": reel,
                    "reel_clips": reel_clips,
                })
                out["total_clips"] += len(clips)
                out["total_reel_clips"] += reel_clips
            return out

        def _agg_queue(self):
            """Uncertain-call fix queue across matches (web-beta queue-card, ported)."""
            items = []
            for match, result in self._all_results():
                for item in result.get("uncertain_queue") or []:
                    entry = dict(item) if isinstance(item, dict) else {"value": item}
                    entry["match_id"] = match["id"]
                    entry["match_name"] = match.get("name") or match["id"]
                    items.append(entry)
            return {"items": items, "total": len(items)}

        def _agg_skills(self):
            """Measured-only aggregates. Only counts/durations the engine wrote to
            result.json are reported; anything else is listed under not_measured
            and never shown as a number."""
            totals = {
                "matches_analyzed": 0,
                "total_points": 0,
                "winners": {"A": 0, "B": 0, "unsure": 0},
                "favorites": 0,
                "verified_points": 0,
                "timeline_points": 0,
                "uncertain_remaining": 0,
                "labels_confirmed": 0,
                "longest_rally_hits": None,
                "longest_rally_seconds": None,
                "per_match": [],
            }
            for match, result in self._all_results():
                points = result.get("points") or []
                timeline = result.get("score_timeline") or []
                queue = result.get("uncertain_queue") or []
                winners = {"A": 0, "B": 0, "unsure": 0}
                favorites = 0
                longest_hits = None
                longest_seconds = None
                for p in points:
                    w = p.get("winner")
                    winners["A" if w == "A" else "B" if w == "B" else "unsure"] += 1
                    if p.get("favorite"):
                        favorites += 1
                    hits = p.get("hits")
                    if isinstance(hits, (int, float)):
                        longest_hits = hits if longest_hits is None else max(longest_hits, hits)
                    start = p.get("first_hit", p.get("start"))
                    end = p.get("last_hit", p.get("end"))
                    if (isinstance(start, (int, float)) and isinstance(end, (int, float))
                            and end >= start):
                        dur = end - start
                        longest_seconds = dur if longest_seconds is None else max(longest_seconds, dur)
                verified = sum(1 for row in timeline
                               if isinstance(row, dict) and row.get("verified"))
                totals["matches_analyzed"] += 1
                totals["total_points"] += len(points)
                for k in winners:
                    totals["winners"][k] += winners[k]
                totals["favorites"] += favorites
                totals["verified_points"] += verified
                totals["timeline_points"] += len(timeline)
                totals["uncertain_remaining"] += len(queue)
                totals["labels_confirmed"] += match.get("labels_confirmed") or 0
                if longest_hits is not None:
                    cur = totals["longest_rally_hits"]
                    totals["longest_rally_hits"] = longest_hits if cur is None else max(cur, longest_hits)
                if longest_seconds is not None:
                    cur = totals["longest_rally_seconds"]
                    totals["longest_rally_seconds"] = longest_seconds if cur is None else max(cur, longest_seconds)
                totals["per_match"].append({
                    "match_id": match["id"],
                    "name": match.get("name") or match["id"],
                    "points": len(points),
                    "winners": winners,
                    "favorites": favorites,
                    "verified": verified,
                    "timeline_points": len(timeline),
                    "uncertain": len(queue),
                    "longest_rally_hits": longest_hits,
                    "longest_rally_seconds": longest_seconds,
                })
            totals["measured_from"] = ["result.json: points, score_timeline, uncertain_queue, clips"]
            totals["not_measured"] = ["serve speed", "shot mix", "player movement",
                                      "rally winners by shot type"]
            return totals

        # -- match create / helpers -----------------------------------------
        def _summary(self, match):
            out = {k: match.get(k) for k in
                   ("id", "name", "video_name", "source_kind", "status", "created",
                    "duration", "n_points", "final_score", "labels_confirmed")}
            result = self._load_result(match)
            if result is not None:
                teams = (result.get("meta") or {}).get("teams")
                if teams:
                    out["teams"] = teams
            return out

        def _detail(self, match):
            out = self._summary(match)
            out["result"] = self._load_result(match)
            out["labels_path"] = os.path.basename(store.labels_path(match["id"], match["video_name"]))
            return out

        def _analyze_opts(self, obj):
            opts = {}
            mode = obj.get("mode", "match")
            if mode not in MODES:
                return None, f"mode must be one of {MODES}"
            opts["mode"] = mode
            sport = obj.get("sport", "tennis")
            if sport not in SPORTS:
                return None, f"sport must be one of {SPORTS}"
            opts["sport"] = sport
            teams = obj.get("teams", ["Team A", "Team B"])
            if not (isinstance(teams, list) and len(teams) == 2
                    and all(isinstance(t, str) and t for t in teams)):
                return None, "teams must be a list of two names"
            opts["teams"] = teams
            first = obj.get("first_server", "A")
            if first not in ("A", "B"):
                return None, "first_server must be A or B"
            opts["first_server"] = first
            if obj.get("final") is not None:
                if not isinstance(obj["final"], str):
                    return None, "final must be a string"
                opts["final"] = obj["final"]
            if obj.get("format_preset") is not None:
                opts["format_preset"] = obj["format_preset"]
            engine = obj.get("engine")
            if engine is not None:
                if engine not in ENGINES:
                    return None, f"engine must be one of {ENGINES}"
                opts["engine"] = engine
            return opts, None

        def _create_match(self):
            ctype = self.headers.get("Content-Type") or ""
            if ctype.startswith("multipart/form-data"):
                return self._create_upload(ctype)
            obj, err = self._read_json()
            if err:
                return self._err(400, err)
            path = obj.get("path")
            if not isinstance(path, str) or not path:
                return self._err(400, "expected multipart upload or JSON {path}")
            try:
                rec = store.register_path(path)
            except FileNotFoundError as e:
                return self._err(404, str(e))
            except PermissionError as e:
                return self._err(403, str(e))
            except ValueError as e:
                return self._err(400, str(e))
            return self._send(201, self._summary(rec))

        def _create_upload(self, ctype):
            m = re.search(r"boundary=([^;]+)", ctype)
            if not m:
                return self._err(400, "multipart upload needs a boundary")
            boundary = m.group(1).strip().strip('"').encode()
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_UPLOAD_BYTES:
                return self._err(400, "bad size")
            match_id, mdir = store.new_match_dir()
            tmp_path = os.path.join(mdir, "upload.part")
            try:
                field, filename, _, _ = save_multipart_file(self.rfile, n, boundary, tmp_path)
                if field != "file" or not filename:
                    raise ValueError("expected a file field named 'file'")
                rec = store.register_upload(match_id, mdir, filename, tmp_path)
            except ValueError as e:
                shutil.rmtree(mdir, ignore_errors=True)
                return self._err(400, str(e))
            return self._send(201, self._summary(rec))

    return H


def create_server(host, port, data_dir, allow_roots=(), engine="real", static_dir=None,
                  storage=None, allow_lan=False):
    """Build (but do not start) the UI server.

    Host must be 127.0.0.1 unless `allow_lan` is set (the explicit opt-in
    behind `ocv ui --lan`, issue #270): the UI has no sign-in, so a network
    bind is never the default.

    `storage` is the backend the match JSON blobs persist through; when None
    it is built from the data dir's storage config (opencourtvision.storage
    .config), which defaults to local storage under the data dir.
    """
    if host != "127.0.0.1" and not allow_lan:
        raise ValueError("--host must be 127.0.0.1 (local-only; "
                         "allow_lan opts into same-network access)")
    if storage is None:
        storage = make_storage_for_data_dir(data_dir)
    store = MatchStore(data_dir, allow_roots, storage=storage)
    runner = JobRunner(store, default_engine=engine)
    handler = make_handler(store, runner, static_dir or STATIC_DIR, AIHook())
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def _lan_ip():
    """Best-effort primary LAN IPv4 of this machine, or None.

    A UDP connect sends no traffic; it only picks the egress interface,
    and the target address does not need to exist.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            return sock.getsockname()[0]
    except OSError:
        return None


def serve(host="127.0.0.1", port=8766, data_dir=None, allow_roots=(), engine="real",
          no_open=False, static_dir=None, storage_config=None, allow_lan=False):
    """Start the UI server and serve until Ctrl-C.

    Loopback-only unless `allow_lan` (with a non-loopback host) opts into
    same-network access for phones (issue #270).

    `storage_config` (the `ocv ui --storage` JSON) overrides the data dir's
    configured storage backend; see opencourtvision.storage.config.
    """
    if data_dir is None:
        data_dir = os.environ.get("OCV_DATA") or os.path.join(os.getcwd(), ".ocv-ui-data")
    storage = None
    if storage_config is not None:
        storage = make_storage_for_data_dir(data_dir, config=storage_config)
    server = create_server(host, port, data_dir, allow_roots, engine, static_dir,
                           storage=storage, allow_lan=allow_lan)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    lines = [f"OCV ui: {url}", f"Data:   {os.path.abspath(data_dir)}"]
    if allow_lan and host != "127.0.0.1":
        lines.append(f"Network: http://{_lan_ip() or host}:{port}/ "
                     "(same-network access is ON: anyone on this network "
                     "can open the UI — it has no sign-in)")
    lines.append("Ctrl-C to stop.")
    print("\n".join(lines), flush=True)
    if not no_open:
        if os.uname().sysname == "Darwin" and os.path.exists("/Applications/Safari.app"):
            subprocess.Popen(["open", "-a", "Safari", url])
        else:
            webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped.")
    return server
