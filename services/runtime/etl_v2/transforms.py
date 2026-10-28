"""Named per-column transforms the plan may reference (``EntitySpec.transforms``).

ONE registry, applied by ``translate.translate_row`` — the single place the writer, the
reconciliation, verify and succession translate through, so a transformed value can
never differ between them.

* the v2-workflow transforms (TD-1206) live in :mod:`workflow_scope`;
* ``v3_persona_display_name`` (this module): a v2 worker's display name must satisfy
  v3's persona naming rule (``workers.persona_name`` — the one rule the registry reader
  and every writer share). The registry SKIPS a row that fails it, so a carried v2 name
  such as "Report Frt" made 11 migrated workers invisible at boot (v3 CI 2026-10-22).
"""
from __future__ import annotations

from services.runtime.etl_v2.workflow_scope import TRANSFORMS as _WORKFLOW_TRANSFORMS


def persona_display_name(value, row):
    """v2 display name → a v3 persona name via the shared deterministic normaliser
    (``workers.persona_name.normalise_persona_name``; the worker id's words when the
    name has none). Fails loud (``TranslateError``) when no valid name results — the
    ETL never carries a name the registry skips."""
    from services.runtime.workers.persona_name import PersonaNameError, normalise_persona_name

    try:
        return normalise_persona_name(value, fallback=str(row.get("agent_id") or ""))
    except PersonaNameError as exc:
        from services.runtime.etl_v2.translate import TranslateError

        raise TranslateError(
            f"display name of v2 worker {row.get('agent_id')!r} cannot be made a v3 persona "
            f"name ({exc}); fix it in v2 or in the naming rule — the ETL will not carry a "
            "name the registry skips") from exc


def _converged_stage(column: str):
    """``kb_approval_stage.<column>`` after D-3 (spec kb-doc-faq-lifecycle): a v2 chain
    row lands in the 2-level shape v3's own rows were converged to
    (``kb_doc_faq_lifecycle_data.converged_stage`` — the ONE rule, shared)."""
    def transform(value, row):
        from services.runtime.migrations.kb_doc_faq_lifecycle_data import converged_stage

        return converged_stage(row).get(column, value)
    return transform


#: The ``kb_approval_stage`` columns D-3 may rewrite.
STAGE_COLUMNS = ("stage_key", "role", "label", "can_edit", "granularity", "status")

TRANSFORMS = {**_WORKFLOW_TRANSFORMS, "v3_persona_display_name": persona_display_name,
              **{f"kb_stage_{c}": _converged_stage(c) for c in STAGE_COLUMNS}}

__all__ = ["STAGE_COLUMNS", "TRANSFORMS", "persona_display_name"]
