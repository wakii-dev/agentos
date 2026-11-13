"""Stored templates — a workflow file input kept ONCE by its owner (spec
``docs/specs/hr-12-bhxh-decrease-resigned.html`` R-11 / R-12, T-16).

Declare: a workflow input ``{"type": "file", "stored": true}`` (no new input type). Save: the owner uploads the workbook on the workflow settings page; it lands in
MinIO under ``tenants/{tenant}/workflow-templates/{workflow}/{input}/v{n}/template.xlsx`` and
a ``workflow_stored_templates`` row records the version, who/when, the content sha256 and the
header fingerprint. Replacing = a NEW version; older rows stay (soft-delete by ``status``).
Use: ``template_source`` (report templates) and ``specs.upload_data`` (DATA files read into a
table, R-20) read the newest active version when the run supplies no file for that input (so
scheduled runs work too) — only while the definition the run executes still declares that
input stored (GitLab #1629) — one rule, :func:`choose_for_run`; every use is audited with the
version (``workflow_template.used``). View: :func:`download_link` presigns one version for
preview / download (spec ``hr-bhxh-worker-consolidation`` R-10, audited
``workflow_template.downloaded``). Check (R-12): the fingerprint is, per sheet that has
exactly one marker row, the cell values of the header block above it. A run whose template
differs stops with "mẫu đã đổi, cần xác nhận lại", naming the first differing cell — the owner
confirms the new layout by saving it as a new version. Role (spec ``run-input-sample-file``):
every row is ``stored`` or ``sample`` (``template_sample``); the run side reads ``stored`` only.

Generic, fail-loud: every refusal is a :class:`StoredTemplateError` (``ValueError``).
A ``.docx`` template (spec ``hr-16`` G-4) is fingerprinted by its ``{{…}}`` name set.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from services.infra.object_key_scope import require_tenant_scoped_key, tenant_key_prefix

from .template_docx_marker import content_type_of, docx_difference, docx_fingerprint, is_docx, object_name_of
from .template_marker import MARKER
from .template_sample import ROLE_SAMPLE, ROLE_STORED, check_role, inputs_for_role, is_stored_input, stored_inputs
from .template_writer import MACRO_PART, TEMPLATE_MAX_BYTES, _zip_parts
from .xlsx_sheet_xml import cell_text, parse_xml, q, shared_strings, split_ref, workbook_sheet_part

#: Object-key scope segment under ``tenants/{tenant}/`` (``object_key_scope``).
KEY_SCOPE = "workflow-templates"
OBJECT_NAME = "template.xlsx"
AUDIT_SAVED, AUDIT_USED = "workflow_template.saved", "workflow_template.used"
AUDIT_DOWNLOADED = "workflow_template.downloaded"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
#: Lifetime of a presigned download link (same hour as ``/artifacts/{id}/download-url``).
DOWNLOAD_URL_TTL_SECONDS = 3600
#: ``workflow_template.used`` sources (``choose_for_run``).
SOURCE_STORED = "stored"
SOURCE_RUN_UPLOAD = "run_upload"
#: Macro-free OOXML only (the marker writers refuse ``.xlsm`` / ``.docm``).
ALLOWED_SUFFIXES = (".xlsx", ".docx")
#: Version history returned with a summary (newest first).
HISTORY_LIMIT = 20

#: A WHOLE workflow-input ref of a step binding: ``${name}`` / ``${name?}`` (no dots).
_WHOLE_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\??\}")

_COLUMNS = ("template_id, tenant_id, workflow_id, input_name, version, object_key, filename, "
            "size_bytes, content_sha256, header_fingerprint, header_digest, uploaded_by, "
            "uploaded_at, status, role")


class StoredTemplateError(ValueError):
    """The template cannot be saved / used (message is the user-facing Vietnamese reason)."""


class TemplateChanged(StoredTemplateError):
    """The template used by a run no longer matches the saved header block (R-12)."""


class StoredTemplateStorageError(RuntimeError):
    """Object storage is not configured or the write failed — nothing was recorded."""


# ── workbook checks + fingerprint (pure) ─────────────────────────────────────────


def safe_filename(name: Any) -> str:
    """``Path(name).name`` of an upload, refusing empty / dot / traversal names and any
    suffix other than ``.xlsx`` / ``.docx``."""
    base = Path(str(name or "")).name.strip()
    if not base or base in {".", ".."} or base.startswith(".") or "\\" in base:
        raise StoredTemplateError("tên tệp mẫu không hợp lệ")
    if Path(base).suffix.lower() not in ALLOWED_SUFFIXES:
        raise StoredTemplateError("chỉ nhận tệp mẫu .xlsx hoặc .docx (không nhận .xls, .xlsm, .docm, .csv)")
    return base


def validate_workbook(content: bytes, label: str = "tệp mẫu") -> dict[str, bytes]:
    """Size cap, zip-bomb bound, macro refusal and OOXML shape; returns the zip parts."""
    if not content:
        raise StoredTemplateError(f"{label} rỗng")
    if len(content) > TEMPLATE_MAX_BYTES:
        raise StoredTemplateError(
            f"{label} vượt giới hạn {TEMPLATE_MAX_BYTES // (1024 * 1024)} MB")
    names = _zip_parts(content, label)  # zip-bomb bound + BadZipFile ⇒ ValueError
    if MACRO_PART in names:
        raise StoredTemplateError(f"{label} có macro (.xlsm) — chỉ hỗ trợ workbook mẫu .xlsx")
    if "xl/workbook.xml" not in names:
        raise StoredTemplateError(f"{label} không phải workbook .xlsx hợp lệ")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _sheet_names(parts: dict[str, bytes]) -> list[str]:
    workbook = parse_xml(parts["xl/workbook.xml"], "xl/workbook.xml")
    sheets = workbook.find(q("sheets"))
    return [s.get("name") for s in ([] if sheets is None else sheets.findall(q("sheet")))
            if s.get("name")]


def _sheet_header(parts: dict[str, bytes], sheet: str, label: str) -> dict | None:
    """``{"marker_row": n, "cells": {ref: text}}`` for a sheet with exactly one marker row,
    else ``None`` (the sheet is not a marker form)."""
    try:
        part = workbook_sheet_part(parts, sheet, label)
    except ValueError:
        return None  # a chart sheet / an unresolvable part holds no marker row
    root = parse_xml(parts[part], part)
    shared = shared_strings(parts)
    data = root.find(q("sheetData"))
    texts: dict[tuple[int, int], tuple[str, str]] = {}
    marker_rows: set[int] = set()
    for cell in [] if data is None else data.iter(q("c")):
        ref = cell.get("r")
        if not ref:
            continue
        text = cell_text(cell, shared)
        if text is None or not str(text).strip():
            continue
        row, col = split_ref(ref)
        if MARKER.match(str(text)):
            marker_rows.add(row)
        texts[(row, col)] = (ref, str(text))
    if len(marker_rows) != 1:
        return None
    (marker_row,) = marker_rows
    cells = {ref: text for (row, _col), (ref, text) in sorted(texts.items()) if row < marker_row}
    return {"marker_row": marker_row, "cells": cells}


def header_fingerprint(content: bytes, label: str = "tệp mẫu") -> dict[str, dict]:
    """Per marker sheet, the header block above its marker row (R-12)."""
    if is_docx(content):  # Word: the fingerprint is its marker-name set (G-4)
        return docx_fingerprint(content, label)
    parts = validate_workbook(content, label)
    out: dict[str, dict] = {}
    for sheet in _sheet_names(parts):
        header = _sheet_header(parts, sheet, label)
        if header is not None:
            out[sheet] = header
    return out


def fingerprint_digest(fingerprint: dict) -> str:
    canonical = json.dumps(fingerprint, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def first_difference(saved: dict, current: dict | None, sheet: str) -> str | None:
    """The first differing header cell (row-major) between two sheet headers, as a
    Vietnamese sentence; ``None`` when identical."""
    if "marker_names" in saved:
        return docx_difference(saved, current)
    if current is None:
        return f"sheet '{sheet}' không còn đúng một dòng đánh dấu {{{{tên_trường}}}}"
    if int(saved.get("marker_row") or 0) != int(current.get("marker_row") or 0):
        return (f"dòng đánh dấu của sheet '{sheet}' chuyển từ dòng {saved.get('marker_row')} "
                f"sang dòng {current.get('marker_row')}")
    before, after = saved.get("cells") or {}, current.get("cells") or {}
    for ref in sorted(set(before) | set(after), key=split_ref):
        if before.get(ref) != after.get(ref):
            return (f"ô {ref} của sheet '{sheet}' khác lúc lưu (lúc lưu: "
                    f"'{before.get(ref, '')}', bây giờ: '{after.get(ref, '')}')")
    return None


def check_header(saved_fp: dict, content: bytes, *, sheet: str | None,
                 label: str = "tệp mẫu") -> None:
    """Raise :class:`TemplateChanged` when ``content``'s header block differs from the saved
    fingerprint — on ``sheet`` when given, else on every saved marker sheet."""
    if not saved_fp:
        return
    current = header_fingerprint(content, label)
    targets = [sheet] if sheet and sheet in saved_fp else sorted(saved_fp)
    for name in targets:
        problem = first_difference(saved_fp[name], current.get(name), name)
        if problem:
            raise TemplateChanged(
                f"mẫu đã đổi, cần xác nhận lại: {problem}. Chủ quy trình hãy kiểm tra rồi lưu "
                "lại tệp mẫu ở trang cấu hình quy trình (mục Dữ liệu cần cung cấp khi chạy)")


# ── persistence ──────────────────────────────────────────────────────────────────


def _stamp(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _load_json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _full(row: Any) -> dict | None:
    if row is None:
        return None
    data = dict(row)
    data["header_fingerprint"] = _load_json(data.get("header_fingerprint")) or {}
    return data


def public_view(row: dict) -> dict:
    """What the API/FE sees of a version (no object key, no fingerprint cell values)."""
    return {"template_id": row["template_id"], "workflow_id": row["workflow_id"],
            "input_name": row["input_name"], "role": row.get("role") or ROLE_STORED,
            "version": int(row["version"]), "filename": row["filename"],
            "size_bytes": int(row["size_bytes"]), "uploaded_by": row["uploaded_by"],
            "uploaded_at": _stamp(row["uploaded_at"]), "content_sha256": row["content_sha256"],
            "header_sheets": sorted((row.get("header_fingerprint") or {}).keys())}


def latest_in(conn, *, tenant_id: str, workflow_id: str, input_name: str,
              role: str = ROLE_STORED) -> dict | None:
    """The newest ``active`` version of the input in ``role`` read on an open connection, or
    ``None`` (callers that hold a connection, not a store — the chat slot schema, #1628)."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT {_COLUMNS} FROM workflow_stored_templates WHERE tenant_id = %s "
                    "AND workflow_id = %s AND input_name = %s AND role = %s AND status = "
                    "'active' ORDER BY version DESC LIMIT 1",
                    (tenant_id, workflow_id, input_name, check_role(role)))
        return _full(cur.fetchone())


