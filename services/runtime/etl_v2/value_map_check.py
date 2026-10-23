"""Plan-build check: every ``value_maps`` target must be a state v3 actually has.

Why this exists (spec ``kb-faq-admin-restore`` R-8, RCA U-2)
============================================================
The plan once carried ``kb_document.status: {"ocr_review": "processing"}`` with the
note "v2 *chờ duyệt OCR* has no v3 state". v3 gained ``ocr_review`` later, nobody
re-read the map, and 14 scanned documents migrated into ``processing`` — a state with
no admin action — instead of the review queue. The engine's per-batch audit
(``engine._audit_status``) could not catch it: ``processing`` IS a legal value, so the
destination CHECK was satisfied while the meaning was lost.

Two deterministic guards close that class, both driven by :data:`VOCABULARIES`:

* :func:`check_value_maps` (here) runs when the plan is built (``plan.PLAN``) and
  refuses a translation whose target is not in the owning module's vocabulary — the
  ETL cannot even start with such a plan.
* ``reconcile.status_distribution`` compares the per-value counts of every registered
  column between v2 and v3, so a translation that folds one LEGAL state into another
  shows up as a per-status mismatch instead of passing silently.

The registry is data: adding a column = adding one row pointing at the vocabulary
its migration module already owns (never a copied list).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping

from services.runtime.etl_v2.errors import EtlError
from services.runtime.migrations.knowledge_policy_kb import DOC_CHECK_STATUSES

#: ``(dst_table, column)`` → the vocabulary v3 admits, imported from the migration
#: module that owns the CHECK (``DOC_CHECK_STATUSES`` = ``DOC_STATUSES`` + the two
#: wave-2 held-back states, i.e. exactly what ``kb_document_status_chk`` admits).
VOCABULARIES: Mapping[tuple[str, str], tuple[str, ...]] = {
    ("kb_document", "status"): DOC_CHECK_STATUSES,
}


class ValueMapError(EtlError):
    """A plan translation targets a value the destination vocabulary does not have."""


def check_value_maps(specs: Iterable, vocabularies: Mapping = VOCABULARIES) -> None:
    """Raise :class:`ValueMapError` naming every bad target; return None when clean."""
    problems: list[str] = []
    for spec in specs:
        for column, mapping in spec.value_maps.items():
            allowed = vocabularies.get((spec.dst_table, column))
            if allowed is None:
                continue
            bad = {src: dst for src, dst in mapping.items() if dst not in allowed}
            if bad:
                problems.append(
                    f"{spec.entity}: value_maps[{column!r}] targets {bad} but "
                    f"{spec.dst_table}.{column} only admits {sorted(allowed)}"
                )
    if problems:
        raise ValueMapError(
            "ETL plan translates into states v3 does not have — fix the plan (and "
            "contracts/naming-map.json::enum_values):\n  - " + "\n  - ".join(problems)
        )


def reconciled_columns(spec, vocabularies: Mapping = VOCABULARIES) -> tuple[str, ...]:
    """Registered columns of ``spec`` whose per-value distribution must survive."""
    return tuple(col for (table, col) in vocabularies if table == spec.dst_table)


__all__ = ["VOCABULARIES", "ValueMapError", "check_value_maps", "reconciled_columns"]
