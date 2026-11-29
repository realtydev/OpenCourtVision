#!/usr/bin/env python3
"""Validate public scoring labels offline and optionally grade winner predictions.

A predictions file is a JSON list of {idx, winner} rows for one video. A/B names
the winning team, "skip" marks a non-point, and a null or missing winner or row
abstains. Winner accuracy only grades A/B decisions on labeled true points.
"""

import argparse
import json
import math
import sys
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opencourtvision.labels.points import LabeledSegment, completed_set_score  # noqa: E402
from opencourtvision.scoring.rules import advance, initial_state  # noqa: E402


def _predictions(rows, labels):
    if not isinstance(rows, list):
        raise ValueError("predictions must be a JSON list")
    known = {segment.idx for segment in labels.segments}
    choices = {}
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict) or set(row) - {"idx", "winner"} or type(row.get("idx")) is not int:
            raise ValueError(f"prediction row {i} must have an integer idx and optional winner")
        idx, winner = row["idx"], row.get("winner")
        if idx not in known:
            raise ValueError(f"unknown prediction idx {idx}")
        if idx in choices:
            raise ValueError(f"duplicate prediction idx {idx}")
        if winner not in ("A", "B", "skip", None):
            raise ValueError(f"prediction idx {idx} winner must be A, B, skip, or null")
        choices[idx] = winner
    return choices


def _score_replay(labels, predictions, expected_score):
    report = dict(legal=None, status="insufficient_decisions", extra_played_indices=[], final_score=None, final_score_agrees=None)
    if any(winner is None for winner in predictions):
        return report

    # Build a new timeline from the supplied choices. Human winner labels,
    # score snapshots and server overrides never constrain this replay.
    segments = [
        LabeledSegment(
            idx=segment.idx, start=segment.start, end=segment.end,
            kind="non_point" if winner == "skip" else "point",
            winner=None if winner == "skip" else winner,
        )
        for segment, winner in zip(labels.segments, predictions, strict=True)
    ]
    replay = replace(labels, segments=segments)
    states = replay.states()
    extra = [segment.idx for segment, before in zip(segments, states[:-1], strict=True) if segment.kind == "point" and before.done]
    if extra:
        return dict(report, legal=False, status="points_after_match_end", extra_played_indices=extra)
    if not states[-1].done:
        return dict(report, legal=True, status="incomplete_match")
    final = replay.final_score()
    return dict(report, legal=True, status="complete", final_score=final, final_score_agrees=final == expected_score)


def _score_after_points(labels, predictions, eligible):
    """Compare numeric score snapshots over the independently replayable prefix."""
    fmt = labels.fmt
    predicted = initial_state(fmt, labels.match.get("first_server") or "A")
    reference = labels.states()
    predicted_sets, reference_sets = [], []
    compared = correct = 0
    withheld_from = withheld_reason = None
    for index, (segment, winner) in enumerate(zip(labels.segments, predictions, strict=True)):
        if winner is None or (predicted.done and winner != "skip"):
            withheld_from = segment.idx
            withheld_reason = "unresolved_decision" if winner is None else "point_after_match_end"
            break
        before = predicted
        if winner != "skip":
            predicted = advance(before, winner, fmt)
        if before.sets != predicted.sets:
            predicted_sets.append(completed_set_score(before, predicted))
        expected_before, expected = reference[index], reference[index + 1]
        if expected_before.sets != expected.sets:
            reference_sets.append(completed_set_score(expected_before, expected))
        if segment.kind == "point":
            compared += 1
            correct += (
                predicted_sets == reference_sets
                and (predicted.sets, predicted.games, predicted.pts, predicted.tb, predicted.done)
                == (expected.sets, expected.games, expected.pts, expected.tb, expected.done)
            )

    return dict(
        eligible_points=eligible, compared_points=compared, correct_points=correct,
        accuracy=correct / compared if compared else None,
        coverage=compared / eligible if eligible else None,
        withheld_from_segment=withheld_from, withheld_reason=withheld_reason,
    )


