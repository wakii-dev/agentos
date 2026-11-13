"""Unit tests for the S3 metering proxy (services.infra.s3_client._MeteredS3Client).

Uses a fake inner client so no boto3/network/prometheus is required (metrics
degrade to no-ops locally). Verifies: metered ops run + return their result,
non-metered attrs/methods pass through untouched, and errors re-raise.
"""
from __future__ import annotations

import pytest

from services.infra.s3_client import _MeteredS3Client, _METERED_OPS, get_s3_client_for


class _FakeClient:
    def __init__(self):
        self.put_calls = 0
        self.meta = "META-OBJECT"

    def put_object(self, **kwargs):
        self.put_calls += 1
        return {"ETag": "etag-123", "kwargs": kwargs}

    def get_object(self, **kwargs):
        raise RuntimeError("boom")

    def generate_presigned_url(self, *args, **kwargs):  # local op — not metered
        return "https://signed.example/url"

    def can_paginate(self, op):  # non-metered passthrough callable
        return True


def test_metered_op_returns_result_and_passthrough_kwargs():
    c = _MeteredS3Client(_FakeClient())
    out = c.put_object(Bucket="b", Key="k")
    assert out["ETag"] == "etag-123"
    assert out["kwargs"] == {"Bucket": "b", "Key": "k"}


def test_metered_op_error_reraises():
    c = _MeteredS3Client(_FakeClient())
    with pytest.raises(RuntimeError, match="boom"):
        c.get_object(Bucket="b", Key="k")


def test_non_metered_method_passthrough():
    c = _MeteredS3Client(_FakeClient())
    # generate_presigned_url is local (not in the allowlist) → plain passthrough.
    assert "generate_presigned_url" not in _METERED_OPS
    assert c.generate_presigned_url("get_object") == "https://signed.example/url"
    assert c.can_paginate("put_object") is True


def test_attribute_passthrough():
    c = _MeteredS3Client(_FakeClient())
    assert c.meta == "META-OBJECT"


# ── explicit-credentials factory (ETL integration request #2) ────────────────
# boto3 client construction is offline (no network, no credential lookup when the
# keys are passed in), so these assert the real gateway, not a fake.


def test_get_s3_client_for_uses_given_coordinates_and_portable_checksums():
    c = get_s3_client_for("http://src.example:9000", "AK", "SK", "ap-southeast-1")
    # Metered like every other client from this gateway.
    assert isinstance(c, _MeteredS3Client)
    assert c.meta.endpoint_url == "http://src.example:9000"
    assert c.meta.region_name == "ap-southeast-1"
    # The non-AWS-store portability flags MUST be on: MinIO / FPT S3 reject boto3's
    # post-1.36 streaming checksums with XAmzContentSHA256Mismatch on PutObject.
    assert c.meta.config.request_checksum_calculation == "when_required"
    assert c.meta.config.response_checksum_validation == "when_required"


def test_get_s3_client_for_defaults_region_without_touching_settings():
    c = get_s3_client_for("http://src.example:9000", "AK", "SK")
    assert c.meta.region_name == "us-east-1"


def test_etl_source_client_goes_through_the_canonical_gateway(monkeypatch):
    """The v2→v3 ETL must not build its own boto3 client (rules.md §6.4).

    RED if ``etl_v2.objects.build_source_client`` stops delegating: the spy below
    would never be called.
    """
    from services.runtime.etl_v2 import objects as objects_mod
    from services.runtime.etl_v2.config import SourceObjectStore

    seen: dict[str, object] = {}

    def _spy(endpoint, access_key, secret_key, region="us-east-1"):
        seen.update(endpoint=endpoint, access_key=access_key,
                    secret_key=secret_key, region=region)
        return "CLIENT"

    monkeypatch.setattr("services.infra.s3_client.get_s3_client_for", _spy)
    store = SourceObjectStore(endpoint="http://v2-store:9000", access_key="AK2",
                              secret_key="SK2", bucket="v2-bucket",
                              region="ap-southeast-1")
    assert objects_mod.build_source_client(store) == "CLIENT"
    assert seen == {"endpoint": "http://v2-store:9000", "access_key": "AK2",
                    "secret_key": "SK2", "region": "ap-southeast-1"}
