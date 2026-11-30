"""Exercise local native decoding and holdout scoring with generated footage."""

import json
import shutil
import subprocess
from fractions import Fraction

import numpy as np
import pytest

from benchmarks.run_amateur_holdout import main, run_holdout
from opencourtvision.ball import physics3d
from opencourtvision.ball.own import heatnet
from opencourtvision.ffmpeg import ffmpeg_bin, ffprobe_bin
from opencourtvision.labels.amateur_holdout import INDEX_SCHEMA, SCHEMA
from opencourtvision.labels.export_amateur_holdout import export_annotations
from opencourtvision.labels.index_amateur_holdout import index_view
from opencourtvision.research.unconstrained.court_video import decode_native_context


@pytest.fixture
def holdout(tmp_path):
    if not shutil.which(ffmpeg_bin()) or not shutil.which(ffprobe_bin()):
        pytest.skip("requires FFmpeg and ffprobe")
    path = tmp_path / "synthetic.mkv"
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error", "-itsoffset", "3.1", "-f", "lavfi",
        "-i", "color=red:size=64x48:rate=30", "-frames:v", "90", "-c:v", "mpeg4", str(path),
    ], check=True)
    index = index_view("main", path)
    ticks = index["pts"]
    assert index["media_zero_pts"] != 0
    assert (ticks[67] - index["media_zero_pts"]) * Fraction(*index["time_base"]) > 2
    window = {
        "window_id": "point", "context_pts": [ticks[67], ticks[79]], "scoring_pts": [ticks[68], ticks[78]],
        "exposures": [[i, ticks[i]] for i in range(67, 79)],
        "reviewed": {kind: [[ticks[68], ticks[78]]] for kind in ("bounce", "contact")},
        "events": [
            {"event_id": "bounce", "kind": "bounce", "pts": ticks[72], "possible_pts": [ticks[72], ticks[72]],
             "side": "near", "status": "ok"},
            {"event_id": "contact", "kind": "contact", "pts": ticks[74], "possible_pts": [ticks[74], ticks[74]],
             "side": "far", "status": "ok"},
        ],
    }
    view = {
        "view_id": "main", "recording_group_id": "recording", "primary": True, "rotation_deg": 0,
        "frame_count": len(ticks), "windows": [window],
        "source": {"source_id": "synthetic", "url": "https://example.invalid/generated", "uploader": "fixture",
                   "attribution": "generated fixture", "footage_license": "MIT fixture", "license_checked_on": "2000-01-01",
                   "label_license": "MIT", "sha256": index["sha256"]},
        **{key: index[key] for key in ("image_size", "time_base", "media_zero_pts")},
    }
    manifest = {
        "schema": SCHEMA, "dataset_revision": "example", "sampling_rule": "generated window",
        "matches": [{"match_id": "match", "venue_id": "court", "split": "test", "discipline": "singles", "views": [view]}],
    }
    decoded = {"schema": INDEX_SCHEMA, "views": [index]}
    annotations = export_annotations(
        manifest,
        [dict(clip="point", frame=str(i), pts=str(ticks[i]), x="32", y="24", visibility="1", status="ok",
              visibility_reason="clear", side="near") for i in (69, 70)],
        decoded_index=decoded,
    )
    camera = physics3d.Camera.look_at([5.5, -12, 4], [5.5, 12, 0], 40, (64, 48))
    assets = {"main": {"video": str(path), "fps": 30, "camera": {
        "K": camera.K.tolist(), "R": camera.R.tolist(), "t": camera.t.tolist(), "image_size": list(camera.image_size),
    }}}
    return manifest, decoded, annotations, assets


class SyntheticTracker:
    def __init__(self, *_args, **_kwargs):
        pass

    def run(self, frames, batch):
        assert frames.shape == (12, 48, 64, 3)
        assert np.all(frames[..., 2] > 200)
        return [[(32, 24, 0.9)] for _ in frames], 0


def test_video_to_export_to_scorer_with_fractional_event(holdout, monkeypatch):
    def fit(camera, candidates, config):
        assert config.fps == 30
        assert np.all(candidates[:, 0, :2] == (32, 24))
        pos = np.full((12, 2), np.nan)
        pos[2:4] = [32, 24]
        conf = np.zeros(12)
        conf[2:4] = [1, 0.6]
        return {"pos": pos, "conf": conf, "events": [{"kind": "bounce", "k": 5.25}, {"kind": "hit", "k": 7}]}

    monkeypatch.setattr(physics3d, "track", fit)
    result = run_holdout(*holdout, SyntheticTracker())
    summary = result["summary"]
    assert [summary["ball"][name]["recall"] for name in ("raw", "inlier", "filled")] == [1.0, 0.5, 0.5]
    assert summary["events"]["40"]["bounce"]["median_abs_error_ms"] == 8
    assert summary["events"]["40"]["contact"]["median_abs_error_ms"] == 0


