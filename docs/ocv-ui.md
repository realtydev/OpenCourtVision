# OCV UI — local web UI (`ocv ui`)

Phase 1 of the OCV app: a local-only web UI for importing a match video,
auto-running the existing OCV pipeline, reviewing points on a score timeline,
correcting them, and saving labels. Everything stays on your machine and the
server talks only to localhost. No accounts, no upload, no telemetry.

## Quickstart

```bash
pip install -e ".[dev]"   # or: pip install -e .
ocv ui                    # serves http://127.0.0.1:8766/ and opens the browser
```

Options: `--port` (default 8766, `0` picks one), `--data DIR` (default
`$OCV_DATA` or `./.ocv-ui-data`), `--engine real|stub|auto` (default `real`;
`stub` runs a synthetic demo with no video processing), `--allow-root DIR`
(extra roots for path-registered videos), `--no-open`, `--lan` (same-network
access for phones; see "On your phone" below).

## Flow

1. **Import** — drag-and-drop a video (or use the file picker) to upload it
   into the data dir, or register an existing local path (it must live under
   the data dir or an `--allow-root` root). Supported formats: mp4, mov, m4v,
   mkv, webm, avi (probed with ffprobe; anything else is rejected).
2. **Analyze** — pick mode (`match` / `rallies`), sport, teams, first server
   and start. The existing pipeline runs as a background job with progress;
   Cancel stops it between stages. Results are saved under
   `<data>/matches/<id>/` (`result.json`, `work/`, labels).
3. **Review** — points list + score timeline. Click a point to play that
   segment in the video. Winners and scores show confidence honestly; a
   point the engine could not call is shown as unsure, never as fact.
4. **Correct** — edit start/end, winner (A/B/skip), kind (point/non-point),
   notes, favourite; mark reviewed. Save writes `ocv.point_labels.v1`
   (`<video-stem>.labels.json`, previous version kept as `.labels.bak.json`)
   so `ocv eval` and the point labeler can read it. Export writes the
   `labels/` event schema (`point_start` / `point_end`) for `ocv eval`.
   One-tap fixes from the correction queue use `reinfer` and recompute the
   timeline. Keyboard: `A`/`B` winner, `Space` play/pause, `N`/`P` next/prev
   point, `[`/`]` set start/end to the playhead, `F` favourite.

## Where files are saved

- `<data>/matches/<id>/match.json` — match record (id, source, status, score).
- `<data>/matches/<id>/source.<ext>` — uploaded video (path-registered videos
  are never copied).
- `<data>/matches/<id>/result.json` — pipeline result (points, timeline, queue).
- `<data>/matches/<id>/<stem>.labels.json` — corrected labels.
- `<data>/matches/<id>/work/` — pipeline work dir (segments, score timeline).

## On your phone (PWA + same network)

The UI is an installable PWA. Start it with same-network access:

```bash
ocv ui --lan   # prints a Network: URL for other devices on this network
```

Open that URL on a phone on the same Wi-Fi and use the browser's
**Install app** / **Add to Home Screen** to install OCV like a native app.
The app shell is cached by a service worker so the installed app opens
instantly; match data always comes from the server, never from the cache.
Without `--lan` nothing changes: the server stays on `127.0.0.1` and only
this machine can open it.

Two honest limits: the UI has **no sign-in**, so with `--lan` anyone on the
network can open it — only use it on networks you trust. And browsers only
treat `http://localhost` and `https://…` as secure contexts, so over plain
same-network `http://` a phone can open the UI and add it to the home
screen, but the service worker and the install prompt only activate on a
secure context (localhost, or an https tunnel / reverse proxy in front of
`ocv ui`).

## Notes and limits

- The server binds `127.0.0.1` only by default; `--host` refuses anything
  else unless `--lan` opts into same-network access (above).
- Contributions are a visibly disabled placeholder ("Contribute labels —
  coming later, off"). There is no code path that uploads anything.
- The AI hook is stubbed and off by default (no model, no keys, no network);
  it is a seam for the phase-2 coach, insights, and search work.
- Cancellation is cooperative: a running engine stage finishes, then the
  result is discarded. Video seeking depends on the browser's codecs
  (Safari plays 4K HEVC; other browsers vary).
- Real match footage and real-match labels stay out of the repository;
  tests use synthetic fixtures only. See [the UI plan](ui-plan.md) and
  [CONTRIBUTING](../CONTRIBUTING.md).

## Pages (phase 2)

The UI is a multi-page app with client-side hash routing and a persistent
left nav (a bottom tab bar on narrow screens, so it works as a phone PWA).
Deep links and browser back/forward work through the hash.

- **Library** (`#/`) — every match as a row with date, teams, score and
  status (`imported` / `analyzing` / `analyzed` / `reviewed`), with search
  and sort. The **Import** button opens the drag-and-drop / path import as
  a modal. Click a match to open it.
- **Match** (`#/match/<id>`) — video player plus tabs: **Overview** (match
  summary, score timeline, and the Analyze form), **Points**, **Review**
  (the correction/labeling flow with its keyboard shortcuts, saving
  `ocv.point_labels.v1`, plus the per-match correction queue), and
  **Highlights**. The tab is part of the link: `#/match/<id>?tab=review`.
- **Highlights** (`#/highlights`) — clips and reel plans across matches,
  from each match's engine output. Nothing is shown for a match the engine
  produced no clips for.
- **Trainer** (`#/trainer`) — the fix queue of uncertain calls across all
  matches (the web-beta one-tap fixes, ported). One tap applies a
  correction through `reinfer`; bounce fixes offer "No bounce", and
  player-id fixes point at the match review because they need a near/far
  mapping.
- **Skills** (`#/skills`) — a measured-only dashboard: matches and points
  analyzed, points won per side, unsure winners, favourites, verified
  score points, longest rally (hits and seconds), uncertain calls left,
  labels confirmed. Stats the engine does not measure yet (serve speed,
  shot mix, player movement) are not shown at all — no estimates and no
  invented ratings.
- **Settings** (`#/settings`) — data folder, engine (real/stub/auto),
  server status, and the AI hook status.

New read-only endpoints behind these pages (all local, same-origin):
`GET /api/status`, `GET /api/highlights`, `GET /api/trainer-queue`,
`GET /api/skills`. Match summaries now include `teams` (from the analysis
result) when known. Static assets are served under `/static/` and the
page references them by those paths.
