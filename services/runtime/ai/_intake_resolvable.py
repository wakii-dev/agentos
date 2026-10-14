"""Resolvable-input model for the degrade-to-editable-draft intake build.

Spec: ``docs/specs/intake-resolvable-inputs.html`` (R-1 build degrades / never dead-ends,
R-2 resolvable-input model is generic + typed).

When an intake extraction is IMPERFECT but the gap is RESOLVABLE — an ambiguous SOURCE for
a first/branch single-input transform (no ``from_ref`` but >1 confirmed source), or an
incomplete-but-buildable OP PARAM (a ``merge`` mode=union whose ``union_columns`` resolved
EMPTY) — the deterministic builder emits a DRAFT node + a typed ``unresolved`` entry INSTEAD
of hard-refusing the whole build. A genuinely-unbuildable op (no engine op, or a multi-source
chain with NO buildable fan-in) still map-or-refuses (fail-loud) — that is a capability gap,
not a resolvable input.

This module is the SINGLE, GENERIC model for those entries — no per-usecase / ``if usecase``
logic (architecture-conformance §2). One mechanism serves from_ref, union, and any future
incomplete param.

CONTRACT (frozen — Stage-2 FE depends on this exact FLAT shape, keep verbatim)::

    {"step_id": "T{n}",          # 1-based, == f"T{transform_index+1}"
     "transform_index": int,     # 0-based index into intake['transforms']
     "kind": "source_choice" | "op_param",
     "label": str,               # Vietnamese, user-facing
     "field": str,               # source_choice → "from_ref"; op_param → "union_columns"
     "options": list[str]}       # source_choice → source display-names (intake order);
                                 # op_param → [] (the FE sources columns from samples)

Pure + deterministic, no I/O. ``unresolved`` entries are emitted in intake order; ``options``
preserve intake SOURCE order (no dict/set ordering) so the build stays byte-reproducible.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

# ── Stable vocabulary (Stage-2 FE keys on these literals) ─────────────────────────
KIND_SOURCE_CHOICE = "source_choice"
KIND_OP_PARAM = "op_param"
#: A 2-input op (join/reconcile/merge-join) that could not resolve BOTH of its inputs
#: (no left_ref/right_ref, no input_ref list of ≥2 known producers) while ≥2 producers
#: exist → the user must name the two branches it combines. Distinct from ``source_choice``
#: (a SINGLE-input step's one source) — this needs TWO picks. (spec intake-branch-wiring-trial-gate R-2)
KIND_JOIN_INPUTS = "join_inputs"

#: A workbook SOURCE whose sheet is not bound: several sheets and none named, or the named
#: sheet is missing / ambiguous (spec excel-multi-sheet-selection R-2/R-3). Distinct from the
#: transform-scoped kinds above — it is SOURCE-scoped (``source_index``, ``step_id`` "S{n}",
#: ``transform_index`` -1) and the user may pick several sheets (``multi``).
KIND_SHEET_CHOICE = "sheet_choice"

FIELD_FROM_REF = "from_ref"
FIELD_UNION_COLUMNS = "union_columns"
FIELD_SHEETS = "sheets"
#: The 2-input op names its inputs via ``left_ref``/``right_ref`` (top-level intake refs the
#: builder resolves the SAME way ``normalize_transform_refs`` does).
FIELD_JOIN_REFS = "join_refs"


@dataclass(frozen=True)
class Unresolved:
    """One RESOLVABLE gap the user must fill before a degraded draft can activate (R-5).

    Immutable value object; serialize with :meth:`to_dict` — that flat dict is the shape
    persisted (``intake_spec.unresolved``) and sent to the FE verbatim. ``step_id`` is
    DERIVED from ``transform_index`` so the two can never disagree."""

    transform_index: int
    kind: str
    label: str
    field: str
    options: tuple[str, ...] = ()

    @property
    def step_id(self) -> str:
        # 1-based intake step id, == f"T{transform_index+1}" (the FE + op-chain editor key).
        return f"T{self.transform_index + 1}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "transform_index": int(self.transform_index),
            "kind": self.kind,
            "label": self.label,
            "field": self.field,
            "options": list(self.options),
        }


def source_choice_unresolved(
    transform_index: int, verb: str, options: Iterable[str]
) -> dict[str, Any]:
    """A ``source_choice`` unresolved (R-1): a first/branch single-input transform that is
    AMBIGUOUS about which confirmed source it reads (no ``from_ref``, >capacity sources).
    The builder wires a DRAFT node to the FIRST source as a placeholder; this entry asks the
    user which source it should actually read. ``options`` are the confirmed producer source
    DISPLAY-names in intake SOURCE order (deterministic). Generic — no use-case logic."""
    label = (
        f"Bước '{verb}' đọc dữ liệu từ nguồn nào? "
        f"Hãy chọn nguồn đầu vào cho bước này."
    )
    return Unresolved(
        transform_index=transform_index,
        kind=KIND_SOURCE_CHOICE,
        label=label,
        field=FIELD_FROM_REF,
        options=tuple(options),
    ).to_dict()


def op_param_union_columns_unresolved(
    transform_index: int, verb: str
) -> dict[str, Any]:
    """An ``op_param`` unresolved (R-1 / T-2): an incomplete-but-buildable union whose
    ``union_columns`` resolved EMPTY (a bare ``{"mode":"union"}`` from the extractor). The
    builder KEEPS a DRAFT union node (mode stays 'union'; the engine can execute it once the
    columns are filled); this entry asks the user to pick the key column from each source.
    ``options`` is ``[]`` — the FE sources the column candidates from the uploaded samples."""
    label = (
        f"Bước '{verb}' (hợp nhất/union) chưa có cột khóa — "
        f"hãy chọn cột khóa từ mỗi nguồn để hợp nhất."
    )
    return Unresolved(
        transform_index=transform_index,
        kind=KIND_OP_PARAM,
        label=label,
        field=FIELD_UNION_COLUMNS,
        options=(),
    ).to_dict()


def join_inputs_unresolved(
    transform_index: int, verb: str, options: Iterable[str]
) -> dict[str, Any]:
    """A ``join_inputs`` unresolved (spec intake-branch-wiring-trial-gate R-2): a 2-input op
    (join / reconcile / merge mode=join) whose ``left_ref``/``right_ref`` (or ``input_ref``
    list) did NOT resolve to two known producers while ≥2 producer outputs exist. The builder
    wires a DRAFT to two placeholder producers; this entry asks the user to NAME the two
    branches it combines. ``options`` are the candidate producer DISPLAY-names / step-ids in
    deterministic order (source order, then prior steps). Generic — no use-case logic.

    Distinct from ``source_choice`` (a single-input step picks ONE source): a 2-input op needs
    TWO picks, so the FE renders two selectors. Without this entry a join missing its refs
    silently linear-wired to ONE input (dropping its second table) — the B2 defect."""
    label = (
        f"Bước '{verb}' (ghép/đối soát 2 bảng) chưa rõ nối hai nhánh nào — "
        f"hãy chọn hai nguồn/bước đầu vào cho bước này."
    )
    return Unresolved(
        transform_index=transform_index,
        kind=KIND_JOIN_INPUTS,
        label=label,
        field=FIELD_JOIN_REFS,
        options=tuple(options),
    ).to_dict()


_SHEET_CHOICE_LABELS = {
    "multi": "Tệp của nguồn '{source}' có nhiều sheet — hãy chọn (các) sheet cần dùng.",
    "not_found": "Không tìm thấy sheet '{requested}' trong tệp của nguồn '{source}' — hãy chọn lại.",
    "ambiguous": "Tên sheet '{requested}' khớp nhiều sheet trong tệp của nguồn '{source}' — hãy chọn đúng sheet.",
}


def sheet_choice_unresolved(
    source_index: int, source_name: str, options: Iterable[str], *,
    reason: str = "multi", requested: str = "",
) -> dict[str, Any]:
    """A ``sheet_choice`` unresolved (spec excel-multi-sheet-selection R-2/R-3): the workbook
    of ``sources[source_index]`` has several sheets and none is bound — never default to the
    first sheet. ``options`` are the VISIBLE sheet names in workbook order; the FE writes the
    pick(s) to ``sources[source_index].sheets``. ``pattern_suggestions`` maps a sheet whose name
    carries a period number to its proposed pattern (``*`` = one digit run) that the user may
    confirm (OQ-2). Additive to the frozen flat contract — existing keys keep their meaning."""
    from services.runtime.excel_sheets import suggest_sheet_pattern

    opts = tuple(str(option) for option in options)
    template = _SHEET_CHOICE_LABELS.get(reason, _SHEET_CHOICE_LABELS["multi"])
    return {
        "step_id": f"S{int(source_index) + 1}",
        "transform_index": -1,
        "source_index": int(source_index),
        "kind": KIND_SHEET_CHOICE,
        "label": template.format(source=source_name, requested=requested),
        "field": FIELD_SHEETS,
        "options": list(opts),
        "multi": True,
        "reason": reason,
        "pattern_suggestions": {
            option: pattern for option in opts if (pattern := suggest_sheet_pattern(option))
        },
    }


def incomplete_union_unresolved(
    spec: dict[str, Any] | None, transform_index: int, verb: str
) -> dict[str, Any] | None:
    """Return an ``op_param`` unresolved IFF the just-built ``spec`` is a DRAFT union whose
    ``union_columns`` is EMPTY, else ``None`` (T-2 — detected additively in the build path,
    by inspecting the BUILT op; does not touch ``_intake_build_transforms``' param passing).

    A ``merge`` op with ``mode == 'union'`` and empty/absent ``union_columns`` is buildable
    (the schema requires the key present, not non-empty; merge.py can run it once filled) but
    incomplete — it needs the key columns. Generic: any union with empty columns, no use-case
    marker. Pure; never raises."""
    if not isinstance(spec, dict):
        return None
    operations = spec.get("operations")
    if not isinstance(operations, list) or not operations:
        return None
    op = operations[0]
    if not isinstance(op, dict) or op.get("kind") != "merge":
        return None
    params = op.get("params") if isinstance(op.get("params"), dict) else {}
    if params.get("mode") != "union":
        return None
    if params.get("union_columns"):  # a non-empty key list → complete, nothing to resolve
        return None
    return op_param_union_columns_unresolved(transform_index, verb)


__all__ = [
    "Unresolved",
    "KIND_SOURCE_CHOICE",
    "KIND_OP_PARAM",
    "KIND_JOIN_INPUTS",
    "KIND_SHEET_CHOICE",
    "FIELD_FROM_REF",
    "FIELD_UNION_COLUMNS",
    "FIELD_JOIN_REFS",
    "FIELD_SHEETS",
    "sheet_choice_unresolved",
    "source_choice_unresolved",
    "op_param_union_columns_unresolved",
    "join_inputs_unresolved",
    "incomplete_union_unresolved",
]
