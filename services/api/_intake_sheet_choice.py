"""Apply the user's SHEET pick for an already-uploaded workbook slot (spec
excel-multi-sheet-selection R-2) — one sheet, or SEVERAL when one workbook feeds the process
from more than one sheet (a reference list + a data sheet, e.g. "Danh bạ" + "Tăng ca Tháng 9").

The builder already turns ``intake.sources[i].sheets`` with N names into N ingest producers
sharing the ONE upload (``_intake_sheet_binding``); this is the session-side write of that
list. Split out of ``_intake_column_gate`` (size budget). Pure compute, never guesses a sheet.
"""
from __future__ import annotations

from typing import Any

from ._intake_slot_shape import slot_column_meta, slot_columns, slot_source_name


def apply_sheet_choice(
    spec: dict | None, slot_key: str, sheet: "str | list[str]", filename: str = "",
) -> "tuple[dict | None, str | None]":
    """Pick ``sheet`` (a name, or a list of names) for an ALREADY-UPLOADED workbook slot →
    ``(new_spec, error)``.

    The upload response already stored every sheet's header (``sheet_columns``), so the
    choice is resolved from the session — the user does NOT have to upload the file again
    just to switch sheet. Writes the pick to BOTH places that own it:
    ``intake.sources[i].sheets`` (the single source of truth the builder binds from) and the
    slot's ``columns`` / ``sheet_used`` (what the column pickers read). With several sheets
    the slot's columns are their UNION (every op on any of them can pick a real column);
    ``sheet_used`` is the first pick and ``sheets_used`` lists them all.

    ``error`` is a short reason when the slot/file/sheet cannot be resolved (the caller maps
    it to a 400) — never a silent no-op, and never a guessed sheet."""
    sheets = list(dict.fromkeys(
        s.strip() for s in ([sheet] if isinstance(sheet, str) else list(sheet or []))
        if isinstance(s, str) and s.strip()
    ))
    if not sheets:
        return spec, "chưa chọn sheet nào"
    if not isinstance(spec, dict):
        return spec, "intake chưa có dữ liệu mẫu"
    sample_map = spec.get("sample_columns")
    slot = sample_map.get(slot_key) if isinstance(sample_map, dict) else None
    if not isinstance(slot, dict):
        return spec, f"không có tệp mẫu nào cho '{slot_key}'"
    files = slot.get("files")
    entries = list(files) if isinstance(files, list) else [slot]
    target = None
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("sheet_columns"), dict):
            continue
        if not filename or str(entry.get("filename") or "") == filename:
            target = entry
    if target is None:
        return spec, "tệp mẫu không phải workbook nhiều sheet (không có danh sách sheet)"
    per_sheet = target["sheet_columns"]
    unknown = [s for s in sheets if s not in per_sheet]
    if unknown:
        available = ", ".join(per_sheet) or "không có"
        return spec, f"sheet '{unknown[0]}' không có trong tệp mẫu; sheet hiện có: {available}"

    union = list(dict.fromkeys(str(c) for s in sheets for c in per_sheet[s] or []))
    chosen = _entry_for_sheet(target, sheets[0], union)
    if len(sheets) > 1:
        chosen["sheets_used"] = sheets
    else:
        chosen.pop("sheets_used", None)
    new_entries = [chosen if e is target else e for e in entries]
    new_slot = {**slot, "files": new_entries} if isinstance(files, list) else new_entries[0]
    new_slot["columns"] = slot_columns(new_entries)
    # TD-0191: rebuild the flat ``column_meta`` too, else the slot keeps the flags of whatever
    # sheet was sampled first while ``columns`` already describes the newly chosen one.
    new_slot["column_meta"] = slot_column_meta(new_entries)
    new_spec = {**spec, "sample_columns": {**sample_map, slot_key: new_slot}}

    # Mirror the pick onto the intake source so the builder binds THESE sheets (R-2) instead
    # of re-asking through a ``sheet_choice`` gap.
    intake = new_spec.get("intake")
    if isinstance(intake, dict) and isinstance(intake.get("sources"), list):
        wanted = slot_source_name(slot_key)
        sources = [
            {**s, "sheets": list(sheets)}
            if isinstance(s, dict) and str(s.get("name") or "") == wanted else s
            for s in intake["sources"]
        ]
        new_spec["intake"] = {**intake, "sources": sources}
    return new_spec, None


def _entry_for_sheet(entry: dict, sheet: str, columns: "list[Any]") -> dict:
    """ONE file entry rewritten for the CHOSEN ``sheet``: that sheet's header, ``sheet_used``,
    and — spec trial-sample-grounding R-1 — that sheet's stored rows promoted to
    ``row_sample``.

    The promote is what makes the Mode-A trial run on the user's REAL data: by the time the
    sheet is picked the upload bytes are gone (``source_samples: {}``,
    ``uploaded_file_key: None``), so a sample not carried in the session is lost for good and
    the trial silently substitutes a fabricated frame. A session sampled BEFORE R-1 has no
    ``sheet_row_samples`` ⇒ ``row_sample`` is left untouched here (the dry-run heals it, T-2b).
    Never mutates ``entry``."""
    out = {**entry, "columns": [str(c) for c in columns], "sheet_used": sheet}
    per_sheet_rows = entry.get("sheet_row_samples")
    rows = per_sheet_rows.get(sheet) if isinstance(per_sheet_rows, dict) else None
    if isinstance(rows, list) and rows:
        out["row_sample"] = rows
    # TD-0191: promote that sheet's real-date flags too. They are what lets the derive picker
    # auto-fill + disable the date-format input; without them a workbook that needed a sheet
    # pick made the user type a format for a column that already arrives as a real date.
    per_sheet_meta = entry.get("sheet_column_meta")
    meta = per_sheet_meta.get(sheet) if isinstance(per_sheet_meta, dict) else None
    if isinstance(meta, dict) and meta:
        out["column_meta"] = meta
    return out


__all__ = ["apply_sheet_choice"]
