"""Selective publication uses the rules engine after each retained winner."""

import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from opencourtvision.api.match_report import LockedScoreError, apply_decoder_winners, load_schema
from opencourtvision.scoring.decoder import ScoreConflict, decode
from opencourtvision.scoring.formats import get_format
from opencourtvision.scoring.rules import PointEvidence

FIXTURE = Path(__file__).resolve().parents[1] / "examples/match_report_v2/tennis_singles.json"
TENNIS = replace(get_format("tennis", "advantage"), tiebreak_to=10)


def validate_published(result):
    schema = load_schema()
    Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/published_score"}).validate(result["published"])


def case():
    scoring = json.loads(FIXTURE.read_text())["scoring"]
    scoring["published"]["points"] = scoring["published"]["points"][:4]
    scoring["user_overrides"] = []
    for field in ("final_sets", "final_games"):
        scoring["published"][field].update(source="model", locked=False)
    rows = scoring["published"]["points"]
    ids = [row["point_id"] for row in rows]
    decoded = decode([
        PointEvidence(p_a=0.95), PointEvidence(p_a=0.52),
        PointEvidence(p_a=0.05), PointEvidence(p_point=0.001),
    ], TENNIS, first_server="A", ends0=0)
    return scoring, ids, decoded


def test_unsure_winner_keeps_before_and_later_point_replays_from_that_state():
    scoring, ids, decoded = case()
    original = copy.deepcopy(scoring)
    result = apply_decoder_winners(scoring, decoded, point_ids=ids, fmt=TENNIS, min_winner_confidence=0.8)

    first, unsure, later, skip = result["published"]["points"]
    assert first["after"]["points"] == [1, 0]
    assert unsure["winner"]["state"] == "unsure" and unsure["winner"]["value"] is None
    assert unsure["before"] == first["after"]
    assert unsure["after"]["state"] == "abstain" and unsure["after"]["points"] is None
    assert later["before"] == first["after"]
    assert later["after"]["points"] == [1, 1]
    assert skip["winner"]["state"] == skip["before"]["state"] == skip["after"]["state"] == "abstain"
    assert result["published"]["final_sets"]["state"] == "abstain"
    assert result["automatic"] == original["automatic"]
    for source, updated in zip(original["published"]["points"], result["published"]["points"], strict=True):
        assert updated["server_team"] == source["server_team"]
        assert updated["server_player_id"] == source["server_player_id"]
    assert scoring == original
    validate_published(result)


def test_locked_winner_is_replayed_even_when_below_the_threshold():
    scoring, ids, decoded = case()
    expected_lock = dict(value="B", source="user", locked=True, state="measured", confidence=1.0)
    scoring["published"]["points"][1]["winner"] = expected_lock
    scoring["user_overrides"] = [{
        "id": "confirmation", "scope": "point_winner", "point_id": ids[1],
        "source": "user", "locked": True, "value": "B", "model_value_at_lock": "A",
    }]
    final_lock = dict(value=[2, 0], source="user", locked=True, state="measured", confidence=1.0)
    scoring["published"]["final_sets"] = final_lock
    result = apply_decoder_winners(scoring, decoded, point_ids=ids, fmt=TENNIS, min_winner_confidence=0.8)

    assert result["published"]["points"][1]["winner"] == expected_lock
    assert result["published"]["points"][1]["after"]["points"] == [1, 1]
    assert result["published"]["points"][2]["after"]["points"] == [1, 2]
    assert result["published"]["final_sets"] == final_lock
    assert result["user_overrides"] == scoring["user_overrides"]
    validate_published(result)


def test_rejects_reordered_point_ids_and_keeps_inconsistent_snapshot_lock_intact():
    scoring, ids, decoded = case()
    with pytest.raises(ValueError, match="chronological"):
        apply_decoder_winners(scoring, decoded, point_ids=ids[::-1], fmt=TENNIS, min_winner_confidence=0.8)

    locked = scoring["published"]["points"][2]["before"]
    locked.update(source="user", locked=True, points=[4, 3])
    original = copy.deepcopy(scoring)
    with pytest.raises(LockedScoreError, match="before"):
        apply_decoder_winners(scoring, decoded, point_ids=ids, fmt=TENNIS, min_winner_confidence=0.8)
    assert scoring == original


def test_impossible_decoder_constraints_still_raise_score_conflict():
    with pytest.raises(ScoreConflict) as error:
        decode([PointEvidence(confirmed="A")], TENNIS, final=(2, 0))
    assert isinstance(error.value.conflicts, list)


def test_completes_unambiguous_match_and_accepts_exact_threshold_probability():
    scoring, _, _ = case()
    scoring["published"]["points"] = json.loads(FIXTURE.read_text())["scoring"]["published"]["points"][:8]
    for row in scoring["published"]["points"]:
        for field in ("winner", "before", "after"):
            row[field].update(source="model", locked=False)
    fmt = replace(TENNIS, games_per_set=1, sets_to_win=1)
    scoring["format"].update(games_per_set=1, sets_to_win=1)
    ids = [point["point_id"] for point in scoring["published"]["points"]]
    result = decode([PointEvidence(confirmed="A")] * 8, fmt, first_server="A", ends0=0)
    assert result.states[-1].done
    boundary = 0.8
    result = replace(result, confidence=[boundary] * 8)
    projected = apply_decoder_winners(scoring, result, point_ids=ids, fmt=fmt, min_winner_confidence=boundary)
    rows = projected["published"]["points"]
    assert all(point["winner"]["state"] == "measured" for point in rows)
    assert rows[-1]["after"]["done"]
    assert projected["published"]["final_sets"]["value"] == [1, 0]
    validate_published(projected)
