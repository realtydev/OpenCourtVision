"""Background analysis jobs for `ocv ui`.

One thread per job runs the existing pipeline via opencourtvision.api.engine
(real engine, or the built-in stub for demos/tests). Cancellation is
cooperative: the flag is checked before the engine starts and after it
returns; a running engine stage finishes, the result is then discarded.
Job state is a plain dict guarded by a lock; results persist as result.json
in the match dir so a server restart can re-list finished matches.
"""
import datetime
import json
import os
import threading
import traceback
import uuid

from ..api import engine as api_engine
from .labels import build_initial_labels, save_labels

# (work-dir artifact, stage name, progress) — the worker polls these while the
# engine runs so the UI can show more than a spinner.
ARTIFACT_STAGES = (
    ("rallies.json", "rallies", 0.25),
    ("segments.csv", "segments", 0.5),
    ("score_timeline.csv", "score", 0.75),
    ("swingcut_report.json", "report", 0.9),
)


def _utcnow():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _final_score_from_timeline(timeline):
    """Best-effort final score string from the last timeline row, or None."""
    if not timeline:
        return None
    last = timeline[-1].get("after") or {}
    call = last.get("call")
    sets = last.get("sets")
    if call:
        return str(call)
    if sets:
        return f"{sets[0]}-{sets[1]}"
    return None


class JobRunner:
    """Runs analysis jobs on worker threads. `analyze_fn` is injectable for tests."""

    def __init__(self, store, analyze_fn=None, default_engine="real"):
        self.store = store
        self.analyze_fn = analyze_fn or api_engine.analyze
        self.default_engine = default_engine
        self._lock = threading.Lock()
        self._jobs = {}
        self._threads = {}

    # -- queries -----------------------------------------------------------
    @staticmethod
    def _public(job):
        return {k: v for k, v in job.items() if not k.startswith("_")}

    @staticmethod
    def _progress_from_files(work_dir):
        """(stage, progress) from the pipeline artifacts present in work_dir."""
        stage, progress = "analyzing", 0.0
        for name, sname, prog in ARTIFACT_STAGES:
            if os.path.exists(os.path.join(work_dir, name)):
                stage, progress = sname, prog
        return stage, progress

    def get(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
            return self._public(job) if job is not None else None

    def running_for_match(self, match_id):
        with self._lock:
            for job in self._jobs.values():
                if job["match_id"] == match_id and job["status"] in ("queued", "running"):
                    return self._public(job)
        return None

    # -- lifecycle ---------------------------------------------------------
    def start(self, match, opts):
        """Start analysis for a match record. Raises ValueError if one is already running."""
        if self.running_for_match(match["id"]) is not None:
            raise ValueError("an analysis job is already running for this match")
        job = {
            "id": uuid.uuid4().hex[:12],
            "match_id": match["id"],
            "status": "queued",
            "stage": "queued",
            "progress": 0.0,
            "error": None,
            "created": _utcnow(),
            "finished": None,
        }
        cancel = threading.Event()
        done = threading.Event()
        with self._lock:
            self._jobs[job["id"]] = job
            job["_cancel"] = cancel
        t = threading.Thread(target=self._worker, args=(job, match, dict(opts or {}), cancel, done),
                             name=f"ocv-ui-job-{job['id']}", daemon=True)
        with self._lock:
            self._threads[job["id"]] = t
        t.start()
        return self._public(job)

    def cancel(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
            thread = self._threads.get(job_id)
        if job is None:
            return None
        job["_cancel"].set()
        if job["status"] in ("queued", "running"):
            # The worker adopts the cancellation when it next checks; if the
            # thread already finished, _worker has set the terminal state.
            if thread is not None and not thread.is_alive():
                self._adopt_cancel(job)
        return self._public(job)

    def _adopt_cancel(self, job):
        if job["status"] in ("queued", "running"):
            job["status"] = "cancelled"
            job["stage"] = "cancelled"
            job["finished"] = _utcnow()
            self.store.update(job["match_id"], status="imported")

    # -- worker ------------------------------------------------------------
    def _set(self, job, **fields):
        with self._lock:
            job.update(fields)

    def _monitor(self, job, work_dir, done):
        """Poll pipeline artifacts so the UI sees stage progress while analyze runs."""
        while not done.wait(1.0):
            stage, progress = self._progress_from_files(work_dir)
            with self._lock:
                if job["status"] == "running":
                    job["stage"] = stage
                    job["progress"] = progress

    def _worker(self, job, match, opts, cancel, done):
        work_dir = match["work_dir"]
        os.makedirs(work_dir, exist_ok=True)
        monitor = threading.Thread(target=self._monitor, args=(job, work_dir, done),
                                   name=f"ocv-ui-monitor-{job['id']}", daemon=True)
        try:
            self._set(job, status="running", stage="analyzing", progress=0.0)
            self.store.update(match["id"], status="analyzing")
            if cancel.is_set():
                self._set(job, status="cancelled", stage="cancelled", finished=_utcnow())
                self.store.update(match["id"], status="imported")
                return
            monitor.start()
            engine = opts.pop("engine", None) or self.default_engine
            call_opts = dict(opts)
            call_opts["engine"] = engine
            call_opts["work"] = work_dir
            result = self.analyze_fn(match["source"], call_opts)
            if cancel.is_set():
                self._set(job, status="cancelled", stage="cancelled", finished=_utcnow())
                self.store.update(match["id"], status="imported")
                return
            result_dict = result.to_dict() if hasattr(result, "to_dict") else dict(result)
            with open(self.store.result_path(match["id"]), "w") as f:
                json.dump(result_dict, f, indent=1, sort_keys=True)
            timeline = result_dict.get("score_timeline") or []
            points = result_dict.get("points") or []
            labels_doc = build_initial_labels(match, result_dict, work_dir)
            labels_path = self.store.labels_path(match["id"], match["video_name"])
            save_labels(labels_path, labels_doc)
            confirmed = sum(1 for s in labels_doc.get("points", [])
                            if s.get("kind") == "point" and s.get("winner") in ("A", "B"))
            self.store.update(
                match["id"],
                status="done",
                n_points=len(points),
                final_score=_final_score_from_timeline(timeline),
                labels_confirmed=confirmed,
            )
            self._set(job, status="done", stage="done", progress=1.0, finished=_utcnow())
        except Exception as e:  # noqa: BLE001 - job failures are reported, not raised
            self._set(job, status="failed", stage="failed", error=f"{type(e).__name__}: {e}"[:500],
                      finished=_utcnow())
            self.store.update(match["id"], status="failed")
            traceback.print_exc()
        finally:
            done.set()
            monitor.join(timeout=5)
            with self._lock:
                job.pop("_cancel", None)
