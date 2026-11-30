"""End-to-end tests for opencourtvision.ui.server over real HTTP on 127.0.0.1."""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request

import pytest

from opencourtvision.ui.server import create_server


def make_video(path, seconds=1.0):
    ff = os.environ.get("OCV_FFMPEG") or shutil.which("ffmpeg")
    if not ff:
        pytest.skip("ffmpeg not available")
    subprocess.run([ff, "-y", "-f", "lavfi", "-i",
                    f"testsrc=duration={seconds}:size=64x64:rate=10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
                   check=True, capture_output=True)


@pytest.fixture()
def server(tmp_path):
    videos = tmp_path / "videos"
    videos.mkdir()
    data = tmp_path / "data"
    srv = create_server("127.0.0.1", 0, str(data), allow_roots=[str(videos)], engine="stub")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    yield {"base": base, "videos": videos, "data": data}
    srv.shutdown()
    srv.server_close()


def req(base, method, path, body=None, headers=None, raw=False):
    data = body
    if body is not None and not raw:
        data = json.dumps(body).encode()
    r = urllib.request.Request(base + path, data=data, method=method)
    for k, v in (headers or {}).items():
        r.add_header(k, v)
    if body is not None and not raw:
        r.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def wait_job(base, job_id, timeout=20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        status, _, body = req(base, "GET", f"/api/jobs/{job_id}")
        assert status == 200
        job = json.loads(body)
        if job["status"] in ("done", "failed", "cancelled"):
            return job
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish")


def test_health_and_index(server):
    status, _, body = req(server["base"], "GET", "/api/health")
    assert status == 200 and json.loads(body) == {"ok": True}
    status, headers, body = req(server["base"], "GET", "/")
    assert status == 200
    assert "text/html" in headers["Content-Type"]
    assert b"<title>OCV" in body
    status, _, body = req(server["base"], "GET", "/api/nope")
    assert status == 404 and json.loads(body)["error"]


def test_static_allowlist(server):
    status, _, _ = req(server["base"], "GET", "/static/app.js")
    assert status == 200
    status, _, _ = req(server["base"], "GET", "/static/tokens.css")
    assert status == 200
    status, _, _ = req(server["base"], "GET", "/static/server.py")
    assert status == 404
    status, _, _ = req(server["base"], "GET", "/static/../server.py")
    assert status == 404


def test_full_flow_register_analyze_labels(server):
    base = server["base"]
    video = server["videos"] / "match.mp4"
    make_video(video)
    status, _, body = req(base, "POST", "/api/matches", {"path": str(video)})
    assert status == 201, body
    match = json.loads(body)
    match_id = match["id"]
    assert match["status"] == "imported"

    status, _, body = req(base, "POST", f"/api/matches/{match_id}/analyze",
                          {"engine": "stub", "teams": ["A", "B"]})
    assert status == 202, body
    job = wait_job(base, json.loads(body)["job_id"])
    assert job["status"] == "done"

    # a final score string is accepted; a boolean final is rejected
    status, _, body = req(base, "POST", f"/api/matches/{match_id}/analyze",
                          {"engine": "stub", "final": "6-4 6-3"})
    assert status == 202, body
    wait_job(base, json.loads(body)["job_id"])
    status, _, _ = req(base, "POST", f"/api/matches/{match_id}/analyze",
                       {"engine": "stub", "final": True})
    assert status == 400

    status, _, body = req(base, "GET", f"/api/matches/{match_id}/points")
    assert status == 200
    points = json.loads(body)["points"]
    assert len(points) == 24
    assert all("A" in p and "B" in p for p in points)

    status, _, body = req(base, "GET", f"/api/matches/{match_id}/labels")
    assert status == 200
    doc = json.loads(body)
    assert doc["schema"] == "ocv.point_labels.v1"
    assert len(doc["points"]) == 24
    assert doc["points"][0]["winner"] is None  # engine winner is only a suggestion
    assert doc["points"][0]["extra"]["sugg_winner"] in ("A", "B")

    doc["points"][0]["kind"] = "point"
    doc["points"][0]["winner"] = "A"
    doc["points"][0]["winner_src"] = "user"
    status, _, body = req(base, "POST", f"/api/matches/{match_id}/labels", doc)
    assert status == 200, body
    status, _, body = req(base, "GET", f"/api/matches/{match_id}/labels")
    assert json.loads(body)["points"][0]["winner"] == "A"

    status, _, body = req(base, "GET", f"/api/matches/{match_id}/labels/export")
    assert status == 200
    export = json.loads(body)
    assert export["video"] == "match.mp4"
    assert [(e["type"], e["t"]) for e in export["events"]] == [
        ("point_start", doc["points"][0]["start"]), ("point_end", doc["points"][0]["end"])]

    status, headers, body = req(base, "GET", f"/api/matches/{match_id}/video",
                                headers={"Range": "bytes=0-99"})
    assert status == 206
    assert headers["Content-Range"].startswith("bytes 0-99/")
    assert len(body) == 100

    status, _, body = req(base, "GET", f"/api/matches/{match_id}")
    detail = json.loads(body)
    assert detail["result"]["meta"]["engine"] == "stub"
    assert detail["n_points"] == 24


def test_reinfer(server):
    base = server["base"]
    video = server["videos"] / "m.mp4"
    make_video(video)
    _, _, body = req(base, "POST", "/api/matches", {"path": str(video)})
    match_id = json.loads(body)["id"]
    _, _, body = req(base, "POST", f"/api/matches/{match_id}/analyze", {"engine": "stub"})
    wait_job(base, json.loads(body)["job_id"])
    _, _, body = req(base, "GET", f"/api/matches/{match_id}")
    before = json.loads(body)["result"]["points"][0]["winner"]
    status, _, body = req(base, "POST", f"/api/matches/{match_id}/reinfer",
                          {"corrections": [{"kind": "point_winner", "point": 1,
                                            "value": "B" if before == "A" else "A"}]})
    assert status == 200, body
    after = json.loads(body)["points"][0]
    assert after["winner"] != before
    assert after["winner_src"] == "user"
    # a forbidden field rejects the whole batch
    status, _, body = req(base, "POST", f"/api/matches/{match_id}/reinfer",
                          {"corrections": [{"kind": "point_winner", "point": 1,
                                            "value": "A", "name": "x"}]})
    assert status == 400
    status, _, body = req(base, "POST", f"/api/matches/{match_id}/reinfer",
                          {"corrections": "not a list"})
    assert status == 400


def test_create_validation(server):
    base = server["base"]
    text = server["videos"] / "notes.txt"
    text.write_text("not a video")
    status, _, body = req(base, "POST", "/api/matches", {"path": str(text)})
    assert status == 400
    status, _, _ = req(base, "POST", "/api/matches", {"path": "/etc/passwd"})
    assert status == 403
    status, _, _ = req(base, "POST", "/api/matches", {"path": str(server["videos"] / "nope.mp4")})
    assert status == 404
    status, _, _ = req(base, "POST", "/api/matches", {"wrong": "shape"})
    assert status == 400
    status, _, _ = req(base, "GET", "/api/matches/nope")
    assert status == 404
    status, _, _ = req(base, "GET", "/api/jobs/nope")
    assert status == 404
    status, _, _ = req(base, "POST", "/api/jobs/nope/cancel", {})
    assert status == 404


def test_upload(server):
    base = server["base"]
    video = server["videos"] / "up.mp4"
    make_video(video)
    with open(video, "rb") as f:
        payload = f.read()
    boundary = "----ocvtestboundary"
    body = (f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="up.mp4"\r\n'
            "Content-Type: video/mp4\r\n\r\n").encode() + payload + f"\r\n--{boundary}--\r\n".encode()
    status, _, resp = req(base, "POST", "/api/matches", body, raw=True,
                          headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    assert status == 201, resp
    rec = json.loads(resp)
    assert rec["source_kind"] == "uploaded"
    # non-video upload is rejected and the match dir is cleaned up
    body = (f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="notes.txt"\r\n'
            "Content-Type: text/plain\r\n\r\n").encode() + b"hello" + f"\r\n--{boundary}--\r\n".encode()
    status, _, _ = req(base, "POST", "/api/matches", body, raw=True,
                       headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    assert status == 400
    status, _, resp = req(base, "GET", "/api/matches")
    assert len(json.loads(resp)) == 1  # only the good upload remains


def test_ai_status_disabled(server):
    status, _, body = req(server["base"], "GET", "/api/ai/status")
    assert status == 200
    assert json.loads(body)["enabled"] is False


def test_host_must_be_loopback(tmp_path):
    with pytest.raises(ValueError, match="127.0.0.1"):
        create_server("0.0.0.0", 0, str(tmp_path / "data"))


def test_no_non_localhost_network():
    """Static guard: the ui package and its static files never call anywhere
    but localhost, and never use a network client library. The one allowed
    exception is display text: the URL serve() prints for the opt-in
    same-network bind (issue #270) — it is shown to the user, never called."""
    import opencourtvision.ui as ui_pkg
    root = os.path.dirname(ui_pkg.__file__)
    py_files = []
    for dirpath, _, names in os.walk(root):
        py_files += [os.path.join(dirpath, n) for n in names if n.endswith(".py")]
    static = [os.path.join(root, "static", n)
              for n in ("index.html", "app.js", "tokens.css", "pwa.js", "sw.js")]
    for path in py_files:
        src = open(path).read()
        assert "import requests" not in src
        assert "urllib.request" not in src
        assert "http.client" not in src
        assert "https://" not in src
        for m in re.finditer(r"https?://", src):
            rest = src[m.start():]
            assert rest.startswith("http://127.0.0.1") or \
                rest.startswith("http://{_lan_ip() or host}"), path
    for path in static:
        src = open(path).read()
        assert "http://" not in src and "https://" not in src, path
