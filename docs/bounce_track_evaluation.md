# Evaluating bounce detection on paired tracks

Run `python -m benchmarks.eval_bounce_tracks` for the generated rallies.
The two arms use the same calibrated camera, cadence, and existing 3D bounce
fitter. The labelled arm receives annotated ball pixels. The predicted arm
receives the top predicted pixel per exposure. In the synthetic benchmark,
those predictions come from a simulator with noise, misses, and clutter.
Neither arm receives the bounce or racket labels during fitting.

For local evaluation, pass `--manifest /path/to/heldout.json` with a top-level
`clips` array. Each clip needs these fields.

| Field | Format |
| --- | --- |
| `camera` | Pinhole camera `K`, `R`, `t`, and `image_size` in the ball fitter's units |
| `fps`, `source_start_s` | Native fixed cadence and source time of the first exposure |
| `labelled`, `predicted` | Equal-length arrays of full-source `[x, y]` pixels or `null`, one entry per exposure |
| `bounces` | Referenced `[source_seconds, court_x_metres, court_y_metres]` ground events |
| `contacts_s` | Separately annotated source seconds for racket contacts |

Use fixed-camera windows with reviewed labels for all bounce and racket
events. Use a consistent court orientation with the near baseline at
`y=0`. A gap in either track is a null row. Keep labels, predictions, and
media outside the repository. The report contains counts and errors per clip.

`--tolerance-s 0.04 0.08` matches bounce times one to one for both windows.
After bounce matching, the report counts the remaining predictions within the
same tolerance of a racket contact and the number of distinct contacts paired
to those false bounces. Side-specific recall and errors use the labelled
bounce side. Side-specific false positives use the predicted bounce location.
Timing and court-plane errors are mean absolute milliseconds and mean
Euclidean centimetres on matched bounces. Undefined metrics are null.
