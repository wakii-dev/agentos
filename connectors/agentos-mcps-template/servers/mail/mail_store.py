"""Platform object refs for the mail server (spec mail-worker R-2, R-3, R-7).

* Reads: ``body_ref`` / ``attachments[]`` are ``minio://<bucket>/<key>`` (or ``s3://``)
  refs the platform hands in. A ref is accepted only in the configured bucket and under
  the CALLING tenant's prefix ``tenants/<tenant>/`` (tenant from ``X-AgentOS-Tenant``,
  ``agentos_mcp_sdk.refs``); anything else is refused before any read.
* Writes: a reply body goes to ``tenants/<tenant>/mcp/mail-replies/…`` (``refs.object_key``)
  and only the ref comes back in the tool result.

:class:`S3ObjectStore` is the one object-store client of this server (boto3, imported
lazily, sync calls run in a thread); every call is timed and counted.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Protocol

from agentos_mcp_sdk.contract import ToolFailure
from agentos_mcp_sdk.refs import TENANT_ROOT
from prometheus_client import Counter, Histogram

STORE_SECONDS = Histogram("agentos_mcp_mail_store_seconds", "Object-store call latency",
                          ["op"], buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10])
STORE_CALLS = Counter("agentos_mcp_mail_store_calls_total", "Object-store calls by outcome",
                      ["op", "outcome"])
SCHEMES = ("minio://", "s3://")
#: Stable tag in the message of a refused ref (the SDK only knows the contract codes).
REF_NOT_ALLOWED = "ref_not_allowed"


class ObjectStore(Protocol):
    async def get(self, bucket: str, key: str, *, max_bytes: int) -> bytes: ...

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None: ...


def tenant_ref_key(ref: Any, tenant: str, bucket: str) -> str:
    """The object key of ``ref`` when it is in ``bucket`` under ``tenants/<tenant>/``."""
    text = ref.strip() if isinstance(ref, str) else ""
    scheme = next((s for s in SCHEMES if text.startswith(s)), None)
    ref_bucket, _, key = text[len(scheme):].partition("/") if scheme else ("", "", "")
    parts = key.split("/")
    if scheme is None or ref_bucket != bucket or any(p in ("", ".", "..") for p in parts) \
            or "\\" in key or len(parts) < 3 or parts[:2] != [TENANT_ROOT, tenant]:
        raise ToolFailure("upstream_forbidden",
                          f"[{REF_NOT_ALLOWED}] Tệp không thuộc kho của đơn vị đang gọi.")
    return key


class S3ObjectStore:
    def __init__(self, *, endpoint_url: str, access_key: str, secret_key: str,
                 region: str = "us-east-1", timeout_s: float = 15.0) -> None:
        import boto3
        from botocore.config import Config

        self._client = boto3.client(
            "s3", endpoint_url=endpoint_url, aws_access_key_id=access_key,
            aws_secret_access_key=secret_key, region_name=region,
            config=Config(connect_timeout=timeout_s, read_timeout=timeout_s,
                          retries={"mode": "standard", "max_attempts": 3},
                          s3={"addressing_style": "path"}))

    async def _metered(self, op: str, fn: Any) -> Any:
        from botocore.exceptions import BotoCoreError, ClientError

        started, outcome = time.monotonic(), "error"
        try:
            result = await asyncio.to_thread(fn)
            outcome = "ok"
            return result
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in ("NoSuchKey", "404"):
                outcome = "not_found"
                raise ToolFailure("not_found", "Không tìm thấy tệp trong kho.") from None
            outcome = "rejected"
            raise ToolFailure("upstream_unavailable", "Kho tệp từ chối yêu cầu.") from None
        except BotoCoreError:
            outcome = "unavailable"
            raise ToolFailure("upstream_unavailable", "Không kết nối được kho tệp.") from None
        finally:
            STORE_CALLS.labels(op, outcome).inc()
            STORE_SECONDS.labels(op).observe(time.monotonic() - started)

    async def get(self, bucket: str, key: str, *, max_bytes: int) -> bytes:
        def _get() -> bytes:
            body = self._client.get_object(Bucket=bucket, Key=key)["Body"]
            try:
                return body.read(max_bytes + 1)
            finally:
                body.close()

        data = await self._metered("get", _get)
        if len(data) > max_bytes:
            raise ToolFailure("invalid_arguments", "Tệp vượt quá dung lượng cho phép.")
        return data

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        await self._metered("put", lambda: self._client.put_object(
            Bucket=bucket, Key=key, Body=data, ContentType=content_type))


__all__ = ["REF_NOT_ALLOWED", "SCHEMES", "ObjectStore", "S3ObjectStore", "tenant_ref_key"]
