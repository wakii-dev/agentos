"""Inline-or-object-store transport for document text envelopes."""
from __future__ import annotations

import hashlib
from typing import Any

from services.runtime.operation_errors import OperationError


def _put(store: Any, key: str, body: bytes) -> str:
    if store is not None:
        if hasattr(store, "put"):
            store.put(key, body)
        else:
            store.put_object(Key=key, Body=body, ContentType="text/markdown; charset=utf-8")
        return key
    from services.api.config import get_s3_bucket
    from services.infra.s3_client import get_s3_client
    bucket = get_s3_bucket()
    get_s3_client().put_object(Bucket=bucket, Key=key, Body=body, ContentType="text/markdown; charset=utf-8")
    return f"s3://{bucket}/{key}"


def make_envelope(
    text: str, metadata: dict[str, Any], *, inline_max_bytes: int,
    store: Any = None, run_id: str = "unscoped", step_id: str = "fetch",
) -> dict[str, Any]:
    body = text.encode("utf-8")
    envelope: dict[str, Any] = {"content_kind": "document", "metadata": dict(metadata)}
    if len(body) <= inline_max_bytes:
        envelope["text"] = text
        return envelope
    digest = hashlib.sha256(body).hexdigest()
    key = f"runs/{run_id}/steps/{step_id}/documents/{digest}.md"
    try:
        uri = _put(store, key, body)
    except Exception as exc:
        raise OperationError("Không thể spill tài liệu lớn vào object store.", kind="fetch") from exc
    envelope["ref"] = {
        "__kind__": "document_ref", "uri": uri, "media_type": "text/markdown",
        "bytes": len(body), "sha256": digest,
    }
    return envelope


def is_document_ref(value: Any) -> bool:
    return isinstance(value, dict) and value.get("__kind__") == "document_ref"


def resolve_document(value: dict[str, Any], store: Any = None) -> str:
    if isinstance(value.get("text"), str):
        return value["text"]
    ref = value.get("ref")
    if not is_document_ref(ref):
        raise OperationError("Document envelope thiếu text/ref hợp lệ.", kind="fetch")
    uri = str(ref["uri"])
    key = uri.split("/", 3)[-1] if uri.startswith("s3://") else uri
    if store is not None:
        raw = store.get(key) if hasattr(store, "get") else store.get_object(Key=key)["Body"].read()
    else:
        from services.api.config import get_s3_bucket
        from services.infra.s3_client import get_s3_client
        raw = get_s3_client().get_object(Bucket=get_s3_bucket(), Key=key)["Body"].read()
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
        raise OperationError("DocumentRef checksum không khớp.", kind="fetch")
    return raw.decode("utf-8")


__all__ = ["make_envelope", "is_document_ref", "resolve_document"]
