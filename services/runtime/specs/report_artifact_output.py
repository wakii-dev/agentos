"""Materialize report outputs emitted by generated-skill specifications."""
from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path
from typing import Any

logger = logging.getLogger("agentos.specs.run_skill_spec_exec")


def materialize_report_artifacts(
    outputs: dict[str, Any],
    *,
    run_id: str,
    step_id: str | None,
    store: Any,
    warnings_out: list[str] | None = None,
    tenant_id: str | None = None,
) -> list[str]:
    """Best-effort persistence for legacy frames and generic report deliveries."""
    from services.runtime.operations.base import ReportArtifact
    from services.runtime.operations.report import make_report_key

    written: list[str] = []
    for name, value in list(outputs.items()):
        if not isinstance(value, ReportArtifact):
            continue
        try:
            if value.deliveries:
                from services.runtime.report_delivery.materialize import (
                    materialize_rendered_deliveries,
                )

                refs: dict[str, str] = {}
                written.extend(
                    materialize_rendered_deliveries(
                        value.deliveries,
                        run_id=run_id,
                        step_scope=step_id or name,
                        store=store,
                        warnings_out=warnings_out,
                        tenant_id=tenant_id,
                        refs_out=refs,
                    )
                )
                if refs:
                    value.deliveries = tuple(
                        replace(item, ref=refs[item.filename]) if item.filename in refs else item
                        for item in value.deliveries
                    )
                continue
            if value.format == "bundle":
                # The deliverables path (``report`` op) answered with NO file — e.g. a ``split_by``
                # over an empty table (spec hr-16 AD-13, #1931). That is the whole answer: the
                # legacy frame fallback below is only for the frame-only artifact (csv/xlsx), and
                # must never invent a ``<name>.csv`` the author did not ask for.
                continue
            filename = value.filename or f"{name}.csv"
            ext = Path(filename).suffix.lower()
            if ext == ".xls":
                normalized = str(Path(filename).with_suffix(".xlsx"))
                message = (
                    f"report {filename!r} normalized to {normalized!r}: "
                    "openpyxl writes OOXML .xlsx, not binary .xls"
                )
                logger.warning(message)
                if warnings_out is not None:
                    warnings_out.append(message)
                filename = normalized
                ext = ".xlsx"
            # Dispatch by the output's filename extension so a ``.xlsx`` output is a
            # REAL xlsx workbook (not CSV text mislabeled ``.xlsx``) and a ``.csv`` is
            # UTF-8-with-BOM — both open with correct Vietnamese in Excel. The
            # content_type MUST match the bytes actually written. Streamed to disk →
            # multipart upload (perf.artifact_streamer) instead of building the whole
            # serialized string + bytes in RAM (the second OOM window on a large
            # report). Returns the object size, or None if no S3.
            from services.runtime.perf.artifact_streamer import (
                stream_frame_to_csv,
                stream_frame_to_xlsx_result,
            )

            key = make_report_key(run_id, step_id or name, filename)
            if ext == ".xlsx":
                try:
                    xlsx_result = stream_frame_to_xlsx_result(
                        value.frame, key=key, column_lineage=value.column_lineage
                    )
                except Exception as formula_exc:
                    if value.column_lineage is None:
                        raise
                    message = (
                        f"xlsx formula export fell back to value-only for {filename!r}: "
                        f"{formula_exc}"
                    )
                    logger.warning(message)
                    if warnings_out is not None:
                        warnings_out.append(message)
                    # The legacy path is the recovery boundary: a formula-specific
                    # defect must not silently remove an otherwise valid report.
                    xlsx_result = stream_frame_to_xlsx_result(
                        value.frame, key=key, column_lineage=None
                    )
                size = xlsx_result.size if xlsx_result is not None else None
                if xlsx_result is not None and warnings_out is not None:
                    warnings_out.extend(xlsx_result.warnings)
                content_type = (
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
            else:
                size = stream_frame_to_csv(value.frame, key=key)
                content_type = "text/csv; charset=utf-8"
            if size is not None:
                store.add_artifact(
                    run_id,
                    filename,
                    key,
                    content_type=content_type,
                    size_bytes=size,
                )
                written.append(filename)
        except Exception as exc:  # noqa: BLE001 - artifact write is best-effort
            # A forged / malformed attachment reference is a CONTRACT/SECURITY
            # violation, not a transient storage failure — it must fail loud and
            # NEVER degrade to a silent best-effort skip (rules.md §0).
            from services.runtime.report_delivery.materialize import (
                AttachmentReferenceError,
            )

            if isinstance(exc, AttachmentReferenceError):
                raise
            logger.warning(
                "report artifact materialize failed (run=%s name=%s): %s",
                run_id,
                name,
                exc,
            )
            # A LOST artifact must be visible in the run trace, not log-only: a
            # succeeded run whose report silently vanished is the exact silent-wrong
            # boundary the writer contract forbids. Carry the exception TYPE only —
            # a raw exception string can embed a DSN / presigned URL (see TD-0149).
            if warnings_out is not None:
                warnings_out.append(
                    f"report artifact {name!r} was not materialized "
                    f"({type(exc).__name__}); see run logs"
                )
    return written


__all__ = ["materialize_report_artifacts"]