def evaluate_predictions(labels, rows):
    """Grade decisions at the label segment IDs and independently replay their score."""
    by_idx = _predictions(rows, labels)
    predictions = [by_idx.get(segment.idx) for segment in labels.segments]
    paired = list(zip(labels.segments, predictions, strict=True))
    points = [(s, w) for s, w in paired if s.kind == "point"]
    picks = [(s, w) for s, w in points if w in ("A", "B")]
    correct = sum(s.winner == w for s, w in picks)
    abstained = [s.idx for s, w in paired if w is None]
    return dict(
        eligible_points=len(points),
        decided_winners=len(picks),
        correct_winners=correct,
        winner_accuracy=correct / len(picks) if picks else None,
        winner_coverage=len(picks) / len(points) if points else None,
        skipped_points=sum(w == "skip" for _, w in points),
        non_points_marked_as_points=sum(s.kind == "non_point" and w in ("A", "B") for s, w in paired),
        non_points_correctly_skipped=sum(s.kind == "non_point" and w == "skip" for s, w in paired),
        abstentions=len(abstained),
        abstained_indices=abstained,
        score_after_point=_score_after_points(labels, predictions, len(points)),
        replay=_score_replay(labels, predictions, labels.final_score()),
    )


def analyze_local_video(path, labels):
    """Run the real engine blind and associate unambiguous detections by time."""
    from opencourtvision import api

    if not path.is_file():
        raise ValueError("the selected video must be a local file")
    preset = labels.match["preset"]
    if labels.match["sport"] == "tennis" and preset == "golden_point":
        preset = "no_ad"
    with TemporaryDirectory(prefix="ocv-public-score-") as work:
        match = api.analyze(str(path), {"engine": "real", "work": work, "sport": labels.match["sport"],
                                       "format_preset": preset, "format": labels.match.get("format"),
                                       "first_server": labels.match["first_server"]})
    by_segment = defaultdict(list)
    outside = ambiguous = 0
    ambiguous_segments = set()
    for point in match.points:
        onset = point["first_hit"]
        segment_ids = [s.idx for s in labels.segments if s.start <= onset < s.end] if math.isfinite(onset) else []
        if not segment_ids:
            outside += 1
        elif len(segment_ids) > 1:
            ambiguous += 1
            ambiguous_segments.update(segment_ids)
        else:
            # The app export retains serve outcome separately from segment kind.
            non_point = point.get("kind") == "non_point" or point.get("serve_outcome") == "fault"
            by_segment[segment_ids[0]].append("skip" if non_point else point.get("winner"))

    rows = [
        {"idx": idx, "winner": choices[0]}
        for idx, choices in by_segment.items()
        if len(choices) == 1 and idx not in ambiguous_segments
    ]
    return rows, {
        "engine_mode": match.meta.get("mode"),
        "detections": len(match.points),
        "matched_segments": len(rows),
        "detections_outside_label_windows": outside,
        "detections_in_multiple_label_windows": ambiguous,
        "label_windows_with_multiple_detections": sum(len(choices) > 1 for choices in by_segment.values()),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="public scoring manifest")
    parser.add_argument("--video-id", help="evaluate one video from the manifest")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--predictions", type=Path, help="independent winner predictions for the selected video")
    source.add_argument("--video", type=Path, help="run the real engine on the selected local video")
    args = parser.parse_args(argv)

    from opencourtvision.labels.public_scoring import load_public_matches

    try:
        matches = load_public_matches(args.manifest)
        if args.video_id is not None:
            if args.video_id not in matches:
                raise ValueError(f"unknown video ID {args.video_id!r}")
            matches = {args.video_id: matches[args.video_id]}
        if (args.predictions is not None or args.video is not None) and len(matches) != 1:
            mode = "--predictions" if args.predictions is not None else "--video"
            raise ValueError(f"{mode} requires --video-id when the manifest contains multiple videos")

        videos = {}
        for video_id, labels in matches.items():
            videos[video_id] = {
                "labels_verified": True,
                "segments": len(labels.segments),
                "labeled_points": sum(segment.kind == "point" for segment in labels.segments),
                "labeled_non_points": sum(segment.kind == "non_point" for segment in labels.segments),
                "reference_final_score": labels.final_score(),
            }
            if args.predictions is not None:
                rows = json.loads(args.predictions.read_text(encoding="utf-8"))
                videos[video_id]["evaluation"] = evaluate_predictions(labels, rows)
            elif args.video is not None:
                rows, analysis = analyze_local_video(args.video, labels)
                videos[video_id]["video_analysis"] = analysis
                videos[video_id]["evaluation"] = evaluate_predictions(labels, rows)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({"videos": videos}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
