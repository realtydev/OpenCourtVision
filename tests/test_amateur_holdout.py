"""Offline manifest validation with generated matches and clocks."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from opencourtvision.labels.amateur_holdout import main, validate_manifest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "amateur_tennis_holdout"


@pytest.fixture
def documents():
    return tuple(json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
                 for name in ("manifest.synthetic.json", "decoded.synthetic.json"))


def test_generated_index_and_cli_have_deterministic_counts(documents, capsys):
    manifest, decoded = documents
    expected = {
        "development": {"matches": 1, "views": 2, "windows": 4},
        "validation": {"matches": 1, "views": 1, "windows": 2},
        "test": {"matches": 1, "views": 1, "windows": 2},
    }
    assert validate_manifest(manifest, decoded) == validate_manifest(manifest) == expected
    main([str(EXAMPLES / "manifest.synthetic.json"), "--decoded-index", str(EXAMPLES / "decoded.synthetic.json")])
    assert json.loads(capsys.readouterr().out) == {"decoded_index_checked": True, "splits": expected}


@pytest.mark.parametrize(("key", "message"), [
    ("recording_group_id", "recording group"),
    ("source_id", "source ID"),
    ("url", "source URL"),
    ("sha256", "asset checksum"),
])
def test_split_rejects_reused_capture_identity_even_under_a_different_match_id(documents, key, message):
    manifest, _ = documents
    development = manifest["matches"][0]["views"][1]
    test = manifest["matches"][-1]["views"][0]
    if key == "recording_group_id":
        test[key] = development[key]
    else:
        test["source"][key] = development["source"][key]
    with pytest.raises(ValueError, match=f"{message} crosses splits"):
        validate_manifest(manifest)


def test_same_match_cannot_be_listed_twice_in_different_splits(documents):
    manifest, _ = documents
    duplicate = deepcopy(manifest["matches"][0])
    duplicate["split"] = "test"
    manifest["matches"].append(duplicate)
    with pytest.raises(ValueError, match="duplicate ID fixture-development"):
        validate_manifest(manifest)


@pytest.mark.parametrize(("exposures", "message"), [
    ([[0, 1004], [0, 1037]], "consecutive ordinals"),
    ([[0, 1004], [2, 1090]], "consecutive ordinals"),
    ([[0, 1004], [1, 1004]], "increasing PTS"),
    ([[0, 999]], "outside the asset or context"),
])
def test_bad_source_exposures_fail_without_a_decoded_index(documents, exposures, message):
    manifest, _ = documents
    manifest["matches"][0]["views"][0]["windows"][0]["exposures"] = exposures
    with pytest.raises(ValueError, match=message):
        validate_manifest(manifest)


@pytest.mark.parametrize("problem", ["missing", "wrong_pts", "wrong_count", "wrong_clock"])
def test_decoded_index_verifies_exact_frames(documents, problem):
    manifest, decoded = documents
    view = manifest["matches"][0]["views"][0]
    if problem == "missing":
        view["windows"][0]["exposures"].pop(0)
    elif problem == "wrong_pts":
        decoded["views"][0]["pts"][0] += 1
    elif problem == "wrong_count":
        decoded["views"][0]["pts"].append(1189)
    else:
        decoded["views"][0]["time_base"] = [1, 30]
    with pytest.raises(ValueError, match="differs"):
        validate_manifest(manifest, decoded)


def test_adjacent_scoring_windows_reject_overlap_and_events_on_excluded_end(documents):
    manifest, _ = documents
    first, second = manifest["matches"][0]["views"][0]["windows"]
    second["scoring_pts"][0] -= 1
    with pytest.raises(ValueError, match="windows overlap"):
        validate_manifest(manifest)
    second["scoring_pts"][0] += 1
    first["events"][0]["possible_pts"][1] = first["scoring_pts"][1]
    with pytest.raises(ValueError, match="possible time must be inside scoring"):
        validate_manifest(manifest)


def test_exact_event_timestamp_must_fall_within_its_plausible_interval(documents):
    manifest, _ = documents
    contact = manifest["matches"][0]["views"][0]["windows"][0]["events"][0]
    contact["pts"] = contact["possible_pts"][1] + 1
    with pytest.raises(ValueError, match="timestamp must be inside possible time"):
        validate_manifest(manifest)



def test_overlapping_context_cannot_omit_an_exposure_known_from_another_window(documents):
    manifest, _ = documents
    second = manifest["matches"][0]["views"][0]["windows"][1]
    second["exposures"].pop(0)
    with pytest.raises(ValueError, match="context omits a source exposure"):
        validate_manifest(manifest)
