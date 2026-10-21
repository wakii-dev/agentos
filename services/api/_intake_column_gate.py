"""Column-fidelity readiness gate — wire the ``intake_column_check`` seam into the
intake endpoints' readiness/contract/dry-run, ALWAYS-ON (no flag).

P0-A: when the user's sampled file header IS known (``intake_spec.sample_columns``), a
built/confirmed op-chain that references a column the header does NOT have must be told
"NOT ready" and the missing columns NAMED — not "ready / blocking:0" that crashes at run
time. ``map_intake`` readiness cannot see the header (it only tracks op-kind support) and
``contract_validator`` defers an absent column to a dry-run that, for a portal/fetch team,
never runs. This helper is the missing cross-check.

Kept OUT of the route files (LOC guardrail): the heavy lifting lives in
``services.runtime.ai.intake_column_check``; this is the thin "collect known columns →
run the check → fold a BLOCKING readiness issue in + force ok=false" lane the endpoints
call. Pure compute (no request/store/IO). Deterministic.
"""
from __future__ import annotations

import logging
from typing import Any

from . import intake_sheet_metrics as _sheet_metrics

# TD-0191: the slot-shape unions live in ONE module because BOTH the sheet pick
# (``_intake_sheet_choice``) and ``_intake_sampling`` (upload) rebuild them.
from ._intake_slot_shape import slot_columns
from ._intake_slot_shape import slot_source_name as _slot_source_name
from ._intake_sheet_choice import apply_sheet_choice  # noqa: F401 (re-export)

logger = logging.getLogger("agentos.api.intake_column_gate")

#: Leading cross-mark the IntakePanel reads as a BLOCKING (severity=error) readiness issue
#: (mirrors ``IntakePanel.issueIsBlocking`` MARK_ERR). Unicode escape — no raw glyph in src.
_MARK_ERR = "❌"


def _chosen_sheets(spec: dict, source_name: str) -> list[str]:
    """Sheet(s) the user picked for that source (spec excel-multi-sheet-selection R-2/R-3)."""
    intake = spec.get("intake") if isinstance(spec.get("intake"), dict) else {}
    for src in intake.get("sources") or []:
        if isinstance(src, dict) and str(src.get("name") or "") == source_name:
            return [s for s in (src.get("sheets") or []) if isinstance(s, str) and s.strip()]
    return []


def effective_slot_columns(spec: dict, slot_key: Any, entry: dict) -> list[str]:
    """Columns of ONE sampled file that actually apply — ``entry["columns"]`` when the
    sample was read with a sheet chosen, else the header of the CHOSEN sheet out of
    ``entry["sheet_columns"]``.

    A workbook uploaded BEFORE its sheet was picked is stored with ``columns: []`` +
    ``sheet_used: None`` (R-3 — the reader must not guess a sheet) but WITH the per-sheet
    headers. Once the user picks the sheet in the "Cần bạn xác nhận" panel the pick lands on
    ``intake.sources[i].sheets`` — and every column consumer here used to keep reading the
    empty ``columns``, so: the fidelity gate could not judge (a ``<UNKNOWN>`` column passed
    as "no sample known"), from_ref inference lost the source, and the ACTIVATE gate told the
    user "chưa tải tệp mẫu" for a file they HAD uploaded. The headers are already in the
    session, so resolve them here instead of asking for a re-upload."""
    cols = [str(c) for c in (entry.get("columns") or []) if str(c)]
    if cols:
        return cols
    per_sheet = entry.get("sheet_columns")
    if not isinstance(per_sheet, dict):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for sheet in _chosen_sheets(spec, _slot_source_name(slot_key)):
        for c in per_sheet.get(sheet) or []:
            cs = str(c)
            if cs and cs not in seen:
                seen.add(cs)
                out.append(cs)
    return out


