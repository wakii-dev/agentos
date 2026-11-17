"""Centralized S3/MinIO client gateway.

All S3 client instantiation goes through here to avoid duplicated config.
boto3 is imported lazily to keep module loadable inside Temporal sandbox.

Network operations are wrapped in a thin metering proxy so every S3 call emits
a latency observation + an ok/error counter (code-health: "every external API
call MUST have a latency metric + error counter"). boto3's own retries stay
intact — the proxy only times/counts the call the SDK ultimately makes.
"""
from __future__ import annotations

import time

from services.api.config import settings
from services.api.config_infra import get_s3_addressing_style, get_s3_region

# S3 operations that hit the network — only these are metered. Everything else
# (meta, exceptions, get_paginator, generate_presigned_url which is local, …)
# passes through untouched so we never alter client behaviour.
_METERED_OPS = frozenset({
    "put_object", "get_object", "head_object", "delete_object", "delete_objects",
    "list_objects", "list_objects_v2", "copy_object", "create_bucket", "head_bucket",
    "upload_fileobj", "download_fileobj", "upload_file", "download_file",
})


class _MeteredS3Client:
    """Transparent wrapper: meters network ops, passes everything else through."""

    def __init__(self, client):
        object.__setattr__(self, "_client", client)

    def __getattr__(self, name):
        attr = getattr(self._client, name)
        if name not in _METERED_OPS or not callable(attr):
            return attr

        def wrapped(*args, **kwargs):
            from services.infra.metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY
            t0 = time.perf_counter()
            try:
                result = attr(*args, **kwargs)
                EXTERNAL_LATENCY.labels("s3", name).observe(time.perf_counter() - t0)
                EXTERNAL_CALLS.labels("s3", name, "ok").inc()
                return result
            except Exception:
                EXTERNAL_LATENCY.labels("s3", name).observe(time.perf_counter() - t0)
                EXTERNAL_CALLS.labels("s3", name, "error").inc()
                raise

        return wrapped


# boto3>=1.36 defaults to flexible (streaming CRC/SHA256) checksums that
# S3-compatible stores (FPT cloud S3, MinIO) reject — PutObject fails with
# XAmzContentSHA256Mismatch. "when_required" restores the pre-1.36 behaviour
# (checksum only when the operation itself requires it), keeping us portable across
# non-AWS object stores. (Env override: AWS_REQUEST_CHECKSUM_CALCULATION.)
# ONE definition, shared by every factory below — it used to be copy-pasted per
# factory and a third copy had grown in services/runtime/etl_v2/objects.py.
_PORTABLE_CHECKSUMS: dict[str, str] = {
    "request_checksum_calculation": "when_required",
    "response_checksum_validation": "when_required",
}


def get_s3_client_for(
    endpoint: str,
    access_key: str | None,
    secret_key: str | None,
    region: str | None = None,
    *,
    addressing_style: str | None = None,
    **config_kwargs,
):
    """S3 client for an EXPLICITLY supplied endpoint + credential pair.

    Same metering proxy and same non-AWS checksum portability as
    :func:`get_s3_client`, but the caller owns the coordinates (endpoint + creds) —
    nothing credential-shaped is read from ``settings``. That is what the v2→v3 ETL
    needs (ADR-0069 §4.4): it talks to the *source* store with
    ``AGENTOS_ETL_SOURCE_S3_*`` credentials while the destination keeps using the
    settings-bound client, so a long-lived v3 process can never pick up v2 credentials
    and "copy" can never degenerate into "copy onto itself". Added for the ETL
    integration request rather than letting that module keep its own boto3 call
    (rules.md §6.4: one gateway).

    ``region`` / ``addressing_style`` left ``None`` resolve to the deployment's
    ``AGENTOS_S3_REGION`` / ``AGENTOS_S3_ADDRESSING_STYLE`` (prod-readiness R-1); an
    unset addressing style sets none (botocore default). ``config_kwargs`` are extra
    ``botocore.config.Config`` options (retries, timeouts) for callers that need them.
    """
    import boto3
    from botocore.config import Config
    style = addressing_style or get_s3_addressing_style()
    if style:
        config_kwargs["s3"] = {**config_kwargs.get("s3", {}), "addressing_style": style}
    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=region or get_s3_region(),
        config=Config(**_PORTABLE_CHECKSUMS, **config_kwargs),
    )
    return _MeteredS3Client(client)


def get_s3_client():
    """S3 client using internal endpoint (pod-to-pod or localhost)."""
    return get_s3_client_for(
        settings.s3_endpoint, settings.s3_access_key, settings.s3_secret_key
    )


def get_s3_presign_client():
    """S3 client using external URL for browser-accessible presigned URLs.

    Same gateway as every other client; presigning needs its OWN signature config and
    keeps path addressing unless ``AGENTOS_S3_ADDRESSING_STYLE`` says otherwise.
    """
    return get_s3_client_for(
        settings.s3_external_url or settings.s3_endpoint,
        settings.s3_access_key,
        settings.s3_secret_key,
        addressing_style=get_s3_addressing_style() or "path",
        signature_version="s3v4",
    )
