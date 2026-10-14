"""Auto-propose the pre-join GROUP a non-unique join key requires (hướng 2).

``_intake_join_uniqueness`` detects that a join key REPEATS on one side — the condition that
makes an outer-join reconciliation fabricate discrepancies. This module composes the repair:
a ``group`` transform that collapses that side to ONE row per key (summing the amounts)
inserted immediately BEFORE the join, marked ``auto_proposed`` so the op-chain editor SHOWS
it and the user confirms/adjusts it (the same contract ``intake_schema.ensure_fan_in`` uses —
never a silent rewrite of the user's numbers).

THE HARD PART is not the group, it is INSERTING it. Intake refs are POSITIONAL: a transform
names an earlier step as ``T{i+1}`` where ``i`` indexes ``intake.transforms``, and
``intake.output[*].from_ref`` does too. Worse, a transform with NO explicit ref chains
IMPLICITLY from its immediate predecessor. So an insert at position ``p`` must:

  1. pin the implicit chain of the transform AT ``p`` (give it an explicit ``from_ref``
     naming its current predecessor) — otherwise it would silently start consuming the
     INSERTED step instead of what it consumed before;
  2. shift every ``T{n}`` with ``n >= p + 1`` up by one, in every ref field of every
     transform AND of every output;
  3. point the join's ref for the affected side at the inserted group.

Getting that wrong mis-wires the pipeline silently — the exact failure class this repair
exists to prevent — so each step is done explicitly here and pinned by tests.

Pure + deterministic: no I/O, no LLM.
"""
from __future__ import annotations

import re
from typing import Any

_REF_FIELDS = ("from_ref", "left_ref", "right_ref")
_T_REF = re.compile(r"^T(\d+)$")
#: ``mapped.mapped[*].element_ref`` is positional too (``transforms[i]``), so an insert must
#: shift it as well AND register the new step — a mapped entry is what makes the builder emit
#: an agent for a transform at all, so a missing one silently drops the repair from the graph.
_ELEMENT_REF = re.compile(r"^transforms\[(\d+)\]$")


def _shift_ref(value: Any, threshold: int) -> Any:
    """``T{n}`` with ``n >= threshold`` → ``T{n+1}``; anything else (a SOURCE name, a
    non-ref) is returned unchanged. Pure."""
    if not isinstance(value, str):
        return value
    m = _T_REF.match(value.strip())
    if not m:
        return value
    n = int(m.group(1))
    return f"T{n + 1}" if n >= threshold else value


def _shift_all_refs(intake: dict[str, Any], threshold: int) -> None:
    """Shift every positional ref in ``intake`` (transforms + output) at/after
    ``threshold``. Mutates in place."""
    for tr in intake.get("transforms") or []:
        if not isinstance(tr, dict):
            continue
        for field in _REF_FIELDS:
            if field in tr:
                tr[field] = _shift_ref(tr[field], threshold)
    for out in intake.get("output") or []:
        if isinstance(out, dict) and "from_ref" in out:
            out["from_ref"] = _shift_ref(out["from_ref"], threshold)


def _shift_mapped_refs(mapped: Any, threshold_idx: int) -> None:
    """Shift every ``transforms[i]`` element_ref with ``i >= threshold_idx`` up by one.
    The ``transforms[*]`` wildcard entry is positional-free and left alone. Mutates."""
    if not isinstance(mapped, dict):
        return
    for entry in mapped.get("mapped") or []:
        if not isinstance(entry, dict):
            continue
        m = _ELEMENT_REF.match(str(entry.get("element_ref") or "").strip())
        if not m:
            continue
        idx = int(m.group(1))
        if idx >= threshold_idx:
            entry["element_ref"] = f"transforms[{idx + 1}]"


def _register_mapped_group(mapped: Any, idx: int, key: str) -> None:
    """Register the inserted group as an ``aggregate`` transform so the builder emits it."""
    if not isinstance(mapped, dict):
        return
    entries = mapped.get("mapped")
    if not isinstance(entries, list):
        entries = []
        mapped["mapped"] = entries
    entries.append({
        "element_ref": f"transforms[{idx}]", "primitive_kind": "transform",
        "primitive": "aggregate", "confidence": 1.0, "unknown": False,
        "rationale": f"Gộp theo '{key}' trước khi nối (khóa nối bị trùng).",
    })


def _join_side_for_key(join: dict[str, Any], key: str) -> str | None:
    """Which side of ``join`` uses ``key`` — ``'left_ref'`` / ``'right_ref'`` — or ``None``.
    The key column name is what ties a uniqueness finding to a side, so no ref-chain
    resolution (and no guessing) is needed."""
    params = join.get("params") if isinstance(join.get("params"), dict) else {}
    for side, on in (("left_ref", "left_on"), ("right_ref", "right_on")):
        cols = params.get(on) or []
        if isinstance(cols, str):
            cols = [cols]
        if key in [c for c in cols if isinstance(c, str)]:
            return side
    return None


def _columns_used_after(transforms: list[Any], join_idx: int) -> list[str]:
    """Column names the transforms AFTER ``join_idx`` reference (order-stable). Pure."""
    from services.runtime.ai.intake_column_check import referenced_columns

    out: list[str] = []
    for tr in transforms[join_idx:]:
        if not isinstance(tr, dict):
            continue
        for col in sorted(referenced_columns(tr)):
            if col not in out:
                out.append(col)
    return out


