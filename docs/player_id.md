# 4-player ID tracker (doubles)

Goal: four stable identities (A1, A2 = the user's team; B1, B2 = opponents) across a whole match, from one camera,
without faces or biometrics. Code: `opencourtvision/players/`; Mac measurement tool: `tools/player_id/`.

## Pipeline

1. **Detect** people with RF-DETR Nano (pretrained COCO, 384 px) on the full frame plus native-resolution tiles over
   the far court (detbench `rfn384_tiles`: 98 % near / 95 % far). Tile boxes cut by the far-ROI bottom edge (near
   players at the net) are dropped in favour of the full-frame box (`geometry.merge_far`); box-in-box duplicates are
   removed by containment NMS.
2. **Court mask + in play.** Foot points go to court metres through the court homography; people outside the play zone
   (court + run-off) are dropped (benches, the next court). Per side the best two by an in-play score are kept: in
   court, human-sized, and close to someone who was in play in the previous frame ("stays in play from the serve").
   A learned alternative (per-match MLP on the same features) is ablated.
3. **Cues** per detection: clothing colour (CIELAB histograms of the shirt band and the shorts band, inside the Apple
   Vision person instance mask, bands from Vision body pose), OSNet re-ID embedding (body + outfit), a learned
   per-match metric head on top of OSNet + colour, and serve **roles** at the contact (server / receiver by position,
   or by the arm-up pose, or by a learned pose-role MLP). Pose is used for body bands and roles only: no limb
   lengths, no gait, no faces.
4. **Tracker** (`tracker.IDTracker`), point by point:
   - *motion*: detections are chained into tracklets per side by court position; any ambiguous step (partners
     crossing) cuts the tracklets, so motion never carries an identity through a crossing;
   - tracklets that overlap in time on a side are different people, so each side's tracklets form 2-colourable
     components with exactly two labellings;
   - *court*: the changeover schedule (from the score) says which team is on which side;
   - remaining cues are summed per component in cascade order and the cascade stops at margin `tau`; appearance cues
     are computed on at most 3 frames per tracklet;
   - *rules*: within a set the serve order and receiving sides are fixed, so the server / receiver at each serve
     contact are matched against a rotation memory learned during the match.
5. **Labelling** (`deduce.deduce_ids`): the user taps **two** players, ideally one per team (e.g. himself and one
   opponent). His partner is the other in-play person on his side; the remaining person is the other opponent.
   The app should ask for the taps on a frame where all four are visible (two per side); if a side does not show two
   people the deduction defers to the next such frame. Fewer taps: one tap (or two on the same team) names that team,
   opponents stay anonymous ("Opponent 1/2"); no taps: teams by side only. Side switches and the serve rotation then
   keep the names consistent.

## Evaluation (17 Oct doubles) and its truth

There are no hand identity labels, so the numbers are against a **proxy**, said plainly:

- **Serve-frame "rules truth"** (`truth.build_serve_truth`): at each serve contact the people are split by Antony's
  point labels (server team, deuce/ad, score) and the rules (server deep on the serving side, receiver on the
  diagonal, per-set fixed serve order and receiving sides, changeovers). Only a few binary links are left (which
  pair is which team per changeover block, which serve-order class is which receive-side class per team and set,
  set-to-set naming); each is decided by an appearance majority over many points, and its margin is reported. The
  team naming of the first block was checked by eye on the point-1 and point-11 frames (B serves from the far end
  in game 1, A in game 2).
- **Rally "motion-chain truth"** (`truth.motion_chain`): from the serve frame each side is followed by court position
  only and stops at the first ambiguous step. Motion is the truth source there, so the motion cue is not ablated on
  rally frames, and crossings are not covered.
- **Check set for Antony**: `check/gallery.jpg`, `check/serve_sheet_*.jpg` and `check/check_set.json` under the
  private run folder: 24 serve frames with the four crops and the id the truth gave each. Marking the wrong ones turns
  this into hand truth.

Learned models are trained on set 1 only and compared with the hand cues on set 2 ("later sets").

## Results (17 Oct doubles, 97 points, 4 372 frames at 2.5 fps; proxy truth)

ID accuracy = share of truth player-frames with the right named id (taps at point 2). "Later sets" = set 2 only (the
learned models train on set 1). ms/frame = detector p10 (350 ms; the Mac was under background QoS, so this is not an
unthrottled number) + the cue extraction each variant actually charges. Detection recall is the same for every variant
(near 90.0 %, far 94.2 %; 91.2 / 96.1 % with the learned in-play MLP); false players 0.0 per 100 frames for all.

| variant | serve frames | rally frames | later sets | ID switches /100 pts | ms/frame |
|---|---|---|---|---|---|
| court only | 34.5 % | 38.8 % | 40.4 % | 2396 | 350 |
| court + motion | 38.5 % | 39.0 % | 40.8 % | 127 | 350 |
| + serve-rotation rules (role_pos) | 54.4 % | 51.3 % | 40.8 % | 113 | 350 |
| + colour (box bands) | 71.3 % | 73.4 % | 71.8 % | 102 | 350 |
| + colour (Vision mask) | 78.4 % | 77.5 % | 72.5 % | 94 | 363 |
| + OSNet | 71.6 % | 70.8 % | 63.9 % | 94 | 356 |
| + learned metric head | 65.9 % | 67.8 % | 65.7 % | 83 | 356 |
| + arm-up pose role | 41.2 % | 40.5 % | 40.8 % | 135 | 350 |
| + learned pose-role MLP | 44.6 % | 43.8 % | 40.8 % | 129 | 350 |
| all hand cues, summed | 75.3 % | 74.1 % | 67.6 % | 83 | 369 |
| all, learned (head, pose MLP) | 75.3 % | 73.6 % | 67.0 % | 83 | 369 |
| all, learned + learned fusion weights | 76.4 % | 77.2 % | 72.5 % | 81 | 369 |
| all hand + learned in-play MLP | 76.4 % | 74.2 % | 67.7 % | 81 | 369 |
| **cascade, cheap first, tau 0.5** | **91.6 %** | **90.7 %** | **88.9 %** | **46** | **354** |
| cascade tau 1 / 2 / 3 | 82.8 / 80.1 / 75.3 % | 81.4 / 79.1 / 73.6 % | 76.4 / 73.1 / 67.0 % | 50 / 63 / 83 | 354–360 |

Per player (cascade tau 0.5): A1 97.1 %, A2 97.0 %, B1 82.7 %, B2 82.7 %. The B pair is two navy kits; the A pair is
olive vs navy.

**Ablation** (gain when added alone to court + motion; loss when removed from all hand cues; extraction ms per player):

| cue | gain alone serve / rally | loss when removed serve / rally | ms/player |
|---|---|---|---|
| court (changeovers) | +9.5 % / n/a | 30.4 % / 29.9 % | 0 |
| motion tracklets | +4.1 % / n/a (truth source) | 3.7 % / 4.2 %; switches 83 → 635 | 0 |
| serve-rotation rules | +15.9 % / +12.2 % | −1.0 % / +0.8 % | 0 |
| colour, box bands | +32.8 % / +34.3 % | −3.7 % / −4.0 % | 0.6 |
| colour, Vision mask | +39.9 % / +38.5 % | −1.0 % / −0.6 % | 34 (Vision mask + pose) |
| OSNet | +33.1 % / +31.8 % | −4.1 % / −4.3 % | 16.6 |
| learned metric head (on OSNet + colour) | +27.4 % / +28.7 % | n/a | 16.6 (OSNet) + 0.005 |
| arm-up pose role | +2.7 % / +1.5 % | 0 | 34 |
| learned pose-role MLP | +6.1 % / +4.7 % | n/a | 34 + 0.007 |

Negative losses mean the summed model got better without that cue: summing every cue at fixed scales double-counts
correlated appearance cues, which is why the stopping cascade wins.

**Learned vs hand.** The metric head (MLP 592→256→64, triplet loss on set-1 motion tracklets, 2 806 samples) is
below raw OSNet and colour alone; it overfits one set of one match. The learned in-play classifier matches the hand
rule (precision 99.98 %, recall 99.7 % vs 100 / 100 %) and adds ~1 point of recall. The pose-role MLP picks the server
better than the arm-up rule (83 % vs 44 % on set 2) but neither helps ID much. Learned fusion weights (logistic
regression, 70 samples) put all weight on OSNet + roles and gain ~1 point over equal weights. None beats the
cheap-first cascade, so the learned models stay as ablation options, not defaults.

**Cascade recommendation.** court → motion → serve rules → box colour → OSNet → Vision-mask colour → pose, stop at
margin 0.5. Rules are used in every decision and settle ~59 % of tracklet components alone; box colour is reached in
41 %, OSNet in 24 %, Vision mask / learned head in 19 %, pose in 13–15 %. Cue cost above the detector is ~4 ms/frame
vs ~19 ms for computing everything. The detector dominates (350 ms p10 throttled here), so the next speed-up is there.

**Two taps vs four.** Tapping one player per team gives exactly the same result as tapping all four (accuracy and
switches identical): on all 1 117 frames with truth for all four, the deduction named all four correctly (0 errors).
With 2 taps on the same team or 1 tap, the user's team is named and the opponents stay "Opponent 1/2" (accuracy
under the best naming of the opponents is the same). With 0 taps only teams by side. The deduction needs both sides
showing exactly two in-play people: possible on 75.7 % of all frames. It defers on 1+2 (15.1 %), 2+1 (4.9 %), 0+0
(1.6 %), 2+0 (1.1 %) and 1+1 (0.9 %) frames, mostly because the camera misses the near receiver in the near-left
corner. The app should offer the tap on a frame with two people per side.

