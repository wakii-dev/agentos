"""Approval-card choices taken from a PACK TABLE (spec ams-w1-auto-access-monitor R-20).

Harness component: **Context** — the picker on an approval card lists the rows of a
reference table the worker pack shipped as DATA (``pack_tables``: role / group names, a
monitor roster — never a person's contact data, enforced at install by
``workforce_seed.pack_tables.person_like``), grounding the choice in the system's own
masterdata instead of free text.

The source is a mapping on an ``editable_inputs`` entry (``x-agentos-options-from``)::

    {"table": "ams_monitors", "value": "username", "label": "label"}

It reads the rows of ``table`` for the RUN's tenant, newest active version (the ONE
reader ``workforce_seed.pack_tables.read_table`` — parameterised SQL, semver ordering),
maps each row to ``Choice(str(row[value]), str(row[label] or row[value]))`` and folds the
query the same way the fixed-list branch does. A table that is missing, carries no such
column, or is otherwise unreadable yields NO items plus a Vietnamese reason — never a 500
(the card still opens; the value is accepted on the input's own contract, like every
other unloadable source in ``_approval_options``).

Generic for every workflow; knows no use case (rules G0 / P1.2).
"""
from __future__ import annotations

from typing import Any, Mapping

from services.runtime.tools.mcp_options import Choice

#: The key that makes ``x-agentos-options-from`` a pack-table source (vs. a tool source).
TABLE_KEY = "table"


def is_table_source(raw: Any) -> bool:
    """``True`` when ``raw`` is a ``{"table": "<name>", ...}`` source (a pack table), as
    opposed to a tool source (``server``/``tool``) or a fixed list (``None``)."""
    return isinstance(raw, Mapping) and isinstance(raw.get(TABLE_KEY), str) and bool(
        raw.get(TABLE_KEY).strip())


def table_choices(store: Any, raw: Mapping[str, Any], *, tenant_id: str, query: str
                  ) -> tuple[list[Choice], str | None]:
    """``(choices, reason)`` for a pack-table source. ``reason`` is ``None`` on success;
    a Vietnamese sentence (no items) when the table cannot be read or the declaration is
    malformed. Never raises for a data problem — the card must still open."""
    from services.runtime.intent.slot_values import fold
    from services.runtime.workforce_seed.pack_tables import PackTableError, read_table

    name = str(raw.get(TABLE_KEY) or "").strip()
    value_col = raw.get("value")
    label_col = raw.get("label")
    if not name or not isinstance(value_col, str) or not value_col or not isinstance(
            label_col, str) or not label_col:
        return [], "Nguồn danh sách chưa khai báo đủ (table, value, label)."
    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            table = read_table(store, conn, tenant_id, name)
    except PackTableError as exc:
        return [], f"Không tải được danh sách: {exc}"
    except Exception as exc:  # noqa: BLE001 - a catalog/data problem is never a 500 here
        return [], f"Không tải được danh sách: {type(exc).__name__}"

    needle = fold(query) if query else ""
    pairs: list[Choice] = []
    seen: set[str] = set()
    for row in table.get("rows") or ():
        if not isinstance(row, Mapping) or value_col not in row:
            continue
        raw_value = row.get(value_col)
        if raw_value is None or isinstance(raw_value, bool):
            continue
        value = str(raw_value).strip()
        if not value or value in seen:
            continue
        raw_label = row.get(label_col)
        label = str(raw_label).strip() if raw_label not in (None, "") and not isinstance(
            raw_label, bool) else value
        if needle and needle not in fold(value) and needle not in fold(label):
            continue
        seen.add(value)
        pairs.append(Choice(value, label))
    return pairs, None


__all__ = ["TABLE_KEY", "is_table_source", "table_choices"]
