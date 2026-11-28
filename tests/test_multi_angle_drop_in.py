"""Drop-in imports using synthetic container and sidecar metadata."""

import json
import math
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from opencourtvision.multi_angle.import_dropin import import_drop_in
from opencourtvision.multi_angle.timeline import load_timeline

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "multi_angle" / "match.v0.json"


@pytest.fixture
def timeline():
    document = load_timeline(EXAMPLE)
    document["sources"] = document["sources"][:1]
    document["coverage"] = document["coverage"][:1]
    return document


def _mock_probe(monkeypatch, metadata):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs == {"capture_output": True, "check": True, "text": True}
        return CompletedProcess(command, 0, stdout=json.dumps({"format": metadata}))

    monkeypatch.setattr("opencourtvision.multi_angle.import_dropin.subprocess.run", run)
    monkeypatch.setenv("OCV_FFPROBE", "probe")
    return calls


@pytest.mark.parametrize("point_id", ["p-12", 12])
def test_sidecar_only_import_roundtrips_hint_and_negative_offset(timeline, point_id, tmp_path, monkeypatch):
    calls = _mock_probe(monkeypatch, {})
    captured_at = "2026-11-28T08:02:08.500-06:00"
    imported = import_drop_in(timeline, "clips/point.mov", captured_at=captured_at, duration_s=7.25, point_id=point_id)

    assert not calls
    assert imported["sources"][-1] == {
        "id": "drop-in-1",
        "role": "drop_in",
        "path": "clips/point.mov",
        "captured_at": captured_at,
        "offset_s": -2.5,
        "sync": {"method": "capture_time"},
        "user_hint": {"point_id": point_id},
    }
    assert imported["coverage"][-1] == {"source_id": "drop-in-1", "t0": -2.5, "t1": 4.75, "point_ids": None}
    assert imported["sources"][:-1] == timeline["sources"]
    assert imported["coverage"][:-1] == timeline["coverage"]
    assert imported["sources"][0] is not timeline["sources"][0]
    assert len(timeline["sources"]) == len(timeline["coverage"]) == 1
    destination = tmp_path / "match.json"
    destination.write_text(json.dumps(imported, allow_nan=False), encoding="utf-8")
    assert load_timeline(destination) == imported


def test_container_metadata_uses_one_local_probe(timeline, tmp_path, monkeypatch):
    calls = _mock_probe(monkeypatch, {"duration": "4.375000", "tags": {"creation_time": "2026-11-28T14:02:28Z"}})
    path = tmp_path / "point.mov"
    path.touch()
    monkeypatch.setenv("OCV_DATA", str(tmp_path))

    imported = import_drop_in(timeline, "$OCV_DATA/point.mov")

    assert calls == [[
        "probe", "-v", "error", "-protocol_whitelist", "file",
        "-show_entries", "format=duration:format_tags=creation_time", "-of", "json", "-i", str(path.resolve()),
    ]]
    assert imported["sources"][-1]["path"] == "$OCV_DATA/point.mov"
    assert imported["sources"][-1]["captured_at"] == "2026-11-28T14:02:28Z"
    assert imported["sources"][-1]["offset_s"] == 17.0
    assert imported["coverage"][-1]["t1"] == 21.375


@pytest.mark.parametrize(
    ("sidecar", "expected_offset", "expected_end"),
    [
        ({"captured_at": "2026-11-28T14:02:15Z"}, 4.0, 8.0),
        ({"duration_s": 5.0}, 2.0, 7.0),
    ],
)
def test_explicit_metadata_takes_precedence_per_field(timeline, tmp_path, monkeypatch, sidecar, expected_offset, expected_end):
    _mock_probe(monkeypatch, {"duration": "4.0", "tags": {"creation_time": "2026-11-28T14:02:13Z"}})
    monkeypatch.chdir(tmp_path)
    Path("point.mov").touch()

    imported = import_drop_in(timeline, Path("point.mov"), **sidecar)

    assert imported["sources"][-1]["offset_s"] == expected_offset
    assert imported["coverage"][-1]["t1"] == expected_end


def test_repeated_imports_have_distinct_source_ids(timeline):
    hints = {"captured_at": "2026-11-28T14:02:13Z", "duration_s": 4.0}
    first = import_drop_in(timeline, "first.mov", **hints)
    second = import_drop_in(first, "second.mov", **hints)

    assert [source["id"] for source in second["sources"]][-2:] == ["drop-in-1", "drop-in-2"]
    assert [coverage["source_id"] for coverage in second["coverage"]][-2:] == ["drop-in-1", "drop-in-2"]


def test_missing_container_capture_time_is_an_error(timeline, tmp_path, monkeypatch):
    _mock_probe(monkeypatch, {"duration": "4.0"})
    monkeypatch.chdir(tmp_path)
    Path("point.mov").touch()

    with pytest.raises(ValueError, match="captured_at is missing.*creation_time"):
        import_drop_in(timeline, "point.mov")


def test_invalid_container_duration_is_an_error(timeline, tmp_path, monkeypatch):
    _mock_probe(monkeypatch, {"duration": "N/A"})
    monkeypatch.chdir(tmp_path)
    Path("point.mov").touch()

    with pytest.raises(ValueError, match="duration_s is missing or invalid"):
        import_drop_in(timeline, "point.mov", captured_at="2026-11-28T14:02:13Z")


@pytest.mark.parametrize("duration", [0, -2, math.inf, math.nan])
def test_rejects_invalid_sidecar_duration(timeline, duration):
    with pytest.raises(ValueError, match="positive duration|finite number"):
        import_drop_in(timeline, "point.mov", captured_at="2026-11-28T14:02:13Z", duration_s=duration)


def test_rejects_invalid_primary_offset(timeline):
    timeline["sources"][0]["offset_s"] = 0.5
    with pytest.raises(ValueError, match="primary source offset_s must be zero"):
        import_drop_in(timeline, "point.mov", captured_at="2026-11-28T14:02:13Z", duration_s=4.0)


def test_rejects_naive_capture_time(timeline):
    with pytest.raises(ValueError, match="drop-in captured_at.*timezone"):
        import_drop_in(timeline, "point.mov", captured_at="2026-11-28T14:02:13", duration_s=4.0)


@pytest.mark.parametrize("path", ["https://example.com/point.mov", "file:point.mov", "/absolute/point.mov", "~/point.mov"])
def test_rejects_nonrelative_source_references_even_with_sidecar(timeline, path):
    with pytest.raises(ValueError, match="local and relative"):
        import_drop_in(timeline, path, captured_at="2026-11-28T14:02:13Z", duration_s=4.0)


def test_missing_local_file_does_not_launch_probe(timeline, tmp_path, monkeypatch):
    calls = _mock_probe(monkeypatch, {})
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="existing local file"):
        import_drop_in(timeline, "missing.mov")

    assert not calls


def test_data_path_cannot_probe_outside_its_root(timeline, tmp_path, monkeypatch):
    calls = _mock_probe(monkeypatch, {})
    data = tmp_path / "data"
    data.mkdir()
    (tmp_path / "outside.mov").touch()
    monkeypatch.setenv("OCV_DATA", str(data))

    with pytest.raises(ValueError, match="must resolve inside"):
        import_drop_in(timeline, "$OCV_DATA/../outside.mov")

    assert not calls
