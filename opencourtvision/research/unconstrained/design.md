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

For a view that already has a support-backed pose, pass optional `paint_frames` and
`motion_image_size` to `fit_view_timeline`. Paint frames are undistorted grayscale images
at calibration resolution. The motion proxy must cover that same full image, resized to
`motion_image_size`. The last accepted pose and proxy shift seed a local search in the new
image. The search fits visible white line centres and intersects them for ground landmarks.
Jointly ambiguous, clipped, or weak lines can leave too little evidence for an update.
`refit_planar_court_pose` then checks the error and separation of the physical planar
solutions, using the support-backed pose for intrinsics and orientation. Unsupported
frames clear the active pose. A large move that takes the markings outside the local
search may require a new support-backed calibration. [OpenCV planar pose estimation](https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html)

When the initial ground homography is unavailable, `initialize_court_pose_from_net_anchors` can
propose a pose from the two opposite cord supports and the foot directly beneath one of them.
The three input pixels must already be labelled in the shared frame. OpenCV AP3P proposes the
poses. Ground junctions measured in the current frame corroborate them, and the foot is checked
again after the pose is refined. Require exactly one passing fit. In a rendered check this
approach recovered oblique views where the coarse court finder withheld a seed. Use the existing
paint-seed path when a frontal view gives weak three-anchor geometry.
[OpenCV three-point pose estimation](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html)

For an oblique view with two labelled cord support pixels, `net_posts.initialize_court_pose_from_visible_posts`
can propose a foot from the current frame. It searches a narrow region below each support for two shaft edges, then traces
consistent contrast down to the visible end. A proposed foot goes through the same paint and reprojection checks as a supplied
foot. If both posts produce poses, the poses must agree across the court. The helper requires clear shaft contrast. Use it
with measured shared-frame support labels and known intrinsics.

`fit_view_timeline` combines per-sample landmark observations with `robust.camera_motion.analyze`
output for the same times. It can reuse the last pose across reliable samples within the allowed
offset in motion proxy pixels. The last fit must also be at most five seconds old by default.
Movement, unreliable samples, and failed fits clear the pose. Once the landmarks support a new
fit at a reliable sample, the timeline resumes returning poses. The tests use supplied synthetic
landmarks and a synthetic camera bump.
