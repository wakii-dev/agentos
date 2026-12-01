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

import json
import re
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Any

import pandas as pd

from services.runtime.report_delivery.capabilities import (
    SPLIT_PLACEHOLDER,
    DeliveryRequest,
    normalize_attachment_deliverable,
    normalize_deliverables,
    normalize_delivery_filename,
)
from services.runtime.report_delivery.contracts import (
    AttachmentDelivery,
    CanonicalReport,
    RenderedDelivery,
)
from services.runtime.report_delivery.renderers import render_delivery
from services.runtime.report_delivery.resolvers import resolve_report_input
from services.runtime.report_delivery.template_source import template_loader_from_context

from ._report_projection import apply_column_map, normalize_column_map
from ._window_rows import group_key
from .base import OpContext, OperationError, ReportArtifact, register


#: Cap of files one ``split_by`` deliverable may produce (spec hr-16 G-2); over it ⇒ fail loud.
REPORT_SPLIT_MAX_FILES = 500
#: Note of a template deliverable whose table is untyped-empty (#2542) — shown on the result.
NO_DATA_NOTE = "Không có dữ liệu trong kỳ này nên không tạo file."
_UNSAFE_NAME_CHARS = re.compile(r"[^\w.\-]+")


def _name_part(value: Any, column: str) -> str:
    """A group's value as one safe file-name segment (no separators, no ``..``)."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = "" if value is None or bool(pd.isna(value)) else str(value).strip()
    text = PurePosixPath(text.replace("\\", "/")).name
    if text in {".", ".."}:
        text = ""
    text = re.sub(r"\.{2,}", "_", _UNSAFE_NAME_CHARS.sub("_", text)).strip(".")
    if not text:
        raise ValueError(f"split_by: column {column!r} has an empty value, no file name can be built")
    return text


def _memoized(loader):
    """Read each template once for all the files of a split (the loader records a use)."""
    cache: dict[str, bytes] = {}

    def load(template: dict) -> bytes:
        key = json.dumps(template, sort_keys=True, default=str)
        if key not in cache:
            cache[key] = loader(template)
        return cache[key]

    return load


def _input_table(blackboard: dict, name: str, what: str) -> pd.DataFrame | None:
    """A table input of the step by name (``None`` = not bound); not a table ⇒ fail loud."""
    from ._rule_rows import RuleRowsError, table_records

    value = blackboard.get(name)
    if isinstance(value, pd.DataFrame) or value is None:
        return value
    try:
        rows = table_records(value)
    except RuleRowsError as exc:
        raise ValueError(f"{what} {name!r} is not a table ({type(value).__name__})") from exc
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"{what} {name!r} is not a table of records")
    return pd.DataFrame(rows)


def _header_record(params: dict, blackboard: dict) -> dict[str, Any] | None:
    """The ONE record ``params.header_table`` names (spec ams-inc-15-1-aegis R-11): the values
    an image's info lines read (``from``). Unbound or no row ⇒ ``None`` (an info line reading
    it then fails loud by name); two or more rows ⇒ fail loud, a header holds one value per
    field."""
    name = params.get("header_table")
    if name is None:
        return None
    if not isinstance(name, str) or not name.strip():
        raise ValueError("report 'header_table' must name a table input of the step")
    frame = _input_table(blackboard, name.strip(), "report header_table")
    if frame is None or not len(frame):
        return None
    if len(frame) > 1:
        raise ValueError(f"report header_table {name!r} has {len(frame)} rows — a header "
                         "takes exactly one")
    return frame.to_dict(orient="records")[0]


def _header_rows(params: dict, blackboard: dict) -> list[dict[str, Any]]:
    """EVERY record of ``params.header_table`` (a grouped image reads the row of its group)."""
    name = params.get("header_table")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("report 'header_key' needs 'header_table' to name a table input")
    frame = _input_table(blackboard, name.strip(), "report header_table")
    return [] if frame is None else frame.to_dict(orient="records")


def _group_header(rows: list[dict[str, Any]], key: str, value: Any) -> dict[str, Any]:
    """The ONE header record whose ``key`` column reads the group's value (none / several ⇒ loud)."""
    if rows and key not in rows[0]:
        raise ValueError(f"report header_key: header_table has no column {key!r}")
    text = group_key(value)
    hits = [r for r in rows if group_key(r.get(key)) == text]
    if len(hits) != 1:
        raise ValueError(f"report header_table has {len(hits)} rows for {key} = {text!r} — "
                         "a group takes exactly one")
    return hits[0]


def _fill_group(text: str | None, group: pd.DataFrame) -> str | None:
    """``{column}`` of a grouped image's title / source line → the group's value (a placeholder
    that is not a column of the table is left as written)."""
    if not text:
        return text
    return SPLIT_PLACEHOLDER.sub(lambda m: group_key(group[m.group(1)].iloc[0])
                                 if m.group(1) in group.columns else m.group(0), text)


