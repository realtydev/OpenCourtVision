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
(extra roots for path-registered videos), `--no-open`.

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

## Notes and limits

- The server binds `127.0.0.1` only; `--host` refuses anything else.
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
