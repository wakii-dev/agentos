"""Deterministic cause groups for unanswered KB questions (spec ``kb-learning-loop`` R-2).

Harness component 6 (Observability) feeding 3 (Validation): an admin sees "how many
questions fell in each failure class, per day" instead of one reason string per row,
and the nightly replay (R-3) can tell a fix that moved a class from one that did not.

**Rules are DATA.** :data:`RULES_PATH` (``kb_unanswered_groups.fixture.json``, tracked
next to this module like ``attribute_registry.fixture.json``) holds the group
vocabulary (code + Vietnamese label), the named thresholds and an ORDERED rule list —
first match wins, the last rule is the unconditional fallback. This module is only
the evaluator: :func:`features` reads a diagnosis (``kb_unanswered_diagnosis.build``
output) into a flat dict of ids/scores/enums, :func:`classify` walks the rules. No
model call, no I/O beyond reading the tracked file once, never any text of the
question or the passages (the diagnosis does not carry any).

A broken rules file FAILS LOUD at load (unknown group, unknown feature, unknown
operator, no fallback): a classifier that silently drops rules would mislabel the
whole backlog — rules §0 invariant 4.
"""
from __future__ import annotations

import functools
import json
import pathlib
from collections.abc import Mapping
from typing import Any

RULES_PATH = pathlib.Path(__file__).with_name("kb_unanswered_groups.fixture.json")

#: Condition operators a rule may use (a bare scalar/bool means equality).
_OPS = frozenset({"in", "not_in", "lt", "gte", "contains", "present"})

#: Every feature :func:`features` emits — a rule naming anything else fails the load.
FEATURES = (
    "reason", "tier", "verdict", "stop_stage", "stop_reason", "rerank",
    "has_conflict", "conflict_on_top_evidence", "placeholder_kinds", "unaccented",
    "rewritten", "best_vector", "faq_pinned", "faq_nearest_sim", "retrieval_count",
    "clarify_kind", "compose_outcome",
    # stage 3 (R-2): evidence coverage at admission (``diagnosis.coverage``, counts only)
    "cov_terms", "cov_topk_ratio", "cov_best_ratio", "cov_pool_ratio", "cov_documents",
    "cov_score_gap", "cov_top_table",
)


@functools.lru_cache(maxsize=1)
def rules() -> dict[str, Any]:
    """The parsed + validated rules file (cached; fail-loud on a malformed file)."""
    data = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    version = str(data.get("version") or "").strip()
    groups = [str(g["code"]) for g in data.get("groups") or ()]
    thresholds = {str(k): float(v) for k, v in (data.get("thresholds") or {}).items()}
    ordered = list(data.get("rules") or ())
    if not version or not groups or not ordered:
        raise ValueError(f"{RULES_PATH.name}: needs version, groups and rules")
    for i, rule in enumerate(ordered):
        if rule.get("group") not in groups:
            raise ValueError(f"{RULES_PATH.name} rule {i}: unknown group {rule.get('group')!r}")
        for feature, cond in (rule.get("when") or {}).items():
            if feature not in FEATURES:
                raise ValueError(f"{RULES_PATH.name} rule {i}: unknown feature {feature!r}")
            if isinstance(cond, Mapping):
                bad = set(cond) - _OPS
                if bad or len(cond) != 1:
                    raise ValueError(f"{RULES_PATH.name} rule {i}: bad condition {cond!r}")
                arg = next(iter(cond.values()))
                if isinstance(arg, str) and next(iter(cond)) in ("lt", "gte") \
                        and arg not in thresholds:
                    raise ValueError(f"{RULES_PATH.name} rule {i}: unknown threshold {arg!r}")
    if ordered[-1].get("when"):
        raise ValueError(f"{RULES_PATH.name}: the last rule must be the unconditional fallback")
    return {"version": version, "groups": data["groups"], "codes": tuple(groups),
            "thresholds": thresholds, "rules": ordered}


def version() -> str:
    return rules()["version"]


def group_codes() -> tuple[str, ...]:
    return rules()["codes"]