**Truth caveats (read before trusting the numbers).** The truth is a proxy, not hand labels. Several of its
appearance-decided links are weak: B's serve-order~receive-side link margins are 0.04 (set 1) and 0.00 (set 2), A's in
set 2 is 0.06, B's set-1~set-2 link is 0.08. A visual check of the serve sheets found serves where the truth swaps A1
and A2 (the olive and navy player). So the absolute numbers, B in particular, can be off either way, and appearance
cues are partly judged on truth they helped build. The check set (24 serve frames, private run folder) is the quickest
path to hand truth: marking the wrong crops fixes the links, then the eval is re-run with no new detection.

## Reproduce

```bash
STEPS="detect vision eval" bash tools/player_id/run_pid.sh        # OUT=~/VamosFootage/pid/run1 by default
PID_A_NEAR_FIRST_BLOCK=1 python tools/player_id/pid_run.py eval --out ~/VamosFootage/pid/run1
```

Outputs (crops, truth, per-match models, check set) stay in the private run folder and are never committed.

## Privacy gates for the closed EU beta (Ops V6/V7, 21 Oct 2026)

- **Appearance data is per match, in memory only.** OSNet embeddings and CIELAB colour histograms live inside one
  `IDTracker`. It returns slot ids and margins only, refuses pickling/copying, and `end_match()` (or leaving a
  `with IDTracker() as tr:` block) drops every template. A new match uses a new tracker, so nothing carries across
  matches and there is no "recognise this person" profile. Use `players.strip_appearance()` before saving any frames or
  detections. Enforced by `tests/test_players_privacy.py`, which includes a static check that nothing outside
  `players/` reads these features.
