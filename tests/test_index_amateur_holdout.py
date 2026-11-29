"""Build a holdout frame index from generated local media."""

import hashlib
import json
import shutil
import subprocess

import pytest

from opencourtvision.ffmpeg import ffmpeg_bin, ffprobe_bin
from opencourtvision.labels.amateur_holdout import INDEX_SCHEMA, SCHEMA, validate_manifest
from opencourtvision.labels.index_amateur_holdout import _presentation_ticks, index_view, main


def test_index_keeps_delayed_irregular_source_frames_and_verifies_manifest(tmp_path, capsys):
    if not all(shutil.which(binary) for binary in (ffmpeg_bin(), ffprobe_bin())):
        pytest.skip("requires FFmpeg and FFprobe")
    video = tmp_path / "delayed source.mkv"
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error",
        "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono:d=3",
        "-itsoffset", "1.4", "-f", "lavfi", "-i", "color=s=32x24:r=10:d=0.8",
        "-map", "1:v", "-map", "0:a", "-vf", "select='not(eq(n,1)+eq(n,4))'",
        "-fps_mode", "passthrough", "-c:v", "ffv1", "-c:a", "pcm_s16le", "-output_ts_offset", "3", str(video),
    ], check=True)
    main(["--view", "camera-a", str(video)])
    raw = capsys.readouterr().out
    assert str(video) not in raw
    index = json.loads(raw)
    sha = hashlib.sha256(video.read_bytes()).hexdigest()
    assert index == {"schema": INDEX_SCHEMA, "views": [{
        "view_id": "camera-a", "sha256": sha, "image_size": [32, 24], "time_base": [1, 1000],
        "media_zero_pts": 3000, "pts": [4400, 4600, 4700, 4900, 5000, 5100],
    }]}
    manifest = {"schema": SCHEMA, "dataset_revision": "test", "sampling_rule": "fixture", "matches": [{
        "match_id": "a", "venue_id": "court", "split": "test", "discipline": "singles", "views": [{
            "view_id": "camera-a", "recording_group_id": "group", "primary": True, "image_size": [32, 24],
            "rotation_deg": 0, "time_base": [1, 1000], "media_zero_pts": 3000, "frame_count": 6,
            "source": {"source_id": "asset", "url": "https://example.org/asset", "sha256": sha,
                       "uploader": "fixture", "attribution": "fixture", "footage_license": "CC0",
                       "label_license": "CC0", "license_checked_on": "2026-01-01"},
            "windows": [{"window_id": "w", "context_pts": [4500, 5050], "scoring_pts": [4600, 4900],
                         "exposures": [[1, 4600], [2, 4700], [3, 4900], [4, 5000]],
                         "reviewed": {"bounce": [], "contact": []}, "events": []}],
        }],
    }]}
    assert validate_manifest(manifest, index)["test"] == {"matches": 1, "views": 1, "windows": 1}


@pytest.mark.parametrize(("rows", "message"), [
    (["frame|pts=N/A|width=32|height=24"], "integer PTS"),
    (["frame|pts=1|width=24|height=32"], "dimensions"),
    (["frame|pts=3|width=32|height=24", "frame|pts=3|width=32|height=24"], "increasing"),
    (["frame|pts=4|width=32|height=24", "frame|pts=3|width=32|height=24"], "increasing"),
    ([], "no video frames"),
])
def test_missing_ticks_duplicates_or_changed_dimensions_fail_closed(rows, message):
    with pytest.raises(ValueError, match=message):
        _presentation_ticks(rows, [32, 24], 0)


def test_duplicate_ids_are_rejected_before_probing(capsys):
    with pytest.raises(SystemExit) as error:
        main(["--view", "cam", "missing-a", "--view", "cam", "missing-b"])
    assert error.value.code == 2
    output = capsys.readouterr()
    assert not output.out
    assert "duplicate view ID cam" in output.err


def test_mp4_b_frames_are_indexed_in_presentation_order(tmp_path):
    if not all(shutil.which(binary) for binary in (ffmpeg_bin(), ffprobe_bin())):
        pytest.skip("requires FFmpeg and FFprobe")
    path = tmp_path / "b-frames.mp4"
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=32x24:r=30000/1001",
        "-frames:v", "8", "-c:v", "mpeg4", "-bf", "2", "-video_track_timescale", "30000", str(path),
    ], check=True)

    row = index_view("camera-b", path)
    assert row["time_base"] == [1, 30000]
    assert row["media_zero_pts"] == 0
    assert row["pts"] == [i * 1001 for i in range(8)]


def test_concat_manifest_cannot_be_fingerprinted_as_a_video_asset(tmp_path, capsys):
    if not shutil.which(ffprobe_bin()):
        pytest.skip("requires FFprobe")
    playlist = tmp_path / "splice.ffconcat"
    playlist.write_text("ffconcat version 1.0\nfile a.mp4\nfile b.mp4\n", encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        main(["--view", "splice", str(playlist)])
    assert error.value.code == 2
    output = capsys.readouterr()
    assert not output.out
    assert "FFprobe could not open the asset" in output.err
