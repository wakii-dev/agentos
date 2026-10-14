"""Unit tests for the S3 metering proxy (services.infra.s3_client._MeteredS3Client).

Uses a fake inner client so no boto3/network/prometheus is required (metrics
degrade to no-ops locally). Verifies: metered ops run + return their result,
non-metered attrs/methods pass through untouched, and errors re-raise.
"""
from __future__ import annotations

import pytest

from services.infra.s3_client import _MeteredS3Client, _METERED_OPS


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