def promote_sheet_columns(spec: dict | None) -> dict | None:
    """``spec`` COPY whose slots carry the columns of the sheet the user chose.

    Read-path projection so a resumed session shows real column pickers without a
    re-upload; ``sheet_used`` is filled in too when exactly one sheet was chosen. Slots that
    already have columns, or whose source has no sheet picked yet, pass through unchanged.
    Never mutates the input; never raises."""
    if not isinstance(spec, dict):
        return spec
    sample_map = spec.get("sample_columns")
    if not isinstance(sample_map, dict):
        return spec
    new_map: dict[str, Any] = {}
    touched = False
    for slot_key, slot_data in sample_map.items():
        if not isinstance(slot_data, dict):
            new_map[slot_key] = slot_data
            continue
        files = slot_data.get("files")
        entries = files if isinstance(files, list) else [slot_data]
        new_entries = []
        for entry in entries:
            if not isinstance(entry, dict) or (entry.get("columns") or []):
                new_entries.append(entry)
                continue
            cols = effective_slot_columns(spec, slot_key, entry)
            if not cols:
                new_entries.append(entry)
                continue
            chosen = _chosen_sheets(spec, _slot_source_name(slot_key))
            patch = {**entry, "columns": cols}
            if len(chosen) == 1 and not entry.get("sheet_used"):
                patch["sheet_used"] = chosen[0]
            new_entries.append(patch)
            touched = True
        if isinstance(files, list):
            patched_slot = {**slot_data, "files": new_entries}
            # The slot ALSO carries ``columns`` = union of its files (built by
            # ``merge_sample_columns`` for consumers reading the flat list — the FE column
            # autocomplete is one of them, via ``useSlotSamples``). Rebuild it, else the UI
            # keeps showing "Tải tệp mẫu để lấy danh sách cột" next to a file it already
            # reports as "9 cột".
            union = slot_columns(new_entries)
            if union:
                patched_slot["columns"] = union
            new_map[slot_key] = patched_slot
        else:
            new_map[slot_key] = new_entries[0] if new_entries else slot_data
    return {**spec, "sample_columns": new_map} if touched else spec


def sample_columns_by_source(spec: dict | None) -> dict[str, list[str]]:
    """PER-SOURCE detected headers → ``{source-display-name: [columns]}`` for R-3
    deterministic from_ref inference (spec intake-branch-wiring-trial-gate).

    Unlike :func:`known_sample_columns` (which UNIONs every slot into one flat list), this
    keeps each slot's columns SEPARATE and keys them by the source DISPLAY-name so the
    builder can tell WHICH source a step's referenced columns belong to. Slot ids are
    ``intake:<sourceName>`` (TD-0003) — the ``intake:`` prefix is stripped to recover the
    source name the intake ``sources[].name`` uses (so it resolves via
    ``source_name_to_output``). A slot with no recoverable columns is skipped. Portal/fetch
    sources that were never sampled simply have NO entry (→ inference stays None for their
    branch, the safe degrade). Tolerates a missing / non-dict spec; never raises."""
    if not isinstance(spec, dict):
        return {}
    sample_map = spec.get("sample_columns")
    if not isinstance(sample_map, dict):
        return {}
    out: dict[str, list[str]] = {}
    for slot_key, slot_data in sample_map.items():
        if not isinstance(slot_data, dict):
            continue
        cols: list[str] = []
        seen: set[str] = set()
        files = slot_data.get("files")
        entries = files if isinstance(files, list) else [slot_data]
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            # Falls back to the CHOSEN sheet's header when the sample was read before the
            # sheet was picked (see ``effective_slot_columns``).
            for c in effective_slot_columns(spec, slot_key, entry):
                if c not in seen:
                    seen.add(c)
                    cols.append(c)
        if not cols:
            continue
        out[_slot_source_name(slot_key)] = cols
    return out


def sample_sheets_by_source(spec: dict | None) -> "dict[str, list[dict]]":
    """PER-SOURCE sampled workbook sheet inventory → ``{source-display-name: [{name, index,
    visible}]}`` for the builder's sheet binding (spec excel-multi-sheet-selection R-1/R-2).
    Same ``intake:<sourceName>`` slot → source-name recovery as
    :func:`sample_columns_by_source`. Never raises.

    TD-0184: "no workbook" and "malformed spec" are NOT the same answer. No ``sample_columns``
    / a CSV-only slot is legitimately absent (``{}`` for it, silently). A malformed spec is
    logged + counted (``intake_sheet_metrics``), and a slot whose slot-level inventory is
    missing/malformed is RECOVERED from its file entries (the same latest-workbook-wins rule
    ``merge_sample_columns`` writes it with) — dropping it would make the builder skip the
    ``sheet_choice`` question and the run silently read the FIRST sheet."""
    if not isinstance(spec, dict) or spec.get("sample_columns") is None:
        return {}
    sample_map = spec["sample_columns"]
    if not isinstance(sample_map, dict):
        _sheet_degrade(_sheet_metrics.MALFORMED_SAMPLE_COLUMNS,
                       "sample_columns is %s, not an object", type(sample_map).__name__)
        return {}
    out: dict[str, list[dict]] = {}
    for slot_key, slot_data in sample_map.items():
        if not isinstance(slot_data, dict):
            _sheet_degrade(_sheet_metrics.MALFORMED_SLOT, "slot %r is %s, not an object",
                           slot_key, type(slot_data).__name__)
            continue
        sheets = _slot_sheet_inventory(slot_key, slot_data)
        if sheets:
            out[_slot_source_name(slot_key)] = sheets
    return out


