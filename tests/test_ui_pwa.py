"""Tests for the installable PWA (issue #270): manifest, icons, service
worker, install wiring in the shell, and the opt-in same-network bind."""
import json
import os
import struct
import threading
import urllib.error
import urllib.request

import pytest

from opencourtvision.cli import ui as ui_cli
from opencourtvision.ui.server import STATIC_DIR, create_server


@pytest.fixture()
def server(tmp_path):
    srv = create_server("127.0.0.1", 0, str(tmp_path / "data"), engine="stub")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def req(base, path):
    r = urllib.request.Request(base + path, method="GET")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def png_size(body):
    assert body[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", body[16:24])


def test_manifest_served_and_valid(server):
    status, headers, body = req(server, "/manifest.webmanifest")
    assert status == 200
    assert "application/manifest+json" in headers["Content-Type"]
    manifest = json.loads(body)
    assert manifest["name"] == "OpenCourtVision"
    assert manifest["short_name"] == "OCV"
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    # Dark-theme background + deep court green accent from tokens.css.
    assert manifest["background_color"] == "#101613"
    assert manifest["theme_color"] == "#14532d"
    purposes = {(icon["sizes"], icon.get("purpose", "any")) for icon in manifest["icons"]}
    assert ("192x192", "any") in purposes
    assert ("512x512", "any") in purposes
    assert ("512x512", "maskable") in purposes


def test_manifest_icons_served_at_declared_sizes(server):
    _, _, body = req(server, "/manifest.webmanifest")
    manifest = json.loads(body)
    for icon in manifest["icons"]:
        if icon["type"] != "image/png":
            continue
        status, headers, body = req(server, icon["src"])
        assert status == 200, icon["src"]
        assert "image/png" in headers["Content-Type"]
        declared = tuple(int(n) for n in icon["sizes"].split("x"))
        assert png_size(body) == declared, icon["src"]


def test_apple_touch_icon_served(server):
    status, _, body = req(server, "/static/apple-touch-icon.png")
    assert status == 200
    assert png_size(body) == (180, 180)


def test_service_worker_served_with_root_scope(server):
    status, headers, body = req(server, "/sw.js")
    assert status == 200
    assert "text/javascript" in headers["Content-Type"]
    assert headers.get("Service-Worker-Allowed") == "/"
    assert b"ocv-shell-" in body
    assert b"/api/" in body  # live data is explicitly never cached


def test_sw_precache_paths_exist(server):
    _, _, body = req(server, "/sw.js")
    sw = body.decode()
    shell = sw.split("var SHELL = [", 1)[1].split("]", 1)[0]
    paths = [p.strip().strip('",') for p in shell.splitlines() if '"/' in p]
    assert "/" in paths and "/manifest.webmanifest" in paths
    for path in paths:
        if path.startswith("/static/"):
            assert os.path.isfile(os.path.join(STATIC_DIR, path[len("/static/"):])), path
        status, _, _ = req(server, path)
        assert status == 200, path


def test_index_install_wiring(server):
    status, _, body = req(server, "/")
    assert status == 200
    html = body.decode()
    assert '<link rel="manifest" href="/manifest.webmanifest">' in html
    assert 'name="theme-color"' in html
    assert '<link rel="apple-touch-icon" href="/static/apple-touch-icon.png">' in html
    assert '<script src="/static/pwa.js" defer></script>' in html
    assert 'id="installBtn"' in html


def test_create_server_refuses_network_bind_without_opt_in(tmp_path):
    with pytest.raises(ValueError):
        create_server("0.0.0.0", 0, str(tmp_path / "data"), engine="stub")


def test_create_server_allows_network_bind_with_opt_in(tmp_path):
    srv = create_server("0.0.0.0", 0, str(tmp_path / "data"), engine="stub",
                        allow_lan=True)
    try:
        assert srv.server_address[0] == "0.0.0.0"
    finally:
        srv.server_close()


def _capture_serve(monkeypatch):
    seen = {}
    monkeypatch.setattr(ui_cli, "serve", lambda **kw: seen.update(kw))
    return seen


def test_cli_default_bind_stays_loopback(monkeypatch):
    seen = _capture_serve(monkeypatch)
    ui_cli.main(["--no-open", "--data", "/tmp/x"])
    assert seen["host"] == "127.0.0.1"
    assert seen["allow_lan"] is False


def test_cli_lan_flag_binds_all_interfaces(monkeypatch):
    seen = _capture_serve(monkeypatch)
    ui_cli.main(["--lan", "--no-open", "--data", "/tmp/x"])
    assert seen["host"] == "0.0.0.0"
    assert seen["allow_lan"] is True


def test_cli_lan_keeps_explicit_host(monkeypatch):
    seen = _capture_serve(monkeypatch)
    ui_cli.main(["--lan", "--host", "192.0.2.10", "--no-open", "--data", "/tmp/x"])
    assert seen["host"] == "192.0.2.10"
    assert seen["allow_lan"] is True


def test_cli_network_host_without_lan_refused():
    with pytest.raises(SystemExit) as exc:
        ui_cli.main(["--host", "192.0.2.10"])
    assert exc.value.code == 2
