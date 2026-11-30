"""Synthetic serve sequences with the evidence available at contact."""

import json

import pytest

from opencourtvision.cli.ocv import main
from opencourtvision.scoring.serve_sequence import classify_serve_attempts


def attempt(t_s, side="deuce", server="A", **evidence):
    return {"t_s": t_s, "side": side, "server": server, **evidence}


def test_lets_repeat_the_current_attempt_and_faults_advance_it():
    rows = [
        attempt(1, let=True),
        attempt(5, serve_in=False),
        attempt(9, let=True, serve_in=True),
        attempt(13, hits=1, receiver_swing=False),
        attempt(25, side="ad", serve_in=True, hits=1, receiver_swing=False),
        attempt(37, serve_in=False),
        attempt(42, serve_in=True),
    ]
    expected = [
        (1, "let", False), (1, "fault", False), (2, "let", False),
        (2, "double_fault", True), (1, "in_play", True),
        (1, "fault", False), (2, "in_play", True),
    ]
    actual = classify_serve_attempts(rows)
    assert [(row["attempt"], row["outcome"], row["point_resolved"]) for row in actual] == expected
    assert all(row["sequence_issue"] is None for row in actual)


def test_let_replay_must_use_the_same_court_even_on_a_first_serve():
    rows = [attempt(1, let=True), attempt(7, side="ad", serve_in=True)]
    _, result = classify_serve_attempts(rows)
    assert result["sequence_issue"] == "retry_changed_court"


def test_landing_evidence_can_confirm_second_fault_even_with_a_receiver_swing():
    rows = [attempt(1, serve_in=False), attempt(9, serve_in=False, receiver_swing=True)]
    assert classify_serve_attempts(rows)[-1]["outcome"] == "double_fault"


def test_repeat_court_is_invalid_outside_tiebreak_after_a_resolved_point():
    rows = [attempt(1, serve_in=True), attempt(9, serve_in=False), attempt(15, side="ad", serve_in=True)]
    _, illegal, recovery = classify_serve_attempts(rows)
    assert (illegal["outcome"], illegal["sequence_issue"]) == ("invalid", "repeated_court")
    assert illegal["attempt"] is None
    assert recovery["attempt"] == 1


def test_repeat_court_allowed_when_marked_as_tiebreak():
    rows = [attempt(1, tiebreak=True, serve_in=True), attempt(10, tiebreak=True, serve_in=True)]
    assert [row["outcome"] for row in classify_serve_attempts(rows)] == ["in_play", "in_play"]


@pytest.mark.parametrize("retry", [attempt(9, side="ad"), attempt(9, server="B"), attempt(9, tiebreak=True)])
def test_retry_cannot_carry_a_fault_to_another_court_or_tiebreak_state(retry):
    _, result = classify_serve_attempts([attempt(1, serve_in=False), retry])
    assert (result["attempt"], result["outcome"], result["sequence_issue"]) == (
        1, "abstain", "retry_changed_court",
    )


def test_retry_at_twenty_seconds_cannot_confirm_a_double_fault():
    _, result = classify_serve_attempts([
        attempt(1, serve_in=False), attempt(21, hits=1, receiver_swing=False),
    ])
    assert (result["attempt"], result["outcome"], result["sequence_issue"]) == (None, "abstain", "retry_gap")


def test_retry_one_sound_requires_explicit_no_swing():
    _, result = classify_serve_attempts([attempt(1, serve_in=False), attempt(10, hits=1)])
    assert (result["attempt"], result["outcome"], result["point_resolved"]) == (2, "abstain", None)


def test_ambiguous_first_serve_cannot_promote_next_observation_to_second_serve():
    rows = [attempt(1, hits=1, receiver_swing=False), attempt(9, serve_in=False),
            attempt(18, side="ad", serve_in=True)]
    actual = classify_serve_attempts(rows)
    assert [row["attempt"] for row in actual] == [1, None, 1]
    assert [row["outcome"] for row in actual] == ["abstain", "abstain", "in_play"]
    assert actual[-1]["sequence_issue"] is None


@pytest.mark.parametrize("rows", [
    [attempt(1), attempt(1)], [attempt(float("inf"))], [attempt(1, side="unknown")],
    [attempt(1, serve_in="false")], [attempt(1, hits=True)], [attempt(1, tiebreak=None)],
])
def test_reject_malformed_observations(rows):
    with pytest.raises(ValueError, match="serve attempt"):
        classify_serve_attempts(rows)


def test_ocv_command_reads_attempts_and_outputs_classifications(tmp_path, capsys):
    path = tmp_path / "attempts.json"
    path.write_text(json.dumps({"attempts": [attempt(1, serve_in=False), attempt(9, serve_in=False)]}))
    main(["serve-attempts", str(path)])
    assert [row["outcome"] for row in json.loads(capsys.readouterr().out)] == ["fault", "double_fault"]