def test_cli_runs_actual_native_fit_and_matches_raw_ball(holdout, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(heatnet, "HeatNetTracker", SyntheticTracker)
    manifest, decoded, annotations, assets = holdout
    for name, row in (("manifest", manifest), ("decoded", decoded), ("annotations", annotations), ("assets", assets)):
        (tmp_path / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")
    main([str(tmp_path / "manifest.json"), str(tmp_path / "annotations.json"),
          "--decoded-index", str(tmp_path / "decoded.json"), "--assets", str(tmp_path / "assets.json"),
          "--weights", str(tmp_path / "synthetic.pt")])
    result = json.loads(capsys.readouterr().out)
    assert result["summary"]["ball"]["raw"]["matched"] == 2
    assert result["summary"]["events"]["80"]["bounce"]["fn"] == 1


def test_rejects_a_different_local_asset_before_tracking(holdout, tmp_path):
    assets = holdout[-1]
    replacement = tmp_path / "different.mkv"
    replacement.write_bytes(b"generated replacement")
    assets["main"]["video"] = str(replacement)
    with pytest.raises(ValueError, match="checksum differs"):
        run_holdout(*holdout, SyntheticTracker())


def test_rejects_frame_index_that_mismatches_decoded_pts(holdout):
    manifest, decoded, _, _ = holdout
    decoded["views"][0]["pts"][72] += 1
    manifest["matches"][0]["views"][0]["windows"][0]["exposures"][5][1] += 1
    with pytest.raises(ValueError, match="decoded integer PTS or time base differs"):
        run_holdout(*holdout, SyntheticTracker())


def test_limits_native_context_before_decode(holdout):
    with pytest.raises(ValueError, match="exceeds max_samples"):
        run_holdout(*holdout, SyntheticTracker(), max_samples=11)


def test_rejects_annotations_from_another_revision_before_opening_assets(holdout):
    manifest, decoded, annotations, _ = holdout
    annotations["dataset_revision"] = "obsolete"
    with pytest.raises(ValueError, match="same dataset revision"):
        run_holdout(manifest, decoded, annotations, {}, SyntheticTracker())


def test_native_context_matches_a_later_transport_stream_window(tmp_path):
    if not shutil.which(ffmpeg_bin()) or not shutil.which(ffprobe_bin()):
        pytest.skip("requires FFmpeg and ffprobe")
    path = tmp_path / "synthetic.ts"
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error", "-f", "lavfi", "-i",
        "testsrc2=size=64x48:rate=30", "-t", "8", "-c:v", "libx264", "-g", "120", str(path),
    ], check=True)
    index = index_view("main", path)
    ticks = index["pts"]
    expected = tuple(ticks[68:78])
    window = {
        "context_pts": [ticks[68], ticks[78]],
        "exposures": list(enumerate(expected, start=68)),
    }
    decoded, _, frames = decode_native_context(path, index, window, max_samples=len(expected))
    assert decoded == expected
    assert frames.shape == (len(expected), 48, 64, 3)


def test_rejects_stale_scoring_bounds_with_the_same_revision(holdout):
    manifest, decoded, annotations, assets = holdout
    annotations = json.loads(json.dumps(annotations))
    window = manifest["matches"][0]["views"][0]["windows"][0]
    new_start = decoded["views"][0]["pts"][71]
    window["scoring_pts"][0] = new_start
    for intervals in window["reviewed"].values():
        intervals[0][0] = new_start
    with pytest.raises(ValueError, match="annotation export differs from the manifest"):
        run_holdout(manifest, decoded, annotations, assets, SyntheticTracker())


def test_rejects_a_media_origin_that_differs_from_the_asset(holdout):
    manifest, decoded, _, assets = holdout
    view = manifest["matches"][0]["views"][0]
    view["media_zero_pts"] -= 1
    decoded["views"][0]["media_zero_pts"] = view["media_zero_pts"]
    annotations = export_annotations(manifest, (), decoded_index=decoded)
    with pytest.raises(ValueError, match="local video clock differs from the holdout asset"):
        run_holdout(manifest, decoded, annotations, assets, SyntheticTracker())
