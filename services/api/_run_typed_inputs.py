"""Run-start gate 3 of ``_run_start_service``, a module of its own (that one is at its size
budget): declared numbers typed before any run row, and read by every later gate; inputs
whose choices come from a pack table checked against that table (spec ams-inc-15-1-aegis
R-24(a) — the API door refuses what the form cannot pick)."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from ..runtime.recording_params import ParamInvalid
from ..runtime.run_param_check import typed_run_inputs


def _table_inputs(store: Any, definition: Any, inputs: dict, tenant_id: str) -> None:
    """Each declared input with a pack-table ``x-agentos-options-from``: blank and required ⇒
    ``param_missing``; a value outside the table (for the caller's tenant), or a table that
    cannot be read ⇒ ``param_invalid`` — the rule of the hand-off check
    (``targets.check_table_source``), so no door hands a step a value nobody chose."""
    from ..runtime.tools.mcp_options import OPTIONS_FROM_KEY
    from ..runtime.tools.table_options import is_table_source
    from ..runtime.triggers.targets import SpawnRefused, check_table_source

    declared = definition.get("inputs") if isinstance(definition, dict) else None
    for item in declared if isinstance(declared, list) else ():
        if not isinstance(item, dict) or not is_table_source(item.get(OPTIONS_FROM_KEY)):
            continue
        name = str(item.get("name") or item.get("key") or "")
        label, loc, value = item.get("label") or name, ["body", "inputs", name], inputs.get(name)
        given = value if isinstance(value, list) else [value]
        if not [v for v in given if v is not None and str(v).strip()]:
            if item.get("required"):
                raise ParamInvalid(name, "required", f"thiếu đầu vào bắt buộc {label!r}",
                                   code="param_missing", loc=loc)
            continue
        try:
            check_table_source(name, item, value, store=store, tenant_id=tenant_id)
        except SpawnRefused as exc:
            raise ParamInvalid(name, "enum", str(exc), loc=loc) from exc


def typed_inputs(definition: Any, inputs: dict | None, *, store: Any = None,
                 tenant_id: str = "") -> dict:
    """``run_param_check.typed_run_inputs``; a value that is no number ⇒ the same 422 as a bad
    recording parameter, on its field (``CodedFieldError``, the Portal form reads it). With
    ``store``: pack-table inputs checked too (:func:`_table_inputs`, same 422 shape)."""
    try:
        out = typed_run_inputs(definition, inputs)
        if store is not None:
            _table_inputs(store, definition, out, tenant_id)
        return out
    except ParamInvalid as exc:
        raise HTTPException(422, [exc.field_error()]) from exc
