"""Regression tests for the Match Review label-overwrite bugs filed as
issue #289 (the app.js half of the flaw PR #288 fixed for the Trainer
in pages.js):

1. A failed or malformed read of a match's saved labels must not be
   treated as "no labels yet". Match Review used to synthesize default
   labels from the engine points on any non-404 read failure (and to
   accept a stored document that does not parse as labels), and the
   next save silently overwrote the real document — a point's note
   erased, its winner flipped, its user source and favourite cleared.
2. Match Review cached the whole labels document at page load, so a
   Review save reverted edits saved through the Trainer after Review
   loaded (the stale cached document was posted back whole).

Driven end to end in headless Chrome against the real UI server;
skipped when no Chrome/Chromium is available.
"""
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request

import pytest

pw = pytest.importorskip("playwright.sync_api")

from opencourtvision.ui.server import create_server  # noqa: E402

_MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROME = (os.environ.get("OCV_CHROME")
          or (_MAC_CHROME if os.path.exists(_MAC_CHROME) else None)
          or shutil.which("google-chrome") or shutil.which("chromium"))

pytestmark = pytest.mark.skipif(not CHROME, reason="needs Chrome/Chromium")


def make_video(path, seconds=1.0):
    ff = os.environ.get("OCV_FFMPEG") or shutil.which("ffmpeg")
    if not ff:
        pytest.skip("ffmpeg not available")
    import subprocess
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


def seed_labels(server, match_id):
    """Save a labels doc the way an earlier labeling session would:
    point 1 already called for B by the user, with a note and a
    favourite — exactly the data the overwrite bug destroyed."""
    base = server["base"]
    status, body = req(base, "GET", f"/api/matches/{match_id}/points")
    assert status == 200
    points = json.loads(body)["points"]
    assert len(points) >= 2
    status, body = req(base, "GET", "/api/matches")
    summary = [m for m in json.loads(body) if m["id"] == match_id][0]
    label_points = []
    for i, p in enumerate(points):
        label_points.append({
            "idx": i,
            "start": p.get("first_hit"),
            "end": p.get("last_hit"),
            "kind": "point",
            "winner": p.get("winner"),
            "winner_src": None,
            "server": None,
            "side": None,
            "score_before": None,
            "notes": "",
            "favorite": bool(p.get("favorite")),
            "fav_seen": False,
        })
    label_points[0].update({
        "winner": "B", "winner_src": "user",
        "notes": "keep me", "favorite": True,
    })
    doc = {
        "schema": "ocv.point_labels.v1",
        "video": {"name": summary.get("video_name") or "match.mp4",
                  "duration": summary.get("duration")},
        "match": {"teams": summary.get("teams") or ["A", "B"],
                  "first_server": "A"},
        "points": label_points,
        "decoded": {},
        "labeler": {},
    }
    status, body = req(base, "POST", f"/api/matches/{match_id}/labels", doc)
    assert status == 200, body
    return doc


def get_labels(server, match_id):
    status, body = req(server["base"], "GET", f"/api/matches/{match_id}/labels")
    assert status == 200
    return json.loads(body)


@pytest.fixture()
def browser_page():
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=CHROME,
            args=["--autoplay-policy=no-user-gesture-required"])
        page = browser.new_page()
        page_errors = []
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        yield page, page_errors
        browser.close()


def open_review(page, base, match_id, tab="review"):
    page.goto(base + "/#/match/" + match_id + "?tab=" + tab)


def select_first_point(page):
    """On the Points tab, click the first point, then switch to the
    Review tab — the path a user takes to review that point."""
    page.wait_for_selector("#pointsList li", timeout=15000)
    page.click("#pointsList li")
    page.click("#tabBtn-review")


LABELS_URL = re.compile(r"/api/matches/[^/]+/labels$")


