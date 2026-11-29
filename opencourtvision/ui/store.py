"""Match store for `ocv ui`: registers local videos and persists match state.

Local-only. No network, no accounts. A match is a directory under
<data>/matches/<id>/ holding match.json, the uploaded source video (if any),
result.json, labels, and the pipeline work dir. Path-registered videos are
never copied; they must live under an allowed root (the data dir, plus any
--allow-root entries) and probe as video.
"""
import datetime
import json
import os
import shutil
import uuid

from ..ffmpeg import duration as probe_duration
from ..ffmpeg import video_codec as probe_codec

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
MAX_UPLOAD_BYTES = 64 * 1024 * 1024 * 1024


def is_video_file(path):
    """True only if the extension is a video type and ffprobe finds a video stream."""
    if os.path.splitext(path)[1].lower() not in VIDEO_EXTENSIONS:
        return False
    try:
        if not probe_codec(path):
            return False
        probe_duration(path)
    except Exception:  # noqa: BLE001 - any probe failure means "not a usable video"
        return False
    return True


def _utcnow():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class MatchStore:
    """Owns <data>/matches/<id>/ and the match.json record inside each one."""

    def __init__(self, data_dir, allow_roots=()):
        self.data_dir = os.path.abspath(os.path.expanduser(data_dir))
        self.matches_dir = os.path.join(self.data_dir, "matches")
        os.makedirs(self.matches_dir, exist_ok=True)
        self.allow_roots = [os.path.realpath(os.path.abspath(os.path.expanduser(r)))
                            for r in (allow_roots or ())]
        self.allow_roots.append(os.path.realpath(self.data_dir))
        self._matches = {}
        self._load_all()

    # -- paths -------------------------------------------------------------
    def match_dir(self, match_id):
        return os.path.join(self.matches_dir, match_id)

    def record_path(self, match_id):
        return os.path.join(self.match_dir(match_id), "match.json")

    def result_path(self, match_id):
        return os.path.join(self.match_dir(match_id), "result.json")

    def labels_path(self, match_id, video_name):
        stem, _ = os.path.splitext(video_name)
        return os.path.join(self.match_dir(match_id), stem + ".labels.json")

    def work_dir(self, match_id):
        return os.path.join(self.match_dir(match_id), "work")

    # -- persistence -------------------------------------------------------
    def _load_all(self):
        if not os.path.isdir(self.matches_dir):
            return
        for match_id in sorted(os.listdir(self.matches_dir)):
            path = self.record_path(match_id)
            if not os.path.isfile(path):
                continue
            try:
                with open(path) as f:
                    rec = json.load(f)
                if isinstance(rec, dict) and rec.get("id") == match_id:
                    self._matches[match_id] = rec
            except (OSError, ValueError):
                continue

    def _save(self, rec):
        path = self.record_path(rec["id"])
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(rec, f, indent=1, sort_keys=True)
        os.replace(tmp, path)

    # -- queries -----------------------------------------------------------
    def get(self, match_id):
        return self._matches.get(match_id)

    def list(self):
        return [self._matches[k] for k in sorted(self._matches, key=lambda m: self._matches[m].get("created", ""), reverse=True)]

    def update(self, match_id, **fields):
        rec = self._matches.get(match_id)
        if rec is None:
            return None
        rec.update(fields)
        self._save(rec)
        return rec

    # -- creation ----------------------------------------------------------
    def new_match_dir(self):
        match_id = uuid.uuid4().hex[:12]
        mdir = self.match_dir(match_id)
        os.makedirs(mdir, exist_ok=True)
        os.makedirs(self.work_dir(match_id), exist_ok=True)
        return match_id, mdir

    def _new_record(self, match_id, name, source, source_kind, duration):
        rec = {
            "id": match_id,
            "name": name,
            "video_name": os.path.basename(source),
            "source": source,
            "source_kind": source_kind,  # "uploaded" | "registered"
            "status": "imported",
            "created": _utcnow(),
            "duration": duration,
            "n_points": None,
            "final_score": None,
            "labels_confirmed": 0,
            "work_dir": self.work_dir(match_id),
            "result_path": self.result_path(match_id),
        }
        self._matches[match_id] = rec
        self._save(rec)
        return rec

    def register_upload(self, match_id, mdir, filename, tmp_path):
        """Validate an uploaded file, move it into the match dir, create the record."""
        ext = os.path.splitext(filename)[1].lower()
        if ext not in VIDEO_EXTENSIONS:
            raise ValueError(f"not a video file: {filename!r}")
        dest = os.path.join(mdir, "source" + ext)
        shutil.move(tmp_path, dest)
        try:
            if not is_video_file(dest):
                raise ValueError(f"not a usable video file: {filename!r}")
            dur = probe_duration(dest)
        except ValueError:
            if os.path.exists(dest):
                os.remove(dest)
            raise
        return self._new_record(match_id, os.path.splitext(filename)[0], dest, "uploaded", dur)

    def register_path(self, path):
        """Register an existing local video by path. It must live under an allowed root."""
        resolved = os.path.realpath(os.path.abspath(os.path.expanduser(path)))
        if not os.path.isfile(resolved):
            raise FileNotFoundError(f"no such file: {path!r}")
        if not any(resolved == r or resolved.startswith(r + os.sep) for r in self.allow_roots):
            raise PermissionError(f"path is outside the allowed roots: {path!r}")
        if not is_video_file(resolved):
            raise ValueError(f"not a usable video file: {path!r}")
        match_id, mdir = self.new_match_dir()
        dur = probe_duration(resolved)
        return self._new_record(match_id, os.path.splitext(os.path.basename(resolved))[0],
                                resolved, "registered", dur)
