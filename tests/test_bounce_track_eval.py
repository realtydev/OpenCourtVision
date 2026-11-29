import copy

import pytest

from benchmarks.eval_bounce_tracks import evaluate_clip, score_events, synthetic_clip


def test_bounce_match_is_one_to_one_and_prioritizes_bounces_before_racket_negatives():
    bounce = [(1.0, 3, 5), (2.0, 4, 19), (3.0, 1, 20)]
    predicted = [(1.125, 3, 5), (1.0, 3, 5), (2.0, 4.1, 19), (2.1, 2, 5), (2.11, 3, 5)]
    score = score_events(predicted, bounce, [1.0, 2.1], 0.125)
    assert (score["tp"], score["fp"], score["fn"]) == (2, 3, 1)
    assert score["false_bounces_near_racket"] == 3
    assert score["racket_contacts_with_false_bounce"] == 2
    assert score["by_side"]["near"]["time_mae_ms"] == 0
    assert score["by_side"]["far"]["recall"] == 0.5
    assert score["by_side"]["far"]["ground_mae_cm"] == pytest.approx(10)
    boundary = score_events(predicted[:1], bounce[:1], [], 0.125)
    assert boundary["tp"] == 1
    assert score_events(predicted[:1], bounce[:1], [], 0.124)["tp"] == 0


def test_paired_fit_reports_the_effect_of_lost_detections():
    clip = synthetic_clip(1)
    clip["predicted"] = [None] * len(clip["labelled"])
    output = evaluate_clip(clip, [0.08])
    labelled, predicted = output["labelled"]["scores"][0], output["predicted"]["scores"][0]
    assert labelled["by_side"]["near"]["recall"] == 1.0
    assert predicted["tp"] == 0 and predicted["fn"] == len(clip["bounces"])
    assert predicted["precision"] is None
    invalid = copy.copy(clip)
    invalid["predicted"] = clip["predicted"][:-1]
    with pytest.raises(ValueError, match="same source frames"):
        evaluate_clip(invalid, [0.08])
