#!/usr/bin/env python3
"""Pre-seed a labeler session from what we already know about a match (stdlib only).

  python3 make_seed.py --segments segments.csv [--sv sv_points.json] --video "match.MP4" --date 2026-10-17 --out seed.json
  python3 make_seed.py --prelabels prelabels.json --out seed.json

segments.csv: our rally segmenter output (idx,start_s,end_s,...; times on the video timeline).
sv_points.json: story.highlight.points_from_swingvision() output ({"points": [{winner, server, t_last, ...}]}), whose
t_last is SwingVision "Video Time" (video time = t_last + --sv-offset, 2.00 s on 17 Oct). Matched SwingVision points give
SUGGESTED winners/servers only: the labeler shows them greyed and they are not ground truth until confirmed.
Teams: A = host (the recording user's side, as in scoring/decoder.py), B = guest.
"""
import argparse
import csv
import json
import os
from math import isfinite


def _seed_document(points, video, date, final, teams, first_server=None):
    return {"schema": "ocv.labeler_seed.v1", "video": video, "date": date, "sport": "tennis", "preset": "advantage",
            "final_hint": final, "teams": teams, "first_server": first_server, "points": points}


def build_seed(segments, sv_points=None, sv_offset=2.0, video=None, date=None, final=None, tol=5.0):
    segs = [dict(start=round(float(r["start_s"]), 3), end=round(float(r["end_s"]), 3), src_idx=int(r["idx"])) for r in segments]
    side = {"host": "A", "guest": "B"}
    used = set()
    for p in sv_points or []:
        t = float(p["t_last"]) + sv_offset
        def gap(s):
            return 0.0 if s["start"] <= t <= s["end"] else min(abs(t - s["start"]), abs(t - s["end"]))
        cands = [i for i, s in enumerate(segs) if gap(s) <= tol and i not in used]
        if cands:
            i = min(cands, key=lambda j: gap(segs[j]))
        else:                                  # the segmenter missed this point: add a segment around SwingVision's
            span = float(p.get("rally_span_s") or 0.0)
            segs.append(dict(start=round(max(0.0, t - span - 6.0), 3), end=round(t + 2.0, 3), src_idx=None, sv_only=True))
            i = len(segs) - 1
        used.add(i)
        segs[i]["sugg_winner"] = side.get(p.get("winner"))
        segs[i]["sugg_server"] = side.get(p.get("server"))
        segs[i]["sv_point"] = p.get("point")
        if p.get("detail"):
            segs[i]["sv_detail"] = p["detail"]
    segs.sort(key=lambda s: s["start"])
    for a, b in zip(segs, segs[1:]):          # one segment held two SwingVision points: split it where the 2nd starts
        if a["end"] > b["start"]:
            a["end"] = round(max(a["start"] + 1.0, b["start"] - 0.05), 3)
            a["split_by_seed"] = True
    for s in segs:
        if "sv_point" not in s:
            s["sugg_kind"] = "non_point?"     # no SwingVision point: often a fault, let, or a cut-short rally
    first_server = next((s["sugg_server"] for s in segs if s.get("sugg_server")), None)
    return _seed_document(segs, video, date, final, {"A": "Host (my side)", "B": "Guest"}, first_server)


def build_prelabel_seed(document, *, video=None, date=None, final=None):
    """Copy only source-clock review windows from the CC prelabel export."""
    if not isinstance(document, dict) or document.get("schema") != "vamos-prelabel-v0":
        raise ValueError("expected a complete vamos-prelabel-v0 file")
    if (document.get("sport"), document.get("video_kind"), document.get("label_mode")) != ("tennis", "full_match", "match"):
        raise ValueError("scoring review needs full-match tennis prelabels with label_mode match")
    rallies = document.get("rallies")
    if not isinstance(rallies, list) or not rallies:
        raise ValueError("prelabels contain no review windows")
    points, seen = [], set()
    for row in rallies:
        if not isinstance(row, dict):
            raise ValueError("each rally must be a record")
        idx, start, end = row.get("rally"), row.get("start_s"), row.get("end_s")
        if type(idx) is not int or idx <= 0 or idx in seen:
            raise ValueError("prelabel rally IDs must be unique positive integers")
        if (any(type(t) not in (int, float) or not isfinite(t) for t in (start, end))
                or not max(0.0, start) < end):
            raise ValueError(f"rally {idx} has an invalid review interval")
        points.append({"start": max(0.0, start), "end": end, "src_idx": idx})
        seen.add(idx)
    points.sort(key=lambda point: point["start"])
    name = video or document.get("video")
    seed = _seed_document(points, os.path.basename(name) if name else None, date, final, {"A": "Team A", "B": "Team B"})
    return dict(seed, verified=False)


def main(argv=None):
    ap = argparse.ArgumentParser()
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--segments", help="pipeline segments CSV")
    source.add_argument("--prelabels", help="CC full-match tennis prelabels.json")
    ap.add_argument("--sv")
    ap.add_argument("--sv-offset", type=float, default=2.0)
    ap.add_argument("--video")
    ap.add_argument("--date")
    ap.add_argument("--final")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.prelabels and a.sv:
        ap.error("--sv requires --segments")
    try:
        if a.prelabels:
            with open(a.prelabels, encoding="utf-8") as handle:
                seed = build_prelabel_seed(json.load(handle), video=a.video, date=a.date, final=a.final)
        else:
            with open(a.segments, newline="", encoding="utf-8") as handle:
                segs = list(csv.DictReader(handle))
            sv = None
            if a.sv:
                with open(a.sv, encoding="utf-8") as handle:
                    sv = json.load(handle)["points"]
            seed = build_seed(segs, sv, a.sv_offset, a.video and os.path.basename(a.video), a.date, a.final)
        with open(a.out, "w", encoding="utf-8") as handle:
            json.dump(seed, handle, indent=1)
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        ap.error(str(exc))
    n = sum("sv_point" in s for s in seed["points"])
    print(f"{a.out}: {len(seed['points'])} segments, {n} with SwingVision suggestions")


if __name__ == "__main__":
    main()
