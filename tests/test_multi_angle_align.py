"""Structural drop-in alignment with generated audio and invented match points."""

import subprocess
from pathlib import Path

import numpy as np
import pytest
from scipy.io import wavfile

from opencourtvision.api.engine import clips_for
from opencourtvision.detection import audio
from opencourtvision.ffmpeg import ffmpeg_bin
from opencourtvision.multi_angle.align import align_drop_in
from opencourtvision.multi_angle.choose import choose_angles
from opencourtvision.multi_angle.import_dropin import import_drop_in
from opencourtvision.multi_angle.timeline import load_timeline, validate_timeline
from opencourtvision.synthetic import SR, render_audio

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "multi_angle" / "match.v0.json"


@pytest.fixture
def primary():
    timeline = load_timeline(EXAMPLE)
    timeline["sources"] = timeline["sources"][:1]
    timeline["coverage"] = timeline["coverage"][:1]
    timeline["coverage"][0]["t1"] = 200.0
    return timeline


def _recording(tmp_path, onsets=(4.1, 5.2, 6.3), duration_s=10.5):
    path = tmp_path / "sideline.wav"
    samples = render_audio(onsets, duration_s, seed=7)
    wavfile.write(path, SR, (samples * 32767).astype(np.int16))
    return duration_s


def _import(primary, duration_s, *, captured_at="2026-11-28T14:02:36.750Z", hint=None):
    return import_drop_in(primary, "$OCV_DATA/sideline.wav", captured_at=captured_at, duration_s=duration_s, point_id=hint)


def _point(point_id, first, last, hits):
    return dict(id=point_id, first_hit=first, last_hit=last, hits=hits)


def test_unique_rally_snaps_from_local_audio_and_feeds_the_point_chooser(primary, tmp_path, monkeypatch):
    monkeypatch.setenv("OCV_DATA", str(tmp_path))
    imported = _import(primary, _recording(tmp_path))
    points = [
        _point("p-6", 22, 24.2, 4),            # nearby, correct duration, wrong hit count
        _point("p-7", 31.1, 33.3, 3),
        _point("p-8", 42.5, 45.8, 3),          # nearby, correct hit count, wrong duration
        _point("p-9", 63, 65.2, 3),            # exact signature outside the coarse-time window
    ]
    clips = clips_for(points)
    opened = []
    load = audio.load_audio

    def load_drop_in(path, *, local_only, preserve_media_clock):
        assert local_only and preserve_media_clock
        opened.append(Path(path))
        assert Path(path) == tmp_path / "sideline.wav"
        return load(path, local_only=local_only, preserve_media_clock=preserve_media_clock)

    monkeypatch.setattr(audio, "load_audio", load_drop_in)
    result = align_drop_in(imported, "drop-in-1", points, clips)

    assert opened == [tmp_path / "sideline.wav"]
    assert result["state"] == "confident" and result["reason"] == "unique_rally"
    assert result["point_id"] == "p-7" and result["candidate_point_ids"] == ["p-7"]
    assert result["snapped"]
    source = result["timeline"]["sources"][-1]
    assert source["offset_s"] == pytest.approx(27.0, abs=0.05)
    assert source["sync"]["method"] == "capture_time+structural_snap"
    assert source["sync"]["residual_ms"] == pytest.approx((source["offset_s"] - 25.75) * 1000)
    assert "confidence" not in source["sync"]
    assert result["whole_point_ids"] == ["p-7"]
    assert result["partial_point_ids"] == []
    assert result["angle_choices"]["p-7"] == "drop-in-1"
    assert result["timeline"]["coverage"][-1]["t1"] == pytest.approx(source["offset_s"] + 10.5)
    assert validate_timeline(result["timeline"]) == result["timeline"]
    assert imported["sources"][-1]["offset_s"] == 25.75
    assert align_drop_in(result["timeline"], "drop-in-1", points, clips) == result


