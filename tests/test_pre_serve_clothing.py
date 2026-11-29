"""Clothing-only identity through light changes and rule-driven end swaps."""

from pathlib import Path

import pytest

from benchmarks.eval_pre_serve_clothing import clip, correct_count, setup
from opencourtvision.labels.points import load_point_labels
from opencourtvision.players.tracker import IDTracker
from opencourtvision.scoring.formats import get_format
from opencourtvision.scoring.rules import advance, initial_state


@pytest.mark.parametrize("per_side", [1, 2])
def test_single_tap_keeps_ids_across_swaps_and_colour_outliers(per_side):
    tracker = IDTracker(cues=("motion", "colour_box"), pre_serve_clothing=True)
    seed = setup(per_side)
    mapping = tracker.init_from_tap(seed, 0)
    assert mapping[0] == "A1"
    assert mapping == {i: d["_true"] for i, d in enumerate(seed["dets"])}
    for point, end in enumerate((0, 1, 0, 1), 1):
        frames = clip(point, end, per_side, point * 10)
        predictions, margins = tracker.point(frames)
        assert correct_count(frames, predictions) == len(frames) * per_side * 2
        assert all(margin > 0 for row in margins for margin in row.values())


def test_setup_needs_complete_lineup_and_colour_clears_at_match_end():
    tracker = IDTracker(cues=("motion", "colour_box"), pre_serve_clothing=True)
    frame = setup(2)
    absent = {**frame, "dets": frame["dets"][:-1]}
    with pytest.raises(ValueError, match="detections per side"):
        tracker.init_from_tap(absent, 0)
    frame["dets"][1]["colour_box"] = [float("nan")]
    tracker.init_from_tap(frame, 0)
    assert not any(tracker.tmpl.values()) and tracker._recent_players
    tracker.end_match()
    assert not tracker.anchor and not tracker._recent_players and not any(tracker.tmpl.values())


def test_no_pre_serve_majority_withholds_the_clothing_cue():
    tracker = IDTracker(cues=("motion", "colour_box"), pre_serve_clothing=True)
    tracker.init_from_tap(setup(1), 0)
    frames = clip(1, 1, 1, 10)
    for frame in frames[:3]:
        for detection in frame["dets"]:
            detection["colour_box"] = None
    predictions, margins = tracker.point(frames)
    assert not any(predictions)
    assert not any(margins)


def test_generated_lineups_follow_committed_match_a_rule_replay():
    fixture = Path(__file__).parent / "fixtures" / "match_a_timing.json"
    points = [row for row in load_point_labels(fixture).segments if row.kind == "point"][:30]
    fmt = get_format("tennis", "advantage")
    state = initial_state(fmt)
    tracker = IDTracker(cues=("motion", "colour_box"), pre_serve_clothing=True)
    tracker.init_from_tap(setup(1), 0)
    observed_ends = []
    expected_ends = []
    for point in points:
        frames = clip(point.idx, state.ends, 1, point.start)
        predicted = tracker.run(frames)
        observed_ends.append(next(frames[5]["dets"][i]["side"] for i, slot in predicted[5].items() if slot == "A1"))
        expected_ends.append(state.ends)
        state = advance(state, point.winner, fmt)
    assert observed_ends == expected_ends
    assert sum(a != b for a, b in zip(observed_ends, observed_ends[1:])) >= 2


def test_a_far_side_tap_assigns_a1_without_a_starting_team_label():
    tracker = IDTracker(cues=("court", "motion", "colour_box"), pre_serve_clothing=True)
    seed = setup(1)
    del seed["near_team"]
    assert tracker.init_from_tap(seed, 1)[1] == "A1"

    frames = clip(1, 1, 1, 10)
    for frame in frames:
        del frame["near_team"]
    predictions, _ = tracker.point(frames)
    assert predictions[5] == {0: "B1", 1: "A1"}
    assert frames[5]["dets"][1]["side"] == 0


def test_matching_kits_keep_recent_tracks_and_withhold_after_a_gap():
    tracker = IDTracker(cues=("court", "motion", "colour_box"), pre_serve_clothing=True)
    seed = setup(2)
    same = seed["dets"][0]["colour_box"]
    for d in seed["dets"]:
        d["colour_box"] = same
    tracker.init_from_tap(seed, 0)
    for point, start in ((1, 0.5), (2, 1.8), (3, 20)):
        frames = clip(point, 0, 2, start, corrupt=False)
        for frame in frames:
            for d in frame["dets"]:
                d["colour_box"] = same
        predictions, _ = tracker.point(frames)
        if point < 3:
            assert correct_count(frames, predictions) == 48
        else:
            assert not any(predictions)


@pytest.mark.parametrize("conflict", [False, True])
def test_serve_role_can_disambiguate_kits_but_withholds_on_conflict(conflict):
    tracker = IDTracker(cues=("court", "motion", "colour_box", "role_pos"), pre_serve_clothing=True)

    def mark_role(frame):
        frame.update(set=0, server="A", parity=0, rside=0)
        frame["dets"][0].update(role_pos="srv", p_role_pos=1)
        frame["dets"][2].update(role_pos="rcv", p_role_pos=1)

    seed = setup(2)
    seed["serve"] = True
    mark_role(seed)
    tracker.init_from_tap(seed, 0)
    frames = clip(1, 0, 2, 20, corrupt=False)
    for frame in frames:
        if not conflict:
            for d in frame["dets"]:
                d["colour_box"] = seed["dets"][0]["colour_box"]
            continue
        for first, second in ((0, 1), (2, 3)):
            a, b = frame["dets"][first], frame["dets"][second]
            a["colour_box"], b["colour_box"] = b["colour_box"], a["colour_box"]
    mark_role(frames[5])
    predictions, _ = tracker.point(frames)
    if conflict:
        assert not any(predictions)
    else:
        assert correct_count(frames, predictions) == 48