def _render_requested(report: CanonicalReport, request: DeliveryRequest, language: str, *,
                      loader, warnings, diff, header=None, header_rows=None, splits=None
                      ) -> list[RenderedDelivery]:
    """One delivery, or (``split_by``) one per distinct value of the column, in first-seen order.
    A grouped png (#2297) fills ``{column}`` in its title / source line, reads its own header
    row (``header_key``) and, over ``max_groups``, renders nothing and records ``over_cap``."""
    if not request.split_by:
        if request.template and report.frame.shape == (0, 0):
            # Untyped-empty (AD-13, #2542): the source answered with no rows, so no column was
            # ever known and no marker of the template can be matched. "No data in" is not a
            # template error: no file, and a note that says why (same outcome as split_by).
            if warnings is not None:
                warnings.append(NO_DATA_NOTE)
            return []
        return [render_delivery(report, request, language, template_loader=loader,
                                warnings=warnings, diff=diff, header=header)]
    column, frame = request.split_by, report.frame
    names = [column, *dict.fromkeys(SPLIT_PLACEHOLDER.findall(request.filename or ""))]
    if frame.shape == (0, 0):
        # Untyped-empty (AD-13: the source answered with no rows at all, so no column was ever
        # known): nothing to split, same outcome as a typed table with no rows below.
        if warnings is not None:
            warnings.append(f"split_by '{column}': bảng không có dòng nào nên không tạo file.")
        return []
    absent = [n for n in names if n not in frame.columns]
    if absent:
        raise ValueError(f"split_by: column(s) absent from the report table: {', '.join(absent)}")
    groups = [g for _, g in frame.groupby(column, sort=False, dropna=False)]
    if not groups:
        if warnings is not None:
            warnings.append(f"split_by '{column}': bảng không có dòng nào nên không tạo file.")
        return []
    if splits is not None:
        splits.append({"group_by": column, "groups": len(groups),
                       "max_groups": request.max_groups, "over_cap": False,
                       "values": [group_key(g[column].iloc[0]) for g in groups]})
    if request.max_groups is not None and len(groups) > request.max_groups:
        if splits is not None:
            splits[-1]["over_cap"] = True
        return []
    if len(groups) > REPORT_SPLIT_MAX_FILES:
        raise ValueError(f"split_by '{column}' gives {len(groups)} files, over the limit "
                         f"{REPORT_SPLIT_MAX_FILES}")
    drop: list[str] = []
    if request.format == "docx" and request.template and loader is not None:
        # The split / name columns need not be cells of the Word template (spec G-2).
        from services.runtime.report_delivery.template_docx_marker import docx_marker_names

        markers = set(docx_marker_names(loader(request.template),
                                        str(request.template.get("input") or "tệp Word mẫu")))
        drop = [n for n in names if n not in markers]
    elif (request.format == "xlsx" and request.template and loader is not None
          and request.template.get("mode") == "marker"):
        # Same rule for an Excel marker template: the split / name columns that are not a
        # {{marker}} of the target sheet leave the table (spec hr-07-fptshop AD-15).
        from services.runtime.report_delivery.template_marker import xlsx_marker_names

        markers = set(xlsx_marker_names(
            loader(request.template), sheet=request.template.get("sheet"),
            sheet_pattern=request.template.get("sheet_pattern"),
            label=str(request.template.get("input") or "workbook mẫu")))
        drop = [n for n in names if n not in markers]
    out: list[RenderedDelivery] = []
    seen: set[str] = set()
    for group in groups:
        # The same normalisation as every other download name (extension aligned to the format,
        # length bound), THEN the clash check — two values can normalise to one name, and a
        # file system / zip may fold case.
        filename = normalize_delivery_filename(request.format, SPLIT_PLACEHOLDER.sub(
            lambda m: _name_part(group[m.group(1)].iloc[0], m.group(1)), request.filename or ""))
        if filename.casefold() in seen:
            raise ValueError(f"split_by '{column}': two groups give the same file name {filename!r}")
        seen.add(filename.casefold())
        part = replace(report, frame=group.drop(columns=drop).reset_index(drop=True))
        mine = (_group_header(header_rows or [], request.header_key, group[column].iloc[0])
                if request.header_key else header)
        out.append(render_delivery(
            part, replace(request, filename=filename, split_by=None,
                          title=_fill_group(request.title, group),
                          source_note=_fill_group(request.source_note, group)),
            language, template_loader=loader, warnings=warnings, diff=diff, header=mine))
    return out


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
        splitting = any(r.split_by for r in requests)
        if loader is not None and splitting:
            loader = _memoized(loader)
        warnings = (extra.setdefault("warnings", [])
                    if loader is not None or splitting else None)
        keyed = any((r.template or {}).get("mode") == UPDATE_BY_KEY for r in requests)
        diff: list[dict[str, Any]] | None = [] if keyed else None
        blackboard = extra.get("_blackboard") or {}
        by_group = any(r.header_key for r in requests)
        header = None if by_group else _header_record(params, blackboard)
        header_rows = _header_rows(params, blackboard) if by_group else None
        splits: list[dict[str, Any]] = []
        deliveries = tuple(
            item for request in requests
            for item in _render_requested(report, request, language, loader=loader,
                                          warnings=warnings, diff=diff, header=header,
                                          header_rows=header_rows, splits=splits)
        )
        # split_by names are only known after rendering: one name per download, across
        # every deliverable, or one file would replace another under the same name.
        names = [d.filename for d in deliveries if d.channel == "download" and d.filename]
        folded = [n.casefold() for n in names]
        clashes = sorted({n for n in names if folded.count(n.casefold()) > 1})
        if clashes:
            raise ValueError(f"two download files share a name: {', '.join(clashes)}")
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
        deliveries=deliveries, split=splits[0] if splits else None)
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