def latest(store, *, tenant_id: str, workflow_id: str, input_name: str,
           role: str = ROLE_STORED) -> dict | None:
    """The newest ``active`` version of the input in ``role``, or ``None``."""
    with store._conn() as conn:
        return latest_in(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                         input_name=input_name, role=role)


def history(store, *, tenant_id: str, workflow_id: str, input_name: str,
            limit: int = HISTORY_LIMIT, role: str = ROLE_STORED) -> list[dict]:
    with store._conn() as conn:
        rows = store._fetchall(
            conn, f"SELECT {_COLUMNS} FROM workflow_stored_templates WHERE tenant_id = %s "
                  "AND workflow_id = %s AND input_name = %s AND role = %s AND status = "
                  "'active' ORDER BY version DESC LIMIT %s",
            (tenant_id, workflow_id, input_name, check_role(role), limit))
    return [_full(r) for r in rows]


def summaries(store, *, tenant_id: str, workflow_id: str, definition: Any,
              role: str = ROLE_STORED) -> list[dict]:
    """One entry per input declared for ``role``: label, newest version (or ``None``),
    history (``template_sample.inputs_for_role``)."""
    out = []
    for decl in inputs_for_role(definition, role):
        name = str(decl["name"])
        versions = history(store, tenant_id=tenant_id, workflow_id=workflow_id,
                           input_name=name, role=role)
        out.append({"input_name": name, "label": decl.get("label") or name,
                    "required": bool(decl.get("required")),
                    "latest": public_view(versions[0]) if versions else None,
                    "versions": [public_view(v) for v in versions]})
    return out


