# Evaluate padel racket hits on reviewed audio

Label continuous windows on the original recording's timeline. Use both picture and audio to identify each racket contact. Mark glass, wall, and other audible contacts for error attribution. Use `uncertain` when the source of a contact is unresolved. Include short margins outside the contacts you want to score so timing tolerance can work at the window edges. Choose windows before inspecting candidate predictions. Keep recording and venue groups separate when selecting thresholds and reporting results.

Keep media and local annotation files under your own data directory. If selecting a public source from the catalogue, recheck its licence and attribution using the [CC footage workflow](../tools/cc_footage/README.md). The schema uses timestamps and event types only.

Save labels as JSON. These times are invented.

```json
{
  "schema": "ocv.padel_audio_labels.v1",
  "windows": [{
    "start_s": 10.0,
    "end_s": 13.0,
    "events": [
      {"t_s": 10.52, "kind": "racket"},
      {"t_s": 11.04, "kind": "glass"},
      {"t_s": 12.08, "kind": "uncertain"}
    ]
  }]
}
```

Each window is start-inclusive and end-exclusive. Submit windows in time order with no overlap. An empty event list means the window was reviewed and contained no contacts to label. Run from the repository root with FFmpeg and FFprobe available.

```sh
python benchmarks/eval_padel_audio.py "$OCV_DATA/padel.mp4" "$OCV_DATA/padel-audio-labels.json"
```

The evaluator decodes the reviewed ranges and enough nearby audio for the detector's background estimate. The result reports decoded seconds, reviewed seconds and recording coverage. Candidates in the extra audio are counted separately. Candidates are matched one-to-one within a reviewed window at ±50 ms. The assignment first maximizes matched racket events, then minimizes total timing error. Unmatched candidates near a confirmed source count as false positives and are attributed to that source. A candidate near an uncertain event only is withheld from precision and counted separately. Record the number withheld with every reported result. Precision or recall is null when its denominator is zero.

[Event-based sound detection metrics](https://dcase.community/challenge2016/metrics)

## Compare the experimental rebound filter

Run both modes against the same media and reviewed windows.

```sh
python benchmarks/eval_padel_audio.py "$OCV_DATA/padel.mp4" "$OCV_DATA/padel-audio-labels.json"
python benchmarks/eval_padel_audio.py "$OCV_DATA/padel.mp4" "$OCV_DATA/padel-audio-labels.json" --rebound-filter
python benchmarks/eval_padel_rebounds.py
python benchmarks/eval_padel_rebounds.py --rebound-filter
python benchmarks/eval_padel_rebounds.py --seeds 30 31 32 33 34 35 --channel highpass-echo
python benchmarks/eval_padel_rebounds.py --seeds 30 31 32 33 34 35 --channel highpass-echo --rebound-filter
```

The filter compares power in 300–2100 Hz and 2100–6000 Hz in a 35 ms window
around each onset. It drops low-band-dominant candidates before the minimum
distance between peaks is applied, so a loud rebound cannot suppress a nearby
racket candidate that passes the filter. Both reports include the
`rebound_filter` setting.

The current synthetic generator uses high-frequency racket pops and adds a
low-frequency component to every rebound. The high-pass/echo stress fixture
attenuates that component with a 1.4 kHz high-pass filter and mixes in a
weaker copy delayed by 29 ms. It keeps the same labels. On recordings, compare missed
rackets and false positives by contact type and venue. Microphone response,
overlapping contacts, and reverberation can change the power ratio. The
filter is available for evaluation only.

[PadelTracker100 annotation methods](https://doi.org/10.1016/j.dib.2026.112546) · [SciPy peak distance](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.find_peaks.html)

## Compare with the public CVPR Workshops rally dataset

Place one rally and the authors' `metadata/hits.csv` in your local data directory.
Keep the original rally basename so the evaluator can select its annotations.

```sh
python benchmarks/eval_padel_hit_windows.py "$OCV_DATA/20230528_VIGO_13.mp4" "$OCV_DATA/hits.csv"
```

This runs both modes on the same decoded audio. The reported coverage assigns
onsets one-to-one to the authors' start-inclusive, end-exclusive hit windows.
An onset can cover at most one window, including where the annotations overlap.
An unmatched candidate may be a duplicate, a rebound, or another sound. The
dataset's windows provide interval coverage. Use the reviewed-window evaluator
above for exact-contact precision and source attribution.

[Public rally files and hit annotations](https://cloud.ilabt.imec.be/index.php/s/TFimLDWno6W9ED3) · [Annotation method](https://doi.org/10.1109/CVPRW63382.2024.00335)
