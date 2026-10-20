"""Where a report template workbook comes from at run time.

Spec ``docs/specs/excel-multi-sheet-selection.html`` (DAA-157) R-14: a template deliverable
names the RUN INPUT that carries the workbook (``template.input`` — the source's run-form
upload field). The report worker itself does not declare that upload, so the bytes are read
from the run-level inputs threaded to every step (``workflow.py`` ``_inputs``) plus the store,
both handed to the op via ``OpContext.extra``. A dry-run/trial may pre-supply
``extra["template_files"]`` keyed by input name. Unreadable ⇒ ``ValueError`` (the report op
turns it into a fail-loud ``OperationError``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable


def template_loader_from_context(extra: dict[str, Any] | None) -> Callable[[dict[str, Any]], bytes]:
    extra = extra if isinstance(extra, dict) else {}
    template_files = extra.get("template_files") if isinstance(extra.get("template_files"), dict) else {}
    run_inputs = extra.get("run_inputs") if isinstance(extra.get("run_inputs"), dict) else {}
    store = extra.get("store")

    def load(template: dict[str, Any]) -> bytes:
        name = str(template.get("input") or "").strip()
        if name in template_files:
            return bytes(template_files[name])
        ref = run_inputs.get(name)
        if isinstance(ref, (list, tuple)):
            ref = ref[0] if ref else None
        if isinstance(ref, (bytes, bytearray)):
            return bytes(ref)
        client_supplied = isinstance(ref, str) and bool(ref.strip())
        if not client_supplied:
            # Not a run-form upload ⇒ a PORTAL source: its download was registered as a run
            # artifact by the browser worker. Use it only when it is the ONE workbook the run
            # downloaded — never guess between several.
            ref = _portal_workbook_key(store, extra.get("run_id"), name)

        from services.runtime.specs.upload_data import _is_safe_local_upload

        if _is_safe_local_upload(ref):
            return Path(ref).read_bytes()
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
        return body

    return load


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
