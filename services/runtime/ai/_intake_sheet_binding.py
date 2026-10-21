"""Workbook sheet binding for the deterministic intake builder.

Spec ``docs/specs/excel-multi-sheet-selection.html`` (DAA-157) R-2/R-3/R-4/R-5/R-8 — the
builder-side half of the harness **Context + Validation** for multi-sheet workbooks:

* :func:`bind_source_sheets` binds ``sources[i].sheets`` (the names the user said, verbatim)
  against the sampled sheet inventory WITHOUT guessing. Nothing named + one visible sheet ⇒
  auto-bind (R-4); several sheets and none named, or a name that is missing/ambiguous ⇒ a
  ``sheet_choice`` resolvable (R-3) — never a silent first-sheet read.
* :func:`build_ingest_producers` / :func:`apply_portal_sheets` turn the bound sheets into
  producers: one ingest skill per sheet sharing ONE run-form upload, or one fetch skill whose
  N ops read N sheets of ONE portal download (OQ-1) — each sheet its own producer output.

Pure + deterministic, no I/O. A source with no bound sheet builds byte-identically to before.
Generic — no use-case sheet names (architecture-conformance §2).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from services.runtime.excel_sheets import (
    SheetInfo,
    find_sheet,
    match_sheet_pattern,
    visible_sheet_names,
)

from ._intake_build_parts import build_ingest_skill, slugify
from ._intake_resolvable import sheet_choice_unresolved

logger = logging.getLogger("agentos.runtime.intake_sheet_binding")

#: ``(sheet name, confirmed period pattern or None)`` in the order the user chose.
BoundSheet = tuple[str, "str | None"]


@dataclass(frozen=True)
class SheetBinding:
    sheets: tuple[BoundSheet, ...] = ()
    unresolved: dict[str, Any] | None = None


def bind_source_sheets(
    index: int, source: dict[str, Any], inventory: list[dict[str, Any]] | None,
) -> SheetBinding:
    """Bind one INPUT source's sheets. ``inventory`` is the sampled workbook's sheets
    (``[{name, index, visible}]``) or ``None`` when no workbook sample exists (a portal not
    yet test-run / a CSV) — then user-named sheets are kept verbatim for the run path to
    resolve (and fail loud on), and an un-named source keeps the legacy read (OQ-4)."""
    if source.get("content_kind") == "document":
        return SheetBinding()
    requested = _dedupe(s.strip() for s in source.get("sheets") or [] if isinstance(s, str) and s.strip())
    patterns = source.get("sheet_patterns") if isinstance(source.get("sheet_patterns"), dict) else {}
    sheets = _inventory(inventory)
    if not sheets:
        return SheetBinding(tuple((name, _str(patterns.get(name))) for name in requested))

    source_name = str(source.get("name") or f"source {index}")
    visible = visible_sheet_names(sheets)
    if requested:
        bound: list[BoundSheet] = []
        for wanted in requested:
            hit, candidates = find_sheet(wanted, sheets)
            if hit is None:
                return SheetBinding(unresolved=sheet_choice_unresolved(
                    index, source_name, visible,
                    reason="ambiguous" if candidates else "not_found", requested=wanted,
                ))
            pattern = _str(patterns.get(wanted)) or _str(patterns.get(hit))
            bound.append((hit, _valid_pattern(pattern, hit)))
        return SheetBinding(tuple(_dedupe_bound(bound)))
    if len(visible) == 1:
        return SheetBinding(((visible[0], _valid_pattern(_str(patterns.get(visible[0])), visible[0])),))
    if len(visible) > 1:
        return SheetBinding(unresolved=sheet_choice_unresolved(index, source_name, visible))
    return SheetBinding()


def build_ingest_producers(
    index: int, source: dict[str, Any], sheets: tuple[BoundSheet, ...],
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """FILE/FOLDER source → its ingest producer(s). ≤1 bound sheet ⇒ the single historic
    ingest skill (+ the sheet facet on its upload input); N sheets ⇒ N ingest skills that
    declare the SAME run-form upload (``derive_run_inputs`` dedups it) and read one sheet each."""
    if len(sheets) <= 1:
        spec, node = build_ingest_skill(index, source)
        if sheets:
            _set_upload_sheet(spec, *sheets[0])
        return [(spec, node)]
    producers = []
    for sheet, pattern in sheets:
        spec, node = build_ingest_skill(index, source, sheet_suffix=sheet)
        _set_upload_sheet(spec, sheet, pattern)
        producers.append((spec, node))
    return producers


def apply_portal_sheets(spec: dict[str, Any], sheets: tuple[BoundSheet, ...]) -> None:
    """Portal fetch skill → read the bound sheet(s) of its ONE download. One sheet ⇒ the
    params on the existing op; N sheets ⇒ N fetch ops sharing the recording, each output
    named by its op id (the interpreter maps a declared output to the op of that id)."""
    operations = spec.get("operations") or []
    if not sheets or not operations:
        return
    base = operations[0]
    if len(sheets) == 1:
        base["params"] = _with_sheet(base.get("params") or {}, *sheets[0])
        return
    ops, outputs = [], []
    for sheet, pattern in sheets:
        op_id = f"{base['id']}_{slugify(sheet, fallback='sheet')}"
        ops.append({**base, "id": op_id, "params": _with_sheet(base.get("params") or {}, sheet, pattern)})
        outputs.append({"name": op_id, "type": "table"})
    spec["operations"] = ops
    spec["outputs"] = outputs


def sheet_display_names(source: dict[str, Any], sheets: tuple[BoundSheet, ...], count: int) -> list[Any]:
    """Display name per produced output: the source name itself for a single producer (so a
    sheet-less build registers exactly as before), ``<source> · <sheet>`` per sheet otherwise."""
    if count <= 1 or len(sheets) != count:
        if count > 1:  # TD-0187: the per-sheet labels are lost — say so, do not degrade silently
            logger.warning("sheet_display_names: %d outputs but %d bound sheets for %r — "
                           "using the source name for every output", count, len(sheets),
                           source.get("name"))
        return [source.get("name")] * count
    base = str(source.get("name") or "")
    return [f"{base} · {sheet}" for sheet, _ in sheets]


# ── internals ────────────────────────────────────────────────────────────────────


def _inventory(inventory: list[dict[str, Any]] | None) -> list[SheetInfo]:
    out: list[SheetInfo] = []
    for i, entry in enumerate(inventory or []):
        if isinstance(entry, dict) and isinstance(entry.get("name"), str):
            try:
                index = int(entry.get("index", i))
            except (TypeError, ValueError):  # TD-0187: a malformed entry is skipped, loudly
                logger.warning("sheet inventory: entry %r has a non-integer index %r — skipped",
                               entry["name"], entry.get("index"))
                continue
            out.append(SheetInfo(name=entry["name"], index=index,
                                 visible=bool(entry.get("visible", True))))
    return out


def _valid_pattern(pattern: str | None, sheet: str) -> str | None:
    """Keep a pattern only when it matches the sheet it was confirmed for (never store a
    pattern that would already resolve to a different sheet)."""
    if not pattern:
        return None
    if match_sheet_pattern(pattern, [SheetInfo(sheet, 0, True)]):
        return pattern
    # TD-0187: the confirmed pattern no longer matches its own sheet — dropped, said aloud.
    logger.warning("sheet pattern %r does not match its sheet %r — pattern dropped "
                   "(a renamed sheet will fail loud instead of auto-matching)", pattern, sheet)
    return None


def _with_sheet(params: dict[str, Any], sheet: str, pattern: str | None) -> dict[str, Any]:
    out = {**params, "sheet": sheet}
    if pattern:
        out["sheet_pattern"] = pattern
    return out


def _set_upload_sheet(spec: dict[str, Any], sheet: str, pattern: str | None) -> None:
    for decl in spec.get("inputs") or []:
        if isinstance(decl, dict) and decl.get("source") == "upload" and decl.get("type") == "table":
            decl["sheet"] = sheet
            if pattern:
                decl["sheet_pattern"] = pattern


def _str(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _dedupe(values) -> list[str]:
    return list(dict.fromkeys(values))


def _dedupe_bound(bound: list[BoundSheet]) -> list[BoundSheet]:
    seen: set[str] = set()
    out: list[BoundSheet] = []
    for sheet, pattern in bound:
        if sheet not in seen:
            seen.add(sheet)
            out.append((sheet, pattern))
    return out


__all__ = [
    "SheetBinding",
    "apply_portal_sheets",
    "bind_source_sheets",
    "build_ingest_producers",
    "sheet_display_names",
]
