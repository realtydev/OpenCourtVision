"""Compare two native-clock prediction exports against one amateur tennis holdout."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from benchmarks.eval_amateur_holdout import (
    BALL_SOURCES,
    EVENT_TYPES,
    REASONS,
    SIDES,
    SPLITS,
    TOLERANCES_MS,
    score_holdout,
)

SCHEMA = "ocv.amateur_tennis_holdout_comparison.v1"


def _divide(numerator, denominator):
    return np.divide(
        numerator, denominator, out=np.full_like(denominator, np.nan, dtype=float), where=denominator > 0,
    )


def _interval(draws):
    return np.percentile(draws, [2.5, 97.5]).tolist() if len(draws) >= 2 else None


def _rate(numerator, denominator):
    return {
        "numerator": int(numerator), "denominator": int(denominator),
        "value": float(numerator / denominator) if denominator else None,
    }


def _compare_rate(pairs, weights, *, equal_match=False):
    baseline, candidate = np.asarray(pairs, dtype=np.int64)
    baseline_rate, candidate_rate = _rate(*baseline.sum(axis=0)), _rate(*candidate.sum(axis=0))
    paired = (baseline[:, 1] > 0) & (candidate[:, 1] > 0)
    paired_count = int(paired.sum())
    delta = None
    if baseline_rate["value"] is not None and candidate_rate["value"] is not None:
        delta = candidate_rate["value"] - baseline_rate["value"]

    # Each bootstrap row contains the multiplicity of the same sampled
    # matches in both arms. Windows and exposures within a match move together.
    draws = np.empty(0)
    if paired_count >= 2:
        candidate_counts = weights @ candidate
        baseline_counts = weights @ baseline
        differences = _divide(*candidate_counts.T) - _divide(*baseline_counts.T)
        draws = differences[np.isfinite(differences)]
    report = {
        "baseline": baseline_rate, "candidate": candidate_rate, "delta": delta,
        "paired_matches_with_denominator": paired_count,
        "resamples_used": len(draws), "interval_95": _interval(draws),
    }
    if equal_match:
        match_delta = _divide(*candidate[paired].T) - _divide(*baseline[paired].T)
        equal_draws = np.empty(0)
        if paired_count >= 2:
            selected = weights[:, paired]
            differences = _divide(selected @ match_delta, selected.sum(axis=1))
            equal_draws = differences[np.isfinite(differences)]
        report.update(
            equal_match_delta=float(match_delta.mean()) if paired_count else None,
            equal_match_resamples_used=len(equal_draws),
            equal_match_interval_95=_interval(equal_draws),
        )
    return report


def _counts(arms, extract):
    return [[extract(match) for match in arm] for arm in arms]


def _ball(arms, weights):
    def recall(groups):
        return _compare_rate(_counts(groups, lambda row: (row["matched"], row["visible"])), weights, equal_match=True)

    return {
        "recall": recall(arms),
        "by_side": {
            side: {"recall": recall(_counts(arms, lambda row: row["by_side"][side]))} for side in SIDES
        },
        "by_visibility": {
            reason: {"recall": recall(_counts(arms, lambda row: row["by_visibility"][reason]))}
            for reason in REASONS
        },
        "out_of_frame_rate": _compare_rate(
            _counts(arms, lambda row: (
                row["by_visibility"]["out_of_frame"]["predicted"], row["by_visibility"]["out_of_frame"]["checked"],
            )), weights,
        ),
    }


def _events(arms, weights):
    return {
        "precision": _compare_rate(_counts(arms, lambda r: (r["tp"], r["tp"] + r["fp"])), weights),
        "recall": _compare_rate(_counts(arms, lambda r: (r["tp"], r["tp"] + r["fn"])), weights, equal_match=True),
        "f1": _compare_rate(_counts(arms, lambda r: (2 * r["tp"], 2 * r["tp"] + r["fp"] + r["fn"])), weights),
        "by_side": {
            side: {"recall": _compare_rate(
                _counts(arms, lambda r: (r["by_side"][side]["matched"], r["by_side"][side]["reference"])),
                weights, equal_match=True,
            )} for side in SIDES
        },
    }


def compare_holdout(
    annotations, baseline, candidate, *, split="test", include_secondary=False, resamples=10_000, seed=0,
):
    """Score identical reviewed windows and compute candidate-minus-baseline rates."""
    if type(resamples) is not int or resamples < 2 or type(seed) is not int or seed < 0:
        raise ValueError("resamples must be an integer >= 2 and seed an integer >= 0")
    scores = []
    for name, predictions in (("baseline", baseline), ("candidate", candidate)):
        try:
            scores.append(score_holdout(annotations, predictions, split=split, include_secondary=include_secondary))
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ValueError(f"{name}: {exc}") from exc
    match_ids = sorted(scores[0]["by_match"])
    matches = [[score["by_match"][key] for key in match_ids] for score in scores]
    count = len(match_ids)
    weights = np.random.default_rng(seed).multinomial(count, [1 / count] * count, size=resamples)
    return {
        "schema": SCHEMA, "dataset_revision": scores[0]["dataset_revision"],
        "split": split, "include_secondary": include_secondary,
        "matches": count, "windows": len(scores[0]["by_window"]), "resamples": resamples, "seed": seed,
        "by_match": {
            match_id: {"baseline": baseline_summary, "candidate": candidate_summary}
            for match_id, baseline_summary, candidate_summary in zip(match_ids, *matches, strict=True)
        },
        "ball": {source: _ball(_counts(matches, lambda row: row["ball"][source]), weights) for source in BALL_SOURCES},
        "events": {
            str(ms): {
                kind: _events(_counts(matches, lambda row: row["events"][str(ms)][kind]), weights)
                for kind in EVENT_TYPES
            } for ms in TOLERANCES_MS
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("annotations", "baseline", "candidate"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--split", choices=SPLITS, default="test")
    parser.add_argument("--include-secondary", action="store_true")
    parser.add_argument("--resamples", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    documents = []
    digests = {}
    try:
        for name in ("annotations", "baseline", "candidate"):
            raw = getattr(args, name).read_bytes()
            documents.append(json.loads(raw))
            digests[name] = hashlib.sha256(raw).hexdigest()
        del raw
        result = compare_holdout(
            *documents, split=args.split, include_secondary=args.include_secondary,
            resamples=args.resamples, seed=args.seed,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({**result, "inputs_sha256": digests}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
