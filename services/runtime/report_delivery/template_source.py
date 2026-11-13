"""Where a report template workbook comes from at run time.

Spec ``docs/specs/excel-multi-sheet-selection.html`` (DAA-157) R-14: a template deliverable
names the RUN INPUT that carries the workbook (``template.input`` — the source's run-form
upload field). The report worker itself does not declare that upload, so the bytes are read
from the run-level inputs threaded to every step (``workflow.py`` ``_inputs``) plus the store,
both handed to the op via ``OpContext.extra``. A dry-run/trial may pre-supply
``extra["template_files"]`` keyed by input name. Unreadable ⇒ ``ValueError`` (the report op
turns it into a fail-loud ``OperationError``).

Spec ``hr-12-bhxh-decrease-resigned`` R-11 / R-12: an input declared ``"stored": true`` may
carry a template the owner saved once (``template_store``). A run that supplies no file for
it uses the newest stored version (scheduled runs included); a run that uploads its own file
uses that file for this run only. Either way, in ``marker`` mode the header block must match
the saved fingerprint, else the run stops naming the first differing cell. The version used
is audited on the run (``workflow_template.used``). Which version a run uses is the ONE rule
``template_store.choose_for_run`` (shared with data inputs, R-20); the header check is this
path's only (a data file is checked by its required columns instead).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from . import template_store
from .template_writer import TEMPLATE_MAX_BYTES


def template_loader_from_context(extra: dict[str, Any] | None) -> Callable[[dict[str, Any]], bytes]:
    extra = extra if isinstance(extra, dict) else {}
    template_files = extra.get("template_files") if isinstance(extra.get("template_files"), dict) else {}
    run_inputs = extra.get("run_inputs") if isinstance(extra.get("run_inputs"), dict) else {}
    store = extra.get("store")

    def load(template: dict[str, Any]) -> bytes:
        name = str(template.get("input") or "").strip()
        if name in template_files:
            return _bounded(bytes(template_files[name]), name)
        ref = run_inputs.get(name)
        if isinstance(ref, (list, tuple)):
            ref = ref[0] if ref else None
        if isinstance(ref, (bytes, bytearray)):
            return _bounded(bytes(ref), name)
        client_supplied = isinstance(ref, str) and bool(ref.strip())
        # The saved version counts only while the definition THIS run executes still
        # declares ``name`` stored (GitLab #1629); no resolvable definition (no database /
        # run / tenant) ⇒ ``None`` ⇒ choose_for_run fails closed (no stored fallback).
        definition = template_store.run_definition(
            store, run_id=extra.get("run_id"), tenant_id=extra.get("tenant_id"))
        stored, source = template_store.choose_for_run(
            store, run_id=extra.get("run_id"), tenant_id=extra.get("tenant_id"),
            input_name=name, client_supplied=client_supplied, definition=definition)
        if source == template_store.SOURCE_STORED:
            # R-11: no file this run ⇒ the owner's newest saved template.
            return _checked(template_store.read_stored(store, stored), template, stored, source)
        if source == template_store.SOURCE_RUN_UPLOAD:
            # R-12: a file uploaded for THIS run must keep the saved header block.
            return _checked(_read_ref(ref, name), template, stored, source)
        if not client_supplied:
            # Not a run-form upload ⇒ a PORTAL source: its download was registered as a run
            # artifact by the browser worker. Use it only when it is the ONE workbook the run
            # downloaded — never guess between several.
            ref = _portal_workbook_key(store, extra.get("run_id"), name)

        return _read_ref(ref, name, client_supplied=client_supplied)

    def _read_ref(ref: str, name: str, *, client_supplied: bool = True) -> bytes:
        from services.runtime.specs.upload_data import _is_safe_local_upload

        if _is_safe_local_upload(ref):
            # Read cap+1, never the whole file: an oversized upload is refused without
            # landing in memory (same pattern as the intake upload routes).
            with Path(ref).open("rb") as handle:
                return _bounded(handle.read(TEMPLATE_MAX_BYTES + 1), name)
        if ref.startswith("/"):
            raise ValueError(
                f"workbook mẫu của input '{name}' chưa đồng bộ lên kho lưu trữ — hãy tải lại tệp"
            )
        if store is None:
            raise ValueError(f"không đọc được workbook mẫu của input '{name}': thiếu kho lưu trữ")
        if client_supplied:
            # A run-form key is client-controlled: read it only inside the run's tenant
            # (TD-0198, the one shared helper; ObjectKeyScopeError is a ValueError).
            from services.infra.object_key_scope import require_tenant_scoped_key

            require_tenant_scoped_key(ref, extra.get("tenant_id"))
        from services.runtime.specs.artifact_data import resolve_artifact_bytes

        body, _content_type = resolve_artifact_bytes(store, ref)
        return _bounded(body, name)

    def _checked(body: bytes, template: dict[str, Any], stored: dict, source: str) -> bytes:
        body = _bounded(body, str(stored["input_name"]))
        if template.get("mode") == "marker":
            template_store.check_header(stored["header_fingerprint"], body,
                                        sheet=template.get("sheet"))
        template_store.record_use(store, run_id=extra.get("run_id"),
                                  tenant_id=extra.get("tenant_id"), row=stored, source=source)
        return body

    return load


def _bounded(body: bytes, name: str) -> bytes:
    """Refuse a template over ``TEMPLATE_MAX_BYTES`` before anything parses it (TD-0186)."""
    if len(body) > TEMPLATE_MAX_BYTES:
        raise ValueError(
            f"workbook mẫu của input '{name}' vượt giới hạn {TEMPLATE_MAX_BYTES // (1024 * 1024)} MB"
            " — hãy dùng tệp mẫu nhỏ hơn"
        )
    return body


def _portal_workbook_key(store: Any, run_id: Any, name: str) -> str:
    """Object key of the single workbook this run downloaded through a portal replay
    (browser-worker artifacts live under ``…/browser/…``)."""
    if store is None or not run_id:
        raise ValueError(f"không tìm thấy workbook mẫu của input '{name}' trong lần chạy này")
    from services.runtime.excel_sheets import is_workbook_name

    workbooks = [
        artifact for artifact in store.list_artifacts(str(run_id)) or []
        if is_workbook_name(artifact.get("name")) and "/browser/" in str(artifact.get("path") or "")
    ]
    if len(workbooks) != 1:
        found = ", ".join(str(a.get("name")) for a in workbooks) or "không có"
        raise ValueError(
            f"không xác định được workbook mẫu của input '{name}': lần chạy tải về "
            f"{len(workbooks)} workbook từ portal ({found})"
        )
    return str(workbooks[0]["path"])


__all__ = ["template_loader_from_context"]
