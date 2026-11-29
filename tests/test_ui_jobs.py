"""Tests for opencourtvision.ui.jobs (background analysis jobs)."""
import json
import os
import threading
import time

import pytest

from opencourtvision.api.engine import analyze as real_analyze
from opencourtvision.ui.jobs import JobRunner
from opencourtvision.ui.store import MatchStore


def _match(store, video="match.mp4"):
    match_id, mdir = store.new_match_dir()
    rec = {"id": match_id, "name": "m", "video_name": video, "source": os.path.join(mdir, "source.mp4"),
           "source_kind": "registered", "status": "imported", "created": "x", "duration": 10.0,
           "n_points": None, "final_score": None, "labels_confirmed": 0,
           "work_dir": store.work_dir(match_id), "result_path": store.result_path(match_id)}
    store._matches[match_id] = rec
    store._save(rec)
    return rec


def _wait(runner, job_id, timeout=15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = runner.get(job_id)
        if job["status"] in ("done", "failed", "cancelled"):
            return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} still {runner.get(job_id)['status']} after {timeout}s")


def test_start_runs_stub_and_persists(tmp_path):
    store = MatchStore(str(tmp_path / "data"))
    runner = JobRunner(store, default_engine="stub")
    match = _match(store)
    job = runner.start(match, {})
    assert job["status"] in ("queued", "running")  # snapshot taken at start; worker flips it
    done = _wait(runner, job["id"])
    assert done["status"] == "done"
    assert done["progress"] == 1.0
    result_path = store.result_path(match["id"])
    assert os.path.isfile(result_path)
    with open(result_path) as f:
        result = json.load(f)
    assert len(result["points"]) == 24
    assert result["meta"]["engine"] == "stub"
    rec = store.get(match["id"])
    assert rec["status"] == "done"
    assert rec["n_points"] == 24
    assert result["score_timeline"], "stub result should have a timeline"
    assert result["score_timeline"][-1]["after"]["call"]
    assert rec["final_score"] == result["score_timeline"][-1]["after"]["call"]
    assert os.path.isfile(store.labels_path(match["id"], "match.mp4"))
    assert all(not k.startswith("_") for k in done)


def test_start_twice_conflict(tmp_path):
    store = MatchStore(str(tmp_path / "data"))
    started = threading.Event()

    def slow(video, opts):
        started.set()
        time.sleep(3)
        return real_analyze(video, {**opts, "engine": "stub"})

    runner = JobRunner(store, default_engine="stub", analyze_fn=slow)
    match = _match(store)
    job = runner.start(match, {})
    assert started.wait(5)
    with pytest.raises(ValueError, match="already running"):
        runner.start(match, {})
    assert _wait(runner, job["id"])["status"] == "done"


def test_cancel_discards_result(tmp_path):
    store = MatchStore(str(tmp_path / "data"))

    def slow(video, opts):
        time.sleep(5)
        return real_analyze(video, {**opts, "engine": "stub"})

    runner = JobRunner(store, default_engine="stub", analyze_fn=slow)
    match = _match(store)
    job = runner.start(match, {})
    time.sleep(0.2)
    cancelled = runner.cancel(job["id"])
    assert cancelled["id"] == job["id"]  # terminal state is adopted by the worker
    done = _wait(runner, job["id"])
    assert done["status"] == "cancelled"
    assert not os.path.isfile(store.result_path(match["id"]))
    assert runner.cancel("nope") is None


def test_failure(tmp_path):
    store = MatchStore(str(tmp_path / "data"))

    def boom(video, opts):
        raise RuntimeError("pipeline exploded")

    runner = JobRunner(store, default_engine="stub", analyze_fn=boom)
    match = _match(store)
    job = runner.start(match, {})
    done = _wait(runner, job["id"])
    assert done["status"] == "failed"
    assert "pipeline exploded" in done["error"]
    assert store.get(match["id"])["status"] == "failed"


def test_progress_from_files(tmp_path):
    store = MatchStore(str(tmp_path / "data"))
    runner = JobRunner(store)
    work = tmp_path / "work"
    work.mkdir()
    assert runner._progress_from_files(str(work)) == ("analyzing", 0.0)
    (work / "rallies.json").write_text("{}")
    assert runner._progress_from_files(str(work)) == ("rallies", 0.25)
    (work / "segments.csv").write_text("start_s,end_s\n0,1\n")
    assert runner._progress_from_files(str(work)) == ("segments", 0.5)
    (work / "score_timeline.csv").write_text("t\n0\n")
    assert runner._progress_from_files(str(work)) == ("score", 0.75)
    (work / "swingcut_report.json").write_text("{}")
    assert runner._progress_from_files(str(work)) == ("report", 0.9)
