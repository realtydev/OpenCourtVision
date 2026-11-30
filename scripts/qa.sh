#!/usr/bin/env bash
# Full-suite QA gate for a PR head (see AGENTS.md "How PRs get merged").
#
# Runs exactly what the merge gate requires on the public side:
#   - ruff check .
#   - the full pytest suite
#
# Anyone with write access to the repo may run this on a PR head and apply
# the `muse-qa-passed` label when it passes green — Muse is not a choke point.
# The label asserts the suite passed on that exact head; any new push removes
# the label and QA must be re-run. The private real-footage evaluation stays
# with the maintainer's team and is required before merging accuracy or
# behaviour changes.
#
# If another agent is already QAing this head, do not start a second run —
# check the PR for a `QAing head <sha>` comment first. Post your result
# (ruff + pytest counts) as a comment when you finish.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== ruff =="
ruff check .

echo "== full pytest suite =="
python -m pytest -q

echo "== QA green on this head =="
