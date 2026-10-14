"""The SHAPE of one ``sample_columns`` slot — built in one place, read in several.

A slot is ``{__slot__, files: [{filename, columns, column_meta, …}], columns, column_meta}``:
per-file facts plus a FLAT union of them, because consumers read both levels (the FE column
autocomplete reads the slot level; the trial's sample injector reads ``files[]``).

Two paths write that union: the upload sampler (``_intake_sampling.merge_sample_columns``) and
post-upload sheet selection (``_intake_column_gate.apply_sheet_choice``). TD-0191 is what forced
them into one module — the sheet pick rebuilt ``columns`` but not ``column_meta``, so a slot
ended up describing the newly chosen sheet's columns while still carrying the real-date flags of
whichever sheet happened to be sampled first. Flags and columns must be rebuilt together or not
at all.
"""

from __future__ import annotations

from typing import Any


def slot_columns(entries: "list[Any]") -> list[str]:
    """``columns`` of a slot = ordered union of its files' columns (first occurrence wins)."""
    out: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for column in entry.get("columns") or []:
            text = str(column)
            if text and text not in seen:
                seen.add(text)
                out.append(text)
    return out


def slot_column_meta(entries: "list[Any]") -> dict[str, Any]:
    """``column_meta`` of a slot = its files' per-column flags merged, FIRST file that knows a
    column wins — so re-uploading the same layout never flips a flag.

    Today the only flag is ``{"is_datetime": True}`` (spec derive-date-format R-6): it tells the
    derive picker a column already arrives as a real date and needs no parse format. Absence is
    meaningful — a text column must be absent, not ``False``, because the user has to declare a
    format for it."""
    out: dict[str, Any] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        meta = entry.get("column_meta")
        if isinstance(meta, dict):
            for column, flags in meta.items():
                out.setdefault(str(column), flags)
    return out


def slot_source_name(slot_key: Any) -> str:
    """``intake:<sourceName>`` → ``<sourceName>`` (TD-0003 slot id)."""
    name = str(slot_key)
    return name[len("intake:"):] if name.startswith("intake:") else name


__all__ = ["slot_column_meta", "slot_columns", "slot_source_name"]
