"""Issue #271 app wiring: `ocv ui` resolves its storage backend from config
(settings.json / $OCV_STORAGE / explicit config) and the match store persists
match records, results and labels through make_storage.

Guarantees pinned here:
  * no config -> LocalStorage rooted at the data dir, and the bytes on disk are
    exactly what the app wrote before the wiring (same paths, same JSON);
  * a settings/env config selecting S3 constructs the S3 backend with the
    configured bucket/endpoint/region, credentials from the credential store
    only (mocked -- no network, no real keychain);
  * missing keychain credentials fail closed (StorageError), never a silent
    fall back to local.
"""
import io
import json
import os
import threading
import urllib.request

import pytest

from opencourtvision.storage import LocalStorage, MemoryCredentialStore, S3Storage, StorageError
from opencourtvision.storage.config import describe_storage, make_storage_for_data_dir, read_storage_config
from opencourtvision.ui.labels import build_initial_labels
from opencourtvision.ui.store import MatchStore

CREDS = {"access_key_id": "AKIDEXAMPLE", "secret_access_key": "secret-example"}
S3_CONFIG = {"backend": "s3", "bucket": "ocv-bucket",
             "endpoint_url": "https://acct.r2.cloudflarestorage.com", "region": "auto"}


# --------------------------------------------------------------------- config

