"""In-memory object store for the source-sample seam (TD-0495 / TD-0252 / TD-0327).

WHY: MinIO runs inside the kind cluster (ns ``agentos-infra``) and is not published to
the host, so in the PG-only unit lane ``put_source_sample`` answers
``502 OBJECT_STORE_UNAVAILABLE`` and every upload-route test went red on a clean HEAD.

WHAT IT REPLACES: exactly one seam — the S3 client + bucket name that
``services.api._source_sample_storage`` binds at import (patch the name bound in THAT
module; patching ``services.infra.s3_client`` would have no effect). Everything else
stays real: route → sanitize → sampler → ``put_source_sample`` (size/filename guards,
scoped key, SHA256) → session store on PostgreSQL → ``get_source_sample_bytes``
(scope + size + checksum verification) on re-read.

The double keeps S3 semantics the product relies on: ``get_object`` of an unknown key
raises a ``NoSuchKey``-coded error (→ ``SOURCE_SAMPLE_NOT_FOUND``), ``Body`` is a
closeable stream, ``delete_object`` removes. The real MinIO path stays covered by the
Playwright ``teach`` lane on the kind cluster.

Opt-in: request the ``object_store`` fixture (exported through ``conftest.py``). It
returns the ``{"<bucket>/<key>": bytes}`` dict so a test can assert what was written.
"""
from __future__ import annotations

import io

import pytest

_SEAM = "services.api._source_sample_storage"
BUCKET = "test-bucket"


class _NoSuchKey(Exception):
    """Shaped like ``botocore.exceptions.ClientError`` (``.response['Error']['Code']``)."""

    def __init__(self, key: str):
        super().__init__(f"NoSuchKey: {key}")
        self.response = {"Error": {"Code": "NoSuchKey"}}


class InMemoryS3:
    def __init__(self, objects: dict[str, bytes]):
        self.objects = objects

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, **_kw) -> dict:
        self.objects[f"{Bucket}/{Key}"] = bytes(Body)
        return {"ETag": "stub"}

    def get_object(self, *, Bucket: str, Key: str, **_kw) -> dict:
        try:
            data = self.objects[f"{Bucket}/{Key}"]
        except KeyError:
            raise _NoSuchKey(Key) from None
        return {"Body": io.BytesIO(data), "ContentLength": len(data)}

    def delete_object(self, *, Bucket: str, Key: str, **_kw) -> dict:
        self.objects.pop(f"{Bucket}/{Key}", None)
        return {}


@pytest.fixture
def object_store(monkeypatch) -> dict[str, bytes]:
    objects: dict[str, bytes] = {}
    client = InMemoryS3(objects)
    monkeypatch.setattr(f"{_SEAM}.get_s3_bucket_if_set", lambda: BUCKET)
    monkeypatch.setattr(f"{_SEAM}.get_s3_client", lambda: client)
    return objects