def test_ambiguous_rally_keeps_coarse_coverage_and_hint_chooses_either_signature(primary, tmp_path, monkeypatch):
    monkeypatch.setenv("OCV_DATA", str(tmp_path))
    duration_s = _recording(tmp_path)
    points = [_point("p-7", 31.1, 33.3, 3), _point("p-8", 42.5, 44.7, 3)]
    clips = clips_for(points)
    imported = _import(primary, duration_s)
    result = align_drop_in(imported, "drop-in-1", points, clips)

    assert result["state"] == "unsure" and result["reason"] == "ambiguous"
    assert result["point_id"] is None and result["candidate_point_ids"] == ["p-7", "p-8"]
    assert not result["snapped"]
    assert result["timeline"]["sources"][-1] == imported["sources"][-1]
    assert result["whole_point_ids"] == ["p-7"]
    assert choose_angles(clips, result["timeline"])["p-7"] == "drop-in-1"
    assert set(result["angle_choices"].values()) == {"fence-near"}

    hinted = _import(primary, duration_s, hint="p-8")
    resolved = align_drop_in(hinted, "drop-in-1", points, clips)
    assert resolved["state"] == "confirmed" and resolved["reason"] == "user_hint"
    assert resolved["point_id"] == "p-8" and resolved["snapped"]
    assert resolved["timeline"]["sources"][-1]["offset_s"] == pytest.approx(38.4, abs=0.05)
    assert resolved["angle_choices"] == {"p-7": "fence-near", "p-8": "drop-in-1"}


def test_hint_for_actual_partial_recording_preserves_coarse_placement(primary, tmp_path, monkeypatch):
    monkeypatch.setenv("OCV_DATA", str(tmp_path))
    duration_s = _recording(tmp_path, onsets=(1.2,), duration_s=4.0)
    imported = _import(primary, duration_s, captured_at="2026-11-28T14:02:43.100Z", hint="p-7")
    points = [_point("p-7", 31.1, 33.3, 3)]
    result = align_drop_in(imported, "drop-in-1", points, clips_for(points))

    assert result["state"] == "confirmed" and result["point_id"] == "p-7"
    assert not result["snapped"] and result["candidate_point_ids"] == []
    assert result["timeline"]["sources"][-1] == imported["sources"][-1]
    row = result["timeline"]["coverage"][-1]
    assert (row["t0"], row["t1"]) == pytest.approx((32.1, 36.1))
    assert row["point_ids"] == ["p-7"]
    assert result["whole_point_ids"] == [] and result["partial_point_ids"] == ["p-7"]
    assert result["angle_choices"] == {"p-7": "fence-near"}


def test_complete_rally_can_snap_while_missing_the_whole_point_pre_roll(primary, tmp_path, monkeypatch):
    monkeypatch.setenv("OCV_DATA", str(tmp_path))
    duration_s = _recording(tmp_path, onsets=(1.0, 2.1, 3.2), duration_s=6.0)
    imported = _import(primary, duration_s, captured_at="2026-11-28T14:02:40Z")
    points = [_point("p-7", 31.1, 33.3, 3)]
    result = align_drop_in(imported, "drop-in-1", points, clips_for(points))

    assert result["state"] == "confident" and result["snapped"]
    assert result["timeline"]["sources"][-1]["offset_s"] == pytest.approx(30.1, abs=0.05)
    assert result["whole_point_ids"] == [] and result["partial_point_ids"] == ["p-7"]
    assert result["angle_choices"] == {"p-7": "fence-near"}


@pytest.mark.parametrize(
    ("onsets", "reason"),
    [((), "no_usable_rally"), ((4.1, 5.2), "no_match"), ((0.15, 1.25), "no_usable_rally"),
     ((0.8, 1.9, 9.3, 10.4), "no_usable_rally")],
)
def test_unusable_or_incompatible_audio_is_not_mapped(primary, tmp_path, monkeypatch, onsets, reason):
    monkeypatch.setenv("OCV_DATA", str(tmp_path))
    imported = _import(primary, _recording(tmp_path, onsets=onsets, duration_s=12.0))
    points = [_point("p-7", 31.1, 33.3, 3)]
    result = align_drop_in(imported, "drop-in-1", points, clips_for(points))

    assert result["state"] == "unsure" and result["reason"] == reason
    assert result["point_id"] is None and not result["snapped"]
    assert result["timeline"]["sources"][-1] == imported["sources"][-1]
    assert result["angle_choices"] == {"p-7": "fence-near"}