def test_no_config_is_none_and_local_default(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    assert read_storage_config(str(data), environ={}) is None
    st = make_storage_for_data_dir(str(data), environ={})
    assert isinstance(st, LocalStorage) and st.root == str(data)


def test_settings_file_selects_backend(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "settings.json").write_text(json.dumps({"storage": S3_CONFIG}))
    assert read_storage_config(str(data), environ={}) == S3_CONFIG
    store = MemoryCredentialStore()
    store.set("s3", CREDS)
    st = make_storage_for_data_dir(str(data), environ={}, credential_store=store)
    assert isinstance(st, S3Storage)
    assert st.bucket == "ocv-bucket"
    assert st.endpoint_url == "https://acct.r2.cloudflarestorage.com"
    assert st.region == "auto"
    assert describe_storage(st) == {"backend": "s3", "bucket": "ocv-bucket",
                                    "endpoint_url": "https://acct.r2.cloudflarestorage.com",
                                    "region": "auto"}


def test_env_var_beats_settings_file(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "settings.json").write_text(json.dumps({"storage": S3_CONFIG}))
    env = {"OCV_STORAGE": json.dumps({"backend": "local", "root": str(tmp_path / "elsewhere")})}
    assert read_storage_config(str(data), environ=env)["root"] == str(tmp_path / "elsewhere")


def test_malformed_config_fails_loudly(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "settings.json").write_text("{not json")
    with pytest.raises(ValueError, match="settings.json"):
        read_storage_config(str(data), environ={})
    with pytest.raises(ValueError, match="OCV_STORAGE"):
        read_storage_config(str(data), environ={"OCV_STORAGE": "[1, 2]"})
    (data / "settings.json").write_text(json.dumps({"storage": "s3"}))
    with pytest.raises(ValueError, match="storage"):
        read_storage_config(str(data), environ={})


def test_credentials_in_settings_are_rejected(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    bad = dict(S3_CONFIG, access_key_id="AKID", secret_access_key="x")
    (data / "settings.json").write_text(json.dumps({"storage": bad}))
    with pytest.raises(ValueError, match="keychain"):
        make_storage_for_data_dir(str(data), environ={}, credential_store=MemoryCredentialStore())


def test_missing_credentials_fail_closed(tmp_path):
    # The backend builds (client is lazy) but the first store operation raises
    # StorageError instead of silently using local storage or no credentials.
    st = make_storage_for_data_dir(str(tmp_path / "data"), config=S3_CONFIG,
                                   credential_store=MemoryCredentialStore())
    assert isinstance(st, S3Storage)
    with pytest.raises(StorageError):
        MatchStore(str(tmp_path / "data"), storage=st)


# --------------------------------------------------------------------- store

def _record(store, video="match.mp4"):
    match_id, _mdir = store.new_match_dir()
    return store._new_record(match_id, "m", os.path.join(store.match_dir(match_id), "source.mp4"),
                             "registered", 10.0)


def test_default_store_writes_the_historical_bytes(tmp_path):
    data = tmp_path / "data"
    store = MatchStore(str(data))
    assert isinstance(store.storage, LocalStorage) and store.storage.root == str(data)
    rec = _record(store)
    with open(store.record_path(rec["id"]), "rb") as f:
        assert f.read() == json.dumps(rec, indent=1, sort_keys=True).encode()
    result = {"points": [{"id": 1}], "meta": {"engine": "stub"}}
    store.save_result(rec["id"], result)
    with open(store.result_path(rec["id"]), "rb") as f:
        assert f.read() == json.dumps(result, indent=1, sort_keys=True).encode()
    assert store.load_result(rec["id"]) == result
    assert store.load_result("missing") is None
    # a fresh store over the same data dir sees the record again
    assert MatchStore(str(data)).get(rec["id"])["id"] == rec["id"]


def test_default_store_labels_bytes_and_backup(tmp_path):
    store = MatchStore(str(tmp_path / "data"))
    rec = _record(store)
    doc = build_initial_labels(rec, {"points": [], "meta": {}}, store.work_dir(rec["id"]))
    store.write_labels(rec["id"], rec["video_name"], doc)
    path = store.labels_path(rec["id"], rec["video_name"])
    with open(path, "rb") as f:
        assert f.read() == json.dumps(doc, indent=1).encode()
    assert store.read_labels(rec["id"], rec["video_name"]) == json.dumps(doc, indent=1).encode()
    assert store.read_labels(rec["id"], "other.mp4") is None
    doc2 = dict(doc, labeler={"tool": "ocv ui", "version": "phase2"})
    store.write_labels(rec["id"], rec["video_name"], doc2)
    bak = path[: -len(".labels.json")] + ".labels.bak.json"
    with open(bak, "rb") as f:
        assert f.read() == json.dumps(doc, indent=1).encode()
    with pytest.raises(ValueError):
        store.write_labels(rec["id"], rec["video_name"], {"schema": "nope"})


class FakeS3Error(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3:
    """In-memory stand-in for a boto3 S3 client (the subset S3Storage uses)."""

    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body):
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise FakeS3Error("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    def head_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise FakeS3Error("404")
        return {}

    def delete_object(self, Bucket, Key):
        self.objects.pop((Bucket, Key), None)

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken=None):
        keys = sorted(k for (b, k) in self.objects if b == Bucket and k.startswith(Prefix))
        return {"Contents": [{"Key": k} for k in keys], "IsTruncated": False}


def test_store_routes_blobs_through_the_configured_backend(tmp_path):
    fake = FakeS3()
    backend = S3Storage("ocv-bucket", client=fake)
    store = MatchStore(str(tmp_path / "data"), storage=backend)
    rec = _record(store)
    key = f"matches/{rec['id']}/match.json"
    assert fake.objects[("ocv-bucket", key)] == json.dumps(rec, indent=1, sort_keys=True).encode()
    store.save_result(rec["id"], {"points": []})
    assert store.load_result(rec["id"]) == {"points": []}
    doc = build_initial_labels(rec, {"points": [], "meta": {}}, store.work_dir(rec["id"]))
    store.write_labels(rec["id"], rec["video_name"], doc)
    assert store.read_labels(rec["id"], rec["video_name"]) == json.dumps(doc, indent=1).encode()
    # a fresh store over the same backend re-lists the match from the bucket
    assert MatchStore(str(tmp_path / "data"), storage=backend).get(rec["id"])["id"] == rec["id"]
    # ... while nothing but the local match dir skeleton exists on disk
    assert not os.path.exists(store.result_path(rec["id"]))


# --------------------------------------------------------------------- server

def _serve(tmp_path, data):
    from opencourtvision.ui.server import create_server
    srv = create_server("127.0.0.1", 0, str(data), engine="stub")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_server_reports_local_storage_by_default(tmp_path):
    data = tmp_path / "data"
    srv, base = _serve(tmp_path, data)
    try:
        with urllib.request.urlopen(base + "/api/storage", timeout=10) as resp:
            info = json.loads(resp.read())
        assert info == {"backend": "local", "root": str(data)}
    finally:
        srv.shutdown()
        srv.server_close()


def test_server_uses_the_settings_file_backend(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    root = tmp_path / "cloud-ish"
    (data / "settings.json").write_text(json.dumps({"storage": {"backend": "local", "root": str(root)}}))
    srv, base = _serve(tmp_path, data)
    try:
        with urllib.request.urlopen(base + "/api/storage", timeout=10) as resp:
            info = json.loads(resp.read())
        assert info == {"backend": "local", "root": str(root)}
    finally:
        srv.shutdown()
        srv.server_close()
