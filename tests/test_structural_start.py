"""Validate structural advice from synthetic tennis point observations."""

import json

import pytest

from benchmarks.eval_structural_start import CASES, opening
from opencourtvision.cli import match_start
from opencourtvision.detection.structural_start import structural_match_start


@pytest.mark.parametrize("name", CASES)
def test_opening_start_recovers_fast_slow_and_long_warmup_fixtures(name):
    truth, spacing = CASES[name]
    result = structural_match_start(opening(truth, spacing))
    assert abs(result["start_s"] - truth) <= 30


@pytest.mark.parametrize(("index", "field", "value"), [
    (-1, "ends", 0),
    (-1, "server", "B"),
    (-1, "side", "ad"),
    (-2, "ends", None),
    (-2, "side", "deuce"),
])
def test_incomplete_or_inconsistent_opening_is_withheld(index, field, value):
    observations = opening(84, 18)
    observations[index][field] = value
    assert structural_match_start(observations) is None


@pytest.mark.parametrize("enabled", [True, False])
def test_cli_preserves_audio_estimate_and_reports_structural_advice(tmp_path, monkeypatch, enabled):
    source = tmp_path / "observations.json"
    source.write_text(json.dumps(opening(84, 18)), encoding="utf-8")
    result = tmp_path / "result.json"
    monkeypatch.setattr(match_start, "estimate_match_start",
                        lambda *args: {"estimate_s": 109, "_groups": [], "rhythm_table": []})
    options = ["--structural-observations", str(source)] if enabled else []
    match_start.main(["unused.wav", "--out", str(result), *options])
    output = json.loads(result.read_text())
    assert output["estimate_s"] == 109
    if enabled:
        assert output["structural_start"]["start_s"] == 84
    else:
        assert "structural_start" not in output


def test_disordered_observations_are_rejected():
    rows = opening(84, 18)
    rows[-1]["t_s"] = rows[-2]["t_s"]
    with pytest.raises(ValueError, match="strictly increasing"):
        structural_match_start(rows)


@pytest.mark.parametrize("spacing", [17.9, 30.1])
def test_cadence_just_outside_bounds_is_withheld(spacing):
    assert structural_match_start(opening(84, spacing)) is None


def test_later_changeover_does_not_replace_missing_opening_game():
    # Video observations start in game two. The teams stay at their ends
    # between games two and three, then change ends after game three.
    rows = [
        {"t_s": (game_index * 4 + i) * 20, "server": server,
         "side": ("deuce", "ad")[i % 2], "ends": ends}
        for game_index, (server, ends) in enumerate((("B", 1), ("A", 1), ("B", 0)))
        for i in range(4)
    ]
    assert structural_match_start(rows) is None
