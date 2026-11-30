"""Match store for `ocv ui`: registers local videos and persists match state.

Local-only by default. No network, no accounts. A match is a directory under
<data>/matches/<id>/ holding the uploaded source video (if any) and the
pipeline work dir; the match's JSON blobs -- match.json, result.json and the
labels doc -- are persisted through the configured storage backend
(opencourtvision.storage, issue #271) under the same relative layout
(matches/<id>/...). With no storage configured that backend is LocalStorage
rooted at the data dir, so the on-disk files are exactly what they have
always been; opting into an S3-compatible backend (settings.json / --storage)
moves only those JSON blobs, never the videos or work dirs. Path-registered
videos are never copied; they must live under an allowed root (the data dir,
plus any --allow-root entries) and probe as video.
"""
import datetime
import json
import os
import shutil
import uuid

from ..ffmpeg import duration as probe_duration
from ..ffmpeg import video_codec as probe_codec
from ..labels.points import parse_point_labels
from ..storage import make_storage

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
    """Owns <data>/matches/<id>/ and the match.json record inside each one.

    `storage` is the backend the JSON blobs (match records, results, labels)
    are persisted through; it defaults to local storage rooted at the data
    dir, which is the historical on-disk layout. The server builds the
    configured backend (see opencourtvision.storage.config) and passes it in.
    """

    def __init__(self, data_dir, allow_roots=(), storage=None):
        self.data_dir = os.path.abspath(os.path.expanduser(data_dir))
        self.matches_dir = os.path.join(self.data_dir, "matches")
        os.makedirs(self.matches_dir, exist_ok=True)
        self.storage = storage if storage is not None else make_storage(
            {"backend": "local", "root": self.data_dir})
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

    # -- storage keys --------------------------------------------------------
    # The blob keys mirror the on-disk layout under the data dir, so the
    # default LocalStorage(root=data_dir) writes exactly the paths above.
    def _record_key(self, match_id):
        return f"matches/{match_id}/match.json"

    def _result_key(self, match_id):
        return f"matches/{match_id}/result.json"

    def _labels_key(self, match_id, video_name):
        stem, _ = os.path.splitext(video_name)
        return f"matches/{match_id}/{stem}.labels.json"

    # -- persistence -------------------------------------------------------
    def _load_all(self):
        for key in self.storage.list_keys("matches/"):
            parts = key.split("/")
            if len(parts) != 3 or parts[2] != "match.json":
                continue
            match_id = parts[1]
            try:
                rec = json.loads(self.storage.get_bytes(key))
                if isinstance(rec, dict) and rec.get("id") == match_id:
                    self._matches[match_id] = rec
            except (OSError, ValueError):
                continue

    def _save(self, rec):
        self.storage.put_text(self._record_key(rec["id"]),
                              json.dumps(rec, indent=1, sort_keys=True))

    def save_result(self, match_id, result):
        """Persist an analysis result dict as the match's result blob."""
        self.storage.put_text(self._result_key(match_id),
                              json.dumps(result, indent=1, sort_keys=True))

    def load_result(self, match_id):
        """The match's parsed result dict, or None when absent or unreadable."""
        try:
            raw = self.storage.get_bytes(self._result_key(match_id))
        except OSError:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return None

    def read_labels(self, match_id, video_name):
        """The match's raw labels doc bytes, or None when no labels exist yet."""
        try:
            return self.storage.get_bytes(self._labels_key(match_id, video_name))
        except FileNotFoundError:
            return None

    def write_labels(self, match_id, video_name, obj):
        """Validate a labels doc and persist it through the storage backend.

        Mirrors ui.labels.save_labels: parse_point_labels validation (raises
        ValueError on invalid docs), the previous doc kept as a .bak blob,
        and the same serialization. Returns the doc as passed in.
        """
        parse_point_labels(obj)  # raises ValueError on invalid docs
        key = self._labels_key(match_id, video_name)
        if self.storage.exists(key):
            bak_key = key[: -len(".labels.json")] + ".labels.bak.json"
            self.storage.put_bytes(bak_key, self.storage.get_bytes(key))
        self.storage.put_text(key, json.dumps(obj, indent=1))
        return obj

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