def _group_step(key: str, source_ref: Any, sum_columns: list[str],
                keep_columns: list[str]) -> dict[str, Any]:
    """The proposed ``group`` transform: one row per ``key``, amounts SUMMED, the other
    carried columns taking their first value."""
    agg = {col: "sum" for col in sum_columns}
    agg.update({col: "first" for col in keep_columns if col not in agg})
    # ``aggregations`` (the op-shaped LIST) carries an explicit ``as`` = the ORIGINAL column
    # name, because the ``agg`` MAP shape derives it as ``f"{func}_{field}"``
    # (``_intake_agg_rules.normalize_aggregations``) — which would rename ``DebitAmount`` to
    # ``sum_DebitAmount``. A repair must not rename the user's columns: the report selects +
    # labels them by name, so the deliverable would suddenly carry a machine-looking header.
    # The MAP rides along too, because the FE GroupPicker reads ``agg`` to RENDER this
    # auto-proposed step for confirmation; the list wins at build time (it is checked first).
    aggregations = [
        {"field": col, "func": "sum" if col in sum_columns else "first", "as": col}
        for col in [*sum_columns, *(c for c in keep_columns if c not in sum_columns)]
    ]
    return {
        "op": "group",
        "params": {"by": [key], "agg": agg, "aggregations": aggregations},
        "from_ref": source_ref,
        "auto_proposed": True,
        "description": (
            f"Gộp theo '{key}' trước khi đối soát (đề xuất tự động — khóa này bị trùng, "
            f"nếu nối trực tiếp thì mỗi dòng một bên sẽ bị so với từng dòng bên kia và "
            f"các bút toán thực ra KHỚP vẫn bị báo lệch). Số tiền được CỘNG TỔNG: "
            f"{', '.join(sum_columns) or '—'}."
        ),
    }


def propose_pre_join_group(
    intake: dict[str, Any], finding: dict[str, Any], mapped: Any = None,
) -> bool:
    """Insert the ``group`` one uniqueness ``finding`` calls for. Mutates ``intake``;
    returns ``True`` iff a step was inserted.

    No-ops (returns ``False``) when there is no ``join`` using the finding's key, or when an
    ``auto_proposed`` group for that key already sits before the join (idempotent — a second
    dry-run must not stack duplicates)."""
    if not isinstance(intake, dict) or not isinstance(finding, dict):
        return False
    key = finding.get("key")
    if not isinstance(key, str) or not key:
        return False
    transforms = intake.get("transforms")
    if not isinstance(transforms, list):
        return False

    join_idx = side = None
    for i, tr in enumerate(transforms):
        if not isinstance(tr, dict) or str(tr.get("op", "")).lower() != "join":
            continue
        found = _join_side_for_key(tr, key)
        if found:
            join_idx, side = i, found
            break
    if join_idx is None:
        return False

    # Idempotent: an auto-proposed group on this key already in the chain ⇒ nothing to do.
    for tr in transforms:
        if (isinstance(tr, dict) and tr.get("auto_proposed")
                and str(tr.get("op", "")).lower() == "group"
                and key in ((tr.get("params") or {}).get("by") or [])):
            return False

    join = transforms[join_idx]
    source_ref = join.get(side)
    if source_ref is None:
        return False  # an implicit-ref join is out of scope — nothing unambiguous to regroup

    # Carry ONLY what the chain still uses after the join — grouping a 42-column export on
    # every column would be wasteful and would invent aggregations nobody asked for.
    # …and only what THIS side actually has: the other source's columns and the chain's
    # own derived columns are not ours to aggregate (aggregating an absent column is a
    # run-time error, and it is how a "helpful" repair breaks the pipeline it repairs).
    own = {c for c in (finding.get("columns") or []) if isinstance(c, str)}
    used = [c for c in _columns_used_after(transforms, join_idx) if c in own]
    numeric = {c for c in (finding.get("numeric_columns") or []) if isinstance(c, str)}
    sum_columns = [c for c in used if c in numeric and c != key]
    keep_columns = [c for c in used if c not in numeric and c != key]

    # (1) Pin the implicit chain of the transform we are displacing, so it keeps consuming
    #     what it consumed before instead of silently picking up the inserted group.
    displaced = transforms[join_idx]
    if not any(f in displaced for f in _REF_FIELDS) and join_idx > 0:
        displaced["from_ref"] = f"T{join_idx}"

    # (2) Shift every ref pointing at/after the insertion point — the 1-based ``T`` refs in
    #     transforms/output, and the 0-based ``transforms[i]`` refs in ``mapped``.
    _shift_all_refs(intake, join_idx + 1)
    _shift_mapped_refs(mapped, join_idx)

    # (3) Insert the group and point the join's side at it (its 1-based number IS join_idx+1
    #     because it now OCCUPIES the old join position).
    transforms.insert(join_idx, _group_step(key, source_ref, sum_columns, keep_columns))
    transforms[join_idx + 1][side] = f"T{join_idx + 1}"
    _register_mapped_group(mapped, join_idx, key)
    return True


def propose_pre_join_groups(
    intake: dict[str, Any], findings: list[dict[str, Any]], mapped: Any = None,
) -> int:
    """Apply :func:`propose_pre_join_group` per finding; returns how many were inserted."""
    return sum(1 for f in findings or [] if propose_pre_join_group(intake, f, mapped))


__all__ = ["propose_pre_join_group", "propose_pre_join_groups"]
