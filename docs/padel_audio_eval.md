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