def test_hint_without_matching_signature_cannot_snap_even_when_geometrically_whole(primary, tmp_path, monkeypatch):
    monkeypatch.setenv("OCV_DATA", str(tmp_path))
    imported = _import(primary, _recording(tmp_path, onsets=(4.1, 5.2)), hint="p-7")
    points = [_point("p-7", 31.1, 33.3, 3)]
    result = align_drop_in(imported, "drop-in-1", points, clips_for(points))

    assert result["point_id"] == "p-7" and result["state"] == "confirmed"
    assert not result["snapped"] and result["whole_point_ids"] == ["p-7"]
    assert result["angle_choices"] == {"p-7": "fence-near"}


def test_choices_ignore_other_capture_time_only_imports(primary, tmp_path, monkeypatch):
    monkeypatch.setenv("OCV_DATA", str(tmp_path))
    duration_s = _recording(tmp_path)
    primary = import_drop_in(primary, "another.wav", captured_at="2026-11-28T14:02:36.750Z", duration_s=duration_s)
    imported = _import(primary, duration_s)
    points = [_point("p-7", 31.1, 33.3, 3), _point("p-8", 42.5, 44.7, 3)]
    result = align_drop_in(imported, "drop-in-2", points, clips_for(points))

    assert result["state"] == "unsure"
    assert result["timeline"]["sources"] == imported["sources"]
    assert result["angle_choices"] == {"p-7": "fence-near", "p-8": "fence-near"}


def test_missing_drop_in_audio_preserves_coarse_coverage(primary, tmp_path, monkeypatch):
    monkeypatch.setenv("OCV_DATA", str(tmp_path))
    imported = _import(primary, 10.5)
    points = [_point("p-7", 31.1, 33.3, 3)]
    result = align_drop_in(imported, "drop-in-1", points, clips_for(points))

    assert result["state"] == "unsure" and result["reason"] == "audio_unavailable"
    assert result["whole_point_ids"] == ["p-7"]
    assert result["angle_choices"] == {"p-7": "fence-near"}


def test_delayed_audio_in_mov_snaps_on_the_video_clock(primary, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _recording(tmp_path, onsets=(3.7, 4.8, 5.9), duration_s=10.1)
    subprocess.run([
        ffmpeg_bin(), "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=10:d=10.5",
        "-itsoffset", "0.4", "-i", "sideline.wav", "-c:v", "mpeg4", "-c:a", "pcm_s16le",
        "sideline.mov",
    ], check=True)
    imported = import_drop_in(primary, "sideline.mov", captured_at="2026-11-28T14:02:36.750Z", duration_s=10.5)
    points = [_point("p-7", 31.1, 33.3, 3)]
    result = align_drop_in(imported, "drop-in-1", points, clips_for(points))

    assert result["state"] == "confident"
    assert result["timeline"]["sources"][-1]["offset_s"] == pytest.approx(27.0, abs=0.05)


def test_local_audio_decode_restricts_ffmpeg_input_protocols(monkeypatch):
    invocations = []

    def run(args, *, check):
        assert check
        invocations.append(args)

    monkeypatch.setattr(audio.subprocess, "run", run)
    audio.extract_wav("recording.mov", "rally.wav", local_only=True)
    audio.extract_wav("recording.mov", "rally.wav")

    local, default = invocations
    assert local[local.index("-i") - 2:local.index("-i") + 2] == [
        "-protocol_whitelist", "file", "-i", "recording.mov",
    ]
    assert "-protocol_whitelist" not in default
