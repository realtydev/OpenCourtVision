import argparse
import csv
import json
import os
import subprocess
import sys

from benchmarks.eval_structural_start import opening
from opencourtvision.events import Event, save
from opencourtvision.ffmpeg import duration
from opencourtvision.pipeline import add_arguments, run
from opencourtvision.story import build


def _args(video, work, *extra):
    return add_arguments(argparse.ArgumentParser()).parse_args([video, "--final", "6-4 6-3", "--work", work, *extra])


def test_full_pipeline_with_story_and_render(clips, tmp_path):
    gt = json.load(open(clips["match_sim"]["gt"]))
    work, out = str(tmp_path / "work"), str(tmp_path / "out")
    rally = next(r for r in gt["rallies"] if r[0] >= gt["match_start_s"] and len(r) >= 5)
    pose = tmp_path / "pose.json"
    save(pose, [Event("contact", rally[2], "near", verified=True, attrs={"precontact_displacement_m": 3.0})])
    advisory_start = gt["match_start_s"] + 4
    observations = tmp_path / "point-observations.json"
    observations.write_text(json.dumps(opening(advisory_start, 20)), encoding="utf-8")
    rep = run(_args(clips["match_sim"]["mp4"], work, "--story", "--story-pose", str(pose),
                    "--render", out, "--name", "Synthetic", "--structural-observations", str(observations)))
    assert rep["structural_start"]["start_s"] == advisory_start
    report = json.loads((tmp_path / "work" / "swingcut_report.json").read_text())
    assert report["structural_start"] == rep["structural_start"]
    assert abs(rep["match_start_s"] - gt["match_start_s"]) <= 2.1  # snapped to a 2 s keyframe grid later; start itself is exact
    assert rep["checks"]["segments"] == len(gt["rallies"]) - sum(1 for r in gt["rallies"] if r[0] < gt["match_start_s"])
    for f in ("rallies.json", "segments.csv", "score_timeline.csv", "story.json", "swingcut_report.json"):
        assert os.path.exists(os.path.join(work, f))
    pts = os.path.join(out, "Synthetic - points only 4K.mp4")
    hl = os.path.join(out, "Synthetic - highlights 4K.mp4")
    assert duration(pts) > duration(hl) > 0
    st = json.load(open(os.path.join(work, "story.json")))
    assert {b["beat"] for b in st["beats"]} >= {"opener", "longest rally", "close"}
    assert any(shot.get("movement_m") == 3.0 and abs(shot["t"] - rally[2]) <= 0.025
               for shot in st["difficult_shots"])


def test_story_empty():
    assert build([], [], 0.0) == {}


def test_cli_help():
    for mod in ("swingcut", "match_start", "reel"):
        r = subprocess.run([sys.executable, "-m", f"opencourtvision.cli.{mod}", "--help"], capture_output=True, text=True)
        assert r.returncode == 0 and "usage" in r.stdout


def test_rallies_only_mode_pipeline(clips, tmp_path):
    work = str(tmp_path / "work")
    a = add_arguments(argparse.ArgumentParser()).parse_args([clips["match_sim"]["mp4"], "--mode", "rallies", "--work", work,
                                                             "--reel-order", "rank", "--region", "US"])
    doc = run(a)
    assert doc["schema"] == "ocv.rally_list.v1" and doc["mode"] == "rallies" and doc["order"] == "rank"
    assert doc["n_rallies"] > 0 and sorted(doc["reel"]) == list(range(1, doc["n_rallies"] + 1))
    assert os.path.exists(os.path.join(work, "rally_list.json"))
    for f in ("score_timeline.csv", "swingcut_report.json"):       # no score engine output in rallies-only mode
        assert not os.path.exists(os.path.join(work, f))
    assert doc["suggestion"]["suggested"] in ("match", "rallies")


def test_match_mode_without_final_runs_and_withholds_measured_final(clips, tmp_path):
    """--final is an optional override, not a requirement: match mode runs without it, the measured
    final is withheld (audio-only segments abstain on winners), and no override is recorded."""
    gt = json.load(open(clips["match_sim"]["gt"]))
    work = str(tmp_path / "work")
    a = add_arguments(argparse.ArgumentParser()).parse_args([clips["match_sim"]["mp4"], "--work", work])
    assert a.final is None
    rep = run(a)
    assert abs(rep["match_start_s"] - gt["match_start_s"]) <= 2.1
    assert "structural_start" not in rep
    assert rep["final_override"] is None
    assert rep["final_score_measured"]["measured"] is False
    assert rep["winners_accepted"] == 0
    # audio-only points abstain; known first-serve faults are not counted as scored points
    assert rep["winners_abstained"] >= 1
    assert rep["winners_abstained"] <= rep["checks"]["segments"]
    assert os.path.exists(os.path.join(work, "segments.csv"))
    assert "winner" in open(os.path.join(work, "segments.csv")).readline()
    assert os.path.exists(os.path.join(work, "swingcut_report.json"))
    assert "serve_positions" not in rep
    assert open(os.path.join(work, "score_timeline.csv")).readline().strip().endswith(",flag")


def test_player_tracks_add_server_and_side_to_the_score_timeline(clips, tmp_path):
    """Opt-in --player-tracks: A set next to the centre mark on the near deuce half, B wide on the far deuce half."""
    video = clips["match_sim"]["mp4"]
    centre = 10.97 / 2
    frames = [{"t_s": i / 2, "players": {"A": {"court_xy": [centre + 0.8, -0.3]},
                                         "B": {"court_xy": [centre - 3.2, 24.5]}}}
              for i in range(int(duration(video) * 2) + 1)]
    tracks = tmp_path / "tracks.json"
    tracks.write_text(json.dumps(frames), encoding="utf-8")
    work = str(tmp_path / "work")
    rep = run(add_arguments(argparse.ArgumentParser()).parse_args([video, "--work", work, "--player-tracks", str(tracks)]))
    serves = rep["serve_positions"]
    assert len(serves) == rep["checks"]["segments"] > 0
    assert all((s["server"], s["side"], s["ends"]) == ("A", "deuce", 0) for s in serves)
    with open(os.path.join(work, "score_timeline.csv")) as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == len(serves)
    assert {(r["server"], r["serve_side"]) for r in rows} == {("A", "deuce")}