#!/usr/bin/env python3
"""Validate public scoring labels offline and optionally grade winner predictions.

A predictions file is a JSON list of {idx, winner} rows for one video. A/B names
the winning team, "skip" marks a non-point, and a null or missing winner or row
abstains. Winner accuracy only grades A/B decisions on labeled true points.
"""

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opencourtvision.labels.points import LabeledSegment  # noqa: E402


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
        replay=_score_replay(labels, predictions, labels.final_score()),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="public scoring manifest")
    parser.add_argument("--video-id", help="evaluate one video from the manifest")
    parser.add_argument("--predictions", type=Path, help="winner predictions for the selected video")
    args = parser.parse_args(argv)

    from opencourtvision.labels.public_scoring import load_public_matches

    try:
        matches = load_public_matches(args.manifest)
        if args.video_id is not None:
            if args.video_id not in matches:
                raise ValueError(f"unknown video ID {args.video_id!r}")
            matches = {args.video_id: matches[args.video_id]}
        if args.predictions is not None and len(matches) != 1:
            raise ValueError("--predictions requires --video-id when the manifest contains multiple videos")
        rows = json.loads(args.predictions.read_text(encoding="utf-8")) if args.predictions is not None else None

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
                videos[video_id]["evaluation"] = evaluate_predictions(labels, rows)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({"videos": videos}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
