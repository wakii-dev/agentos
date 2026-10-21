"""Stream a DataFrame to the object store without materializing the full bytes.

The report-materialization path built the ENTIRE CSV in RAM
(``frame.to_csv(index=False).encode()`` → ``put_object(Body=body)``) — a second
OOM window where the terminal frame + the full CSV string + the full CSV bytes
coexist (this is the path that actually wrote the 516MB artifact). Here we write
the CSV to a temp FILE (pandas streams to the file handle, no full-string buffer)
and upload it via boto3's ``upload_file`` (automatic multipart for large objects),
so peak memory is ~the frame, not 2-3× it.

Two writers share that path — :func:`stream_frame_to_csv` (utf-8-sig BOM so Excel
auto-detects UTF-8) and :func:`stream_frame_to_xlsx` (a REAL openpyxl workbook) —
each with the matching ``content_type``. Picking the writer by the output's
filename extension is the caller's job (``specs/run_skill_spec_exec.py``).

Heavy imports (pandas, boto3) are function-local — safe to import anywhere.
"""
from __future__ import annotations

import logging
import os
import tempfile
from dataclasses import dataclass

logger = logging.getLogger("agentos.perf.artifact_streamer")


@dataclass(frozen=True)
class XlsxWriteResult:
    size: int
    formula_mode: bool
    warnings: tuple[str, ...] = ()


def _stream_frame_to_object(
    frame, *, key: str, suffix: str, content_type: str, write,
) -> "int | None":
    """Shared S3-gated, temp-file streaming upload behind both
    :func:`stream_frame_to_csv` and :func:`stream_frame_to_xlsx`.

    Returns the uploaded object size in bytes, or ``None`` when no object store is
    configured (a local-only dev run cannot serve a cross-pod download — skip, as
    the prior in-RAM upload did when endpoint/bucket were unset).

    ``write(frame, tmp_path)`` serializes the frame to the temp file. pandas
    streams to the file handle block-by-block, so peak memory is ~the frame, not
    2-3x it (the second OOM window the in-RAM ``to_csv().encode()`` path opened);
    boto3's ``upload_file`` then streams from disk (automatic multipart for large
    objects). The temp file is always unlinked.
    """
    try:
        from services.api.config_infra import get_s3_bucket_if_set, get_s3_endpoint
    except Exception:  # noqa: BLE001
        return None
    bucket = get_s3_bucket_if_set()
    if not (get_s3_endpoint() and bucket):
        return None

    fd, tmp = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    try:
        write(frame, tmp)
        size = os.path.getsize(tmp)
        from services.infra.s3_client import get_s3_client
        # upload_file does multipart for large objects, streaming from disk.
        get_s3_client().upload_file(tmp, bucket, key, ExtraArgs={"ContentType": content_type})
        return size
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def stream_frame_to_csv(
    frame, *, key: str, content_type: str = "text/csv; charset=utf-8",
) -> "int | None":
    """Write ``frame`` to CSV in a temp file and upload it to ``key``; return the
    object size in bytes, or ``None`` when no object store is configured.

    Encoding is ``utf-8-sig`` (UTF-8 WITH a BOM): on double-click Excel reads the
    BOM and auto-detects UTF-8, so Vietnamese opens correctly instead of being
    decoded with the system/ANSI codepage (mojibake). The default ``content_type``
    carries ``charset=utf-8`` to match the bytes. ``to_csv(path)`` streams to the
    file handle row-block by row-block — it does NOT build the whole CSV string in
    memory the way ``to_csv()`` (no path) does.
    """
    from services.runtime.report_delivery.cell_safety import neutralize_formula_cells

    # OWASP CSV injection: string data cells that start with a formula trigger are
    # written as literal text (the same neutralizer as the delivery renderers).
    return _stream_frame_to_object(
        frame, key=key, suffix=".csv", content_type=content_type,
        write=lambda f, tmp: neutralize_formula_cells(f).to_csv(
            tmp, index=False, encoding="utf-8-sig"
        ),
    )


def stream_frame_to_xlsx(
    frame, *, key: str, column_lineage=None,
    content_type: str = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
) -> "int | None":
    """Write ``frame`` to a REAL ``.xlsx`` workbook (openpyxl) in a temp file and
    upload it to ``key``; return the object size in bytes, or ``None`` when no
    object store is configured.

    A genuine xlsx is a zip of XML that stores text as UTF-8 internally, so Excel
    opens Vietnamese correctly with NO BOM needed — unlike a CSV mislabeled
    ``.xlsx`` (the bug this fixes). Report outputs are small (per-shop ~2.6k rows +
    a bounded error sheet), so the in-memory ``to_excel`` write is safe; the
    516MB-class artifact is an INPUT on a different path.
    """
    result = stream_frame_to_xlsx_result(
        frame, key=key, column_lineage=column_lineage, content_type=content_type
    )
    return result.size if result is not None else None


def stream_frame_to_xlsx_result(
    frame, *, key: str, column_lineage=None,
    content_type: str = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
) -> "XlsxWriteResult | None":
    """Write xlsx and return formula-mode/warning metadata for the run trace.

    The legacy public writer above still returns ``int | None``. Materialization uses
    this structured variant so formula fallback can never be log-only.
    """
    from services.api.config import settings
    from services.runtime.perf.formula_export import apply_formula_plan, plan_formula_export
    from services.runtime.report_delivery.cell_safety import neutralize_formula_cells

    plan = plan_formula_export(
        frame, column_lineage,
        max_formula_cells=int(getattr(settings, "xlsx_formula_max_cells", 500_000)),
    )

    def _write(f, tmp) -> None:
        # Start from the pandas/openpyxl workbook of the NEUTRALIZED data cells (OWASP
        # CSV injection — openpyxl stores a ``=``-leading str as a live formula), then
        # mutate only cells explicitly authorized by the immutable plan. The plan reads
        # the ORIGINAL frame, so lineage formulas and numeric coercion are untouched.
        neutralize_formula_cells(f).to_excel(tmp, index=False, engine="openpyxl")
        if not plan.enabled:
            return
        from openpyxl import load_workbook
        workbook = load_workbook(tmp)
        apply_formula_plan(workbook, f, plan)
        workbook.save(tmp)

    size = _stream_frame_to_object(
        frame, key=key, suffix=".xlsx", content_type=content_type, write=_write,
    )
    if size is None:
        return None
    return XlsxWriteResult(size=size, formula_mode=plan.enabled, warnings=plan.warnings)


__all__ = [
    "XlsxWriteResult", "stream_frame_to_csv", "stream_frame_to_xlsx",
    "stream_frame_to_xlsx_result",
]
