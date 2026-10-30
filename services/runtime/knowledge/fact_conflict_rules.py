"""What counts as a REAL fact-value conflict (spec kb-role-clarify-conflict-precision R-5).

ONE definition, used by both callers so they can never disagree:

* the live publish gate — :func:`faq_publish._gate_one_fact` (condition 4 for facts);
* the dry-run backlog re-scan — :func:`fact_normalize.rescan_conflicts`.

Two published facts for the same attribute in an overlapping scope are a conflict only when
BOTH hold (pure, deterministic — no LLM):

(a) **their values still differ after normalisation** (:func:`normalise_value`): casefold,
    diacritics stripped (``đ`` → ``d``, via the shared :func:`kb_scope.fold`), whitespace
    collapsed, and number forms canonicalised so ``1.000.000`` = ``1,000,000`` = ``1000000``
    while a decimal is never merged with an integer (``1.5`` ≠ ``15``). Before this, a pure
    spelling difference ("Xuyentts" vs "XuyenTTS") retracted the old fact AND rejected the new.
(b) **their documents are one version lineage** (:func:`comparable`): the same document, or
    the same ``doc_code`` lineage (equal code, or one ``supersedes_id`` the other). Facts of
    different documents never contradict each other — the attribute name is LLM-chosen, so
    a shared name across documents is a coincidence, not a disagreement (48 of the CI flags
    were ``doi_tuong_ap_dung`` across unrelated docs). Rev 3: a shared ``category_id`` is NOT
    a lineage — the kind E2E opened 6 false conflicts between per-role documents of one
    category (each role's bonus is a different, correct value).

A document whose lineage cannot be loaded is treated as comparable: the gate then files the
conflict for a human (degrade-to-resolvable) rather than silently publishing both values.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from services.runtime.ai.kb_scope import fold

#: A run of digits possibly grouped/split by ``.`` or ``,`` ("1.000.000", "1,5", "12").
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_SEP = re.compile(r"[.,]")
#: Sentence punctuation closing a value ("Chi cùng lương tháng." vs "… tháng") — never a
#: difference in meaning; a number's own separators are inside the token, not trailing.
_TRAILING_PUNCT = re.compile(r"[\s.,;:!?…]+$")


def _decimal(int_part: str, frac: str) -> str:
    frac = frac.rstrip("0")
    return f"{int_part}.{frac}" if frac else int_part


def _grouped(groups: Sequence[str]) -> bool:
    """``groups`` read as thousands grouping: lead group 1–3 digits, every other exactly 3."""
    return 1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])


def _canon_number(token: str) -> str:
    """Canonical form of one number token; an ambiguous shape is returned unchanged.

    Vietnamese convention: ``.`` groups thousands, ``,`` marks decimals — but source sheets
    also use the English form, so the rule is shape-based, not locale-based:

    * one separator kind, 3-digit groups (``1.000``, ``1,000,000``) ⇒ thousands ⇒ digits only;
    * one separator, otherwise (``1.5``, ``1,5``, ``1.50``) ⇒ decimal ⇒ ``1.5``;
    * two kinds, last one decimal, earlier ones thousands (``1.000,5``, ``1,000.5``);
    * anything else (``12.10.2026`` dates, ``1.2.3`` article numbers) ⇒ untouched.
    """
    seps = _SEP.findall(token)
    if not seps:
        return token
    groups = _SEP.split(token)
    if len(set(seps)) == 1:
        if _grouped(groups):
            return "".join(groups)
        return _decimal(groups[0], groups[1]) if len(seps) == 1 else token
    last = seps[-1]
    if all(s != last for s in seps[:-1]) and len(set(seps[:-1])) == 1 and _grouped(groups[:-1]):
        return _decimal("".join(groups[:-1]), groups[-1])
    return token


def normalise_value(value: Any) -> str:
    """Comparison form of a fact value (R-5a). Never written back — display keeps the source."""
    folded = _TRAILING_PUNCT.sub("", fold(str(value or "")))
    return _NUMBER.sub(lambda m: _canon_number(m.group(0)), folded)


@dataclass(frozen=True)
class DocLineage:
    """The document attributes that decide comparability (R-5b). ``category_id`` is loaded
    for reporting only — it does not make two documents one lineage (Rev 3)."""

    document_id: int
    doc_code: str = ""
    category_id: int | None = None
    supersedes_id: int | None = None


def comparable(a: DocLineage | None, b: DocLineage | None) -> bool:
    """True when facts of ``a`` and ``b`` may contradict each other (R-5b).

    Unknown lineage (``None``) ⇒ comparable: the caller files a conflict for a human
    instead of guessing the two documents are unrelated."""
    if a is None or b is None:
        return True
    if a.document_id == b.document_id:
        return True
    if a.doc_code and a.doc_code == b.doc_code:
        return True
    return a.supersedes_id == b.document_id or b.supersedes_id == a.document_id


def is_value_conflict(new_value: Any, rival_value: Any, *, new_doc: DocLineage | None,
                      rival_doc: DocLineage | None) -> bool:
    """The ONE predicate: comparable documents AND values that differ after normalisation."""
    return (comparable(new_doc, rival_doc)
            and normalise_value(new_value) != normalise_value(rival_value))


def load_lineage(conn: Any, tenant_id: str,
                 document_ids: Iterable[Any]) -> dict[int, DocLineage]:
    """``{document_id: DocLineage}`` for the tenant's documents among ``document_ids``.

    Single tenant (ADR-0067 R-4): the gate and the re-scan only ever compare a tenant's
    own facts; a foreign id simply comes back absent."""
    ids = sorted({int(d) for d in document_ids if d is not None})
    if not ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.id, d.doc_code, d.category_id, d.supersedes_id FROM kb_document d "
            "JOIN kb_collection c ON c.id = d.collection_id "
            "WHERE c.tenant_id = %s AND d.id = ANY(%s::bigint[])",
            (tenant_id, ids))
        rows = [dict(r) for r in cur.fetchall()]
    return {
        int(r["id"]): DocLineage(
            document_id=int(r["id"]), doc_code=fold(str(r.get("doc_code") or "")),
            category_id=int(r["category_id"]) if r.get("category_id") is not None else None,
            supersedes_id=int(r["supersedes_id"]) if r.get("supersedes_id") is not None
            else None)
        for r in rows
    }


def conflicting_rivals(conn: Any, tenant_id: str, document_id: int, value: Any,
                       rivals: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The subset of ``rivals`` (``fact_store.published_fact_rivals`` rows, which carry the
    source ``document_id``) that genuinely conflict with ``value`` from ``document_id``."""
    if not rivals:
        return []
    lineage = load_lineage(conn, tenant_id,
                           [document_id, *(r.get("document_id") for r in rivals)])
    new_doc = lineage.get(int(document_id))
    return [
        r for r in rivals
        if is_value_conflict(
            value, r.get("value"), new_doc=new_doc,
            rival_doc=(lineage.get(int(r["document_id"]))
                       if r.get("document_id") is not None else None))
    ]


__all__ = [
    "DocLineage", "comparable", "conflicting_rivals", "is_value_conflict", "load_lineage",
    "normalise_value",
]
