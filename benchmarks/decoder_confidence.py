"""Offline input and posterior calibration on invented or independently scored points.

The report uses equal-width reliability bins and weighted expected calibration
error as described in Guo et al., 2017, section 2.
https://proceedings.mlr.press/v70/guo17a.html
"""

import math
import random
from dataclasses import dataclass, field, replace
from numbers import Real

from opencourtvision.scoring.decoder import Anchor, decode
from opencourtvision.scoring.formats import ScoringFormat, get_format
from opencourtvision.scoring.rules import PointEvidence, replay


@dataclass(frozen=True)
class DecoderCase:
    fmt: ScoringFormat
    evidence: list[PointEvidence]
    truth: list[str | None]
    constraints: dict = field(default_factory=dict)


def _probability(value, name):
    if not isinstance(value, Real) or isinstance(value, bool) or not 0 <= value <= 1:
        raise ValueError(f"{name} must be a probability in [0, 1]")
    return float(value)


def reliability(samples, n_bins):
    """Compare (probability, indicator that the event occurred) pairs."""
    if type(n_bins) is not int or n_bins <= 0:
        raise ValueError("n_bins must be a positive integer")
    groups = [[] for _ in range(n_bins)]
    for probability, observed in samples:
        probability = _probability(probability, "confidence")
        # Bins are (lo, hi], with zero also included in the first bin.
        i = max(0, math.ceil(probability * n_bins) - 1)
        groups[i].append((probability, observed))

    rows = []
    n = sum(len(points) for points in groups)
    ece = 0.0
    for i, points in enumerate(groups):
        count = len(points)
        confidence = sum(p for p, _ in points) / count if count else None
        observed_fraction = sum(observed for _, observed in points) / count if count else None
        if count:
            ece += count / n * abs(confidence - observed_fraction)
        rows.append(dict(lo=i / n_bins, hi=(i + 1) / n_bins, count=count,
                         mean_confidence=confidence, observed_fraction=observed_fraction))
    return dict(ece=ece if n else None, count=n, bins=rows)


def evaluate(cases, *, threshold=0.8, n_bins=5):
    """Measure unconfirmed labelled winners using the current decoder.

    Confirmed points may constrain the paths but cannot score as predictions.
    MAP winner accuracy and ECE use the A/B predictions before thresholding.
    MAP skips reduce coverage and the correct-over-eligible fraction.
    Confidence is the posterior mass of that exact MAP choice, including the
    effect of competing skip mass. The threshold is for this report only.
    """
    threshold = _probability(threshold, "winner threshold")
    inputs, published_path = [], []
    selected_correct = map_skips = low_confidence = disagreements = raw_correct = 0
    excluded = dict(unlabelled=0, non_points=0, confirmed_points=0)
    n_cases = 0
    for case in cases:
        if len(case.evidence) != len(case.truth):
            raise ValueError("truth and evidence must have the same length")
        n_cases += 1
        result = decode(case.evidence, case.fmt, **case.constraints)
        for i, (ev, truth) in enumerate(zip(case.evidence, case.truth)):
            if truth is None:
                excluded["unlabelled"] += 1
                continue
            if truth == "skip":
                excluded["non_points"] += 1
                continue
            if truth not in ("A", "B"):
                raise ValueError(f"invalid winner label {truth!r}")
            if ev.confirmed is not None:
                excluded["confirmed_points"] += 1
                continue
            inputs.append((ev.p_a, truth == "A"))
            raw_correct += (ev.p_a >= 0.5) == (truth == "A")

            winner = result.winners[i]
            if winner == "skip":
                map_skips += 1
                continue
            confidence = result.confidence[i]
            if not -1e-9 <= confidence <= 1 + 1e-9:
                raise ValueError("decoder returned invalid winner confidence")
            # Guard the unit interval against tiny forward/backward roundoff.
            confidence = min(1.0, max(0.0, confidence))
            p_a, p_skip = result.p_a[i], result.p_skip[i]
            disagreements += max(p_a, 1 - p_a - p_skip, p_skip) > confidence + 1e-9
            correct = winner == truth
            published_path.append((confidence, correct))
            if confidence >= threshold:
                selected_correct += correct
            else:
                low_confidence += 1

    eligible = len(inputs)
    predicted = len(published_path)
    map_correct = sum(correct for _, correct in published_path)
    selected = predicted - low_confidence
    return dict(
        cases=n_cases,
        scored_points=eligible,
        excluded=excluded,
        input_p_a=dict(winner_accuracy=raw_correct / eligible if eligible else None, **reliability(inputs, n_bins)),
        map_winner=dict(winner_accuracy=map_correct / predicted if predicted else None,
                        correct_over_eligible=map_correct / eligible if eligible else None,
                        coverage=predicted / eligible if eligible else None,
                        lower_than_marginal_max=disagreements, **reliability(published_path, n_bins)),
        selective=dict(threshold=threshold, predicted=selected, map_skip=map_skips, low_confidence=low_confidence,
                       coverage=selected / eligible if eligible else None,
                       abstain_rate=(map_skips + low_confidence) / eligible if eligible else None,
                       accuracy=selected_correct / selected if selected else None),
    )


def synthetic_cases():
    """Generate independent seeded fragments with deliberately sharpened p_a.

    A supplied scoreboard snapshot and one known winner per fragment constrain
    the paths. The fixture uses generated sequences without fitting to them.
    """
    fmt = get_format("tennis", "advantage")
    for seed in range(8):
        rng = random.Random(8100 + seed)
        truth, evidence = [], []
        for i in range(14):
            p = rng.choice((0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85))
            winner = "A" if rng.random() < p else "B"
            # Deliberate log-odds sharpening exposes miscalibration without fitting.
            p_a = p ** 2 / (p ** 2 + (1 - p) ** 2)
            if i == 1:
                winner = "skip"
            p_point = 0.2 if i in (1, 2) else 1.0
            truth.append(winner)
            evidence.append(PointEvidence(p_a=p_a, p_point=p_point, confirmed=winner if i == 3 else None))
        last = replay(truth, fmt)[-1]
        anchor = Anchor(t=0, sets=last.sets, games=last.games, pts=last.pts)
        # The final point outcome is intentionally omitted from grading.
        truth[-1] = None
        yield DecoderCase(fmt, evidence, truth, dict(first_server="A", ends0=0, anchors={len(truth): anchor}))


def case_from_labels(labels, rows):
    """Combine label truth and separate soft evidence ordered by segment idx."""
    labelled = labels.to_evidence()
    if not isinstance(rows, list) or len(rows) != len(labelled):
        raise ValueError("evidence must contain one row per labelled or unlabelled segment")
    evidence, seen = [], set()
    for base, row in zip(labelled, rows):
        if not isinstance(row, dict) or not {"idx", "p_a"} <= row.keys() or row.keys() - {"idx", "p_a", "p_point"}:
            raise ValueError("evidence rows require idx and p_a and may contain p_point")
        idx = row["idx"]
        if type(idx) not in (int, str) or idx != base.meta["idx"]:
            raise ValueError(f"evidence idx does not match segment {base.meta['idx']!r}")
        if idx in seen:
            raise ValueError(f"duplicate evidence idx {idx!r}")
        seen.add(idx)
        # The PointLabels conversion sets ground-truth winners as hard locks.
        # Retain only its segment metadata for held-out grading.
        evidence.append(replace(base, confirmed=None, p_a=_probability(row["p_a"], "p_a"),
                                p_point=_probability(row.get("p_point", 1.0), "p_point")))
    return DecoderCase(labels.fmt, evidence, labels.winners(), dict(first_server=labels.match.get("first_server")))
