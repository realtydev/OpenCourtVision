"""Serialize legal score states into MatchReport v2 score snapshots."""

import pytest
from jsonschema import Draft202012Validator

from opencourtvision.api.match_report import load_schema
from opencourtvision.scoring.formats import get_format
from opencourtvision.scoring.report import abstain_score_snapshot, describe_score_snapshot
from opencourtvision.scoring.rules import ScoreState, advance, initial_state


def test_last_point_and_terminal_tennis_snapshots():
    fmt = get_format("tennis")
    state = ScoreState(sets=(1, 0), games=(5, 3), pts=(3, 0), server="B")
    before = describe_score_snapshot(state, fmt, source="user", confidence=1.0)
    assert before["call"] == "0-40" and before["points"] == [3, 0]
    assert before["server_team"] == "B" and before["serve_side"] == "ad"
    assert before["break_point"] and before["set_point"] and before["match_point"]
    assert before["locked"] and before["confidence"] == 1.0

    after = describe_score_snapshot(advance(state, "A", fmt), fmt, confidence=0.87654)
    assert after["sets"] == [2, 0] and after["call"] == "0-0" and after["done"]
    assert not after["game_point"] and not after["break_point"] and not after["match_point"]
    assert after["serve_side"] is None and not after["locked"] and after["confidence"] == 0.8765


def test_padel_deciding_and_abstain_snapshots_validate():
    schema = load_schema()
    validator = Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/score_snapshot"})
    fmt = get_format("padel", "fip_star_point")
    state = initial_state(fmt)
    for winner in "AAABBBABAB":
        state = advance(state, winner, fmt)
    star = describe_score_snapshot(state, fmt)
    assert (star["call"], star["deciding_point"], star["deuce_index"], star["serve_side"]) == (
        "deuce 3", "star_point", 3, None,
    )
    blank = abstain_score_snapshot()
    assert blank["state"] == "abstain" and blank["confidence"] == 0.0 and not blank["locked"]
    assert blank["call"] is None and blank["sets"] is None and blank["server_team"] is None
    validator.validate(star)
    validator.validate(blank)


def test_snapshot_rejects_formats_outside_match_report_v2():
    fmt = get_format("pickleball")
    with pytest.raises(ValueError, match="tennis and padel"):
        describe_score_snapshot(initial_state(fmt), fmt)