def group_vocabulary() -> list[dict[str, str]]:
    """``[{code, label}]`` in display order — the UI builds its filter from this."""
    return [{"code": str(g["code"]), "label": str(g.get("label_vi") or g["code"])}
            for g in rules()["groups"]]


def _get(d: Any, *path: str) -> Any:
    for key in path:
        d = d.get(key) if isinstance(d, Mapping) else None
    return d


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def features(diagnosis: Mapping[str, Any]) -> dict[str, Any]:
    """Flatten one diagnosis into the rule features (pure, total, never raises)."""
    d = diagnosis or {}
    hits = list(_get(d, "retrieval", "hits") or ())
    admitted = set(_get(d, "admission", "admitted_chunk_ids") or ())
    pool = [h for h in hits if h.get("chunk_id") in admitted] if admitted else hits
    vectors = [v for v in (_num(h.get("vector_score")) for h in pool) if v is not None]
    top_doc = pool[0].get("document_id") if pool else None
    conflict_docs = set(d.get("conflict_documents") or ())
    nearest = [_num(n.get("sim")) for n in (_get(d, "faq", "nearest") or ())]
    nearest = [n for n in nearest if n is not None]
    row = d.get("row") or {}
    cov = d.get("coverage") or {}
    return {
        "reason": row.get("reason") or _get(d, "stop", "reason"),
        "tier": row.get("stopped_at_tier"),
        "verdict": row.get("verdict"),
        "stop_stage": _get(d, "stop", "stage"),
        "stop_reason": _get(d, "stop", "reason"),
        "rerank": _get(d, "backends", "rerank_status") or _get(d, "backends", "rerank"),
        "has_conflict": bool(d.get("conflicts")),
        "conflict_on_top_evidence": top_doc is not None and top_doc in conflict_docs,
        "placeholder_kinds": list(_get(d, "redaction", "kinds") or ()),
        "unaccented": bool(_get(d, "query", "unaccented")),
        "rewritten": bool(_get(d, "query", "rewritten")),
        "best_vector": max(vectors) if vectors else None,
        "faq_pinned": bool(_get(d, "faq", "pinned_ids")),
        "faq_nearest_sim": max(nearest) if nearest else None,
        "retrieval_count": _get(d, "retrieval", "count"),
        "clarify_kind": _get(d, "clarify", "kind"),
        "compose_outcome": _get(d, "compose", "outcome"),
        # null on rows written before the coverage section existed ⇒ lt/gte never match
        "cov_terms": cov.get("terms"),
        "cov_topk_ratio": cov.get("topk_ratio"),
        "cov_best_ratio": cov.get("best_ratio"),
        "cov_pool_ratio": cov.get("pool_ratio"),
        "cov_documents": cov.get("documents"),
        "cov_score_gap": cov.get("score_gap"),
        "cov_top_table": cov.get("top_table"),
    }


def _holds(value: Any, cond: Any, thresholds: Mapping[str, float]) -> bool:
    if not isinstance(cond, Mapping):
        return value == cond
    op, arg = next(iter(cond.items()))
    if op in ("lt", "gte"):
        bound = thresholds[arg] if isinstance(arg, str) else float(arg)
        num = _num(value)
        if num is None:
            return False
        return num < bound if op == "lt" else num >= bound
    if op == "in":
        return value in arg
    if op == "not_in":
        return value not in arg
    if op == "contains":
        return isinstance(value, list | tuple) and arg in value
    return (value is not None) == bool(arg)  # present


def classify(diagnosis: Mapping[str, Any]) -> str:
    """The group code of ``diagnosis`` under the current rules (first match wins)."""
    spec = rules()
    feats = features(diagnosis)
    for rule in spec["rules"]:
        when = rule.get("when") or {}
        if all(_holds(feats.get(f), c, spec["thresholds"]) for f, c in when.items()):
            return str(rule["group"])
    return str(spec["rules"][-1]["group"])  # unreachable: the fallback always matches


__all__ = ["FEATURES", "RULES_PATH", "classify", "features", "group_codes",
           "group_vocabulary", "rules", "version"]
