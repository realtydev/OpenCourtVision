"""Evaluate mixed-language score parsing and flags on fixed synthetic transcripts.

Run python benchmarks/eval_callouts.py. The fixtures supply text and rally
boundaries directly, so the report measures parsing and score consistency.
"""

import json
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opencourtvision.scoring.callouts import parse_callout, score_timeline  # noqa: E402

CALLS = [
    ("zero nada", ("pts", (0, 0))),
    ("cero iguales", ("pts", (0, 0))),
    ("0 all", ("pts", (0, 0))),
    ("fifteen cero", ("pts", (15, 0))),
    ("Fifteen, love.", ("pts", (15, 0))),
    ("quince iguales", ("pts", (15, 15))),
    ("Quince, iguales.", ("pts", (15, 15))),
    ("15 all", ("pts", (15, 15))),
    ("treinta quince", ("pts", (30, 15))),
    ("thirty quince", ("pts", (30, 15))),
    ("Thirty, quince.", ("pts", (30, 15))),
    ("Thirty, fifteen.", ("pts", (30, 15))),
    ("30-15", ("pts", (30, 15))),
    ("quince a treinta", ("pts", (15, 30))),
    ("fifteen to treinta", ("pts", (15, 30))),
    ("treinta 15", ("pts", (30, 15))),
    ("30–0", ("pts", (30, 0))),
    ("thirty iguales", ("pts", (30, 30))),
    ("30 todas", ("pts", (30, 30))),
    ("forty nada", ("pts", (40, 0))),
    ("!Cuarenta quince!", ("pts", (40, 15))),
    ("forty 30", ("pts", (40, 30))),
    ("cuarenta iguales", ("deuce", None)),
    ("40 all", ("deuce", None)),
    ("Forty-all.", ("deuce", None)),
    ("cuarenta todas", ("deuce", None)),
    ("40-40", ("deuce", None)),
    ("deuce", ("deuce", None)),
    ("ad in", ("ad", "in")),
    ("advantage server", ("ad", "server")),
    ("ventaja restador", ("ad", "resto")),
    ("ventaja al resto", ("ad", "resto")),
    ("el marcador es 40—30", ("pts", (40, 30))),
    ("iguales dos", ("deuce_n", 2)),
    ("deuce No. 2", ("deuce_n", 2)),
    ("tercer iguales", ("deuce_n", 3)),
    ("ventaja dos resto", ("ad_n", (2, "resto"))),
    ("advantage two receiver", ("ad_n", (2, "receiver"))),
    ("punto de oro", ("deciding", "golden")),
    ("punto de estrella", ("deciding", "star")),
    ("Quinze–zéro", ("pts", (15, 0))),
    ("Zéro quarante", ("pts", (0, 40))),
    ("Quinze à trente", ("pts", (15, 30))),
    ("quarante 30", ("pts", (40, 30))),
    ("Quinze-A", ("pts", (15, 15))),
    ("Trente à", ("pts", (30, 30))),
    ("Égalité.", ("deuce", None)),
    ("Avantage", ("ad", None)),
    ("quindici zero", ("pts", (15, 0))),
    ("zero-quaranta", ("pts", (0, 40))),
    ("Quindici pari", ("pts", (15, 15))),
    ("30 pari", ("pts", (30, 30))),
    ("quaranta quindici", ("pts", (40, 15))),
    ("Parità", ("deuce", None)),
    ("Vantaggio", ("ad", None)),
    ("trente quindici", ("pts", (30, 15))),
    ("quaranta love", ("pts", (40, 0))),
    ("quince zéro", ("pts", (15, 0))),
]

CONTROLS = [
    "nice shot",
    "all right",
    "todas",
    "the numbers forty and thirty are written there",
    "she spent fifteen minutes with thirty players",
    "the courts look iguales",
    "they said forty; let's get all the balls",
    "score is unclear, maybe thirty or fifteen",
    "fifteen not thirty",
    "15:30",
    "15:30 meeting",
    "-15-30",
    "15-30-40",
    "15-30 minutes",
    "30.15",
    "35teen.",
    "0.40",
    "40th love.",
    "Günze, all.",
    "30s quince",
    "we have an advantage here",
    "practice deuce 2 tomorrow",
    "three cheers for the golden point team",
    "encore quinze secondes et on commence",
    "le départ est à quinze heures",
    "quinze à trente minutes",
    "ci vediamo tra trenta minuti",
    "siamo in parità",
    "vantaggio per la squadra",
    "15 A",
    "fifteen a",
    "quince a",
    "une balle de jeu",
]


def timeline_case(texts):
    """Construct deliberately overlapping clip bounds with known rally onsets."""
    clips, cache = [], {}
    for i, text in enumerate(texts):
        t = i * 10.0 + 4
        clips.append(dict(A=t - 4, B=t + 14, rallies=[dict(t0=t, hits=5)]))
        if text is not None:
            cache[str(i)] = dict(a=t - 3, b=t - 0.15, first_hit=t, text=text)
    return clips, cache


def evaluate():
    start = perf_counter()
    wrong = [text for text, expected in CALLS if parse_callout(text) != expected]
    false_parses = [text for text in CONTROLS if parse_callout(text) is not None]

    legal = ["zero nada", "fifteen cero", "30–0", "forty nada", "cero iguales", "love quince", "quince all", "treinta 15",
             "thirty iguales", "forty 30", "cuarenta iguales", "ventaja restador", "deuce", "advantage server", "00 all"]
    french_italian = ["0–0", "quinze-zéro", "trenta zero", "quarante zéro", "cero iguales", "zéro-quindici",
                      "quinze-a", "trenta quinze", "trenta pari", "quaranta trenta", "égalité", "vantaggio",
                      "parità", "avantage", "zero all"]
    legal_paths = [(calls, score_timeline(*timeline_case(calls), 0.0)) for calls in (legal, french_italian)]
    impossible = [
        ["zero nada", "forty nada"],                # one point cannot reach 40-0
        ["zero nada", None, "fifteen cero"],        # two points cannot reach 15-0
        ["fifteen cero", "zero nada"],              # one point cannot reset from 15-0
        ["zero zero", "quaranta zéro"],             # one point cannot reach 40-0
    ]
    flags = sum(bool(score_timeline(*timeline_case(utterances), 0.0)[-1]["flag"]) for utterances in impossible)
    return dict(
        positives=len(CALLS),
        parsed_correctly=len(CALLS) - len(wrong),
        parse_accuracy=(len(CALLS) - len(wrong)) / len(CALLS),
        wrong=wrong,
        incidental_controls=len(CONTROLS),
        false_parses=false_parses,
        legal_calls_assigned=sum(row["callout"] == expected for calls, rows in legal_paths for row, expected in zip(rows, calls)),
        legal_calls_expected=sum(len(calls) for calls, _ in legal_paths),
        false_discrepancies=sum(bool(row["flag"]) for _, rows in legal_paths for row in rows),
        impossible_transitions=len(impossible),
        impossible_flagged=flags,
        runtime_ms=round((perf_counter() - start) * 1000, 3),
    )


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, ensure_ascii=False))