def _bucket() -> str:
    from services.api.config_infra import get_s3_bucket_if_set

    bucket = get_s3_bucket_if_set()
    if not bucket:
        raise StoredTemplateStorageError("kho lưu trữ tệp (S3/MinIO) chưa được cấu hình")
    return bucket


def _put_object(key: str, content: bytes) -> None:
    from services.infra.s3_client import get_s3_client

    bucket = _bucket()
    try:
        get_s3_client().put_object(Bucket=bucket, Key=key, Body=content, ContentType=content_type_of(key, XLSX_TYPE))
    except Exception as exc:  # any SDK/network failure ⇒ nothing recorded, fail loud
        raise StoredTemplateStorageError(f"không ghi được tệp mẫu vào kho lưu trữ: {exc}") from exc


def save_version(store, *, tenant_id: str, workflow_id: str, input_name: str, filename: Any,
                 content: bytes, actor: str, role: str = ROLE_STORED) -> dict:
    """Store ``content`` as the next ``role`` version of ``input_name``; its public view.

    Validated first (``.xlsx``, size, zip-bomb, macro); the object is written under the
    tenant-scoped key BEFORE the row, inside a per-input-and-role advisory lock, so a row
    never points at a missing object and two concurrent saves cannot mint the same version.
    A ``sample`` lives under ``…/{input}/sample/v{n}/`` (never a ``stored`` key)."""
    role = check_role(role)
    name = safe_filename(filename)
    fingerprint = header_fingerprint(content, f"tệp mẫu '{name}'")
    digest = fingerprint_digest(fingerprint)
    sha = hashlib.sha256(content).hexdigest()
    with store._conn() as conn:
        store._exec(conn, "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"workflow_stored_templates|{tenant_id}|{workflow_id}|{input_name}|{role}",))
        top = store._fetchone(
            conn, "SELECT COALESCE(MAX(version), 0) AS top FROM workflow_stored_templates "
                  "WHERE tenant_id = %s AND workflow_id = %s AND input_name = %s AND role = %s",
            (tenant_id, workflow_id, input_name, role))
        version = int(dict(top)["top"]) + 1
        folder = (input_name, f"v{version}") if role == ROLE_STORED \
            else (input_name, ROLE_SAMPLE, f"v{version}")
        key = tenant_key_prefix(tenant_id, KEY_SCOPE, workflow_id, *folder) \
            + object_name_of(name, OBJECT_NAME)
        _put_object(key, content)
        row = store._fetchone(
            conn, "INSERT INTO workflow_stored_templates (template_id, tenant_id, workflow_id, "
                  "input_name, version, object_key, filename, size_bytes, content_sha256, "
                  "header_fingerprint, header_digest, uploaded_by, role) VALUES "
                  f"(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {_COLUMNS}",
            (f"wst_{uuid4().hex[:16]}", tenant_id, workflow_id, input_name, version, key, name,
             len(content), sha, store._json(fingerprint), digest, actor, role))
    saved = _full(row)
    store.audit(event_type=AUDIT_SAVED, actor=actor, tenant_id=tenant_id,
                payload={"workflow_id": workflow_id, "input_name": input_name, "role": role,
                         "version": version, "template_id": saved["template_id"],
                         "size_bytes": len(content), "content_sha256": sha,
                         "header_digest": digest, "header_sheets": sorted(fingerprint)})
    return public_view(saved)


def get_version(store, *, tenant_id: str, workflow_id: str, input_name: str,
                version: int, role: str = ROLE_STORED) -> dict | None:
    """One ``active`` ``role`` version of the input inside ``tenant_id``, or ``None``."""
    with store._conn() as conn:
        row = store._fetchone(
            conn, f"SELECT {_COLUMNS} FROM workflow_stored_templates WHERE tenant_id = %s "
                  "AND workflow_id = %s AND input_name = %s AND role = %s AND version = %s "
                  "AND status = 'active'",
            (tenant_id, workflow_id, input_name, check_role(role), int(version)))
    return _full(row)


def download_link(store, row: dict, *, actor: str, disposition: str) -> dict:
    """``{url, filename}``: a presigned GET of the stored object (R-10) — key checked inside
    the row's tenant scope first (``ObjectKeyScopeError`` otherwise); audited once issued."""
    from services.infra.s3_client import get_s3_presign_client

    key = require_tenant_scoped_key(row["object_key"], row["tenant_id"], KEY_SCOPE)
    params = {"Bucket": _bucket(), "Key": key, "ResponseContentType": content_type_of(key, XLSX_TYPE),
              "ResponseContentDisposition": disposition}
    try:
        url = get_s3_presign_client().generate_presigned_url(
            "get_object", Params=params, ExpiresIn=DOWNLOAD_URL_TTL_SECONDS)
    except Exception as exc:  # SDK/config failure ⇒ no link, nothing audited, fail loud
        raise StoredTemplateStorageError("không tạo được link tải tệp mẫu") from exc
    store.audit(event_type=AUDIT_DOWNLOADED, actor=actor, tenant_id=row["tenant_id"],
                payload={"workflow_id": row["workflow_id"], "input_name": row["input_name"],
                         "role": row.get("role") or ROLE_STORED,
                         "version": int(row["version"]), "template_id": row["template_id"]})
    return {"url": url, "filename": row["filename"]}


# ── run side (template_source + specs.upload_data, R-11 / R-20) ─────────────────────────


def has_database(store: Any) -> bool:
    """A store that can hold stored templates (unit fakes without a DB have none)."""
    return store is not None and callable(getattr(store, "_conn", None))


def _run_workflow_id(store, run_id: Any, tenant_id: Any) -> str | None:
    """The workflow of ``run_id`` inside ``tenant_id`` (another tenant's run ⇒ ``None``)."""
    if not (has_database(store) and run_id and tenant_id):
        return None
    with store._conn() as conn:
        run = store._fetchone(conn, "SELECT workflow_id FROM runs WHERE run_id = %s "
                                    "AND tenant_id = %s", (str(run_id), str(tenant_id)))
    return None if run is None else str(dict(run)["workflow_id"])


def run_definition(store, *, run_id: Any, tenant_id: Any) -> dict | None:
    """The workflow definition ``run_id`` executes (the pinned version, else the live one),
    inside ``tenant_id``; ``None`` when it cannot be resolved (no database, no run, another
    tenant's run, no definition) — callers then treat NO input as stored (fail closed)."""
    workflow_id = _run_workflow_id(store, run_id, tenant_id)
    if workflow_id is None:
        return None
    from services.runtime.workflow_versions.runtime_load import definition_for_activity

    definition, _source = definition_for_activity(store, workflow_id, run_id=str(run_id))
    return definition if isinstance(definition, dict) else None


def for_run(store, *, run_id: Any, tenant_id: Any, input_name: str) -> dict | None:
    """The newest ``stored`` version of ``input_name`` for the workflow of ``run_id`` (raw
    lookup by name — whether the run may USE it is :func:`choose_for_run`'s rule). Always
    role ``stored``: a sample file is never data of a run (spec run-input-sample-file R-3)."""
    workflow_id = _run_workflow_id(store, run_id, tenant_id)
    if workflow_id is None:
        return None
    return latest(store, tenant_id=str(tenant_id), workflow_id=workflow_id,
                  input_name=input_name, role=ROLE_STORED)


def choose_for_run(store, *, run_id: Any, tenant_id: Any, input_name: str,
                   client_supplied: bool, definition: Any) -> tuple[dict | None, str | None]:
    """Which stored version a run uses for workflow input ``input_name`` — the ONE rule
    shared by report templates (``template_source``) and data inputs (``specs.upload_data``),
    spec R-11 / R-20.

    ``definition`` is the workflow definition the run executes (:func:`run_definition`).
    A saved version counts ONLY while that definition still declares ``input_name`` a stored
    file input (:func:`is_stored_input`, GitLab #1629): a later version that dropped
    ``"stored": true`` — or the input itself — never falls back to a file saved for an older
    one. ``definition`` unavailable (``None``) ⇒ fail closed: no input is stored.

    ``(row, SOURCE_STORED)``: the run sent no file ⇒ read the newest stored version.
    ``(row, SOURCE_RUN_UPLOAD)``: the run sent its own file ⇒ use THAT file for this run
    (the row is the saved version it overrides — audited, and the template path checks
    the header against it). ``(None, None)``: not a stored input of this definition, or
    nothing saved ⇒ the caller behaves exactly as before stored inputs existed (a required
    input without a file fails loud there).
    """
    if input_name not in {str(d["name"]) for d in stored_inputs(definition)}:
        return None, None
    row = for_run(store, run_id=run_id, tenant_id=tenant_id, input_name=input_name)
    if row is None:
        return None, None
    return row, (SOURCE_RUN_UPLOAD if client_supplied else SOURCE_STORED)


def bound_workflow_input(definition: Any, step_id: Any, skill_input: str) -> str | None:
    """Name of the workflow input that step ``step_id`` binds WHOLE to its skill input
    ``skill_input`` (``"file": "${bhxh_mapping}"`` or ``"${bhxh_mapping?}"``), else ``None``
    (a step output, a table, a literal, an embedded ref — never a stored input)."""
    steps = (definition or {}).get("steps") if isinstance(definition, dict) else None
    for step in steps or []:
        if not isinstance(step, dict) or str(step.get("id")) != str(step_id):
            continue
        value = (step.get("inputs") or {}).get(skill_input) \
            if isinstance(step.get("inputs"), dict) else None
        match = _WHOLE_REF.fullmatch(value) if isinstance(value, str) else None
        return match.group(1) if match else None
    return None


def stored_input_bound(definition: Any, step_id: Any, skill_input: str) -> str | None:
    """The workflow input declared ``"stored": true`` in ``definition`` that step
    ``step_id`` binds to ``skill_input``; ``None`` when the step's input is not such a
    binding (today's behaviour)."""
    name = bound_workflow_input(definition, step_id, skill_input)
    stored = {str(d["name"]) for d in stored_inputs(definition)}
    return name if name in stored else None


def stored_input_of_step(store, *, run_id: Any, tenant_id: Any, step_id: Any,
                         skill_input: str) -> str | None:
    """:func:`stored_input_bound` on the definition the run executes."""
    return stored_input_bound(run_definition(store, run_id=run_id, tenant_id=tenant_id),
                              step_id, skill_input)


def read_stored(store, row: dict) -> bytes:
    """The stored bytes, read inside the row's tenant and checked against its sha256."""
    from services.runtime.specs.artifact_data import resolve_artifact_bytes

    if (row.get("role") or ROLE_STORED) != ROLE_STORED:  # a sample is never run data (R-3)
        raise StoredTemplateError(f"tệp mẫu '{row['input_name']}' không phải dữ liệu chạy")
    key = require_tenant_scoped_key(row["object_key"], row["tenant_id"], KEY_SCOPE)
    body, _content_type = resolve_artifact_bytes(store, key, max_bytes=TEMPLATE_MAX_BYTES)
    if hashlib.sha256(body).hexdigest() != row["content_sha256"]:
        raise TemplateChanged(
            f"mẫu đã đổi, cần xác nhận lại: tệp mẫu đã lưu (phiên bản {row['version']}) trong "
            "kho lưu trữ khác nội dung lúc lưu — hãy lưu lại tệp mẫu")
    return body


def record_use(store, *, run_id: Any, tenant_id: Any, row: dict, source: str) -> None:
    """Audit which stored version a run used (``source``: ``stored`` | ``run_upload``)."""
    store.audit(event_type=AUDIT_USED, run_id=str(run_id), tenant_id=str(tenant_id),
                payload={"workflow_id": row["workflow_id"], "input_name": row["input_name"],
                         "role": ROLE_STORED, "version": int(row["version"]),
                         "template_id": row["template_id"], "source": source})


__all__ = [
    "AUDIT_DOWNLOADED", "AUDIT_SAVED", "AUDIT_USED", "KEY_SCOPE", "SOURCE_RUN_UPLOAD",
    "SOURCE_STORED", "StoredTemplateError", "StoredTemplateStorageError", "TemplateChanged",
    "bound_workflow_input", "check_header", "choose_for_run", "download_link",
    "first_difference", "fingerprint_digest", "for_run", "get_version", "has_database",
    "header_fingerprint", "history", "is_stored_input", "latest", "latest_in", "public_view",
    "read_stored", "record_use", "run_definition", "safe_filename", "save_version",
    "stored_input_bound", "stored_input_of_step", "stored_inputs", "summaries",
    "validate_workbook",
]