- **The research tool is not the product.** `tools/player_id/pid_run.py` caches features of Antony's own match under a
  private `--out` folder so the eval can be re-run. It refuses to run when `VAMOS_BETA=1` and is never packaged.
- **OSNet weights (V7):** taken from `VAMOS_MODEL_DIR/osnet/` (bundled) or the cache. In beta mode the only download
  allowed is from our EU host (`VAMOS_MODEL_HOST`); otherwise the OSNet cue is disabled. Google Drive is not used.
  Note that the MSMT17 training set is research-only, so Legal has to clear it before the weights ship.

### Opt-in pre-serve clothing identity

Build the existing clothing-only `colour_box` or `colour_mask` histogram from
each in-play crop. Create `IDTracker(pre_serve_clothing=True)` and call
`init_from_tap(setup_frame, detection_index)` once. The tap selects the
player's box in a setup frame with one or two people per side. The tapped
player takes their team's first slot, or A1 if team labels are unavailable.
The other detections seed anonymous match slots. With motion enabled, a
unique match to a published position within one second carries its identity
forward. Match slots with matching kits can therefore survive continuous
tracking across point boundaries. After a gap, court ends and serve/receive
role evidence can help resolve the lineup. An unsupported partner tie or
a conflict between clothing and serve roles leaves the IDs unresolved.

Use one marked serve per input point window for clothing evidence. For each tracklet the tracker
takes available histograms from the five frames immediately before the
marked serve. At least three valid observations are needed. It selects the
measured histogram at the smallest median distance from its peers, using
total distance to break ties. This measures clothing across lighting
changes without a fixed brightness threshold. Camera-end rules can stay
enabled as a constraint when the input names the near team. Omit that
input or the court cue to measure the end change from clothing. A tie between unknown end assignments withholds
IDs. Call `end_match()` when the match ends.

Run `python -m benchmarks.eval_pre_serve_clothing` for the generated
lighting and detection-outlier comparison. The timing covers tracking of
supplied histograms. [Multi-frame clothing histogram reference](https://fleuret.org/papers/fleuret-et-al-chapter2014.pdf)
