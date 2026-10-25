"""A file downloaded by a machine step becomes the table its skill reads (spec
``tax-reconciliation-onboarding`` R-7 / G-5).

Harness mapping (rules §0): **Context** — the machine step (``edge_dispatch``,
compiled by ``ai/device_step.py``) leaves an ``object_key`` in MinIO; this module
reads it through the canonical reader (``specs.artifact_data.load_download_frame``
→ ``csv_io``/excel reader) into ``fetch_data[op_id]`` — the very slot
``recording_fetch.resolve_browser_recording_fetch_data`` fills for a server-side
replay. The interpreter's ``fetch`` op, and every op after it (transform, merge,
reconcile), cannot tell where the file came from.

Fail-closed, at the step that reads the file:

* an unsupported or corrupt file raises ``OperationError(kind="fetch")`` naming
  what was found (an HTML error page, a PDF, an unreadable workbook);
* a file with no data rows raises — an empty table is never passed on (R-7);
* a wired object key that came back empty raises (the machine step "succeeded"
  without a file).

A key with no informative suffix (the step declared no ``filename``) is typed by
its first bytes before the reader dispatches, so a portal that names its export
``download`` still reads as the workbook it is.
"""
from __future__ import annotations

import logging
from pathlib import PurePosixPath
from typing import Any

from ..ai.device_step import DEVICE_OBJECT_KEY_INPUT, device_fetch_ops
from ..map_items import MAP_ROW_INPUT
from ..operations.base import OperationError

logger = logging.getLogger("agentos.runtime.activities.device_download")

#: Bytes read to type an object whose key has no informative suffix.
SNIFF_BYTES = 4096


def _informative(name: str | None) -> bool:
    """True when the canonical reader can dispatch on ``name``'s suffix alone."""
    if not name:
        return False
    from ..specs.artifact_data import _kind_for

    try:
        _kind_for(name, None)
    except OperationError:
        return False
    return True


def _head(key: str) -> bytes:
    """The first bytes of an object, through the shared S3 gateway."""
    from services.api.config_infra import get_s3_bucket_if_set
    from services.infra.s3_client import get_s3_client

    bucket = get_s3_bucket_if_set()
    if not bucket:
        raise OperationError(
            f"S3 bucket not configured — cannot read device download {key!r}", kind="fetch")
    try:
        obj = get_s3_client().get_object(
            Bucket=bucket, Key=key, Range=f"bytes=0-{SNIFF_BYTES - 1}")
        return obj["Body"].read()
    except Exception as exc:  # boto ClientError / network: one fail-closed shape
        raise OperationError(
            f"không đọc được file máy tải về {key!r}: {exc}", kind="fetch") from exc


def sniff_suffix(head: bytes, key: str) -> str:
    """The suffix the reader should dispatch on, from the file's first bytes.

    Raises for content that is not a table — naming it, because "the portal
    returned its login/error page" is the usual cause and the person can fix it.
    """
    if not head:
        raise OperationError(f"file máy tải về rỗng (0 byte): {key!r}", kind="fetch")
    body = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if head.startswith(b"PK\x03\x04"):
        return ".xlsx" if (b"[Content_Types].xml" in head or b"xl/" in head) else ".zip"
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return ".xls"
    if head.startswith(b"%PDF"):
        raise OperationError(
            f"file máy tải về là PDF, không đọc được thành bảng: {key!r}", kind="fetch")
    if body.startswith(b"<"):
        raise OperationError(
            f"file máy tải về là HTML/XML (thường là trang lỗi hoặc trang đăng nhập của "
            f"cổng), không phải bảng dữ liệu: {key!r}", kind="fetch")
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return ".csv"  # UTF-16 text export; the robust reader detects the encoding
    if b"\x00" in head:
        raise OperationError(
            f"file máy tải về là dữ liệu nhị phân không rõ định dạng: {key!r}", kind="fetch")
    return ".csv"


def load_device_table(
    store: Any, object_key: str, *, filename: str | None = None,
    run_id: str | None = None, step_id: str | None = None,
    sheet: str | None = None, sheet_pattern: str | None = None,
    page_reader: str | None = None, map_row: dict | None = None,
) -> Any:
    """Read one machine download into a table. Never returns an empty one.

    ``page_reader`` (a page-reader profile id, H4): the download is a captured page
    (``capture_page``, HTML) read into its one-row table — checked BEFORE the sniff,
    which refuses HTML for a table download. ``map_row`` = the skill child's
    ``_map_row`` (row key + link) the frame carries as ``__row_key`` / ``__url``."""
    from ..specs.artifact_data import load_download_frame

    if page_reader:
        return load_download_frame(
            store, minio_key=object_key, filename=filename or "page.html", run_id=run_id,
            step_id=step_id, page_reader=page_reader, map_row=map_row)
    hint = filename if _informative(filename) else None
    if hint is None and not _informative(object_key):
        hint = f"{PurePosixPath(object_key).stem or 'download'}{sniff_suffix(_head(object_key), object_key)}"
    frame = load_download_frame(
        store, minio_key=object_key, filename=hint, run_id=run_id, step_id=step_id,
        sheet=sheet, sheet_pattern=sheet_pattern)
    import pandas as pd

    if isinstance(frame, pd.DataFrame) and (frame.empty or len(frame.columns) == 0):
        raise OperationError(
            f"file máy tải về không có dòng dữ liệu nào: {object_key!r} — dừng tại bước "
            "này thay vì chạy tiếp với bảng rỗng", kind="fetch")
    return frame


def resolve_device_recording_fetch_data(
    skill_spec: dict, fetch: dict | None, *, run_id: Any, task_id: Any,
    inputs: dict | None, store: Any,
) -> dict:
    """Fill ``fetch_data[op_id]`` for the skill's device-recording fetch op.

    No-op when the spec has no device op, or the op already has data (a trial
    fixture). When the skill step was NOT wired to a machine step (a trial / dev
    run), the op is left to the interpreter's ``FetchNotAvailable`` — an honest
    "simulated", never a fabricated table.
    """
    ops = device_fetch_ops(skill_spec)
    out = dict(fetch or {})
    if not ops:
        return out
    inputs = inputs or {}
    fetch_data = dict(out.get("fetch_data") or {})
    for op in ops:
        op_id = op.get("id")
        if op_id in fetch_data or DEVICE_OBJECT_KEY_INPUT not in inputs:
            continue
        object_key = inputs.get(DEVICE_OBJECT_KEY_INPUT)
        if not isinstance(object_key, str) or not object_key:
            raise OperationError(
                f"bước chạy trên máy của {op_id!r} báo xong nhưng không có file", kind="fetch")
        params = op.get("params") or {}
        fetch_data[op_id] = load_device_table(
            store, object_key, filename=params.get("filename"), run_id=run_id,
            step_id=op_id, sheet=params.get("sheet"),
            sheet_pattern=params.get("sheet_pattern"), page_reader=params.get("page_reader"),
            map_row=inputs.get(MAP_ROW_INPUT) if isinstance(inputs.get(MAP_ROW_INPUT), dict)
            else None)
        logger.info("device download → table (run=%s step=%s op=%s)", run_id, task_id, op_id)
    out["fetch_data"] = fetch_data
    return out


__all__ = ["SNIFF_BYTES", "load_device_table", "resolve_device_recording_fetch_data",
           "sniff_suffix"]