def test_review_failed_labels_read_never_overwrites(server, browser_page):
    """Repro 1a: the labels GET fails (500) while valid labels exist.
    Match Review must disable editing/saving for the match with a
    retryable error, and the stored document must survive untouched —
    no synthesized defaults may ever be posted over it."""
    match_id = analyze_stub(server)
    seed_labels(server, match_id)
    page, page_errors = browser_page
    posts = []

    def fail_labels_read(route):
        if route.request.method == "POST":
            posts.append(route.request.url)
            route.continue_()
        else:
            route.fulfill(status=500, content_type="application/json",
                          body=json.dumps({"error": "boom"}))

    page.route(LABELS_URL, fail_labels_read)
    open_review(page, server["base"], match_id, tab="points")
    page.wait_for_function(
        "() => document.getElementById('labelsStatus')"
        ".getAttribute('data-kind') === 'error'", timeout=15000)
    select_first_point(page)
    status_text = page.text_content("#labelsStatus")
    assert "editing is disabled" in status_text
    assert "fresh copy" not in status_text
    # nothing can be edited or saved for this match: the review form
    # stays programmatically hidden (its grid CSS overrides the hidden
    # attribute's display, so check the property, not the rendering)
    assert page.evaluate(
        "() => document.getElementById('reviewForm').hidden") is True
    assert page.is_disabled("#saveLabelsBtn")
    # even a direct click on the save button must not post anything
    page.evaluate("() => document.getElementById('saveLabelsBtn').click()")
    page.wait_for_timeout(700)
    assert posts == []
    saved = get_labels(server, match_id)
    assert saved["points"][0]["notes"] == "keep me"
    assert saved["points"][0]["winner"] == "B"
    assert saved["points"][0]["winner_src"] == "user"
    assert saved["points"][0]["favorite"] is True
    assert page_errors == []


def test_review_malformed_labels_read_never_overwrites(server, browser_page):
    """Repro 1b: the stored labels file is malformed, so the read
    returns a 200 whose body is not a labels document. Same rule: the
    match is unavailable to save, an error is shown, and the file on
    disk is left exactly as it was."""
    match_id = analyze_stub(server)
    seed_labels(server, match_id)
    labels_files = list(server["data"].rglob("*.labels.json"))
    assert len(labels_files) == 1
    garbage = b"{ this is not a labels document"
    labels_files[0].write_bytes(garbage)
    page, page_errors = browser_page
    posts = []
    page.on("request", lambda r: posts.append(r.url)
            if r.method == "POST" and LABELS_URL.search(r.url) else None)
    open_review(page, server["base"], match_id)
    page.wait_for_function(
        "() => document.getElementById('labelsStatus')"
        ".getAttribute('data-kind') === 'error'", timeout=15000)
    assert "could not be read" in page.text_content("#labelsStatus")
    assert page.is_disabled("#saveLabelsBtn")
    assert posts == []
    assert labels_files[0].read_bytes() == garbage
    assert page_errors == []


def test_review_save_preserves_trainer_edit(server, browser_page):
    """Repro 2: Match Review loads a match; the Trainer then edits
    point 2 and saves (a whole-document POST, as another surface's
    save reaches the server); Review — still holding its cached copy —
    edits point 1's note and saves. The Review save must keep the
    Trainer edit instead of reverting it."""
    match_id = analyze_stub(server)
    seed_labels(server, match_id)
    page, page_errors = browser_page
    open_review(page, server["base"], match_id, tab="points")
    # Review has loaded the seeded doc: point 1's note is in the form.
    select_first_point(page)
    page.wait_for_function(
        "() => document.getElementById('reviewNotes').value === 'keep me'",
        timeout=15000)

    # The Trainer's save: fetch the doc, change point 2, post the
    # whole document back — after Match Review has loaded.
    doc = get_labels(server, match_id)
    doc["points"][1].update({
        "winner": "A", "winner_src": "user",
        "notes": "trainer edit", "favorite": True,
    })
    status, body = req(server["base"], "POST",
                       f"/api/matches/{match_id}/labels", doc)
    assert status == 200, body

    page.fill("#reviewNotes", "review note")
    page.click("#saveLabelsBtn")
    deadline = time.time() + 15
    saved = None
    while time.time() < deadline:
        saved = get_labels(server, match_id)
        if saved["points"][0]["notes"] == "review note":
            break
        time.sleep(0.2)
    assert saved["points"][0]["notes"] == "review note"
    assert saved["points"][0]["winner"] == "B"
    assert saved["points"][0]["winner_src"] == "user"
    assert saved["points"][0]["favorite"] is True
    # the Trainer edit survived the Review save
    assert saved["points"][1]["winner"] == "A"
    assert saved["points"][1]["winner_src"] == "user"
    assert saved["points"][1]["notes"] == "trainer edit"
    assert saved["points"][1]["favorite"] is True
    assert page_errors == []
