"""Issue #271: storage backends in the #198 order -- local default, S3-compatible opt-in,
credentials in the device keychain only. All S3 tests run against an in-memory fake client;
nothing here touches a network or a real keychain.
"""
import io
import json
import sys

import pytest

from opencourtvision.storage import EnvCredentialStore, KeyringCredentialStore, LocalStorage, MemoryCredentialStore, S3Storage, StorageError, make_storage

CREDS = {"access_key_id": "AKIDEXAMPLE", "secret_access_key": "secret-example"}


# --------------------------------------------------------------------- local

def test_local_roundtrip(tmp_path):
    st = LocalStorage(str(tmp_path))
    assert st.list_keys() == [] and not st.exists("matches/m1/result.json")
    st.put_bytes("matches/m1/result.json", b"{}")
    st.put_text("matches/m1/notes.txt", "hello")
    st.put_bytes("matches/m2/video.mp4", b"\x00\x01")
    assert st.exists("matches/m1/result.json")
    assert st.get_bytes("matches/m1/result.json") == b"{}"
    assert st.get_text("matches/m1/notes.txt") == "hello"
    assert st.list_keys() == ["matches/m1/notes.txt", "matches/m1/result.json", "matches/m2/video.mp4"]
    assert st.list_keys("matches/m1") == ["matches/m1/notes.txt", "matches/m1/result.json"]
    st.put_bytes("matches/m1/result.json", b'{"v": 2}')          # overwrite
    assert st.get_bytes("matches/m1/result.json") == b'{"v": 2}'
    st.delete("matches/m1/result.json")
    assert not st.exists("matches/m1/result.json")
    st.delete("matches/m1/result.json")                          # delete is a no-op when missing
    with pytest.raises(FileNotFoundError):
        st.get_bytes("matches/m1/result.json")


@pytest.mark.parametrize("key", ["../escape", "/absolute", "a//b", "a/./b", "a\\b", ""])
def test_keys_are_validated(tmp_path, key):
    st = LocalStorage(str(tmp_path))
    with pytest.raises(ValueError):
        st.put_bytes(key, b"x")
    with pytest.raises(ValueError):
        S3Storage("bucket", client=FakeS3()).put_bytes(key, b"x")


def test_factory_defaults_to_local(tmp_path, monkeypatch):
    monkeypatch.setenv("OCV_DATA", str(tmp_path))
    st = make_storage()
    assert isinstance(st, LocalStorage) and st.root == str(tmp_path)
    assert isinstance(make_storage({"backend": "local", "root": str(tmp_path)}), LocalStorage)
    with pytest.raises(ValueError):
        make_storage({"backend": "carrier-pigeon"})


def test_factory_rejects_credentials_in_config():
    with pytest.raises(ValueError, match="keychain"):
        make_storage({"backend": "s3", "bucket": "b", "access_key_id": "AKID", "secret_access_key": "x"})


# --------------------------------------------------------------------- credentials

def test_memory_and_env_credential_stores():
    mem = MemoryCredentialStore()
    assert mem.get("s3") is None
    mem.set("s3", CREDS)
    assert mem.get("s3") == CREDS
    mem.delete("s3")
    assert mem.get("s3") is None
    env = EnvCredentialStore({"OCV_CRED_B2_ACCESS_KEY_ID": "k", "OCV_CRED_B2_SECRET_ACCESS_KEY": "s"})
    assert env.get("b2") == {"access_key_id": "k", "secret_access_key": "s"}
    assert env.get("s3") is None
    with pytest.raises(StorageError):
        env.set("b2", CREDS)


class FakeKeyring:
    def __init__(self):
        self.items = {}

    def get_password(self, service, name):
        return self.items.get((service, name))

    def set_password(self, service, name, value):
        self.items[(service, name)] = value

    def delete_password(self, service, name):
        self.items.pop((service, name))


def test_keyring_store_roundtrip():
    fake = FakeKeyring()
    store = KeyringCredentialStore(keyring_module=fake)
    store.set("r2", CREDS)
    assert json.loads(fake.items[("opencourtvision", "r2")]) == CREDS
    assert store.get("r2") == CREDS
    store.delete("r2")
    assert store.get("r2") is None


def test_keyring_store_needs_the_package(monkeypatch):
    monkeypatch.setitem(sys.modules, "keyring", None)            # import keyring -> ImportError
    with pytest.raises(StorageError, match="keyring"):
        KeyringCredentialStore()


# --------------------------------------------------------------------- s3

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


def test_s3_roundtrip_with_prefix():
    fake = FakeS3()
    st = S3Storage("ocv-bucket", prefix="matches", client=fake)
    st.put_bytes("m1/result.json", b"{}")
    st.put_text("m1/notes.txt", "hi")
    assert fake.objects[("ocv-bucket", "matches/m1/result.json")] == b"{}"
    assert st.get_bytes("m1/result.json") == b"{}" and st.get_text("m1/notes.txt") == "hi"
    assert st.exists("m1/result.json") and not st.exists("m1/missing")
    assert st.list_keys() == ["m1/notes.txt", "m1/result.json"]
    assert st.list_keys("m1/res") == ["m1/result.json"]
    st.delete("m1/result.json")
    assert not st.exists("m1/result.json")
    with pytest.raises(FileNotFoundError):
        st.get_bytes("m1/result.json")


def test_s3_client_built_from_keychain_credentials():
    seen = {}

    def factory(kwargs):
        seen.update(kwargs)
        return FakeS3()

    store = MemoryCredentialStore()
    store.set("r2", dict(CREDS, session_token="tok"))
    st = S3Storage("b", endpoint_url="https://acct.r2.cloudflarestorage.com", region="auto",
                   credential_store=store, credentials="r2", client_factory=factory)
    st.put_bytes("a/b.bin", b"1")
    assert seen == {"endpoint_url": "https://acct.r2.cloudflarestorage.com", "region_name": "auto",
                    "aws_access_key_id": "AKIDEXAMPLE", "aws_secret_access_key": "secret-example",
                    "aws_session_token": "tok"}


def test_s3_without_keychain_credentials_fails_closed():
    st = S3Storage("b", credential_store=MemoryCredentialStore(), client_factory=lambda kw: FakeS3())
    with pytest.raises(StorageError, match="keychain"):
        st.put_bytes("a.bin", b"1")


def test_s3_without_boto3_explains_the_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "boto3", None)              # import boto3 -> ImportError
    store = MemoryCredentialStore()
    store.set("s3", CREDS)
    st = S3Storage("b", credential_store=store)
    with pytest.raises(StorageError, match="cloud"):
        st.put_bytes("a.bin", b"1")


def test_factory_builds_s3_without_touching_network():
    store = MemoryCredentialStore()
    store.set("s3", CREDS)
    st = make_storage({"backend": "s3", "bucket": "b", "prefix": "p"}, credential_store=store)
    assert isinstance(st, S3Storage) and st.bucket == "b" and st.prefix == "p"


def test_package_exports():
    import opencourtvision.storage as storage
    assert storage.make_storage is make_storage
    assert storage.LocalStorage is LocalStorage and storage.S3Storage is S3Storage
    assert issubclass(S3Storage, storage.StorageBackend)