def _slot_sheet_inventory(slot_key: Any, slot_data: dict) -> list[dict]:
    """The slot's sheet inventory: slot-level ``sheets`` when well-formed, else recovered
    from the latest file entry that carries one. ``[]`` = no workbook in this slot."""
    raw = slot_data.get("sheets")
    if isinstance(raw, list) and raw:
        sheets = [dict(sheet) for sheet in raw if isinstance(sheet, dict)]
        if len(sheets) == len(raw):
            return sheets
        _sheet_degrade(_sheet_metrics.MALFORMED_SLOT, "slot %r: %d of %d sheet entries are "
                       "not objects", slot_key, len(raw) - len(sheets), len(raw))
        if sheets:
            return sheets
    elif raw is not None and not isinstance(raw, list):
        _sheet_degrade(_sheet_metrics.MALFORMED_SLOT, "slot %r: sheets is %s, not a list",
                       slot_key, type(raw).__name__)
    files = slot_data.get("files") if isinstance(slot_data.get("files"), list) else []
    for entry in reversed(files):
        listed = entry.get("sheets") if isinstance(entry, dict) else None
        recovered = [dict(s) for s in listed or [] if isinstance(s, dict)] if isinstance(
            listed, list) else []
        if recovered:
            _sheet_degrade(_sheet_metrics.RECOVERED_FROM_FILE, "slot %r: sheet inventory "
                           "recovered from its file entry", slot_key)
            return recovered
    return []


def _sheet_degrade(reason: str, message: str, *args: Any) -> None:
    logger.warning("intake sheet inventory: " + message, *args)
    _sheet_metrics.record_sheet_inventory_degraded(reason)


def known_sample_columns(spec: dict | None) -> list[str]:
    """The UNION of every detected sample column across all slots in
    ``intake_spec.sample_columns`` (R-05), order-stable + deduped. Empty when no sample
    has been uploaded yet (the gate then cannot judge — :func:`unresolved_columns`
    returns ``[]``). Tolerates a missing / non-dict spec.

    CHANGED: flatten from ``files[]`` arrays (new shape) with fallback to direct
    ``columns`` (legacy shape) for backward-compat during migration."""
    if not isinstance(spec, dict):
        return []
    sample_map = spec.get("sample_columns")
    if not isinstance(sample_map, dict):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for slot_key, slot_data in sample_map.items():
        if not isinstance(slot_data, dict):
            continue
        # New shape flattens ``files[]`` per slot; the legacy shape (columns directly on the
        # slot) is just the single-entry case. Both go through ``effective_slot_columns`` so a
        # workbook sampled BEFORE its sheet was picked still contributes the CHOSEN sheet's
        # header instead of counting as "no sample known" (which silently disabled the
        # fidelity gate and made ACTIVATE say "chưa tải tệp mẫu" for an uploaded file).
        files = slot_data.get("files")
        entries = files if isinstance(files, list) else [slot_data]
        for file_entry in entries:
            if not isinstance(file_entry, dict):
                continue
            for c in effective_slot_columns(spec, slot_key, file_entry):
                if c not in seen:
                    seen.add(c)
                    out.append(c)
    return out


def _intake_transforms(spec: dict | None) -> list[dict]:
    """The op-chain to check, preferring the CONFIRMED/BUILT definition's lowered ops
    (the authoritative shape that will run) and falling back to the raw intake verbs (so
    the gate fires even before a build). Returns a list of op dicts
    ``intake_column_check.referenced_columns`` understands (BOTH shapes)."""
    if not isinstance(spec, dict):
        return []
    definition = spec.get("definition")
    ops = _definition_ops(definition)
    if ops:
        return ops
    intake = spec.get("intake")
    if isinstance(intake, dict) and isinstance(intake.get("transforms"), list):
        return [t for t in intake["transforms"] if isinstance(t, dict)]
    return []


