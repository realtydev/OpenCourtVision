"""Classify observed first serves, lets, second serves and double faults."""

import argparse
import json

from ..scoring.serve_sequence import read_serve_attempts


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="ocv serve-attempts", description=__doc__,
        epilog="Start at a known first serve. Each observation has t_s, server (A/B), side (deuce/ad), "
               "and optional tiebreak, serve_in, let, receiver_swing and hits fields.",
    )
    parser.add_argument("observations", metavar="JSON", help="ordered serve attempt observations")
    args = parser.parse_args(argv)
    try:
        report = read_serve_attempts(args.observations)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))
