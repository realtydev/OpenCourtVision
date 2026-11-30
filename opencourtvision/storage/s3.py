"""S3-compatible storage (issue #271, first backend in the #198 order): any S3 API endpoint --
AWS S3, Cloudflare R2, Backblaze B2, MinIO. Opt-in only; local stays the default.

The client is boto3 (the `cloud` extra), created lazily on first use. Credentials come from the
device keychain (credentials.py), never from config: build with a credential store and the name
of the entry to use. Tests inject `client` (or `client_factory`) and never touch a network.

    S3Storage("my-bucket", endpoint_url="https://<account>.r2.cloudflarestorage.com",
              credential_store=KeyringCredentialStore(), credentials="r2")
"""
from __future__ import annotations

from .base import StorageBackend, StorageError, validate_key
from .credentials import KeyringCredentialStore

_NOT_FOUND = ("NoSuchKey", "NoSuchBucket", "404")


def _is_not_found(exc):
    code = str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))
    return code in _NOT_FOUND or exc.__class__.__name__ in ("NoSuchKey",)


class S3Storage(StorageBackend):
    name = "s3"

    def __init__(self, bucket, prefix="", endpoint_url=None, region=None,
                 credential_store=None, credentials="s3", client=None, client_factory=None):
        if not bucket:
            raise ValueError("S3 storage needs a bucket name")
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.endpoint_url = endpoint_url
        self.region = region
        self.credential_store = credential_store
        self.credentials = credentials
        self._client = client
        self._client_factory = client_factory

    # -- client ---------------------------------------------------------------

    def _build_client(self):
        if self._client_factory is not None:
            return self._client_factory(self._client_kwargs())
        try:
            import boto3
        except ImportError:
            raise StorageError(
                "the S3 backend needs boto3: install the cloud extra "
                "(pip install 'opencourtvision[cloud]')") from None
        return boto3.client("s3", **self._client_kwargs())

    def _client_kwargs(self):
        kwargs = {}
        if self.endpoint_url:
            kwargs["endpoint_url"] = self.endpoint_url
        if self.region:
            kwargs["region_name"] = self.region
        store = self.credential_store
        if store is None:
            store = KeyringCredentialStore()
        entry = store.get(self.credentials)
        if not entry or "access_key_id" not in entry or "secret_access_key" not in entry:
            raise StorageError(
                f"no S3 credentials in the device keychain under {self.credentials!r}: "
                "add access_key_id / secret_access_key there first (they never live in config)")
        kwargs["aws_access_key_id"] = entry["access_key_id"]
        kwargs["aws_secret_access_key"] = entry["secret_access_key"]
        if entry.get("session_token"):
            kwargs["aws_session_token"] = entry["session_token"]
        return kwargs

    @property
    def client(self):
        if self._client is None:
            self._client = self._build_client()
        return self._client

    # -- backend --------------------------------------------------------------

    def _full_key(self, key):
        validate_key(key)
        return f"{self.prefix}/{key}" if self.prefix else key

    def put_bytes(self, key, data: bytes):
        self.client.put_object(Bucket=self.bucket, Key=self._full_key(key), Body=data)

    def get_bytes(self, key) -> bytes:
        try:
            resp = self.client.get_object(Bucket=self.bucket, Key=self._full_key(key))
        except Exception as exc:
            if _is_not_found(exc):
                raise FileNotFoundError(key) from None
            raise
        return resp["Body"].read()

    def exists(self, key) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._full_key(key))
            return True
        except Exception as exc:
            if _is_not_found(exc):
                return False
            raise

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=self._full_key(key))

    def list_keys(self, prefix=""):
        full = f"{self.prefix}/{prefix}" if self.prefix else prefix
        out, token = [], None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": full}
            if token:
                kw["ContinuationToken"] = token
            resp = self.client.list_objects_v2(**kw)
            for obj in resp.get("Contents", []):
                k = obj["Key"]
                out.append(k[len(self.prefix) + 1:] if self.prefix else k)
            if not resp.get("IsTruncated"):
                return sorted(out)
            token = resp.get("NextContinuationToken")
