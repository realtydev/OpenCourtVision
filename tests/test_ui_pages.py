"""Tests for the multi-page `ocv ui` (hash routing + page data endpoints).

Covers the new pages end to end over real HTTP on 127.0.0.1: Library
routing markup, and the /api/status, /api/highlights, /api/trainer-queue
and /api/skills endpoints, empty and after a stub-engine analysis.
Skills asserts measured-only aggregates: no invented stats.
"""
import json
import os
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


def req(base, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(base + path, data=data, method=method)
    if body is not None:
        r.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def wait_job(base, job_id, timeout=20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        status, body = req(base, "GET", f"/api/jobs/{job_id}")
        assert status == 200
        job = json.loads(body)
        if job["status"] in ("done", "failed", "cancelled"):
            return job
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish")


def analyze_stub(server):
    """Register a video and analyze it with the stub engine; return match id."""
    base = server["base"]
    video = server["videos"] / "match.mp4"
    make_video(video)
    status, body = req(base, "POST", "/api/matches", {"path": str(video)})
    assert status == 201, body
    match_id = json.loads(body)["id"]
    status, body = req(base, "POST", f"/api/matches/{match_id}/analyze",
                       {"engine": "stub", "teams": ["A", "B"]})
    assert status == 202, body
    job = wait_job(base, json.loads(body)["job_id"])
    assert job["status"] == "done", job
    return match_id


def test_status_endpoint(server):
    status, body = req(server["base"], "GET", "/api/status")
    assert status == 200
    data = json.loads(body)
    assert data["ok"] is True
    assert data["engine"] == "stub"
    assert data["matches"] == 0
    assert data["data_dir"] == str(server["data"])
    assert data["ai"]["enabled"] is False


def test_pages_markup_and_static(server):
    base = server["base"]
    status, body = req(base, "GET", "/")
    assert status == 200
    html = body.decode()
    for page in ("library", "match", "highlights", "trainer", "skills", "settings"):
        assert f'data-page="{page}"' in html, f"nav link for {page} missing"
        assert f'id="page-{page}"' in html, f"page section {page} missing"
    assert 'href="#/"' in html
    assert 'href="#/highlights"' in html
    assert 'href="#/trainer"' in html
    assert 'href="#/skills"' in html
    assert 'href="#/settings"' in html
    # assets must use the /static/ routes the server actually serves
    assert 'src="/static/app.js"' in html
    assert 'src="/static/pages.js"' in html
    assert 'href="/static/tokens.css"' in html
    assert 'id="importModal"' in html
    assert 'id="librarySearch"' in html
    assert 'id="librarySort"' in html
    for tab in ("overview", "points", "review", "highlights"):
        assert f'id="tab-{tab}"' in html, f"match tab {tab} missing"
    status, body = req(base, "GET", "/static/pages.js")
    assert status == 200
    # bare asset paths are not served (the phase-1 HTML pointed here and broke)
    status, _ = req(base, "GET", "/app.js")
    assert status == 404
    status, _ = req(base, "GET", "/pages.js")
    assert status == 404
    js = body.decode()
    for route in ('"#/match/"', '"highlights"', '"trainer"', '"skills"', '"settings"'):
        assert route in js, f"route {route} missing from pages.js"
    assert "hashchange" in js


def test_aggregates_empty(server):
    base = server["base"]
    status, body = req(base, "GET", "/api/highlights")
    assert status == 200
    data = json.loads(body)
    assert data == {"matches": [], "total_clips": 0, "total_reel_clips": 0}

    status, body = req(base, "GET", "/api/trainer-queue")
    assert status == 200
    assert json.loads(body) == {"items": [], "total": 0}

    status, body = req(base, "GET", "/api/skills")
    assert status == 200
    data = json.loads(body)
    assert data["matches_analyzed"] == 0
    assert data["total_points"] == 0
    assert data["per_match"] == []
    assert data["longest_rally_hits"] is None
    assert "serve speed" in data["not_measured"]
    assert "shot mix" in data["not_measured"]


def test_aggregates_after_stub_analysis(server):
    base = server["base"]
    match_id = analyze_stub(server)

    status, body = req(base, "GET", "/api/matches")
    assert status == 200
    matches = json.loads(body)
    assert len(matches) == 1
    assert matches[0]["id"] == match_id
    assert matches[0]["status"] == "done"  # store vocabulary; UI displays it as "analyzed"
    assert matches[0]["teams"] == ["A", "B"]

    status, body = req(base, "GET", "/api/highlights")
    assert status == 200
    data = json.loads(body)
    assert data["total_clips"] == 24
    assert len(data["matches"]) == 1
    assert data["matches"][0]["match_id"] == match_id
    clip = data["matches"][0]["clips"][0]
    assert clip["point"] is not None
    assert clip["a"] < clip["b"]

    status, body = req(base, "GET", "/api/trainer-queue")
    assert status == 200
    data = json.loads(body)
    assert data["total"] == len(data["items"])
    assert data["total"] > 0
    assert all(it["match_id"] == match_id for it in data["items"])
    assert all("id" in it and "kind" in it for it in data["items"])

    status, body = req(base, "GET", "/api/skills")
    assert status == 200
    data = json.loads(body)
    assert data["matches_analyzed"] == 1
    assert data["total_points"] == 24
    winners = data["winners"]
    assert winners["A"] + winners["B"] + winners["unsure"] == 24
    assert data["longest_rally_hits"] is not None
    assert data["longest_rally_seconds"] is not None
    assert data["longest_rally_seconds"] >= 0
    assert data["uncertain_remaining"] == data["per_match"][0]["uncertain"]
    assert data["per_match"][0]["points"] == 24
    # measured-only: no invented stat keys anywhere in the payload
    blob = json.dumps(data)
    for invented in ("power_rating", "serve_speed", "shot_mix", "skill_score", "estimated"):
        assert invented not in blob


def test_trainer_fix_removes_item_from_queue(server):
    base = server["base"]
    match_id = analyze_stub(server)
    _, body = req(base, "GET", "/api/trainer-queue")
    items = json.loads(body)["items"]
    assert items, "stub analysis should produce a fix queue"
    winners = [it for it in items if it["kind"] == "point_winner"]
    assert winners, "stub queue should include point_winner items"
    first = winners[0]
    total_before = len(items)

    status, body = req(base, "POST", f"/api/matches/{match_id}/reinfer",
                       {"corrections": [{"item_id": first["id"], "value": "A"}]})
    assert status == 200, body

    _, body = req(base, "GET", "/api/trainer-queue")
    after = json.loads(body)
    # the queue is capped, so the total may stay level; the fixed item must be gone
    assert after["total"] <= total_before
    assert all(it["id"] != first["id"] for it in after["items"])

    _, body = req(base, "GET", "/api/skills")
    assert json.loads(body)["uncertain_remaining"] == after["total"]
