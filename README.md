<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/brand/svg/ocv-lockup-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/brand/svg/ocv-lockup-light.svg">
  <img alt="OpenCourtVision" src="assets/brand/svg/ocv-lockup-light.svg" width="360">
</picture>

OpenCourtVision turns a tennis match you film from the fence into three things: the points, with the dead time cut out; a score; and a highlight reel. The source code is public under the MIT licence, copyright Antony Vo, and runs locally on your computer today. Importing from Google Drive, Dropbox, and other cloud storage is planned. Padel is next.

OpenCourtVision is a standalone open-source project. Antony Vo builds it as a passion project — he also builds and maintains Library GUI for KOReader. Vamos is one downstream consumer of this engine, not the project itself.

An older public mirror (`voantony/opencourtvision-oss`) is still AGPL and is not this licence. The audit and the exclude list are in [docs/OPEN-SOURCE-CHECKLIST.md](docs/OPEN-SOURCE-CHECKLIST.md).

## Demo

[![A real singles point with the court-line overlay and a score overlay](docs/media/demo-rally.webp)](docs/media/demo-rally.mp4)

Real singles footage with the court-line overlay from the pipeline and a score overlay. Ball tracking is not shown.

## App preview

Design direction mockups rendered from synthetic example data (MatchReport v2); not live app output. Players appear as Player A/B.

![Overview of OpenCourtVision’s one-shot match report on a Mac window, showing processing, score, heatmaps, stats, highlights and a US-region report. Design mockup built on synthetic fixture data, not a live app screenshot.](docs/media/ui/overview-mac.png)

Contact sheet of the one-shot match report on Mac (processing, summary, score timeline, heatmaps, stats, highlights, export, trust, and a US-region report).

![OpenCourtVision iPhone point-review screen. An abstract court, a 30–15 score between A and B, and a Check this hint on the model’s winner. Mockup, placeholders only, no real footage.](docs/media/ui/iphone-label-review.png)

Point-review / label-feedback flow on iPhone: abstract court placeholder, A/B score 30–15, and a Confirm point control.

![OpenCourtVision Mac report summary. The match is in play at deuce, the score is locked by the user, and three coaching cards sit below. Mockup on synthetic fixture data.](docs/media/ui/mac-match-summary.png)

In-play match summary on Mac. Hero score reads Deuce; the score is locked by the user; three “What to work on” cards sit below.

## Help wanted

The headline challenge is ball tracking on far-camera amateur footage. On real fence recordings, the current tracker finds the ball in a minority of frames and can lock onto white shoes. If you play or film racquet sports and want to help, start there.

