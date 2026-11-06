"""``report`` operation — produce a (column-selected) report artifact (spec R-03).

Terminal op: selects ``columns`` (if given) from the input frame and returns a
:class:`~services.runtime.operations.base.ReportArtifact`. It does NOT write
bytes to disk/MinIO here (that is an action with I/O, done by the executor when
the worker runs for real); the artifact keeps the frame so a trial can inspect it.

R-10 (Lane G1) — SIDE-EFFECT PATH SCOPING under parallel. The executor
materializes this artifact (``specs/run_skill_spec_exec.py::
_materialize_report_artifacts``). When two PARALLEL sibling workers each emit a
``report`` with the SAME ``filename`` (the common case — a default
``"report.csv"``), the frontier scheduler runs them concurrently and their uploads
would RACE to the same object key, clobbering one. The collision-free key is built
by :func:`make_report_key` (``runs/{run_id}/{step_scope}/{base}`` — unique per
step) AT MATERIALIZATION TIME. The artifact's ``filename`` stays the user's LOGICAL
name (the human-meaningful download name); only the storage KEY is scoped, so the
same spec yields the same filename on every run path (execute or activate). DB
writes are already ``invocation_id``-keyed and need no change.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Any

import pandas as pd

from services.runtime.report_delivery.capabilities import (
    normalize_attachment_deliverable,
    normalize_deliverables,
)
from services.runtime.report_delivery.contracts import AttachmentDelivery
from services.runtime.report_delivery.renderers import render_delivery
from services.runtime.report_delivery.resolvers import resolve_report_input
from services.runtime.report_delivery.template_source import template_loader_from_context

from ._report_projection import apply_column_map, normalize_column_map
from .base import OpContext, OperationError, ReportArtifact, register


def _safe_segment(value: str) -> str:
    """Reduce an id to a single, traversal-safe path segment (no ``..``, no ``/``).

    The step scope is an internal identifier (run/step id), but defence-in-depth:
    take only the final path component and strip leading dots so a crafted id can
    never escape the run prefix when it lands in the object key."""
    seg = PurePosixPath(str(value)).name.lstrip(".")
    return seg or "step"


def make_report_key(run_id: str, step_scope: str, filename: str) -> str:
    """Collision-free MinIO object key for a materialized report artifact:
    ``runs/{run_id}/{step}/{base}``. The per-step segment makes two PARALLEL siblings
    that emit the SAME ``filename`` land on DISTINCT keys (R-10), while the artifact's
    LOGICAL ``filename`` is left untouched. Path-traversal-safe (only the final id
    segment is used) and the filename is reduced to its base name so an explicit dir
    in ``filename`` cannot widen the key."""
    base = PurePosixPath(filename).name or filename
    step = _safe_segment(step_scope)
    return f"runs/{run_id}/{step}/{base}"


#: ``template.mode`` of a row-keyed copy (H7) — the mode whose report carries a diff.
UPDATE_BY_KEY = "update_by_key"
#: The one-row read status column (H4) a row summary counts.
READ_STATUS = "__read_status"
_READ_STATUSES = ("ok", "partial", "failed")


@dataclass
class RowUpdateReport(ReportArtifact):
    """A report that wrote values INTO rows of the input workbook copy (``update_by_key``):
    the per-cell ``diff`` (old → new, H7) and the per-row ``summary``
    ``{ok, partial, failed, total}`` ride in the step outputs (``run_result.diff`` /
    ``summary``, H10) through the one public projection."""

    diff: tuple[dict[str, Any], ...] = ()
    summary: dict[str, int] | None = None

    def public_dict(self) -> dict[str, Any]:
        return {**super().public_dict(), "diff": [dict(d) for d in self.diff],
                "summary": dict(self.summary) if self.summary is not None else None}


def row_summary(frame: pd.DataFrame) -> dict[str, int]:
    """``{ok, partial, failed, total}`` of the rows' ``__read_status`` (a row with no
    status — a table that is not a page read — counts as ``ok``)."""
    statuses = (frame[READ_STATUS].astype(str).tolist() if READ_STATUS in frame.columns
                else ["ok"] * len(frame))
    counts = {k: sum(1 for s in statuses if s == k) for k in _READ_STATUSES}
    return {**counts, "total": len(statuses)}


@register("report", accepted_content_kinds=frozenset({"table", "structured_data", "binary"}))
async def execute(params: dict, data, ctx: OpContext) -> ReportArtifact:
    # Binary is a by-reference terminal lane.  Dispatch before canonical report
    # resolution so neither pandas nor any renderer can read/convert the object.
    from services.runtime.specs.artifact_data import is_binary_ref

    if is_binary_ref(data):
        try:
            request = normalize_attachment_deliverable(
                params, source_filename=str(data.get("filename") or "")
            )
            media_type = str(data.get("content_type") or "application/octet-stream")
            delivery = AttachmentDelivery(
                channel=request.channel,
                format=request.format,
                filename=request.filename or str(data["filename"]),
                media_type=media_type,
                source_ref=dict(data),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise OperationError(str(exc), kind="report") from exc
        return ReportArtifact(
            format="bundle",
            filename=None,
            columns=[],
            row_count=0,
            frame=None,
            deliveries=(delivery,),
        )

    # Preserve the legacy table contract byte-for-byte: selection and downstream
    # CSV/XLSX materialization still receive the same frame-only artifact.
    if (isinstance(data, pd.DataFrame) and "deliverables" not in params
            and params.get("format", "csv") in {"csv", "xlsx"}):
        return _legacy_report(params, data)

    try:
        report = resolve_report_input(data)
        columns = params.get("columns")
        if params.get("column_map"):
            report = replace(
                report, frame=apply_column_map(report.frame, params["column_map"]),
                number_columns=frozenset(e["as"] for e in normalize_column_map(params["column_map"])
                                         if e.get("number")))
        if columns:
            missing = [column for column in columns if column not in report.frame.columns]
            if missing:
                raise ValueError(f"report columns absent: {missing}")
            report = replace(report, frame=report.frame[columns])
        default = None
        if report.kind == "extraction" and "format" not in params and "deliverables" not in params:
            default = (
                {"channel": "inline", "format": "text"},
                {"channel": "download", "format": "pdf", "filename": "report.pdf"},
            )
        requests = normalize_deliverables(params, default=default)
        language = "en" if params.get("language") == "en" else "vi"
        # spec excel-multi-sheet-selection R-9/R-14: a template deliverable reads its workbook
        # from the run inputs/store on ctx.extra; its writer warnings join the run trace.
        extra = ctx.extra if isinstance(ctx.extra, dict) else {}
        loader = template_loader_from_context(extra) if any(r.template for r in requests) else None
        warnings = extra.setdefault("warnings", []) if loader is not None else None
        keyed = any((r.template or {}).get("mode") == UPDATE_BY_KEY for r in requests)
        diff: list[dict[str, Any]] | None = [] if keyed else None
        deliveries = tuple(
            render_delivery(report, request, language, template_loader=loader,
                            warnings=warnings, diff=diff)
            for request in requests
        )
    except Exception as exc:
        # Fail-loud domain boundary: resolve/normalize raise ValueError, but the renderer
        # libraries (reportlab / openpyxl / python-docx) raise heterogeneous exception
        # types. Convert every render/normalize failure into a report OperationError so the
        # terminal op never leaks a raw library traceback nor silently drops an output —
        # the render error counter is already incremented inside ``render_delivery``.
        # (asyncio.CancelledError is a BaseException and is intentionally not caught.)
        raise OperationError(str(exc), kind="report") from exc
    inline = next((item.text for item in deliveries if item.channel == "inline"), None)
    fields: dict[str, Any] = dict(
        format="bundle", filename=None, columns=list(report.frame.columns),
        row_count=int(len(report.frame)), frame=report.frame, text=inline,
        deliveries=deliveries)
    if diff is not None:
        return RowUpdateReport(**fields, diff=tuple(diff), summary=row_summary(report.frame))
    return ReportArtifact(**fields)


def _legacy_report(params: dict, data: pd.DataFrame) -> ReportArtifact:
    columns = params.get("columns")
    frame = apply_column_map(data, params.get("column_map"))
    if columns:
        missing = [c for c in columns if c not in frame.columns]
        if missing:
            raise OperationError(f"report columns absent: {missing}", kind="report")
        frame = frame[columns]

    # R-10: the report op is PURE — it carries the user's LOGICAL filename and does no
    # I/O. Collision-free path scoping happens at materialization time via
    # ``make_report_key`` (the storage KEY is scoped per step, NOT the logical
    # filename), so the same spec yields the same artifact filename on every run path.
    filename = params.get("filename")

    return ReportArtifact(
        format=params.get("format", "csv"),
        filename=filename,
        columns=list(frame.columns),
        row_count=int(len(frame)),
        frame=frame.reset_index(drop=True),
    )
