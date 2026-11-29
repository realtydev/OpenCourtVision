# Unconstrained research track

Status: design + first scoreboard column (19 Oct 2026). Branch home: this package.
Never in the Vamos US artefact. Nothing ships until Legal clears each feature per region.

## Scope (Antony, via CEO)

Mine public competitor patents (SwingVision, Infinity Cube, Maiden, PlaySight, Wingfield,
Foxtenn, Sony) for ideas and improve on them. Covered:

- 3D ball trajectory (single-camera physics ODE; PR #18 `physics3d`)
- Two-phone 3D fusion (triangulation / stereo trajectory) — EU-only research flag pending Legal
- Shot speed from the fitted 3D track
- Backward-correcting score decoding (global / Viterbi-style)
- Motion-based clip boundaries
- Pose triggers
- Auto court calibration (no N1 tap flow)

**Line calls stay out** in every track (product rule, not a patent rule).

## Rules

1. Separate module (`opencourtvision/research/unconstrained`). CI symbol scan keeps N1–N5
   for Vamos US; this package and `physics3d` are on the denylist / EXCLUDE_US list.
2. Nothing ships until Legal clears each feature per region.
3. Scoreboard column **Unconstrained** sits next to EU / US / SwingVision (§2.8.4b).
4. No AGPL code (no Ultralytics YOLO, no BoxMOT).

## First entry (column seed)

| Metric (17 Oct held-out 51–101, or pooled S6) | Unconstrained (physics3d best) | EU (own ball + S6) | US (own ball + S6, D1) | SwingVision |
|---|---|---|---|---|
| SV-3D shot recall | **0.786** | — | — | 1.0 (ref) |
| SV-3D shot precision | 0.816 | — | — | — |
| Bounces / point | 0.53 | 0 | 0 | — |
| Final-bounce correct (SV) | 3/15-class | — | — | — |
| Point-winner S6 first call | **0.673** (tie with EU rally arm) | 0.673 | 0.644–0.594 | 0.83 |
| ms / frame (box, numpy) | ~4 | ~0.8 (2D) | ~0.8 | n/a |

What the unconstrained column currently buys over US: bounce geometry + 3D shot association
and the option to use next-serve overrides / global decode later. It does **not** yet beat
EU S6 on point winner. Point-winner calibration remains priority 1.

## N1–N5 note on physics3d

`physics3d` fits a real 3D ODE (gravity + drag + Magnus) and can emit court-metre
positions, bounce P(in) and speed. That **violates N2 / D2 as product outputs** in the
US/UK builds. Settled placement: keep the solver here under Unconstrained; the US build
ships only 2D image-space tracks (constant-acceleration / quadratic arcs) and never
packages this module.

## Per-view court calibration

The opt-in `court_calibration` module fits a tennis camera pose from known pinhole intrinsics and
labelled, undistorted image pixels. `COURT_LANDMARKS` lists the available court intersections and
cord support points in metres from the near-left doubles corner. The singles and doubles support
labels can both occur in one view. A support label refers to the cord height on the post or stick.
[ITF Rules of Tennis, Rule 1](https://www.itftennis.com/media/7221/2026-rules-of-tennis-english.pdf)

`fit_court_pose` requires at least six visible landmarks, including four spread across the court
plane and one elevated support. It uses OpenCV SQPnP and checks that the solution places the
camera above the court, keeps the landmarks in front of the camera, and reprojects each landmark
within 3 pixels by default. An accepted fit returns a `physics3d.Camera`, the landmark sample time,
and the maximum reprojection error. Install the repository's `dev` extra to run the solver.
[OpenCV pose estimation](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html)

An initial ground estimate can come from a court registration expressed as a court-to-image
homography. Use `court_paint.initialize_court_pose_from_paint` to measure ground landmarks in
the current undistorted grayscale frame. Supply one or more visible cord support pixels with
labels already assigned in the shared court frame. The paint is symmetric after a half turn,
so the helper tests both end assignments against the same labelled supports and requires exactly
one valid fit. It still needs a seed within the local search radius, visible paint, known camera
intrinsics, and the independent support labels.

For a view that already has a support-backed pose, pass optional `paint_frames` and
`motion_image_size` to `fit_view_timeline`. Paint frames are undistorted grayscale images
at calibration resolution. The motion proxy must cover that same full image, resized to
`motion_image_size`. The last accepted pose and proxy shift seed a local search in the new
image. The search fits visible white line centres and intersects them for ground landmarks.
Jointly ambiguous, clipped, or weak lines can leave too little evidence for an update.
`refit_planar_court_pose` then checks the error and separation of the physical planar
solutions, using the support-backed pose for intrinsics and orientation. When the normal
search finds enough junctions but the fit fails, a tighter search can separate the
intended marking from a bright nearby ridge, such as the net cord. The retry uses the
same fit checks. Unsupported frames clear the active pose. A large move that takes the markings outside the local
search may require a new support-backed calibration. [OpenCV planar pose estimation](https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html)

When the initial ground homography is unavailable, `initialize_court_pose_from_net_anchors` can
propose a pose from the two opposite cord supports and the foot directly beneath one of them.
The three input pixels must already be labelled in the shared frame. OpenCV AP3P proposes the
poses. Ground junctions measured in the current frame corroborate them, and the foot is checked
again after the pose is refined. Require exactly one passing fit. In a rendered check this
approach recovered oblique views where the coarse court finder withheld a seed. Use labelled
court landmarks with `fit_court_pose` when a frontal view gives weak three-anchor geometry.
[OpenCV three-point pose estimation](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html)

For an oblique view with two labelled cord support pixels, `net_posts.initialize_court_pose_from_visible_posts`
can propose a foot from the current frame. It searches a narrow region below each support for two shaft edges, then traces
consistent contrast down to the visible end. A proposed foot goes through the same paint and reprojection checks as a supplied
foot. If both posts produce poses, the poses must agree across the court. The helper requires clear shaft contrast. Use it
with measured shared-frame support labels and known intrinsics.

To use this initializer on a motion-aware timeline, pass a `net_supports` sequence to
`fit_view_timeline`, with each labelled mapping indexed alongside its undistorted
`paint_frames` image on the source clock. Explicit landmark observations take priority.
At reliable samples without those observations, a successful post fit can initialize the
view or restore it after motion. A requested post fit with inadequate evidence or a missing
image clears the active pose. When neither kind of support observation is supplied, the
existing paint-only refit can use the last support-backed reference.

Use `net_posts.initialize_court_pose_from_oriented_paint` when the caller has a court-to-image
homography in the shared orientation, but lacks labelled cord pixels. The current paint supplies
a planar pose proposal. Two shaft edges and an inward tape segment locate the cord at a support.
The shaft's visible foot must agree with the elevated fit. One complete support can be enough.
The selected layout describes which posts or sticks to look for. Match format is determined
separately. The orientation comes from the supplied seed because the two court ends look
alike from the paint alone.

When tape and shaft project too close to parallel for a reliable crossing, an independent
tape segment above the near shaft can corroborate the paint pose. This also requires a
continuous visible shaft and its foot. Its cap must project within the interval from the
1.07 m cord height to 1.095 m, with a small pixel tolerance. The cap and foot come from
the same shaft edges. The tape search excludes those shaft pixels. The helper returns the
verified paint pose and leaves the precise cord attachment unmeasured. If any evidence is
missing or inconsistent, the fit is withheld. [ITF Rules of Tennis, Rule 1](https://www.itftennis.com/media/7221/2026-rules-of-tennis-english.pdf)

`court_oblique.initialize_court_pose_from_oblique_frame` can initialize a local pose
without a seed from a reliable undistorted frame with known intrinsics and support
layout. It estimates two calibrated, orthogonal directions from visible paint.
Candidate line assignments must imply a consistent camera height. A bounded
shortlist is ranked by support along the finite painted segments. The existing
paint-junction, cord and post-foot checks verify each pose. Incompatible verified
poses cause the fit to be withheld. Equivalent solutions use a common local end
up to a half turn, which stereo still has to resolve.

When a small frame yields no verified native pose, the oblique initializer can try
one 2× resize. It transforms the known intrinsics with the pixel-centre mapping,
shares a bounded refinement budget across separate projected court locations, then
restores the native camera intrinsics, image size and reprojection units. The
retry applies to frames up to 640 × 360 pixels in area with a short side of at most
360 pixels. Conflicting native fits are withheld immediately. The scaled search
uses the same paint, cord, post-foot and pose-agreement checks.

[OpenCV image resampling](https://docs.opencv.org/4.x/da/d54/group__imgproc__transform.html)

Use the global search on selected initialization exposures. Side-on views where
the cord and shaft overlap, heavy occlusion, or closely competing court markings
can still leave insufficient evidence for a fit.
[Calibrated orthogonal vanishing points](https://www-users.cse.umn.edu/~stergios/papers/ICCV-11-DLS-VanishingPoints.pdf) ·
[Court registration and paint tracking](https://dirk-farin.net/publications/data/Farin2005d.pdf)

For motion handling, pass the optional `oriented_seeds` sequence and `support_layout` to
`fit_view_timeline`. Each seed needs the matching image in `paint_frames`. Samples with explicit
landmarks or labelled net support pixels keep their existing priority. A requested fit that
finds insufficient evidence clears the active pose.

`fit_view_timeline` combines per-sample landmark observations with `robust.camera_motion.analyze`
output for the same times. It can reuse the last pose across reliable samples within the allowed
offset in motion proxy pixels. The last fit must also be at most five seconds old by default.
Movement, unreliable samples, and failed fits clear the pose. Once the landmarks support a new
fit at a reliable sample, the timeline resumes returning poses. The tests use supplied synthetic
landmarks and a synthetic camera bump.

### Initialize a local court from visible paint and net supports

`court_bootstrap.initialize_court_pose_from_frame` accepts an undistorted grayscale
frame, known intrinsics, and the visible support layout. The existing court finder
proposes an end-on registration. A short search around that proposal measures paint
junctions. The cord, a visible support and its foot must then corroborate the pose.
If the end-on proposal is missing or fails verification, the initializer tries the
oblique calibrated line search. A view with weak paint or support evidence can
still be withheld.

Set `auto_initialize=True` on a `CourtView` and supply `paint_frame` at selected
exposures where the court and net are visible. Use `resolve_orientation=True` for
reconstruction. Each camera assigns its own local end, and the stereo check resolves
their relative assignment. Once a view has an accepted pose, its paint-only motion
updates and background-assisted recovery keep that end assignment. The coarse
search runs only before the first fit, on reliable exposures selected by the caller. Use the existing manual input path
when supplying independently labelled landmarks, net supports or oriented seeds.
Choose the support layout independently of match format.

[Fast camera calibration for sports video](https://dirk-farin.net/publications/data/Farin2005d.pdf) ·
[ArtLabss court tracking](https://github.com/ArtLabss/tennis-tracking/blob/3a633be55f13667649c385ff76055176bf074c6b/court_detector.py#L342-L408)

### Reacquire an automatically initialized view after motion

After a failed local paint update at a reliable exposure, an automatically initialized
view can transfer its last verified court homography using background features. The
matcher masks the court, net and supports in both images and requires reciprocal ORB
matches with spatially distributed inliers. The transferred seed still needs a fresh
paint and net fit in the same local court frame. The recovered projection must leave
enough matching background points outside the court in the new image.

Select a full-resolution paint frame where the post-move court and some of the previous
background are visible. A cut, an unreliable exposure or insufficient background leaves
the pose withheld. The similarity transfer can handle modest moves, with larger
perspective changes potentially requiring a new calibration.

[OpenCV similarity estimation](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html#gab3c8822e3f6af0ebf862c382826e0304)

### Shared court observations from calibrated views

Sample-level poses from `fit_view_timeline` carry the landmark fit time. Use the pose for the
same sample as each matched observation. `court_observations.triangulate` checks the two pose
ages, image positions and match clock times, then rejects near-parallel rays, points behind
either camera, and high reprojection error. Defaults are a 5 ms time mismatch, a 3° acute ray
angle, and a 3 px maximum reprojection error. A time tolerance does not correct ball motion
between exposures. When a fit has been invalidated, pass no pose for that sample.
Use `CourtPoint.flight_anchor` to hand a reconstructed point to `physics3d.ballistic_dlt` or
`ballistic_dlt_drag` with the fit's clock reference and caller-chosen weight.

`clock_bound.bound_visual_sync` can establish that bound from a shared visual marker such
as a labelled LED transition. Supply the inclusive exposure-time brackets for each known
marker in the source clock and on the primary match clock. Include the relevant uncertainty
from camera exposure, readout and presentation timestamps in these brackets. The relative
drift limit must be independently justified for the full span. A measured change between
two markers alone cannot establish that limit.

The helper returns a constant offset and its worst-case error over the requested source
interval, including possible clock excursions between markers. Use both values together
when calling the stereo gate. The shifted track must stay within the verified source interval.
The primary track is already on the match clock. Incompatible brackets or missing marker
evidence yield no verified offset.
At common frame rates a whole-frame bracket can leave too much uncertainty for stereo.

[Bradley et al. on visual synchronization and rolling shutter](https://www.cs.ubc.ca/labs/imager/tr/2009/Bradley-PROCAMS-2009/)

For source-clock observation tracks, `court_tracks.triangulate_tracks` applies each
source's `offset_s` to the exposure and its pose timestamp, then calls `triangulate`
only for mutual nearest exposures that stay unique throughout the possible clock shift.
Supply a verified relative clock-error bound for the same interval. The measured
separation and the bound together must fit in the 5 ms stereo budget by default.
Capture metadata gives a placement estimate. A template hit correction measures the
change from that estimate. Both leave the remaining synchronization error unknown.
Pass `None` when no error bound is available. Reconstructed positions keep their
match-clock times for the flight anchor API. [Existing time alignment](../../multi_angle/sync.py)

When the second view's pose may use the opposite court end, pass the same tracks to
`court_orientation.resolve_court_orientation`. The first view defines the common coordinates.
Only use tracks with a consistent end assignment within each source and observations of the
same ball. The resolver uses the same clock gate for both candidate orientations. It requires
at least six checked reconstructions and accepted 3D points on at least 80% of pairs for the
winning hypothesis. The alternate must be consistent with the epipolar geometry on at most
20% of pairs, using a Sampson error tolerance of 3 px per image combined in quadrature.
A narrow triangulation angle can withhold a 3D point without ruling out that orientation.
The winning positions must span at least two horizontal metres between the 10th and 90th
percentiles. A short, symmetric, or conflicting track can leave the assignment unresolved. On success, the result indicates whether the second coordinate frame
needed a half turn and returns accepted points on the match clock. Those points are available
as flight anchors immediately.

Provide an observed centre cord point to `measure_centre_net`, including when the strap is
absent but the cord is visible. It measures height on the known centre vertical and outputs a
timestamped height and reprojection residual. A missing or unobservable cord yields no measurement.
Keep this observation separate from the 1.07 m support reference used by the pose solver.

Use an established in-play player count of two or four for tennis singles/doubles.
`infer_tennis_format` also accepts deduplicated player boxes and fresh poses from a caller-selected
active-play window. It reuses the framing check to discard people outside the play zone and
near the benches. It requires the ground play zone to be in view and three distinct agreeing
timestamps spanning at least one second, with one or two detected players on each side.
Ambiguous or conflicting counts and insufficient evidence fall back to the configured format.
Posts and sticks supply geometry and can coexist. Padel uses a separate court model.

For a supplied calibrated grayscale frame, `net_tape.detect_centre_tape` can also look for an
observable centre band directly. It compares a thin bright band against its nearby upper and
lower pixels, requires support on both sides of the centre, and rejects alternate candidates.
Each sample needs the band and both shoulders in frame. A partly cropped view can still
provide a height when there is enough support on both sides. It masks the projected
ground-line templates so a far service line cannot substitute for a cord. The 0.55–1.30 m search interval is a bound on the image search. Missing tape,
strong foreshortening and a competing band can all leave the height unresolved.

### Estimate clearance near the centre of the net

`net_clearance.centre_net_clearances(result)` consumes checked stereo positions
and the timestamped centre tape estimates in both views. It uses a directly
observed plane crossing or interpolates within a short bracket on the match
clock. It withholds long gaps, off-centre passages and cases where the fresh
tape measurements are missing or disagree. One fresh tape view can contribute
on its own, with its source retained in the result.

The signed estimate is ball-centre height minus the ball radius and the
measured centre-tape height. The default radius comes from the existing
standard-tennis ball model. The result includes the crossing bracket and the
tape observations it used. Calibration uncertainty, interpolation and local
tape sag can change the actual clearance. The estimate supplies geometric
evidence for later trajectory analysis. Contact, a net-cord outcome or a
scoring decision still requires separate observed evidence.

[ITF Rules of Tennis, Rules 22 and 25 and Appendix I](https://www.world.tennis/media/7221/2026-rules-of-tennis-english.pdf)

### Read a source window from video

`court_video.court_view_from_video` assembles a `CourtView` from an already-undistorted
video on its source media clock. Supply the calibrated image dimensions and intrinsics in
the coded orientation, the source-to-match offset, and a half-open source window. The
window preserves a video stream's delay relative to the media start. FFmpeg selects decoded
frames in that window and supplies their native presentation timestamps and pixels in one
pass. No frame-rate grid is required. The adapter checks that every frame has a corresponding
timestamp and matches the calibrated dimensions.

The optional `observe(t_s, gray)` callback returns a `CourtSample` using that frame's timestamp
and full-size pixels. Supply a paint frame when requesting a paint fit and a net frame when
requesting a net-height measurement. They can share the same grayscale array. Include ball
pixels, player boxes or court seed observations when available. With `auto_initialize=True`,
supply the support layout and return paint frames at the selected initialization exposures.
Without callbacks only motion proxies are retained. The proxy dimensions affect the camera-motion thresholds in
pixels. Keep enough samples to observe short movements before using a larger stride.

Use `detect_players(times, frames)` to supply post-NMS player boxes from read-only BGR frames
at the native presentation times. Return one array of full-size xyxy boxes per frame, or
`None` outside the active-play window or when inference is skipped. Leave
`observe`'s player boxes unset when using this callback. The optional player and ball
callbacks share one decode and the same frame buffer. Format inference still requires
enough agreeing in-play observations with fresh poses.

The adapter accepts up to `max_samples` full-size frames per input window. It
reads at most one extra frame to detect when the window exceeds that limit. Decode timestamps describe presentation. They
do not establish exposure timing or an error bound between cameras.

[FFmpeg frame metadata](https://ffmpeg.org/ffmpeg-filters.html#showinfo) ·
[FFmpeg timestamp handling](https://ffmpeg.org/ffmpeg.html)

#### Attach ball detections to the decoded exposures

Pass `detect_balls(timestamps, frames_bgr)` to receive the entire selected window of
native source timestamps and read-only color frames. Return a pixel pair or `None`
for each frame, in the same order. The adapter removes nonfinite and out-of-frame
coordinates and assigns detections to their original exposures. Leave the ball
field unset in the grayscale `observe` callback when using this option. It can still
supply paint, court landmarks and player observations. The color path uses three
bytes per buffered pixel. Keep the source window short.

To reuse the existing fixed-cadence `BallEngine`, configure one engine per source
window and use `court_ball.ball_engine_positions`. A detector callback can use the engine directly.

```python
from opencourtvision.ball.tracker import BallEngine
from opencourtvision.research.unconstrained.court_ball import ball_engine_positions

def detect(timestamps, frames_bgr):
    engine = BallEngine(fps=source_fps, t0=timestamps[0], reacquire="hsv_full")
    return ball_engine_positions(engine, timestamps, frames_bgr)
```

The helper checks the engine's expected cadence against every decoded timestamp
and withholds low-confidence rows. For irregular exposures use a detector that
supports irregular timestamps. Stereo pairs the original decoded times and
still needs independently verified synchronization.


### Run a sampled stereo court reconstruction

Use `court_sequence.reconstruct_court` to run both camera timelines on a sampled interval.
Construct a `CourtView` for each source. Supply its known intrinsics, full image size, source
offset, and one grayscale motion proxy for every `CourtSample`. Use source timestamps for all
samples and undistorted pixel coordinates. A spatially uniform motion proxy clears the active
pose even between periodic correlation checks. A later exposure needs a fresh court fit before
its observations can enter stereo. Supply independently labelled landmark or support
observations where available. An optional paint frame lets the timeline refit the camera.
A separate optional net frame requests tape measurement. It can be the same image as the paint
frame. Supply player boxes only for samples from the active-play window being classified.

```python
from opencourtvision.research.unconstrained.court_sequence import reconstruct_court

result = reconstruct_court(first, second, sync_error_bound_s=verified_error_s)
if result.points:
    anchor = result.points[0].flight_anchor(reference_t_s=flight_start_s, weight=50)
```


Pass the whole clock record from `bound_visual_sync` as `verified_clock=clock` when timing
comes from paired visual markers. Its offset supersedes the second view's stored offset.
The second view's sampled interval must fit inside the record's source interval. Passing
an expired record, or a scalar error bound alongside it, raises a value error before
fitting the views. The result retains the verified record used. For other independently
verified timing sources, the existing scalar-error and per-view offset inputs remain
available. With no verified timing, the entry point returns per-view evidence and withholds
stereo points.

The result includes each view's fresh poses in input order on its source clock. Stereo points
and measured net heights use match seconds. Net measurements remain separated by view. A single
resolved format or agreement between resolved views selects the observed format. If there is
no resolved format or the views disagree, the result uses the configured format, which can be
omitted. With an unknown clock bound, the call can return per-view measurements and format
evidence while withholding all stereo points. A measured net height is available for downstream
net events. An interval without visible tape provides no height.

When the per-view court fit has a nearby seed but no labelled support pixels, set that sample's
`local_court_seed` to a ground-to-image homography and supply its undistorted grayscale
`paint_frame`. Specify the visible `support_layout` (`"singles"` or `"doubles"`) on its
`CourtView`. These inputs let the camera timeline initialize or recover from motion using
visible paint, the cord and a support shaft. The support layout describes geometry. Observed
match format still comes from player boxes.

Use one consistent end assignment throughout each view. If the views already share that
assignment, call `reconstruct_court` with its defaults. If the two local ends may differ
by a half turn, pass `resolve_orientation=True` and supply matched ball observations with
a verified clock bound. This runs the relative orientation check before publishing stereo
points. An ambiguous or weak orientation leaves the points empty. With a resolved assignment,
`result.orientation.second_rotated` records whether the second view required a half turn
and the 3D points and both pose timelines use the first view's coordinate frame. Each view
keeps its source-clock pose timestamps. If the assignment is unresolved, per-view poses
are still available in their local coordinate frames.

### Bracket a known visual marker in one source

Use `visual_markers.bracket_visual_transition` on a caller-identified lamp or other
brightness marker. Supply same-size uint8 grayscale ROIs, calibrated off and on levels,
the expected edge direction, and the inclusive source-clock bounds of each ROI exposure.
Those bounds must account for relevant sensor rows and clock uncertainty. For example,
rolling-shutter row exposures can start and end at different times. [Basler exposure and flash window timing](https://docs.baslerweb.com/line-source#flash-window)

The helper requires a confident old state and a confident new state with at most one
contiguous uncertain transition between them. By default 90% of ROI pixels must agree for
an exposure to be confident. It withholds the result for unsupported ROIs, observable
reversals or ambiguity outside that transition. Select samples around one identified edge.
Toggles between sampled exposures require independent evidence.

The window runs from the **start** of the last confident old exposure to the **end** of the
first confident new exposure. A mostly dark or bright frame can already contain part of a
transition. Using an exposure midpoint, or the gap between those exposures, can exclude
its actual time. Missing samples can widen the returned window.

Pass successful windows as `VisualSyncEvent` inputs to `bound_visual_sync` only after
independently identifying the same physical edge in both cameras. The caller still supplies
exposure timing, event correspondence and the drift bound. If those windows are too wide
for stereo pairing, per-view calibration can still run without 3D reconstruction.

### Source-clock minimap

The research review panel uses the same per-exposure calibration as the court
reconstruction. Pass a decoded `CourtView` and its `ViewCalibration` to
`court_minimap.minimap_samples`. Player positions are projected box feet.
If you have calibrated ball XY, pass a `ball_at` mapping keyed by exact
source presentation seconds. Supply a `MinimapBall` with `measured=True`
for observed positions and `False` for model interpolation. Stereo point
timestamps use the match clock and may lie between the two source exposures.
Use the originating exposure time when associating that evidence with a panel.

Render one BGR panel for a source exposure with
`court_minimap.render_court_minimap(samples, exposure_t_s)`. The result can
be saved with OpenCV or composed into a review frame. Use separate sample
windows at cuts. Missing or stale calibration leaves an empty court, and
the ball trail stops at a missing exposure or a source-time gap. Filled ball
markers and solid segments indicate measured evidence. Hollow markers and
dashed segments indicate interpolation.
