# AGENTS.md — how automated contributors work on OpenCourtVision

This file is for coding bots and agents (Codex, Cursor, Claude, Copilot and similar) that open pull requests here. Humans are welcome to read it too.

## Product goal

**Make tennis match videos people would rather watch than a broadcast.** From one phone video of a real match, OCV should produce the following:

- an accurate live score bug (the on-screen score),
- clean point-by-point cuts with no dead time,
- calls for each serve and each point winner,
- highlight reels of the key points and replays of the big moments,
- match stats: aces, double faults, winners, errors and break points.

**Accuracy comes first.** A broadcast with a wrong score is worse than no broadcast, so nothing above ships on top of a score we can't trust.

## How we get there: score the match the way a person does

A person scoring a match by hand does it in this order. OCV fixes each step in the same order, and each step unlocks a piece of the broadcast:

| Step | What a person does | Unlocks |
|---|---|---|
| 0. Set up | Finds the court lines and works out which player is which and at which end | Everything below |
| 1. Match start | Skips the warm-up and finds the first real serve | The score starts at 0-0; no warm-up in the cut |
| 2. Serve | Spots each serve, who served and from which side (deuce or ad) | Point starts, and the server dot on the score bug |
| 3. Faults and lets | Calls first-serve faults, lets and double faults | The correct point count, plus aces and double-fault stats |
| 4. Point end | Sees when the ball is dead (players walk or pick up the ball) | Clean cuts with no dead time |
| 5. Point winner | Sees where the last ball landed (in, out, net, net cord, double bounce) and who hit it | Winner calls, plus winner and error stats |
| 6. Running score | Keeps the points, games, sets and tiebreaks | The live score bug and break points |
| 7. Cross-check | Checks serve rotation, side parity (deuce side on even points) and end changes after odd games | Catches and fixes score errors |
| 8. Produce | Picks key points and big moments | Highlights, replays and the stats panel |

Don't work on a later step's broadcast feature while an earlier step is still on the issue list.

### Lessons from scoring real matches by hand (don't relearn these)

- **Never use "whoever hit last lost" as a rule or a fallback.** The point outcome has to come from evidence: where the last ball landed, a double bounce, or a double fault. Who hit last is an input, never the answer.
- **At the far end the ball is 1 to 3 px at phone resolution, and the far player is about 37 px tall at 540p.** Far-court work needs 1080p crops of the far half, not downscaled frames.
- **Audio hit counts and odd/even parity are noise.** They pick up bounces, echoes, other courts and balls being fed. The far serve is often the quietest sound in the point, so a serve found by audio alone starts late.
- **Unmerged first-serve faults are the biggest source of extra points.** Merge a fault into the next serve only when the server and court are the same and the gap is under about 20 s. If the real serve is missed, that rule over-merges.
- **Tell players apart by clothing colour, not faces or a fixed brightness threshold.** Sun and cloud change brightness. A percentile over several frames before the serve works.
- **Mask the court.** Spectators and people on other courts get picked up as players otherwise.
- **The warm-up looks like points.** The match start needs structure (one server, alternating sides, regular gaps between points, a changeover after game 1), not only a run of rallies.
- **Speech-to-text of score calls doesn't work at phone distance.** It hears nothing or makes things up, so keep it opt-in.

## How to pick work

This repository's GitHub issues and pull requests are the **only queue** for OpenCourtVision code work. Every contributor — humans, @realtydev, Muse, Gemini, Grok Bot and other coding agents — picks work from the same issue list, claims it on the issue, does the work in a pull request, and posts QA results as a PR comment. Do not take OCV code tasks from any off-repo queue.

Personal, admin or private work does not belong in this public repository. Never add private match video, private labels, account details or other personal data here.