def _definition_ops(definition: Any) -> list[dict]:
    """Every run-time op across a built WorkflowDefinition's spec-backed steps (the
    lowered shape). Skips the ingest ``merge(mode=concat)`` pass-through + fetch/report
    ops (no column refs) — but :func:`referenced_columns` already returns ∅ for those, so
    we simply collect them all and let the extractor decide."""
    if not isinstance(definition, dict):
        return []
    ops: list[dict] = []
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec")
        if not isinstance(spec, dict):
            continue
        for op in spec.get("operations") or []:
            if isinstance(op, dict):
                ops.append(op)
    return ops


def column_fidelity_issue(spec: dict | None) -> tuple[str | None, list[str]]:
    """The single BLOCKING readiness issue (or ``None``) for a chain that references
    columns absent from the known sample header.

    Returns ``(issue_string | None, missing_columns)``: the issue is a ``❌``-prefixed VI
    line NAMING the missing columns (the IntakePanel renders it as a hard blocker); the
    list is the phantom columns (empty ⇒ no issue). When no sample is uploaded yet (no
    known columns) the result is ``(None, [])`` — the gate cannot judge fidelity. Pure;
    never raises."""
    from services.runtime.ai.intake_column_check import unresolved_columns

    known = known_sample_columns(spec)
    if not known:
        return None, []
    transforms = _intake_transforms(spec)
    missing = unresolved_columns(transforms, known)
    if not missing:
        return None, []
    named = ", ".join(f"'{c}'" for c in missing)
    issue = (
        f"{_MARK_ERR} Có cột không tồn tại trong file mẫu đã tải lên: {named}. "
        "Các bước xử lý đang tham chiếu tới cột không có trong dữ liệu — hãy sửa lại "
        "cột cho khớp với tên cột thật trong file (mở từng bước và chọn đúng cột)."
    )
    return issue, missing


def sample_preflight_issue(spec: dict | None) -> str | None:
    """The BLOCKING issue (or ``None``) for a column-processing chain that has NEVER been
    validated against real data — the #8 fix.

    The column-fidelity gate can only judge once a sample is uploaded; with the per-tenant
    publish gate OFF (the default), a chain that READS columns could otherwise activate +
    schedule with ZERO real-data validation. So: ALWAYS-ON (flag-independent) — if the
    chain references any source column AND no sample header is known, require a sample +
    dry-run before activate. Returns ``None`` when a sample IS known (the fidelity gate
    then judges the actual columns) or the chain reads no columns (nothing to validate)."""
    from services.runtime.ai.intake_column_check import referenced_columns

    if known_sample_columns(spec):
        return None  # a sample IS known → column_fidelity_issue judges the real columns
    transforms = _intake_transforms(spec)
    if not any(referenced_columns(op) for op in transforms):
        return None  # no column-referencing transform → nothing to validate against
    return (
        f"{_MARK_ERR} Chưa kiểm tra với dữ liệu thật. Đội này có bước xử lý cột nhưng "
        "chưa tải tệp mẫu để chạy thử — hãy tải tệp mẫu (CSV/Excel) và bấm "
        "'Chạy thử với mẫu' để xác nhận các cột khớp dữ liệu thật trước khi kích hoạt."
    )