Multi-angle and drop-in clips are the other open track: a second camera, or a short sideline clip added after the match, joined into one edit. The design is in [docs/multi_angle.md](docs/multi_angle.md). Issues [#83](https://github.com/voantony/OpenCourtVision/issues/83)–[#88](https://github.com/voantony/OpenCourtVision/issues/88) break that work into steps; [#88](https://github.com/voantony/OpenCourtVision/issues/88) is the challenge.

Smaller starter tasks are listed in the [good first issues](https://github.com/voantony/OpenCourtVision/issues?q=label%3A%22good+first+issue%22).

## Recording setup

A phone high on the fence, behind the baseline, with the whole court in view, is the preferred setup. The higher angle gives a clearer view of the ball, the court lines, and both players, which helps tracking and the rest of the data. [SwingVision's Swing Stick](https://swing.vision/shop/swing-stick-offer) is a fence-mounted phone holder that gets you that height. This project is not affiliated with SwingVision.

You can film on a phone. Processing runs on a computer, not on the phone.

A phone at court level also works. A tripod, a bench, or net-post height is fine. You do not need a fence mount. Court-level recordings and short sideline clips can be added as extra angles; see [docs/multi_angle.md](docs/multi_angle.md).

## How it is built

The engine is a pipeline. Each stage reads plain data and writes plain data. A later stage does not have to trust an earlier one: a hit, a bounce, or a label is only treated as verified when two signals agree.

1. **Sound.** The video's audio is read at 16 kHz. Hits are short bursts in the band a ball makes. Rallies are groups of hits. Warm-up is the long stretch of hitting before the first serve.
2. **Picture.** The ball tracker looks in a small window it predicted, and only then asks a model to find the ball again. On far-camera amateur footage it still misses most frames and can lock onto white shoes. Players and pose are optional. Models are files you already have. `models/registry.yaml` names them and their licences. `opencourtvision.models.prepare` loads a local path. It does not download.
3. **Score.** The rules of the sport replay the point winners. Spoken score calls and the picture can both feed it. A score a person typed is kept, even when the model would have written a different one. A manual final score can still place the changeovers. Line calls, scoring rules, and ball speed run for every match. The one exception is the whole-match score decoder's country switch in `opencourtvision/scoring/region_config.py`, which is under review. Everywhere else, scoring is forward-only plus what a person taps.
4. **Cuts.** Point segments snap to keyframes and are copied without re-encoding. Highlights pick long rallies and loud reactions.
5. **Reel.** A 9:16 crop can follow the ball. That part is still in progress.

```mermaid
flowchart LR
    V[match video] --> A[sound: hits and rallies]
    A --> M[warm-up ends, match starts]
    A --> S[score]
    M --> R[keyframe cuts]
    R --> H[highlights and reel]
    S --> H
```

The package map and the commands are below. Synthetic clips in `examples/match_report_v2/` are the fixtures a clean machine uses. They are invented. `make dev` installs the package and runs those tests. It does not need a match file.

## What the tools do

No single signal is trusted on its own: hits, bounces, point boundaries and labels are only *verified* when independent audio and visual evidence agree (see the verify gate).

- **Point detection (audio + vision)**: ball-hit transients in the 1.5–6 kHz band fused with ball tracking, wrist-speed peaks and player movement; a point ends only when the signals agree it is over.
- **Automatic warmup / match-start detection**: finds where the continuous warmup hitting ends and the first serve starts.
- **Lossless 4K cuts**: keyframe-snapped point segments, stream-copied (no video re-encode). You get a "points only" cut and a highlights cut.
- **Highlights**: long rallies and loud crowd/player reactions, or story beats (see below).
- **Score tracking (multi-signal)**: spoken score callouts (English, Spanish, French, and Italian) are one input alongside serve order, side and the point winner from video; disagreements are flagged, never silently fixed.
- **Ball-follow 9:16 reel**: tracks the ball and pans a vertical crop over the 4K frame, with slow-mo ramps at contact and captions. *(work in progress)*
- **Pose and stroke analysis** *(new, WIP)*: serve/forehand/backhand at each hit (audio onset confirmed by a wrist-speed peak), stance angle, contact point, finish height, serve lean, footwork and court coverage, unsupervised movement "syllables", and era/group comparisons with proper statistics.
- **Doubles label schema, verify gate and `ocv eval`** *(new)*: typed shot labels with handedness rules, captions only for verified events, and per-event/per-label precision/recall against JSON ground truth.
- **Story / shot finder**: per-point excitement, a momentum curve, story beats (opener, turning point, longest rally, peak, close) and difficult-shot candidates ranked from rally timing and local audio contrast. Run `python -m benchmarks.story_difficulty_bench` for synthetic precision at five.

Everything runs locally. The primary target is Apple Silicon (developed on an M2 Pro); the core pipeline also runs on Linux.

## Quickstart

```bash
git clone https://github.com/voantony/OpenCourtVision   # source code is MIT
cd OpenCourtVision
make dev                               # venv, install, synthetic MatchReport v2 tests only
python benchmarks/run_eval.py          # optional: synthetic audio clips, needs ffmpeg
ocv-swingcut path/to/match.mp4 --final "6-4 6-3" --work work/ --story --render exports/
```

`work/` then holds `segments.csv`, `score_timeline.csv`, `story.json` and `swingcut_report.json`, and
`exports/` holds `Match - points only 4K.mp4` and `Match - highlights 4K.mp4`.

## Requirements

- Python 3.10+ with `numpy` and `scipy` (core). Add `opencv-python` for the reel and `mlx-whisper` for `--stt`.
- **ffmpeg / ffprobe.** We recommend a **static build** (for example from evermeet.cx or osxexperts.net for macOS arm64, or BtbN's FFmpeg-Builds `linux64-gpl` — a versioned release such as `n8.1`, not the master snapshot — for Linux), dropped into `~/bin/ffmpeg` and `~/bin/ffprobe`. Lookup order is `$OCV_FFMPEG`/`$OCV_FFPROBE`, then `~/bin/`, then `PATH`; for ffmpeg, a candidate is skipped for the next one when it lacks a filter the pipeline needs or predates ffmpeg 5 (the `-fps_mode` calls need 5+). A static build avoids Homebrew dependency churn, but not every static build ships every filter — the johnvansickle 7.0.2 Linux build omits `drawtext`. The pipeline needs `drawtext` (libfreetype), `loudnorm`, `minterpolate`, `sendcmd` and, on macOS, `h264_videotoolbox`.
- **Apple Silicon target (M2 Pro).** `--stt` uses mlx-whisper on the Apple GPU. The reel decodes with `-hwaccel videotoolbox` and encodes with `h264_videotoolbox`, and the optional TrackNet runs on `mps`. On Linux the reel falls back to software decode and `libx264`, and `--stt` is unavailable.
- Fonts: `$OCV_FONT`, else macOS Arial Bold or DejaVu Sans Bold, else the fontconfig default.

See `requirements.txt` (pip) or `pyproject.toml` extras: `reel`, `stt`, `tracknet`, `dev`.

## Usage

### `ocv ui`: local web UI

`ocv ui` is the local web app for working with a match: import a video, run
the pipeline, review points on a score timeline, correct them, and save labels.
Everything runs on your machine — the server binds `127.0.0.1` only, with no
accounts, no upload, and no telemetry.

```bash
pip install -e ".[dev]"   # or: pip install -e .
ocv ui                    # serves http://127.0.0.1:8766/ and opens the browser
```

Import by drag-and-drop (or register an existing local path), analyze, then
review and correct points. Corrections save as `ocv.point_labels.v1`
(`<video-stem>.labels.json`) for `ocv eval`. See [docs/ocv-ui.md](docs/ocv-ui.md)
for the full flow, options (`--port`, `--data`, `--engine`, `--allow-root`),
and keyboard shortcuts.

Screenshots below use the stub engine and a generated test video.

![Import a match](docs/media/ui/ocv-ui-import.png)
*Import: drop a video in or register a local path — nothing leaves the machine.*

![Review a point](docs/media/ui/ocv-ui-review.png)
*Review: video, live score strip, and the point under review — winner, kind, notes, favourites.*

![Score timeline](docs/media/ui/ocv-ui-score-timeline.png)
*Score timeline: every point's score before and after, with a verified/unverified badge.*

![Highlights](docs/media/ui/ocv-ui-highlights.png)
*Highlights: your favourites first, then the engine's suggested clips — click any clip to jump to it.*

### `ocv-swingcut`: full match pipeline

```bash
ocv-swingcut match.mp4 --final "6-4 6-3"                  # analysis only (cached in <video dir>/../work)
ocv-swingcut match.mp4 --final "6-4 6-3" --stt            # + score callouts (Apple Silicon)
ocv-swingcut match.mp4 --final "6-4 6-3" --story --hl 12 --hl_max 240 --render exports/ --name "Club final"
ocv-swingcut match.mp4 --final "6-4 6-3" --start 512.3    # override a wrong match-start guess
```

Every stage caches in `--work`; delete a cache file (e.g. `rallies.json`) to recompute that stage.
`--model` takes an mlx-whisper model dir or Hugging Face repo (default `mlx-community/whisper-large-v3-turbo`, or `$OCV_WHISPER_MODEL`).

### `ocv-app analyze`: padel score callouts

```bash
ocv-app analyze match.mp4 --work work/ --final "6-4 6-3" --sport padel --format-preset golden_point
```

An explicit Golden Point preset checks regular-game transitions in `score_timeline.csv` using
existing transcripts from `work/stt_cache.json`.
Without a preset, the padel callout timeline displays the calls and withholds transition checks.
The same transition check supports the Advantage preset. Star Point calls are displayed without this
check. The timeline does not infer winners or validate set and tiebreak transitions. Glass and wall
rebounds can still be counted as racket hits during segmentation. [FIP Rules of Padel, Rule 1](https://www.padelfip.com/wp-content/uploads/2025/12/FIP_Rules-of-Padel.pdf)

### `ocv-app highlights`: rallies and a reel

```bash
ocv-app highlights match.mp4
ocv-app highlights match.mp4 --sport pickleball
```

By default, Highlights samples up to three video frames with OpenCV to look for pickleball court
markings. It uses tennis settings when those markings are inconclusive or OpenCV is unavailable.
Use `--sport tennis`, `--sport padel`, or `--sport pickleball` to choose the sport explicitly.
`--no-motion` skips automatic sport detection and the live-play check. The report records the
selected sport and its source in `highlights.json`.

### `ocv-match-start`: standalone warmup → match detector

```bash
ocv-match-start match.mp4 --out start.json --sheet start_sheet.jpg
ocv-match-start match.wav --transcript whisper.json      # fuse with the first cluster of spoken score calls
```

Use `--structural-observations points.json` for a separate, advisory start
estimate. Supply a JSON array of observed point starts with `t_s` (source
seconds), `server` (`A` or `B`), `side` (`deuce` or `ad`), and `ends` (0 or 1 for
the end occupied by side A). Use null for unobserved fields. The report looks
for an opening game with one server, alternating sides, and 18–30 seconds
between starts, followed by the other server opening on deuce at swapped
ends. If the first observed game boundary lacks that confirmation, the
result stays null even when a later game changes ends. Pass the same
option to `ocv-swingcut` in match mode to include the advisory result
in `swingcut_report.json`. The audio estimate, contact sheet, and cuts
use their existing inputs. [ITF Rules of Tennis](https://www.itftennis.com/media/7221/2026-rules-of-tennis-english.pdf)


### `ocv-reel`: ball-follow 9:16 reel *(WIP)*

```bash
cp examples/reel_moments.example.json my_reel.json      # list moments (start/end s, slow-mo ramps, caption triggers)
ocv-reel my_reel.json --work work/reel --out exports/reel.mp4 [--tracknet /path/to/TrackNet]
```

Moments can `snap` to the first detected hit (this needs `rallies.json` from `ocv-swingcut`). `ball_stats.json` and
`ball_debug_sheet.png` in the work dir show detection coverage, the share of frames framed by players (ball lost > 6
frames or low confidence), the crop-height range, wide-mode use and `jerk_p95` (camera smoothness on the float crop path
before rounding, with the rounded value as a debug field; pass/fail against `camera.jerk_baseline`), and the share of
frames where players were clipped or in wide mode. The camera (`opencourtvision/reel/camera.py`) shows 75 % of the
source height by default, widens to 100 % when framing players or when they spread out, tightens to 65 % only for
verified big shots (the ease starts ~1.3 s before contact and lands on the shot), and obeys hard caps: pan and tilt ≤ 0.5
crop-sizes/s (pan up to 0.8 only while the ball is in flight between two verified contacts), accel ≤ 0.6/s², zoom ≤ 15 %/s
(25 %/s, with the pan cap lifted, only on a verified big shot of a `punch_in` moment), no direction reversal within
0.5 s. The pan is planned offline: it eases from contact to contact and reads the target 0.5 s ahead, so it is moving
before the hit; when the ball or players would leave the crop within 0.5 s it widens first and pans only for the rest,
never above 90 % of the source height unless the players' spread needs it or the ball is in a verified fast flight.
`mean_crop_height` and `pct_frames_ge95` are soft-checked (warning only) against a mean of 0.75-0.85 with >= 95 % on
under 25 % of frames. Smoothness wins over coverage. Vertically it follows the players' box (near feet to far heads) with a 15 % dead zone and
widens rather than clip anyone; `camera.center_y` is only the fallback when there are no player boxes. At most one moment per reel (`camera.max_wide`) may use wide mode (whole 16:9 frame
over a blurred fill) when players don't fit even at full height during a fast net exchange. Captions are never typed in: a moment names a
`caption_trigger` (`shot`, `net_exchange`, `rally_of_match`, `ace`, `running_get`, `break_point`, `set_point`,
`match_point`; rules in `opencourtvision/captions.py`) evaluated on the verified Events in the config's `events` file,
and gets no caption when the trigger does not pass. TrackNet weights are **not** shipped; point
`--tracknet` at a checkout that provides `model.BallTrackerNet` and `model_best.pt`.

For moments without verified contacts, the crop can follow a continuous chain of faint yellow contours bracketed by
confident detections. Long gaps without supporting contours use player framing. Each moment's
`camera_weak_observations` count in `ball_stats.json` reports those extra camera samples separately from raw detection
coverage. To collect this evidence for an older detection cache, rerun with a fresh `det_cache` directory.

For fixed-camera footage, opt in to the projected-rebound tracker with a local TrackNetV3 checkpoint:

```bash
pip install -e ".[ball]"
ocv-reel my_reel.json --work work/reel-projected --out exports/reel-projected.mp4 \
  --ball-tracker projected --tracknet-weights /path/to/TrackNet_best.pt
```

Set the config's `source_size` to the source video's dimensions. Use `--tracknet-device` to select a PyTorch
device. On macOS with `coremltools` installed, use `--tracknet-coreml-cache` to select the Core ML backend and
store its model exports in a local directory. The equivalent JSON keys are `ball_tracker`, `tracknet_weights`,
`tracknet_device`, and `tracknet_coreml_cache`. Player framing still takes over when the ball is lost.

Apple Silicon users with an existing Core ML export cache can build the optional native runtime once from this
checkout with the Swift toolchain. The command prints the path to a checksum-pinned manifest. Choose a new
output directory on each build.

```bash
native_manifest=$(python -m scripts.build_native_tracknet --weights /path/to/TrackNet_best.pt \
  --coreml-cache /path/to/coreml-cache --out work/native-tracknet)
ocv-reel my_reel.json --work work/reel-projected --out exports/reel.mp4 \
  --ball-tracker projected --tracknet-weights /path/to/TrackNet_best.pt \
  --tracknet-native-runtime "$native_manifest"
```

Pass the manifest printed by your local build on the command line. It pins the helper and both compiled models
to the selected checkpoint. Inference then runs in process using Apple's Core ML framework. Supplying
`--tracknet-coreml-cache` alongside the native flag enables the Python Core ML backend if the native runtime
is unavailable. A checksum mismatch stops the run.

Projected runs write `crop_trajectory.json` in the work directory. Use `--crop-trajectory` (or
`"crop_trajectory": true`) to collect the same data with the legacy tracker. Both modes sample analysis and
rendering on the same constant-rate grid and read the source for detection. The file lists the source size,
output size, and frame rate. Each moment records its source start and one source-pixel ball position per frame
before the speed ramps, with `null` for a missed ball. The per-frame transform describes the source window
(`win_x`, `cw0`), scaled size (`sw`, `sh`), and output crop offset (`ox`, `oy`). Wide moments show the full
source and have a `null` transform. See the [rendered comparison and benchmark](docs/reel_projected_benchmark.md).

Pass `--projected-track-cache work/projected-tracks` to reuse positions when rebuilding the same moment from the
same footage and checkpoint. Changes to labels, camera settings, captions, or output filenames can reuse the positions.
The reel still analyzes player motion and renders the output each time. `ball_stats.json` reports a cache hit per moment.

### Ball engine v2 *(Step 1 of the engine rewrite; `opencourtvision/ball/`)*

```bash
pip install -e ".[ball]"                     # torch + opencv + gdown
ocv-fetch-weights tracknetv3                 # TrackNetV3 checkpoints (MIT) -> ~/.cache/opencourtvision/tracknetv3, SHA-256 checked
ocv-bench-ball --video match.mp4 --sv shots.xlsx --clips clips.json --calib court_calib.json --out work/bench
ocv-label-ball template --video match.mp4 --start 139.2 --end 149 --clip 16 --prefill work/bench/engine_clip16.csv \
    --out labels/ball/clip16.csv             # then fill/check it (contact sheets, or `ocv-label-ball click` on a Mac)
```

Checked ball labels can include an optional `visibility_reason` column. Use
`clear` or `hard_to_see` for a marked ball centre, and `occluded` or
`out_of_frame` without coordinates. The click tool uses **h** to mark an existing
centre hard to see, **o** for occluded, and **x** for out of frame. Older CSVs and
labels with a blank reason remain usable.

Each clip's `bench.json` labelled results report localization recall where a
centre is known, and prediction frequency for every visibility group. A
prediction on an out-of-frame label is a false detection. An occluded frame's
prediction frequency only shows how often the tracker emitted a position.


`BallEngine` (`ball/tracker.py`) searches HSV ball candidates only inside a Kalman-predicted window, size-gates them
(6.54–6.86 cm at that depth, minor axis), runs full-frame TrackNetV3 (MPS on Apple silicon, CUDA, else CPU) only to
re-acquire a lost ball, fuses both with the reel camera's per-frame confidence (`reel.ball.frame_confidence`), then
keeps only **live** balls (`ball/live.py`): ballistic or bouncing motion with low fit residuals, a contact (audio hit
within ±80 ms near a player, or a velocity reversal), above our court plus margin, not static, not rolling. Bounces are
cleaned with tennis-vision's rules (≤ 1 per 400 ms, ≤ 2 m off court). Every rejected tracklet carries its reasons.
`ocv-bench-ball` reports proxy metrics (event-time agreement with SwingVision and audio hits, false-track rate, fps)
until labelled frames exist, then precision/recall against `labels/ball/*.csv`. Weights are never committed.

For accuracy-first tracking, use `BallEngine(tracking_mode="tracknet_full", tracknet=detector)` or select
`--variants engine_tracknet_full` in `ocv-bench-ball`. Every frame gets a TrackNet detection opportunity and accepted
peaks carry through to the output track and bounce heuristic. Use `engine_tracknet_full_live` to measure the effect
of applying the existing live filter to those same detections.
[Fixed-camera comparison](benchmarks/fixed_camera_ball/README.md)

Use `BallEngine(tracking_mode="tracknet_hybrid", tracknet=detector)` or
`--variants engine_tracknet_hybrid` to recover weaker TrackNet peaks in short gaps between full-frame anchors.
Recoveries retain lower position confidence and are marked in `tracknet_recovered`.
[Recovery benchmark](benchmarks/fixed_camera_ball/README.md#trajectory-supported-recovery)

### `ocv-pose`: pose, strokes and mechanics *(WIP)*

```bash
pip install -e ".[pose]"                                   # MediaPipe (Apache-2.0); model downloads on first use
ocv-pose demo                                              # synthetic player, no video needed
ocv-pose extract match.mp4 --rallies work/rallies.json --out work/kp_near.npz     # pose only near audio hits
ocv-pose analyze work/kp_near.npz --rallies work/rallies.json \
    --court 412,1820,3420,1830,2610,640,1240,636 --out work/pose.json --work work   # corners: near-L, near-R, far-R, far-L
ocv-pose compare "spring/*.json:spring" "autumn/*.json:autumn" --kind forehand    # did my forehand change?
```

`pose.json` holds the strokes (kind, confidence, evidence, stance_deg, contact_cm, finish_cm, lean_cm, court position),
contact `events` (verified only when audio and pose agree and the label passes the schema rules), `footwork`, and
`syllables` (movement pieces with a 2-D map position). On macOS you can use `--backend apple-vision` instead. Details,
assumptions and sources are in [docs/pose.md](docs/pose.md).
Use the optional stroke labelling command to write audio-aligned `hits.json` from
keypoints and supplied point context. See [stroke inputs and evaluation](docs/stroke_labels.md).

### `ocv eval`: score predictions against labelled ground truth

```bash
ocv eval --pred examples/pred_synthetic_doubles.json --labels labels/
ocv eval --synthetic
```

This reports precision, recall and F1 per event type and per label value (±80 ms for contact/bounce, ±150 ms otherwise),
a stroke confusion matrix, and a confidence calibration table. The label format is described in [labels/README.md](labels/README.md).
`python benchmarks/run_pose_eval.py` benchmarks stroke labelling and mechanics on synthetic stick figures.

### `ocv-sv-audit`: import and audit a SwingVision shot export

```bash
pip install -e ".[swingvision]"
ocv-sv-audit match.xlsx --out audit.md \
  --segments "work/segments.csv" --hits work/rallies.json --score "work/score_timeline.csv"   # optional: compare with our detection
```

`opencourtvision.importers.swingvision` turns SwingVision's "Export Shots" workbook into Events (one `contact` per shot,
`point_start`/`point_end` per point), all with `source="swingvision"` and `verified=False`: a reference to compare
against, never ground truth. The audit flags implausible speeds (serves over 90 mph, repeated cap values, second serves
faster than first), coordinates outside the court, sequence and Detail contradictions, Stats that do not follow from the
points, and points that end too soon after the last contact. Player names are replaced by H1/H2/G1/G2 in all output.
Never commit a real export.

### Shell helpers

```bash
scripts/static_reel.sh match.mp4 examples/static_reel_clips.example.txt reel.mp4 cover.jpg   # fixed-crop reel, no tracking
TITLE="FINAL · 6-4 6-3" WINNERS="Team A" LOSERS="Team B" SCORE="6-4  6-3" scripts/static_reel.sh ...
scripts/progress.sh work/ exports/      # live view of long STT/render jobs
```

## Architecture

```mermaid
flowchart LR
    V[match video] --> A[detection.audio<br/>16 kHz wav, band loudness,<br/>hit onsets, rallies]
    A --> M[detection.match_start<br/>warmup cutoff]
    A --> S[scoring.callouts<br/>STT before each rally,<br/>parse + score timeline]
    M --> R[render.cuts<br/>keyframe-snapped segments]
    R --> G[scoring.games<br/>changeovers from final score]
    R --> ST[story.ranking<br/>excitement, beats,<br/>difficult shots]
    G --> H[highlight selection<br/>pipeline.py]
    ST --> H
    S --> REP[reports<br/>segments.csv, score_timeline.csv,<br/>swingcut_report.json]
    H --> REP
    H --> L[render.cuts<br/>lossless points-only + highlights]
    A -.->|rallies.json| REEL[reel.ball + reel.reel<br/>ball track, crop path,<br/>9:16 render]
```

| Package | Responsibility |
|---|---|
| `opencourtvision/detection/` | `audio.py`: hit onsets and rally grouping. `match_start.py`: warmup cutoff and rhythm/callout estimator |
| `opencourtvision/scoring/` | `games.py`: sets and changeovers. `callouts.py`: STT, callout parsing, score timeline |
| `opencourtvision/story/` | `ranking.py`: excitement, momentum, story beats, difficult shots |
| `opencourtvision/render/` | `cuts.py`: segments (end never < last contact + 2 s), lossless cut and concat |
| `opencourtvision/pose/` | keypoints, strokes, mechanics, footwork, syllables, comparisons (`ocv-pose`) |
| `opencourtvision/labels/`, `events.py`, `eval/` | shot label schema and rules, Event + verify gate, `ocv eval` |
| `opencourtvision/importers/` | `swingvision.py`: SwingVision export → reference Events, plausibility audit (`ocv-sv-audit`) |
| `windows.py`, `stages.py` | hit windows, stage layout and content-hash stage cache |
| `opencourtvision/reel/` | `ball.py`: detection, tracking, crop path, zoom, optional TrackNet. `reel.py`: moments → 9:16 reel |
| `opencourtvision/ball/` | ball engine v2: TrackNetV3 (vendored MIT model), ROI/Kalman HSV tracker, size and court gates, live-ball filter, bounces, proxy metrics |
| `opencourtvision/pipeline.py` | wires the stages for `ocv-swingcut` |
| `opencourtvision/cli/` | thin argparse entry points |
| `opencourtvision/synthetic.py` | synthetic clips for tests and benchmarks |
| `benchmarks/` | `make_samples.py`, `run_eval.py`, committed ground truth |

## Benchmark

`python benchmarks/run_eval.py` generates synthetic clips (ffmpeg `testsrc` video plus decaying 2–5 kHz "pops"
at known times over noise, with distractor thumps and chatter in the noisy clip) and reports hit precision, recall
and F1 at ±50 ms, timing error, rally count, and match-start error. Example output from synthetic clips follows.

```
clip | gt_hits | detected | precision | recall | f1 | timing_err_ms_mean | timing_err_ms_max | gt_rallies | detected_rallies | detect_runtime_s
hits_clean | 36 | 36 | 1.0 | 1.0 | 1.0 | 3.3 | 8.0 | 5 | 5 | 0.09
hits_noisy | 36 | 24 | 1.0 | 0.667 | 0.800 | 3.3 | 8.0 | 5 | 5 | 0.10
match_sim | 234 | 234 | 1.0 | 1.0 | 1.0 | 3.5 | 8.0 | 23 | 23 | 0.60

match start (match_sim): truth 281.48 s | warmup_cutoff 281.48 s (err +0.0 s, conf high) | rhythm estimate 171.41 s (err -110.07 s)
```

Recall remains lower on the noisy clip. The standalone rhythm estimator fires early when its 5-minute window
still overlaps the warmup.

### Ball engine v2: proxy benchmark (17 Oct 2026 match, SwingVision 960×540 export, box CPU)

**Proxy numbers, not accuracy**: no ball frames are labelled yet. "Detected" = any ball position within ±150 ms of a
SwingVision shot time (Video Time + 2.00 s, clips aligned to the match clock on our audio hits) or of our audio hit;
"after hits" = share of frames 0–600 ms after each hit with a ball; "false tracks" = output tracklets that are static,
slow/rolling or off our court. SwingVision draws a yellow ball trail on its export, which every detector can latch on
to. 3 clips (31 s, 18 SV shots), where the two external baselines were also run (outside this repo):

| variant | SV shots | audio hits | after hits | false tracks | fps |
|---|---|---|---|---|---|
| engine v2 (live output) | 83 % | 75 % | 51 % | 0 % | 38 |
| engine v2 before live filter | 94 % | 90 % | 69 % | 14 % | 38 |
| old reel HSV tracker | 72 % | 65 % | 35 % | 6 % | 407 |
| TrackNetV3 every frame | 94 % | 75 % | 62 % | 23 % | 25 |
| yastrebksv TrackNet (TennisProject) | 100 % | 100 % | 73 % | 0 % | 1.5 |
| Good-Tennis YOLO ball | 100 % | 100 % | 71 % | 42 % | 8.9 |

Reproduce with `ocv-bench-ball` (see `ocv-bench-ball --help`); fps were measured on a shared 8-core box under load.

## Status

| Part | Status |
|---|---|
| Audio hit/rally detection, warmup cutoff, lossless cuts, highlights | Stable core, tuned on real fixed-camera doubles recordings |
| Callout score tracking | Parses clear English, Spanish, French, Italian, and mixed-language score phrases. Recognition of short or noisy speech still varies with the transcription model. |
| Story/shot finder | WIP: multimodal ranking in progress (see feature branches) |
| Ball-follow reel | WIP: HSV+motion tracker (+ optional TrackNet); coverage varies with lighting and ball colour |
| Ball engine v2 | New: ROI tracker + TrackNetV3 re-acquire + live-ball filter. Proxy-benchmarked on one real match (SwingVision 960×540 export), no labelled ball frames yet |
| Pose/stroke analysis, label schema, eval | New. Tested on synthetic data only, not yet on real footage |
| Padel, 4-player doubles tracking | Padel is next. Tracking is not started (see `ROADMAP.md`, `.github/ISSUE_SEED/`) |
| Multi-angle edits and drop-in clips | Design only: a second phone, or a short sideline clip added after the match, joined into one edit. See `docs/multi_angle.md` |

## Roadmap

See [ROADMAP.md](ROADMAP.md). Multi-angle recording and drop-in clips (design): [docs/multi_angle.md](docs/multi_angle.md). Third-party licences: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Start with the [good first issues](https://github.com/voantony/OpenCourtVision/issues?q=label%3A%22good+first+issue%22).

Sign off commits with `Signed-off-by`. Do not add an AGPL dependency. Do not commit footage, labels from a real match, weights, or a face. Security issues go to the address in [SECURITY.md](SECURITY.md), not into a public issue.

## Contact

Antony Vo, antonyvo@mail.grokbot.com

## Licensing

The source code is MIT, copyright Antony Vo. See [LICENSE](LICENSE).

Weights and checkpoints trained and published by OpenCourtVision, and labelled datasets and annotations published by the maintainer, are Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0), copyright Antony Vo. The full text is [LICENSE-MODELS-DATA](LICENSE-MODELS-DATA). You may share and adapt them for non-commercial use if you credit Antony Vo. A commercial licence for those weights and datasets is available by contacting the maintainer on GitHub: https://github.com/voantony/OpenCourtVision

Third-party models listed in `models/registry.yaml` keep their own licences. Footage you film is not covered by either licence.

Third-party code keeps its own licence. The SIL OFL fonts are not relicensed as MIT. AGPL models are refused by the registry. The public mirror at `voantony/opencourtvision-oss` is still AGPL and is not this licence. See [NOTICE](NOTICE).
