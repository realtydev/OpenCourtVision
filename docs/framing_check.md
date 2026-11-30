# Record-screen framing check

Setup is the biggest adoption hurdle. Before recording, and live while recording, Vamos checks that every court line and
both teams are in frame, and warns when the phone moves, is tilted or is too low. Each check gives one verdict and one
short instruction.

## Recording setup

A phone high on the fence, behind the baseline, with the whole court in view, is the preferred setup. The higher angle
gives a clearer view of the ball, the court lines, and both players, which helps tracking and the rest of the data.
[SwingVision's Swing Stick](https://swing.vision/shop/swing-stick-offer) is a fence-mounted phone holder that gets you
that height. This project is not affiliated with SwingVision.

A phone at court level also works. A tripod, a bench, or net-post height is fine. You do not need a fence mount. The
framing check still runs: a low phone may get a hint that a higher spot would help with far-court calls, but recording
is never blocked. Court-level recordings and short sideline clips can be added as extra angles; see
[multi_angle.md](multi_angle.md).

Code: `opencourtvision/framing/` (`check.py` checker, `synth.py` failure synthesis). Tests: `tests/test_framing_check.py`.
Bench: `benchmarks/framing_check_17oct.py` → `benchmarks/results/framing_check_17oct*.json` (aggregate numbers only).

## v3: make do with imperfect framing (21 Oct, Antony: "sometimes the framing won't be perfect, just make do")

The app has to work with imperfect framing and not nag. Each of the five checks is at one of three levels
(`opencourtvision/framing/status.py`):
- **ok**: nothing to show.
- **hint**: quiet and dismissable, and it never blocks recording. Once the user dismisses a check's hint, that hint
  isn't shown again this session. The check still reports `level: "hint", dismissed: true`, so it can be logged.
- **warn**: firm, and only used when scoring would really break.

Nothing refuses to record or analyse: `blocks_recording` is always false.

| check | firm `warn` only when | `hint` (at most) when | example text |
|---|---|---|---|
| `steady` | the phone moved **while recording** (> 1% of the frame diagonal, or the court can't be re-found) | the phone moved after setup but before recording (the session normally just follows the court then) | warn: "The phone moved. Put it back where it was, or tap Re-lock if the new spot is good." |
| `baselines` | **both** baselines missing (each under half in the picture) | a corner or baseline partly cut off (the 17 Oct near-right corner) | hint: "Turn the phone right if you can; the near baseline is partly cut off." / warn: "Move the phone back or switch to 0.5x: neither baseline is in the picture, so points can't be scored." |
| `lines` | never | lines hard to see (smudge, glare, fog). A cut sideline always comes with a cut corner, which is already the baselines hint | "The court lines are hard to see. Wiping the lens or avoiding glare will help." |
| `level` | never | tilt (any amount) or a low phone | "The phone is tilted about 8°. Level it if you can." / "A higher spot would help with far-court calls." |
| `players` | **one** whole team out of frame for `TEAM_WARN_CHECKS` checks in a row (20, about 20 s at 1 Hz) while the other team is seen | a team unseen across the live window (5 s) | hint: "Can't see the far players right now. Fine between points; …" / warn: "The far players have been out of the picture for a while, so points can't be scored. …" |

Rules for what's shown:
- Both teams missing counts as a break, changeover or warm-up, so there's no message.
- Missing players aren't reported while the picture is soft or the phone moved (one cause, one message).
- One message is shown at a time: any warn first, then the first hint that hasn't been dismissed, in the table's order.
- `fix_check` names the check, so the UI can dismiss exactly that hint.

**Engine quality signal (`opencourtvision/framing/quality.py`).** Every check records numbers only:
- court visible fraction
- per-half visibility
- baseline in-frame fractions
- line support, roll and elevation
- moved, blurred and tracked flags

`FramingSession.quality()` returns `vamos.framing_quality.v1` with timestamped samples and a summary. The app saves it
with the video and passes it to `app.analyze(..., framing=...)` (CLI: `--framing`). The engine stores
`doc["framing_quality"]` and gives every point `point["framing"]`:

| field | how later stages use it |
|---|---|
| `court_visible`, `vis_near`, `vis_far` | `vis_near`/`vis_far` feed `robust.framing.point_evidence`: a side under 50% visible gives no vision evidence, and a partly visible side counts less |
| `reliable` | the share of samples that were neither moved nor blurred |
| `vision_mode` | full / partial / audio from `robust.framing.vision_mode` |
| `uncertainty_scale` | 1.0 for a full, steady court, growing to 4 as visible × reliable drops; later stages widen their spread by it |

A badly framed point is still analysed. It is just scored with less confidence, and it's never dropped.
`attach_to_points` also pulls each point's winner, bounce and player-ID confidence toward 0.5 by its
`uncertainty_scale` (`0.5 + (c - 0.5) / scale`), leaving user-confirmed calls alone, so weakly framed points rise in the
fix-screen queue instead of being refused.

### v3 results on 17 Oct (`benchmarks/framing_check_eval.py`, RF-DETR Nano on the checked pixels; aggregates only)

**Whole-match replay** (195 checks over 72 min, one session set up on the first frame; the user dismisses each hint the
first time and taps Re-lock on each firm "phone moved"):
- Setup: **1 hint** ("Turn the phone right if you can; the near baseline is partly cut off."), dismissed.
- Recording: **4 firm warnings, all `steady`**, and **0 further hints**. The four are the real move at point 47
  (~2318 s, the known 47–53 drift), the re-mounts at the start of view 1 (point 56) and view 3 (point 124), and the
  view 1 creep (point 64). No firm warning for baselines, lines, level or players.
- If hints were never dismissed, 191 of 195 checks would carry one (nearly all the near-right corner): that is what
  dismissal is for.

**Known drift, points 47–53: 12/12 caught, all as firm warnings.**

| check | flagged (hint or warn) P / R | firm warn P / R | false firm on real unedited frames |
|---|---|---|---|
| steady | 1.000 / 0.975 | 1.000 / 0.973 | 0 of 294 frames (any check) |
| baselines | 1.000 / 0.994 | 1.000 / 1.000 (both-baselines-missing zoom, 98/98) | |
| lines | 1.000 / 1.000 | never firm | |
| level | 1.000 / 0.760 | never firm | |
| players | 0.982 / 0.789 | 1.000 / 0.357 (sustained erase: far 24/42, near 6/36) | |

Weak spots: the sustained "team out of frame" warning is slow and misses most near-team cases. On 17 Oct the near
half is partly out of frame (cut corner), so an erased near team is often reported as the baselines hint instead.
`level` still misses squash warps mid-recording (reported as `steady`). Check latency: median 19 ms, p95 24 ms.

Also in v2 (still current):
- **Line evidence** (`line_report`): every court line is sampled under the current fit. Each line reports its share
  inside the frame and its share on visible paint (white top-hat ridge, the same filter as the per-point court refit in
  `tools/ball_track_v2/court_refit.py`). `lines_unclear` fires when under 35% of in-frame samples sit on paint
  (17 Oct clean frames: ~0.8).
- **Blur is not a move.** A detail measure (mean gradient at 320 px) is compared with the setup frame. When the picture
  has lost more than half its detail, the checker reports `lines_unclear` and never `camera_moved`: ORB on a smudged
  frame can produce a confident wrong homography. Laplacian variance was tried first and rejected, because a sigma-1 blur
  alone drops it to 0.04×.
- **Courtside benches:** a person standing more than 0.5 m outside a sideline and within 3 m of the net isn't counted
  as a player. On 17 Oct, people sat there all match and counted as a near team.
- **`boxes=None`** means "the detector didn't run this time", so there's no player call. An empty array means "ran
  and saw nobody".
- **`far_roi(H)`**: a crop rect around the far half for a second detector pass. Far players are about 20 px tall at
  640×360.
- **Engine call** `opencourtvision/framing/api.py` (v3, schema `vamos.framing.v2`):
  - Setup: `FramingSession().setup(frame, court_corners=[4 taps])`, then `check(frame, person_boxes)` at about 1 Hz.
    Before recording, the session re-locks itself when the phone is adjusted. If the court can't be re-found, it hints
    to tap the corners again.
  - Recording: `start_recording()`, then `check(frame, boxes, t=seconds)`. Use `dismiss(fix_check)` for a hint the
    user dismissed and `relock(frame)` after a firm "phone moved". `quality()` returns the engine signal.
  - Fields returned: `status` (ok/hint/warn), `fix`, `fix_check`, `blocks_recording` (always false), `checks`,
    `counts`, `drift_px`, `quality` and `ms`.
  - Live defaults for 1 Hz: a 5 s team window, and a message has to hold for 2 checks.
  - When #28 lands, it can re-export this as `api.framing_session`.
- **Debug overlay** `opencourtvision/framing/overlay.py`: court lines, person boxes, the fix banner and check chips. For
  docs and benches only.
- Privacy: only boxes are used, with no faces, pose or identity features. The session keeps the setup frame and fit in
  memory and writes nothing.

### v2 evaluation (`benchmarks/framing_check_eval.py` → `benchmarks/results/framing_check_eval.json`)

Data: the per-point court-refit frames of 17 Oct (2 frames per point, 1280×720 proxies, checked at 640×360 gray).
Truth comes from the per-point ORB court fits (`H_refit`), never from the checker. View 2 (3 points) is excluded
because its stored auto court fit landed on the fence, so it can't serve as truth. RF-DETR Nano (384, conf 0.5) runs on
the exact pixels checked, including every edited frame, as a full frame plus a far-court crop merged by NMS.

Cases:
- `same_point`: one frame of a point checked against the point's other frame.
- `view_drift`: every point checked against the view's setup frame, which includes the real creep on points 46–53.
- `synthetic`: shift, rotate, zoom, tilt, squash and zoom-out.
- `fullframe`: the same view zoomed out until the whole court fits, which is the "good framing" control.
- `blur` / `haze`: lens smudge, fog or glare at a mild and a bad level.
- `erase_far` / `erase_near`: that team's pixels are replaced by the empty-court median background of the view, then the
  detector is re-run.
- `live`: each view in time order through the debounced live checker.

| check | precision | recall | false-alarm rate (truth ok) |
|---|---|---|---|
| steady (camera moved) | 1.000 | 0.985 (135/137) | 0.000 (0/989) |
| baselines | 1.000 | 0.997 | 0.000 (0/102) |
| lines (cut or unclear) | 1.000 | 0.997 | 0.000 (0/102) |
| lines unclear (blur/haze only) | 1.000 | 1.000 (196/196) | 0.000 (0/196 mild) |
| level | 1.000 | 0.760 (rotate 15/15; squash mid-recording 4/10) | 0.000 |
| players (team missing) | 0.965 | 0.974 (far 98/98, near 93/98) | 0.006 (7/1078) |

- **Real camera move, 17 Oct points 47–53: 12/12 caught.** The refit measured 85–127 px of max-corner drift at
  1280 px, which is about 28 px of mean court shift at 640.
- **False alarms on real unedited footage:** 1 of 98 frames had a single-frame false warning (players). In live mode
  there were 0 false warnings in 196 checks.
- **Whole-court "good framing" control:** 4 of 98 frames had any warning, all of them players, either far players
  too small after the zoom-out or frames between points with nobody on court.
- The baselines and lines negatives come only from the zoomed-out controls (102). On 17 Oct the near-right corner was
  out of frame in every real frame, so those real frames are true positives.
- The two `steady` misses are the debounce in live mode (the first check after a move).
- `level` misses are squash warps while recording: ORB can't re-find the court, so it reports `steady` instead. At
  setup, the fit comes from the tap and `level` is exact.

**Latency on the box CPU** (x86-64, unloaded, 640×360):
- full check (ORB drift + lines + geometry + players), 1 thread: median **19 ms**, p95 24 ms
- setup-screen check without tracking: **0.7 ms**
- RF-DETR Nano 384 full frame + far crop, 4 threads: median 135 ms
- RF-DETR Nano full frame only, 1 thread: about 200–250 ms

On the phone the person boxes come from Apple Vision on the ANE, not from this CPU number. At 1 check per second the
checker itself uses about 2% of one core.

Not measured or stubbed in v2:
- Consecutive 1 Hz frames. The live numbers use the per-point frames in time order (tens of seconds apart), so
  detector misses there are less correlated than on a real 1 Hz stream.
- Auto court detection. The fit still comes from the 4-corner setup tap. A wrong tap shows up as low line support,
  but there's no dedicated "re-tap" message yet.
- A "2 players per side" rule. Players are counted as "nobody on that half". On 17 Oct a 2-per-side rule would fire
  constantly, because one near player was often off the right edge. That case is already caught by `baselines`, since
  the near-right corner is out.

## What it outputs (v1 verdicts, still in Verdict.warnings)

`FramingChecker(size, players_per_side).lock(ref_frame, H)` once the court fit exists, then `check(frame, person_boxes)` →

| verdict (priority order) | when | hint |
|---|---|---|
| `camera_moved` | the court points visible in frame moved > 1% of the frame diagonal (≈7 px at 640×360) from the fit locked at setup, or the court can't be re-found | "phone moved: put it back or tap re-lock" |
| `court_cut_off` | a doubles-court corner is outside the frame (`cut.corners`, `cut.sides`, `cut.edges`) | left+right or top+bottom out → "move phone back (or switch to 0.5x)"; top → "tilt up"; bottom → "tilt down"; one side → "turn phone left/right" |
| `too_low_or_tilted` | horizon roll > 4°, or elevation seen at the far baseline < 3.5° | "level the phone (rotate N° …)" / "raise phone" |
| `far_team_missing` / `near_team_missing` | nobody stands in that half's play zone (court + 4 m sides, 6.5 m behind the baseline). If the half itself is mostly out of frame, this is reported as `court_cut_off` instead | "far players not in view …" |
| `ok` | none of the above | "looks good" |

`warnings` lists every active verdict. In live mode, team presence is judged over a 2 s window and a warning has to hold
for 3 checks (`shown`) before the UI shows it, so a player hidden for one frame doesn't make the screen blink.

### How it works (no learned model in the checker)
- **Geometry from the court fit H (court → image):** project the four corners, test them against the frame with a 0.5% margin. The roll is the angle of the ground plane's horizon, `H⁻ᵀ·(0,0,1)`, which is independent of where the phone points. The elevation comes from foreshortening at the far baseline: a 1 m ground patch looks sin(elevation) times shorter along the line of sight, so the test doesn't depend on resolution or zoom. DLT fits can come out with w < 0, so `normalise_H` fixes the sign.
- **Camera movement:** ORB features of the locked frame are matched to the current frame, with player boxes masked out. An 8-dof RANSAC homography G gives `H_now = G·H_lock`, and drift is the mean displacement of the in-frame court grid between `H_lock` and `H_now`. The similarity transfer already on main (`ball.geometry.transfer_homography`) is available as `MOTION="similarity"`. It scored the same on drift but was 2.5× slower here, so the homography is the default.
- **Players:** the feet point (box bottom centre) of each person box is mapped to court metres through H⁻¹ and counted per half inside the play zone. Spectators on benches fall outside the zone. Any detector works: Apple Vision on iPhone, RF-DETR on the Mac.
- **Reuse from main:** `pose.court` (the court frame), `robust.framing.side_visible_fraction` (half visibility), `ball.geometry.transfer_homography` (the similarity option), and the robust-camera thresholds as the starting point.

## Results: 17 Oct doubles (private frames, read-only, never committed)

Data: the 303 detbench frames (101 points × 3), downscaled to 640×360 gray, with the per-view court fits and person boxes
the Mac bench had already computed: RF-DETR Nano 384 (conf ≥ 0.5), and Apple Vision human rectangles with a far-court ROI pass.
The 4K frames stay on the Mac. The box copy is private and outside the repo.

Cases:
- `clean` (202): other frames of the same point against the point's first frame. Same camera, seconds apart.
- `real_move` (177): frames after a real phone move, checked against the previous view's lock.
- `synthetic` (606): one random warp per frame. Shift, rotate (≤ 10°), zoom-in (≤ 1.5×), zoom-out, tilt (vertical shift) and squash (a lower phone) at random magnitudes. The truth is exactly A·H.
- `team_removed` (606): the far or near players' boxes are dropped.

Drift cases within ×0.5–×2 of the threshold aren't scored (135).

| warning | precision | recall | notes |
|---|---|---|---|
| camera_moved | **0.997** | **1.000** | 602 TP / 2 FP / 0 FN / 246 TN. Real moves 177/177; no false alarms on the 200 same-point clean pairs. Misses none of the warps over 2× the threshold |
| court_cut_off | 0.999 | 0.999 | almost every case is a positive: the 17 Oct setup always had the near corners out of frame (see below). Zoom-out cases supply the negatives (34 TN, 1 FP, 2 FN) |
| corner_out (which corner) | 0.988 | 0.966 | per-corner; this is what the hint depends on |
| too_low_or_tilted | 1.000 | 0.678 | roll 68/68. "Too low" is exact from the setup fit, but while recording a sudden squash-type change is caught only 10/47 times (the ORB match fails and it reports `camera_moved` instead, which asks for a re-lock) |
| far_team_missing | 0.924 | 1.000 | false alarms are single-frame detector misses of far players (10 of 202 clean frames = 5%). The 2 s window + debounce in live mode is meant to remove these; not measured, because the bench frames aren't consecutive |
| near_team_missing | 0.987 | 1.000 | |

With Apple Vision boxes (full frame + far ROI), the iPhone-native detector: far_team_missing P 0.935 / R 1.0, near 0.984 / 1.0.
Everything else is identical, because the checker's geometry and motion don't depend on the detector.

**Latency on the box CPU** (x86-64 VM, 1 thread, 640×360 gray): full check with drift median **26 ms**; an earlier
unloaded run gave 18 ms. p95 was 150–180 ms while the box was heavily loaded (load average ~19). Geometry + players only: **0.3 ms**.

**Findings on Antony's 17 Oct setup**
- **The near-right corner was out of frame in every view, and both near corners in view 3.** The checker would have said "turn phone right" / "move phone back (or switch to 0.5x)" before the match.
- **The phone moved during the match, and the per-view court fits didn't capture it.** The drift scan against each view's first frame found:
  - view 0: a ~30 px jump at ~2298 s
  - view 1: a creep of ~15 px by ~3110 s, reaching 107 px later
  - view 3: up to 71 px from ~5185 s
  - in total, 135 of 303 frames were more than 1% of the diagonal away from their view's fit
- So engine numbers that use those per-view fits (ball gate, bounce in/out, player sides) were computed on stale geometry for part of the match. A follow-up is to refit per point with this tracker.
- Elevation at the far baseline was 5.3–5.6°, so the phone wasn't flagged as too low. The 3.5° threshold is provisional until it's tied to engine accuracy.

**Not measured or stubbed:**
- No automatic court-keypoint detector exists on main, so the court fit comes from the setup tap (4 corners, the existing N1 prompt) or any provided H. Auto court detection is a follow-up and the main gap.
- The live window/debounce false-alarm rate isn't measured; that needs a consecutive-frame clip.
- The person detector wasn't re-run on edited pixels. Team-missing positives drop the boxes rather than erasing the players.
- The guidance direction for roll ("clockwise") needs a check on a device.

## iPhone feasibility (Core ML / Vision)

| piece | iPhone implementation | cost estimate |
|---|---|---|
| frame | `AVCaptureVideoDataOutput`, downscale to 640×360 luma (vImage); check at 2–5 Hz, not every frame | <1 ms |
| person boxes | `VNDetectHumanRectanglesRequest` (system framework, no model to ship). Full frame alone missed far players on the Mac bench (1% far recall), so also run a far-court ROI crop (92% far recall, 0 false players in the ensemble). Alternative: RF-DETR Nano in Core ML (Apache-2.0, 97/93% recall), conversion not done yet | Vision ≈ 31 ms full + ROI ≈ 88 ms per call on the M2 Pro bench (including request overhead). On A15+ at 2 Hz the ANE keeps this off the CPU |
| drift | `VNHomographicImageRegistrationRequest` (built in, returns the 3×3 warp to the locked frame) in place of ORB; or OpenCV ORB (Apache-2.0) at 640×360 | registration ~5–15 ms (estimate); ORB ~15–30 ms on A14+ CPU (estimate from 18–26 ms on the box) |
| geometry, roll, elevation, counts | ~40 lines of Swift with simd | µs |

Estimated budget: ~25–40 ms of work per check at 2 Hz. That's well under 10% of one core plus brief ANE use, so it fits
next to 4K/60 recording on iPhone 12 and newer. Older phones can check at 1 Hz.

### SwiftUI overlay sketch (UNCOMPILED: never built or run, for shape only)

```swift
// UNCOMPILED SKETCH. FramingModel calls the engine at ~1 Hz on the capture queue and publishes vamos.framing.v2.
struct FramingCheck: Decodable { let level: String; let fix: String?; let dismissed: Bool }
struct FramingResult: Decodable {
    let status: String                       // "ok" | "hint" | "warn"
    let fix: String?                         // the one message to show now
    let fix_check: String?                   // which check it belongs to (dismiss target)
    let checks: [String: FramingCheck]       // steady, baselines, lines, level, players
}

struct FramingOverlay: View {
    @ObservedObject var model: FramingModel  // .result, .courtPath, .isRecording, .dismiss(check:), .relock()
    var body: some View {
        ZStack(alignment: .top) {
            model.courtPath.stroke(model.result?.status == "warn" ? Color.red : Color.green.opacity(0.7), lineWidth: 2)
            if let r = model.result, let fix = r.fix {
                if r.status == "warn" {                       // firm: banner + action, stays until fixed
                    VStack(spacing: 6) {
                        Text(fix).font(.headline)
                        if r.fix_check == "steady" { Button("Re-lock") { model.relock() } }
                    }
                    .padding(12).background(.red.opacity(0.85), in: RoundedRectangle(cornerRadius: 12)).padding(.top, 12)
                } else {                                      // hint: small, quiet, one tap to dismiss for this session
                    HStack {
                        Image(systemName: "lightbulb")
                        Text(fix).font(.footnote)
                        Button { model.dismiss(check: r.fix_check) } label: { Image(systemName: "xmark") }
                    }
                    .padding(8).background(.ultraThinMaterial, in: Capsule()).padding(.top, 12)
                }
            }
        }
        .onChange(of: model.result?.checks["steady"]?.level) { lv in
            if lv == "warn" && model.isRecording { UINotificationFeedbackGenerator().notificationOccurred(.warning) }
        }
    }
}
// The record button is never disabled by framing. After recording, session.quality() is saved next to the video and
// passed to the engine (analyze --framing), which widens its uncertainty instead of refusing.
```

## Licences
No new dependencies. Uses numpy (BSD-3) and opencv-python (Apache-2.0), both already in `dev` / `reel` extras. The bench
reads detector outputs the Mac bench produced earlier (RF-DETR: Apache-2.0; Apple Vision: system framework). No AGPL
code is imported.

v2 adds no runtime dependency. The v2 bench runs RF-DETR Nano (`rfdetr`, Apache-2.0) from a separate box-only venv; it
is not imported by the package, and the weights aren't bundled.

### Use a calibrated boundary for player detections

For a court with known run-off on all four sides, pass a margin in metres
to `FramingChecker(size, p={"PLAYER_COURT_MARGIN_M": margin_m})`. Each
box's bottom centre is projected onto the calibrated court plane. Detections
beyond the court plus that margin, or behind the camera plane, are excluded
from the player counts. Existing bench exclusion still applies. Omit the
margin to use the standard play zone.

Detector clients can reuse `filter_player_boxes(H, boxes, margin_m=margin_m)`
to obtain the retained boxes in input order, including confidence columns.
Here `H` maps court metres to the undistorted image of the detections. Stereo
callers can set `player_court_margin_m` on `CourtView` or pass it to
`court_view_from_video`. Format inference checks that the selected ground
zone is visible before using its counts.

```sh
python -m benchmarks.eval_court_player_mask
```

This generated comparison contains four players and two spectators beyond
the far fence in each frame. It reports count accuracy and the time for the
geometry and count stage. Select a margin that includes the playable run-off
at the actual venue.
