"""Read sample-compatible metadata from recording test-run downloads.

The browser replay stores downloaded files in the object store and persists only
their locators in ``skill_recordings.test_result``.  This module is the generic,
draft-scoped read bridge used by the setup API: it verifies ownership, reads the
real bytes through the shared artifact gateway, then delegates column/formula
sampling to the same intake readers used for uploaded samples.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from ._intake_sampling import detect_columns_from_bytes, sanitize_sample_filename

_GREEN_STATUSES = frozenset({"success", "succeeded"})


def _recording_test_result(store: Any, *, tenant_id: str, session_id: str,
                           recording_id: str) -> dict[str, Any]:
    """Return a green test result for a recording owned by this draft.

    New provisional recordings carry ``team_session_id`` directly.  The EXISTS
    fallback preserves recordings attached through the established draft binding
    table, without weakening tenant isolation.
    """
    with store._conn() as conn:  # noqa: SLF001 - canonical PgStore query door
        row = store._fetchone(  # noqa: SLF001
            conn,
            """
            SELECT ar.test_result
            FROM skill_recordings ar
            WHERE ar.id=%s AND ar.tenant_id=%s
              AND (
                ar.team_session_id=%s
                OR EXISTS (
                  SELECT 1 FROM workflow_session_bindings wsb
                  WHERE wsb.tenant_id=ar.tenant_id
                    AND wsb.team_session_id=%s
                    AND wsb.recording_id=ar.id
                    AND wsb.scope='draft'
                )
              )
            """,
            (recording_id, tenant_id, session_id, session_id),
        )
    if not row:
        raise HTTPException(404, "recording not found in draft")
    result = dict(row).get("test_result")
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                409,
                {"error": "TEST_RUN_RESULT_INVALID", "detail": "Kết quả chạy thử không hợp lệ."},
            ) from exc
    if not isinstance(result, dict) or result.get("status") not in _GREEN_STATUSES:
        raise HTTPException(
            409,
            {"error": "TEST_RUN_REQUIRED", "detail": "Hãy chạy thử recording thành công trước."},
        )
    if not result.get("downloads"):
        raise HTTPException(
            409,
            {"error": "TEST_RUN_HAS_NO_FILES", "detail": "Lần chạy thử không tải được file nào."},
        )
    return result


def _validate_object_key(key: Any, *, tenant_id: str, recording_id: str) -> str:
    from services.infra.object_key_scope import is_tenant_scoped_key  # TD-0198: one rule

    if not is_tenant_scoped_key(key, tenant_id, "test-runs", recording_id):
        raise HTTPException(
            409,
            {"error": "TEST_RUN_FILE_INVALID", "detail": "Artifact chạy thử nằm ngoài phạm vi recording."},
        )
    return key


def read_recording_columns(store: Any, *, tenant_id: str, session_id: str,
                           recording_id: str) -> list[dict[str, Any]]:
    """Return one sample-columns-compatible object per downloaded artifact.

    Every download is processed independently but failures are not hidden: returning
    a partial list would let the compatibility gate silently ignore a broken source.
    """
    result = _recording_test_result(
        store, tenant_id=tenant_id, session_id=session_id, recording_id=recording_id
    )
    from services.runtime.specs.artifact_data import resolve_artifact_bytes

    files: list[dict[str, Any]] = []
    for download in result["downloads"]:
        if not isinstance(download, dict):
            raise HTTPException(409, {"error": "TEST_RUN_FILE_INVALID", "detail": "Artifact chạy thử không hợp lệ."})
        key = _validate_object_key(
            download.get("minio_key"), tenant_id=tenant_id, recording_id=recording_id
        )
        raw_name = download.get("filename") or Path(key).name.partition("-")[2] or Path(key).name
        filename = sanitize_sample_filename(str(raw_name))
        try:
            body, _content_type = resolve_artifact_bytes(store, key)
            detected = detect_columns_from_bytes(filename, body)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                422,
                {"error": "TEST_RUN_FILE_UNREADABLE", "detail": f"Không đọc được {filename}: {exc}"},
            ) from exc
        item: dict[str, Any] = {
            "filename": filename,
            "columns": [str(column) for column in detected.get("columns") or []],
        }
        for optional in ("row_sample", "column_formulas", "column_meta"):
            if optional in detected:
                item[optional] = detected[optional]
        files.append(item)
    return files


def recording_download_refs(store: Any, *, tenant_id: str, session_id: str,
                            recording_id: str) -> list[dict[str, str]]:
    """Return ``[{key, filename}]`` for each download of a recording's latest GREEN
    test-run — the durable object identity (MinIO key) of the fetched file(s).

    Same ownership + green-status + key-scope guards as :func:`read_recording_columns`
    (reuses ``_recording_test_result`` + ``_validate_object_key``). Lets the portal fetch
    be materialized into the SAME ``upload_bindings`` shape an upload uses, so the full-
    data validation reads the real fetched file through the SAME reader — no fork."""
    result = _recording_test_result(
        store, tenant_id=tenant_id, session_id=session_id, recording_id=recording_id
    )
    refs: list[dict[str, str]] = []
    for download in result["downloads"]:
        if not isinstance(download, dict):
            raise HTTPException(409, {"error": "TEST_RUN_FILE_INVALID", "detail": "Artifact chạy thử không hợp lệ."})
        key = _validate_object_key(
            download.get("minio_key"), tenant_id=tenant_id, recording_id=recording_id
        )
        raw_name = download.get("filename") or Path(key).name.partition("-")[2] or Path(key).name
        refs.append({"key": key, "filename": sanitize_sample_filename(str(raw_name))})
    return refs


__all__ = ["read_recording_columns", "recording_download_refs"]
