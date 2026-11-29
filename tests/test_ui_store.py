"""Tests for opencourtvision.ui.store (match registry + import validation)."""
import os
import shutil
import subprocess

import pytest

from opencourtvision.ui.store import MatchStore


def make_video(path, seconds=1.0):
    ff = os.environ.get("OCV_FFMPEG") or shutil.which("ffmpeg")
    if not ff:
        pytest.skip("ffmpeg not available")
    subprocess.run([ff, "-y", "-f", "lavfi", "-i",
                    f"testsrc=duration={seconds}:size=64x64:rate=10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
                   check=True, capture_output=True)


def test_register_path_ok(tmp_path):
    data = tmp_path / "data"
    video = data / "match.mp4"
    data.mkdir()
    make_video(video)
    store = MatchStore(str(data))
    rec = store.register_path(str(video))
    assert rec["status"] == "imported"
    assert rec["source_kind"] == "registered"
    assert rec["duration"] and rec["duration"] > 0
    assert os.path.isfile(rec["source"])
    assert store.get(rec["id"])["video_name"] == "match.mp4"


def test_register_path_rejects_non_video(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    text = data / "notes.txt"
    text.write_text("not a video")
    store = MatchStore(str(data))
    with pytest.raises(ValueError, match="not a usable video file"):
        store.register_path(str(text))


def test_register_path_rejects_outside_root(tmp_path):
    data = tmp_path / "data"
    other = tmp_path / "elsewhere"
    data.mkdir()
    other.mkdir()
    video = other / "match.mp4"
    make_video(video)
    store = MatchStore(str(data))
    with pytest.raises(PermissionError):
        store.register_path(str(video))
    # ... unless the caller allows that root
    store2 = MatchStore(str(data), allow_roots=[str(other)])
    assert store2.register_path(str(video))["status"] == "imported"


def test_register_path_rejects_symlink_escape(tmp_path):
    data = tmp_path / "data"
    other = tmp_path / "elsewhere"
    data.mkdir()
    other.mkdir()
    video = other / "match.mp4"
    make_video(video)
    link = data / "link.mp4"
    os.symlink(str(video), str(link))
    store = MatchStore(str(data))
    with pytest.raises(PermissionError):
        store.register_path(str(link))


def test_register_path_missing(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    store = MatchStore(str(data))
    with pytest.raises(FileNotFoundError):
        store.register_path(str(data / "nope.mp4"))


def test_register_upload_moves_and_probes(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    incoming = tmp_path / "upload.mp4"
    make_video(incoming)
    store = MatchStore(str(data))
    match_id, mdir = store.new_match_dir()
    tmp_file = os.path.join(mdir, "upload.part")
    shutil.copy(str(incoming), tmp_file)
    rec = store.register_upload(match_id, mdir, "My Match.MOV", tmp_file)
    assert rec["source_kind"] == "uploaded"
    assert rec["name"] == "My Match"
    assert rec["video_name"] == "source.mov"  # uploads are stored as source.<ext>
    assert os.path.isfile(rec["source"])
    assert rec["source"].endswith(".mov")
    assert not os.path.exists(tmp_file)
    assert rec["duration"] and rec["duration"] > 0


def test_register_upload_rejects_non_video(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    store = MatchStore(str(data))
    match_id, mdir = store.new_match_dir()
    tmp_file = os.path.join(mdir, "upload.part")
    with open(tmp_file, "w") as f:
        f.write("not a video")
    with pytest.raises(ValueError, match="not a video"):
        store.register_upload(match_id, mdir, "notes.txt", tmp_file)


def test_match_ids_unique_and_list(tmp_path):
    store = MatchStore(str(tmp_path / "data"))
    a, adir = store.new_match_dir()
    b, bdir = store.new_match_dir()
    assert a != b
    assert os.path.isdir(adir) and os.path.isdir(bdir)
    assert store.get(a) is None  # new_match_dir alone does not register a match
    video = tmp_path / "m.mp4"
    make_video(video)
    store2 = MatchStore(str(tmp_path / "data2"), allow_roots=[str(tmp_path)])
    rec = store2.register_path(str(video))
    assert [m["id"] for m in store2.list()] == [rec["id"]]
    store2.update(rec["id"], status="done", n_points=3)
    assert store2.get(rec["id"])["n_points"] == 3
    assert store2.get("missing") is None


def test_labels_path_naming(tmp_path):
    store = MatchStore(str(tmp_path / "data"))
    path = store.labels_path("m1", "My Match.mp4")
    assert path.endswith("My Match.labels.json")
