"""Column-grounded business-rule attribution for a built op.

Bridges the two FIXED op vocabularies: a built op's run-time primitive ``kind``
(``derive_column``/``aggregate``/``transform``/``merge``…) vs the analyzer sketch
``kind`` (``transform``/``detect``/``extract``…). An op's ``kind`` alone cannot carry its
rule attribution across that gap, so we match the columns the op ACTUALLY acts on — the
ones it PRODUCES (derive/rename), FILTERS ON (row-drop) or KEYS ON (reconcile/merge) —
against the analyzer sketch that creates/removes/combines them, restricted to a
SEMANTICALLY-COMPATIBLE sketch kind. This is a system-taxonomy bridge, NOT per-use-case
logic. Fail-loud bias: a rule is attributed only when some op genuinely acts on the
column the rule's sketch names (a column no op touches stays uncovered).

Kept in its own module so ``work_chain`` stays within the file-size budget; the two text
helpers are imported lazily (as callers already do with ``work_chain``) to avoid an
import cycle.
"""
from __future__ import annotations

from typing import Any

#: run-time-primitive produce ops attribute from column-CREATION sketches
_PRODUCE_SKETCH_KINDS: frozenset[str] = frozenset({"transform", "extract"})
#: row-drop/detect ops attribute from REMOVAL sketches
_REMOVAL_SKETCH_KINDS: frozenset[str] = frozenset({"detect"})
#: reconcile/merge ops attribute from COMBINE sketches
_COMBINE_SKETCH_KINDS: frozenset[str] = frozenset({"reconcile", "merge"})


def _semantic_probes(op: dict[str, Any], norm) -> list[tuple[set[str], frozenset[str]]]:
    """The ``(column tokens, compatible sketch kinds)`` probes a built op contributes.

    ``norm`` is the shared semantic normaliser. Tokens < 3 chars are dropped to avoid
    noise matches."""
    kind = str(op.get("kind") or "").strip().lower()
    params = op.get("params") if isinstance(op.get("params"), dict) else {}
    probes: list[tuple[set[str], frozenset[str]]] = []

    def _clean(tokens: set[str]) -> set[str]:
        return {t for t in (tok.strip() for tok in tokens) if len(t) >= 3}

    if kind in {"derive_column", "transform"}:
        produced = {norm(d.get("as")) for d in params.get("derivations") or []
                    if isinstance(d, dict) and d.get("as")}
        produced |= {norm(r.get("as")) for r in params.get("rules") or []
                     if isinstance(r, dict) and r.get("as")}
        produced = _clean(produced)
        if produced:
            probes.append((produced, _PRODUCE_SKETCH_KINDS))
        removal: set[str] = set()
        for rule in params.get("rules") or []:
            # Any CONDITIONED row-filter rule (drop_rows OR keep_rows) is a row-selection on
            # its columns → implements a detect/removal rule ("loại bỏ record where <col> …").
            # Keep-vs-drop is the same selection semantics (keep ≠0 == drop ==0), so gate on
            # the presence of conditions, not the drop/keep verb.
            if isinstance(rule, dict) and rule.get("conditions"):
                for cond in rule["conditions"]:
                    if isinstance(cond, dict) and cond.get("column"):
                        removal.add(norm(str(cond["column"])))
        for cond in params.get("conditions") or []:
            if isinstance(cond, dict) and cond.get("column"):
                removal.add(norm(str(cond["column"])))
        removal = _clean(removal)
        if removal:
            probes.append((removal, _REMOVAL_SKETCH_KINDS))
    elif kind == "detect":
        removal = _clean({norm(str(c.get("column"))) for c in params.get("conditions") or []
                          if isinstance(c, dict) and c.get("column")})
        if removal:
            probes.append((removal, _REMOVAL_SKETCH_KINDS))
    elif kind in {"reconcile", "merge"}:
        keys = _clean({norm(k) for k in params.get("key") or []})
        if keys:
            probes.append((keys, _COMBINE_SKETCH_KINDS))
    return probes


def semantic_source_br(op: dict[str, Any], analysis: dict[str, Any]) -> list[str]:
    """Column-grounded BR attribution bridging the primitive↔sketch vocabulary gap."""
    from .work_chain import _as_str, _norm_semantic

    probes = _semantic_probes(op, _norm_semantic)
    if not probes:
        return []
    matched: set[str] = set()
    for detailed in analysis.get("detailed_operations") or []:
        if not isinstance(detailed, dict):
            continue
        brs = [str(v) for v in detailed.get("source_br") or [] if v]
        if not brs:
            continue
        dkind = _as_str(detailed.get("kind")).strip().lower()
        produced = {_norm_semantic(c) for c in detailed.get("produces") or [] if c}
        text = _norm_semantic(detailed.get("description"))
        if not produced and not text:
            continue
        for tokens, kinds in probes:
            if dkind not in kinds:
                continue
            # TD-0228: structured ``produces`` = EXACT column names; the prose substring
            # test ("so" inside "so sanh") is only the fallback when it is absent.
            hit = bool(tokens & produced) if produced else any(tok in text for tok in tokens)
            if hit:
                matched.update(brs)
                break
    return sorted(matched)


__all__ = ["semantic_source_br"]
