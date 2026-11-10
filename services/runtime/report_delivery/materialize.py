"""Object-store boundary for already-rendered report payloads."""

from __future__ import annotations

from typing import Any


class AttachmentReferenceError(ValueError):
    """A binary attachment delivery references an object it does not own.

    This is a CONTRACT / SECURITY violation (a forged or malformed ``BinaryRef``),
    not a transient storage failure — it must fail loud and never be swallowed by
    the executor's best-effort persistence boundary (rules.md §0: no
    silent-wrong at a boundary).
    """


class DeliveryRefError(AttachmentReferenceError):
    """A file a later step needs could not be stored: the step fails, never a warning."""


def upload_rendered_content(content: bytes, *, key: str, media_type: str) -> int | None:
    """Upload bytes when object storage is configured; mirror table streamer semantics."""
    from services.api.config_infra import get_s3_bucket_if_set, get_s3_endpoint

    bucket = get_s3_bucket_if_set()
    if not (get_s3_endpoint() and bucket):
        return None
    from services.infra.s3_client import get_s3_client

    get_s3_client().put_object(Bucket=bucket, Key=key, Body=content, ContentType=media_type)
    return len(content)


def _store_handed_on(
    delivery: Any, *, run_id: str, key: str, tenant_id: str | None, store: Any,
) -> str:
    """Store a file a later step reads and return its ref (``object_refs`` checks the tenant
    prefix, hence ``tenants/<t>/runs/…``, a prefix retention already sweeps). Fail loud: the
    error carries the exception type only, a raw message can embed a key or URL."""
    from services.api.config_infra import get_s3_bucket_if_set
    from services.infra.object_key_scope import ObjectKeyScopeError, tenant_key_prefix

    try:
        scoped = tenant_key_prefix(tenant_id) + key
    except ObjectKeyScopeError as exc:
        raise DeliveryRefError(f"report {delivery.filename!r} needs the run's tenant") from exc
    try:
        size = upload_rendered_content(delivery.content, key=scoped, media_type=delivery.media_type)
        bucket = get_s3_bucket_if_set()
        if size is None or not bucket:
            raise DeliveryRefError(
                f"report {delivery.filename!r} was not stored (object storage not configured)")
        store.add_artifact(
            run_id, delivery.filename, scoped,
            content_type=delivery.media_type, size_bytes=size,
        )
    except DeliveryRefError:
        raise
    except Exception as exc:  # noqa: BLE001 - every storage failure means nothing to hand on
        raise DeliveryRefError(
            f"report {delivery.filename!r} was not stored ({type(exc).__name__})") from exc
    return f"minio://{bucket}/{scoped}"


def materialize_rendered_deliveries(
    deliveries: tuple[Any, ...], *, run_id: str, step_scope: str, store: Any,
    warnings_out: list[str] | None = None, tenant_id: str | None = None,
    refs_out: dict[str, str] | None = None,
) -> list[str]:
    from services.runtime.operations.report import make_report_key
    from services.runtime.report_delivery.capabilities import CAPABILITIES

    written: list[str] = []
    for delivery in deliveries:
        from services.runtime.report_delivery.contracts import AttachmentDelivery
        if isinstance(delivery, AttachmentDelivery):
            ref = delivery.source_ref
            from services.runtime.specs.artifact_data import is_binary_ref
            if not is_binary_ref(ref):
                raise AttachmentReferenceError("attachment requires a complete canonical BinaryRef")
            key = ref.get("uri") or ref.get("minio_key")
            artifact_id = ref.get("artifact_id")
            if not isinstance(artifact_id, int) or isinstance(artifact_id, bool):
                raise AttachmentReferenceError("attachment materialization requires a source artifact_id")
            source = store.get_artifact(artifact_id)
            if not source or source.get("path") != key:
                raise AttachmentReferenceError("attachment source artifact does not match BinaryRef uri")
            size = ref.get("size_bytes")
            store.add_artifact(
                run_id, delivery.filename, key,
                content_type=delivery.media_type, size_bytes=size,
            )
            written.append(delivery.filename)
            continue
        if delivery.channel != "download":
            continue
        if delivery.content is None or not delivery.filename:
            raise ValueError("download delivery requires rendered content and filename")
        key = make_report_key(run_id, step_scope, delivery.filename)
        if CAPABILITIES[delivery.format].hands_on_ref:
            ref = _store_handed_on(
                delivery, run_id=run_id, key=key, tenant_id=tenant_id, store=store)
            if refs_out is not None:
                refs_out[delivery.filename] = ref
            written.append(delivery.filename)
            continue
        size = upload_rendered_content(delivery.content, key=key, media_type=delivery.media_type)
        if size is not None:
            store.add_artifact(
                run_id, delivery.filename, key,
                content_type=delivery.media_type, size_bytes=size,
            )
            written.append(delivery.filename)
        elif warnings_out is not None:
            # A rendered download that could not be stored (object storage not configured)
            # must be VISIBLE in the run trace, not vanish silently — same writer-contract
            # principle the legacy frame materializer follows for a lost artifact.
            warnings_out.append(
                f"report download {delivery.filename!r} was not stored "
                "(object storage not configured)"
            )
    return written
