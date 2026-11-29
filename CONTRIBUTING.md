# Contributing to OpenCourtVision

The engine is MIT, copyright Antony Vo. Issues and pull requests use GitHub. This file is the agreement for people who send code.

## Dev setup

On a clean machine, with no match footage:

```bash
make dev
```

That creates `.venv`, installs the package with the `dev` extra, and runs the synthetic MatchReport v2 tests and the model-registry tests. Those fixtures are invented. They live in `examples/match_report_v2/`. Do not point the tests at a private match.

`.devcontainer/devcontainer.json` runs the same command after the container is created.

You need Python 3.10+. The full suite (`python -m pytest -q`) also wants ffmpeg. The `make dev` path does not.

## What you may change

- Bug fixes and small features with a test.
- Docs, including the starter issues in `docs/good-first-issues.md`.
- A new model row in `models/registry.yaml` only when the code licence is MIT, Apache-2.0, or BSD, and the weights are the same or are left as bring-your-own with `public_bundle: false`.

## What you may not change

- Do not add a dependency whose licence is AGPL, GPL, SSPL, or non-commercial. Ultralytics, BoxMOT, keypoint-MoSeq, and MonoTrack stay out.
- Do not add a country or region switch that turns line calls, scoring rules, or ball speed off. Those stages run everywhere. A score a person typed stays locked.
- Do not change the whole-match decoder's country switch in `opencourtvision/scoring/region_config.py`. That switch is under review. Everywhere else, scoring is forward-only plus what a person taps.
- Do not commit private footage, frames, session dumps, `gold/` data, `*.labels.json`, `point_labels_*.json`, teacher outputs, or weight files (`.pt`, `.onnx`, `.task`, `.safetensors`).
- Do not commit face crops, face embeddings, biometric templates, real names of people on court, or a personal home path (`/Users/...`, `~/AI`, `~/VamosFootage` as a committed default for a new file). Use `$OCV_DATA` or a relative path.
- Do not commit a secret. Tokens, keys, and `.env` files stay out. `deploy/.env.example` style placeholders belong in a private deploy repo.

## Licence of what you send

Code contributions stay under the MIT licence. The Developer Certificate of Origin below is unchanged: sign off the commit, and you confirm you can submit that code under MIT.

Labels and annotations you contribute to an official OpenCourtVision dataset are licensed under CC BY-NC 4.0. See [LICENSE-MODELS-DATA](LICENSE-MODELS-DATA). Sending them means you can license them that way. Footage you film is not part of that dataset and is not covered.

## Developer Certificate of Origin

Every commit must end with a `Signed-off-by` line:

```
Signed-off-by: Your Name <you@example.com>
```

That is the [Developer Certificate of Origin](https://developercertificate.org/) version 1.1. For code, you certify that you wrote the change, or that you have the right to submit it under the MIT licence, and that you are allowed to send it. A pull request without the trailer is not merged.

Git can add the line for you:

```bash
git commit -s
```

## Pull requests

1. Open or pick an issue. The starter issues (#60-#74) are open; see `docs/good-first-issues.md`. For a larger change, describe the approach first.
2. Branch from `main`. Keep the pull request focused.
3. `ruff check .` and `make dev` pass. If you changed detection, also paste `python benchmarks/run_eval.py` output. That benchmark uses synthetic clips only.
4. Fill in the pull request template, including the DCO checkbox.
5. A maintainer reviews it. We squash-merge.

## Code style

Python 3.10+. `ruff check .` uses the config in `pyproject.toml`. Stages take plain data and return plain data. CLIs stay thin.

## Contact

Questions: antonyvo@mail.grokbot.com. Security issues go to that address too, not to a public issue. See `SECURITY.md`.
