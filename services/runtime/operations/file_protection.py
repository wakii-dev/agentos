"""``file_protection`` operation — is a file an xlsx that was saved with an open password?

Spec file-password-check (T-2, R-1/R-2/R-3/R-6). Harness: **Validation** (a deterministic
structural answer, ``unknown`` instead of a guess) · **Security** (one object-store door,
the run's tenant only; nothing is decrypted, decompressed or read from a cell, no model;
only the size and the result are logged) · **Observability**
(``agentos_file_password_check_total{format,result}``).

Input (``input_ref``): ONE object-store ref string (``minio://…`` / ``s3://…``), read through
``object_refs.read_ref_bytes`` (platform bucket, tenant prefix, :data:`MAX_REF_BYTES`). A ref
outside the tenant / bucket, a missing object or a store failure ⇒ :class:`OperationError`
(the shared ``RefError``), never a result.

Output::

    {"protected": "yes" | "no" | "unknown", "format": <FORMATS>, "reason": <REASONS> | ""}

* CFB with ``EncryptionInfo`` + ``EncryptedPackage`` ([MS-OFFCRYPTO]) ⇒ ``yes``,
  format ``encrypted_ooxml`` (the encrypted package hides whether it is xlsx or docx);
* a zip with ``[Content_Types].xml`` and a workbook part (``xl/workbook.xml`` / ``.bin``)
  ⇒ ``no``, format ``xlsx``;
* everything else ⇒ ``unknown`` with a short reason code: ``empty``, ``too_large``,
  ``corrupt`` (a malformed zip / CFB), ``not_ooxml`` (a zip without content types),
  ``not_xlsx`` (another OOXML part, another format), ``not_encrypted_ooxml`` (a CFB without
  the two streams, e.g. a legacy ``.xls``). Never a ``yes``/``no`` for a file not recognised.

Detection lives in ``services/runtime/office_container.py`` (shared with the ingest door).
"""
from __future__ import annotations

import logging
from typing import Any

from prometheus_client import Counter

from services.runtime import office_container as oc

from .base import OpContext, OperationError, register

logger = logging.getLogger(__name__)

KIND = "file_protection"
#: Object size ceiling — the same 25 MiB as ``read_ref``.
MAX_REF_BYTES = 25 * 1024 * 1024
YES, NO, UNKNOWN = "yes", "no", "unknown"
#: ``format`` values (bounded: they are metric labels).
FORMATS = ("encrypted_ooxml", "xlsx", "ooxml", "zip", "cfb", "empty", "other", "unread")
REASONS = ("empty", "too_large", "corrupt", "not_ooxml", "not_xlsx", "not_encrypted_ooxml")
_CONTENT_TYPES = "[content_types].xml"
_WORKBOOK_PARTS = frozenset({"xl/workbook.xml", "xl/workbook.bin"})

FILE_PASSWORD_CHECK = Counter("agentos_file_password_check_total",
                              "File password checks by detected format and result",
                              ["format", "result"])


def _result(protected: str, fmt: str, reason: str = "") -> dict[str, str]:
    return {"protected": protected, "format": fmt, "reason": reason}


def _zip(body: bytes) -> dict[str, str]:
    try:
        names = {name.casefold() for name in oc.zip_member_names(body)}
    except oc.ContainerError:
        return _result(UNKNOWN, "zip", "corrupt")
    if _CONTENT_TYPES not in names:
        return _result(UNKNOWN, "zip", "not_ooxml")
    if not names & _WORKBOOK_PARTS:
        return _result(UNKNOWN, "ooxml", "not_xlsx")
    return _result(NO, "xlsx")


def _cfb(body: bytes) -> dict[str, str]:
    try:
        entries = oc.cfb_entries(body)
    except oc.ContainerError:
        return _result(UNKNOWN, "cfb", "corrupt")
    if oc.has_encrypted_package(entries):
        return _result(YES, "encrypted_ooxml")
    return _result(UNKNOWN, "cfb", "not_encrypted_ooxml")


def classify(body: bytes) -> dict[str, str]:
    """The protection verdict of ``body`` (structure only). Public for tests."""
    if not body:
        return _result(UNKNOWN, "empty", "empty")
    container = oc.sniff(body)
    if container == "zip":
        return _zip(body)
    if container == "cfb":
        return _cfb(body)
    return _result(UNKNOWN, "other", "not_xlsx")


def _read(ref: str, extra: dict) -> bytes | str:
    """The object's bytes, or the ``unknown`` reason the store refused them for: over
    :data:`MAX_REF_BYTES` (``too_large``) or a zero-byte object (``empty``; the S3 read path
    refuses it with ``FileNotFoundError``, a missing key is another error). Every other
    refusal (tenant, bucket, missing object, store down) stays a loud ``RefError``."""
    from services.runtime.activities._s3 import ObjectTooLargeError
    from services.runtime.object_refs import RefError, read_ref_bytes

    try:
        return read_ref_bytes(ref, max_bytes=MAX_REF_BYTES, extra=extra, kind=KIND)
    except RefError as exc:
        if isinstance(exc.__cause__, ObjectTooLargeError):
            return "too_large"
        if isinstance(exc.__cause__, FileNotFoundError):
            return "empty"
        raise


@register(KIND, accepted_content_kinds=frozenset({"table"}))
async def execute(params: dict, data: Any, ctx: OpContext) -> Any:
    if not isinstance(data, str) or not data.strip():
        raise OperationError("file_protection cần đúng một tham chiếu tệp (chuỗi minio://…)",
                             kind=KIND)
    body = _read(data, ctx.extra)
    if isinstance(body, str):
        result = _result(UNKNOWN, "unread" if body == "too_large" else "empty", body)
        size: Any = body
    else:
        result, size = classify(body), len(body)
    FILE_PASSWORD_CHECK.labels(result["format"], result["protected"]).inc()
    logger.info("file_protection bytes=%s protected=%s format=%s", size,
                result["protected"], result["format"])
    return result


__all__ = ["FILE_PASSWORD_CHECK", "FORMATS", "KIND", "MAX_REF_BYTES", "REASONS", "classify",
           "execute"]