def apply_column_gate(readiness: Any, spec: dict | None) -> Any:
    """Fold the PHANTOM-column blocker into a readiness dict IN A COPY: when the chain
    references columns absent from the KNOWN sample header, PREPEND the ❌ issue + force
    ``ok=False`` (and mirror it into ``blocking`` when present). A readiness with no
    phantom columns (or no sample yet) passes through UNCHANGED. Never mutates the input.

    NOTE: the #8 ``sample_preflight_issue`` (chain reads columns but NO sample validated)
    is deliberately NOT folded here — that would block CONFIRM, which legitimately happens
    BEFORE the user uploads a sample. The preflight is enforced at the ACTIVATE gate only
    (``_teams_contract``), the real boundary the FE activate button reads.

    Accepts BOTH readiness shapes: the mapper/builder ``{ok, issues:[str]}`` and the
    contract-checklist ``{ok, issues:[{code,…}], blocking:[…], counts:{…}}``."""
    if not isinstance(readiness, dict):
        return readiness
    issue, missing = column_fidelity_issue(spec)
    if not missing:
        return readiness
    # Idempotent vs the contract-checklist path: if ``readiness_checklist(known_columns=…)``
    # already emitted a structured COLUMN_NOT_IN_SAMPLE blocker, don't ALSO prepend the
    # string form — just ensure ok=False (it already is) and pass through.
    blocking = readiness.get("blocking")
    if isinstance(blocking, list) and any(
        isinstance(b, dict) and b.get("code") == "COLUMN_NOT_IN_SAMPLE" for b in blocking
    ):
        out = dict(readiness)
        out["ok"] = False
        return out
    out = dict(readiness)
    out["ok"] = False
    issues = list(out.get("issues") or [])
    if issue not in issues:  # idempotent: don't double-add
        issues.insert(0, issue)
    out["issues"] = issues
    # Mirror into the structured ``blocking`` + ``counts`` shape when present so the
    # contract-checklist consumer (the activate gate, the FE blocking count) agrees.
    if isinstance(out.get("blocking"), list):
        block_row = {
            "code": "COLUMN_NOT_IN_SAMPLE",
            "severity": "error",
            "where": "intake.sample_columns",
            "message": issue.lstrip(_MARK_ERR).strip(),
            "detail": f"columns absent from sampled header: {missing}",
        }
        out["blocking"] = [block_row, *out["blocking"]]
        counts = dict(out.get("counts") or {})
        counts["blocking"] = int(counts.get("blocking") or 0) + 1
        counts["total"] = int(counts.get("total") or 0) + 1
        out["counts"] = counts
    return out


def ground_columns(
    intake: dict | None, header: list[str] | None
) -> tuple[dict | None, list[str]]:
    """RC-1 + RC-2: resolve EVERY column ref in ``intake.transforms`` against an EXPLICIT
    ``header`` (Excel-LETTER by position + fuzzy column-NAME by accent/case/abbreviation),
    returning ``(new_intake, issues)`` — the SINGLE shared grounding both the confirm/build
    path and the dry-run/readiness path call so they can never disagree on the column set.

    ``issues`` is non-empty ONLY when a ref is AMBIGUOUS (≥2 plausible headers) — a BLOCKING,
    fail-loud refusal the caller surfaces (never a silently-picked wrong column, RC-2). An
    empty/None header (no sample yet) or a non-dict / transform-less intake passes through
    UNCHANGED with no issues. Never mutates the input."""
    if not isinstance(intake, dict) or not header:
        return intake, []
    transforms = intake.get("transforms")
    if not isinstance(transforms, list) or not transforms:
        return intake, []
    from services.runtime.ai.intake_column_resolve import (
        resolve_column_refs_in_transforms,
    )

    # ``resolve_expr_names=True``: ALSO ground ``col["…"]`` NAME refs INSIDE a derive/
    # predicate expression, not just the structured param sites. The live extractor emits
    # them, spelling the column as the requirement's prose does (``col['Phát sinh có']``)
    # while the real header is upper-case (``'PHÁT SINH CÓ'``) — and ``referenced_columns``
    # READS those subscripts, so leaving them ungrounded made the resolver and this gate
    # disagree: a phantom COLUMN_NOT_IN_SAMPLE blocker (→ activate 422) on a chain whose
    # columns all exist. Ambiguity stays fail-loud; header-exact / upstream-produced names
    # are left verbatim (RC-2).
    grounded, issues = resolve_column_refs_in_transforms(
        transforms, header, resolve_expr_names=True,
    )
    if grounded == transforms and not issues:
        return intake, []  # nothing remapped — keep the same object
    return {**intake, "transforms": grounded}, issues


def ground_letter_columns(intake: dict | None, spec: dict | None) -> dict | None:
    """P0-C back-compat wrapper: ground ``intake.transforms`` (letters + fuzzy names) against
    the columns the user already SAMPLED on ``spec`` (``known_sample_columns``), returning the
    grounded intake (DROPPING any ambiguity issues — the issue-returning :func:`ground_columns`
    is what the confirm + dry-run paths use to fail-loud). Kept so existing callers keep
    working; new callers should prefer :func:`ground_columns` to receive the fail-loud issues."""
    grounded, _issues = ground_columns(intake, known_sample_columns(spec))
    return grounded


__all__ = [
    "apply_sheet_choice",
    "effective_slot_columns",
    "promote_sheet_columns",
    "known_sample_columns",
    "column_fidelity_issue",
    "sample_preflight_issue",
    "apply_column_gate",
    "ground_columns",
    "ground_letter_columns",
]