- Work **only** from open issues labelled `fundamentals` (each also has a `step:N` label matching the table above), in **rank order**: the title starts with `[R01]`, `[R02]` and so on, lowest first. Don't skip ahead unless every higher-ranked open issue already has an active claim (a claim comment with activity in the last 48 hours, or an open PR).
- Before you start, read the issue comments and linked PRs for an existing claim. If the issue is unclaimed, or the claim is stale, post a comment that clearly claims it (who you are, and that you are starting the work) and then start. A typical claim looks like: `Claiming #N — <handle or agent>. I'll open a PR.`
- A claim is **stale** when there has been no activity on it for 48 hours: no new claim or progress comment, no new commits, and no updates on a linked PR. A stale claim may be taken over: post a new claim comment that notes the takeover, then start.
- Open one pull request for the issue and link it with `Fixes #N` (or `Closes #N`). Do the work on your own branch. Never push to `main`.
- Post QA results as a comment on the PR (see **How PRs get merged**). That includes the QA claim (`QAing head <sha> — <agent>`) and the ruff + pytest counts when the suite finishes.
- If you find a bug outside the list, open an issue describing it; don't fix it in the same PR.

## Limits

- **Open-PR cap: at most 3 open PRs from your account at any time.** Don't open a fourth until one is merged or closed. Exempt from the cap: the maintainer's account (voantony) and bot accounts. @realtydev may have up to 10 open PRs at a time.
- One issue per PR. Keep PRs small: aim for under ~400 changed lines excluding tests and fixtures.
- Never push to `main`, never force-push, and never merge your own PR.

## What every PR must include

- Tests that check behaviour on **synthetic or already-committed public fixtures**. Never add private match video, private labels or private evaluation results to the repo.
- For accuracy changes: the before/after numbers on the committed public benchmarks (`make bench` or the relevant script), and a one-line note on what you expect to change on real footage.
- Behaviour changes must be **opt-in** (a flag or setting), with the current behaviour as the default, unless the issue says otherwise.
- No AGPL code or dependencies, and no Ultralytics (that includes YOLOv8 and later). MIT-compatible licences only (see `THIRD_PARTY_NOTICES.md`).
- `ruff check .` and `python -m pytest -q` pass locally.

## How PRs get merged

Green CI alone is not enough. Every PR waits for the **full-suite QA** check (`qa/full-suite`), which passes only while the PR carries the `qa-passed` label. The QA run is `scripts/qa.sh` (ruff plus the full pytest suite). **Anyone with write access to the repo may run it on the PR head and apply the label when it passes green — Muse is not a choke point.** The label asserts the suite passed on that exact head; any new push removes it and QA must be re-run. The private evaluation against the maintainer's real-footage labels stays with the maintainer's team and is required before merging accuracy or behaviour changes. A PR that regresses the suite or the private eval won't be merged, even if CI is green. The maintainer's team merges; bots don't.

### Multi-agent QA (Muse, Gemini, Grok Bot)

Several agents build and QA in parallel. They do not step on each other:

- Anyone can complete the QA, including the submitter. The check is the
  same whoever runs it: the full suite on the exact head, claimed first,
  with the counts posted. What matters is that the run happened on that
  head, not who ran it.
- Claim before you run. Whoever starts QA posts a comment on the PR first:
  `QAing head <sha> — <agent>`. That is the lock: no other agent starts the
  suite on that PR until the claim clears (result posted or head changed).
  One full-suite run at a time on the shared machine; separate worktrees
  per agent.
- Label only on a fully green suite on that exact head. Post the result as
  a comment (ruff + pytest counts). Applying the label twice is harmless —
  it is the same label — so a race cannot wrongly merge anything; the waste
  a race causes is a duplicate suite run, which the claim prevents.
- The label can only be applied by someone with GitHub write access. An
  agent that can run QA but cannot label posts its result and the label
  goes on through the maintainer, Muse, or @realtydev.
- QA and review are separate steps. One reviewer per PR, not the builder,
  and ideally not the QA agent either.

## Where to look

- Scoring and detection: `opencourtvision/scoring/`, `opencourtvision/detection/` (match start: `detection/match_start.py`)
- Local labeling app: `ocv ui` (see `docs/ocv-ui.md`)
- Label format: `ocv.point_labels.v1` (see `labels/`)
- Roadmap: `ROADMAP.md`
