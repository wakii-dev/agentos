"""Entity + relation data layer (spec ``kb-entity-layer`` R-1/R-2, T-1/T-2).

Two responsibilities, both over the ``kb_entity`` / ``kb_relation`` tables created by
the ``kb_entity_layer`` migration:

* **entity resolution** — resolve a name to an entity by its FOLDED canonical or any
  FOLDED alias, reusing the ONE fold authority
  :func:`services.runtime.ai.kb_scope.fold`. A name that matches **more than one**
  entity (an alias shared by two different entities — "2 chức danh cùng tên khác đơn
  vị", OQ-3) is **ambiguous**: :func:`ensure_entity` then flags every candidate
  ``needs_review`` and refuses — it NEVER merges or silently elects one (B
  2026-10-11: "trùng ⇒ người xử, không tự gộp"). The ``UNIQUE(tenant, type,
  name_folded)`` index makes a duplicate canonical impossible at the DB level;
  ambiguity therefore only ever comes from shared aliases.
* **relation admission** — :func:`admit_relation` is the span gate for a
  ``kb_relation``: it reuses the FAQ gate's verbatim-span check
  (:func:`services.runtime.knowledge.faq_gate.verify_spans`, which wraps
  ``grounding.verify_span``), so a relation whose ``evidence_span`` is not present
  word-for-word in the source section is REFUSED (not inserted) — the same
  deterministic, fail-loud discipline that governs FAQ/fact publication. A literal
  object must additionally appear inside that evidence span (R-2: "object trích được
  nguyên văn từ đoạn nguồn").

Folding is written by THIS module (``name`` is a DB generated column; ``aliases_folded``
is set here on every write) so the folded forms the DB UNIQUE and the alias lookup
read never disagree with the Python resolver.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Sequence

from services.runtime.ai.kb_scope import fold

logger = logging.getLogger(__name__)

#: Entities in these statuses are "live" for resolution. ``rejected`` / ``retracted``
#: / ``archived`` are excluded; ``needs_review`` IS included so a prior clash keeps
#: surfacing as ambiguous until a human resolves it (never silently reused).
_RESOLVABLE_STATUSES = ("candidate", "published", "needs_review")

STATUS_RESOLVED = "resolved"
STATUS_NONE = "none"
STATUS_AMBIGUOUS = "ambiguous"

_WS = re.compile(r"\s+")

_ENTITY_COLS = ("id, tenant_id, type, canonical_name, name_folded, aliases, "
                "aliases_folded, status, created_at, updated_at")


class EntityClash(ValueError):
    """A name resolved to >1 entity (shared alias). The candidates have been flagged
    ``needs_review``; the caller must NOT merge them."""

    def __init__(self, name: str, candidate_ids: Sequence[int]) -> None:
        self.name = name
        self.candidate_ids = list(candidate_ids)
        super().__init__(
            f"thực thể {name!r} khớp nhiều hơn một bản ghi {self.candidate_ids} "
            f"— đã gắn cờ needs_review, cần người xử (không tự gộp)")


@dataclass(frozen=True)
class EntityResolution:
    """Outcome of :func:`resolve_entity`."""

    status: str
    entity: dict[str, Any] | None = None
    candidates: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class RelationAdmission:
    """Outcome of :func:`admit_relation`. ``admitted`` relations carry a
    ``relation_id``; refused ones carry a bounded ``reason`` (never free text in a
    metric) + a human-readable ``detail``."""

    admitted: bool
    relation_id: int | None = None
    reason: str = "ok"
    detail: str = ""


def _norm(text: str) -> str:
    return _WS.sub(" ", str(text or "").strip())


def _fold_aliases(aliases: Sequence[str]) -> list[str]:
    """Folded, de-duplicated, order-preserving alias terms."""
    out: list[str] = []
    for raw in aliases or ():
        folded = fold(raw)
        if folded and folded not in out:
            out.append(folded)
    return out


def get_entity(conn: Any, tenant_id: str, entity_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_ENTITY_COLS} FROM kb_entity WHERE id = %s AND tenant_id = %s",
            (int(entity_id), tenant_id))
        row = cur.fetchone()
    return dict(row) if row else None


def resolve_entity(conn: Any, tenant_id: str, *, type: str, name: str) -> EntityResolution:
    """Resolve ``name`` to an entity of ``type`` by folded canonical or folded alias.

    One match ⇒ ``resolved``; none ⇒ ``none``; more than one (a shared alias) ⇒
    ``ambiguous`` with every candidate — deliberately NOT electing one (that would be
    a guess, ADR-0054 discipline).
    """
    folded = fold(name)
    if not folded:
        return EntityResolution(STATUS_NONE)
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_ENTITY_COLS} FROM kb_entity "
            "WHERE tenant_id = %(tenant)s AND type = %(type)s "
            f"  AND status IN ({', '.join(repr(s) for s in _RESOLVABLE_STATUSES)}) "
            "  AND (name_folded = %(f)s OR %(f)s = ANY(aliases_folded)) "
            "ORDER BY id",
            {"tenant": tenant_id, "type": type, "f": folded})
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return EntityResolution(STATUS_NONE)
    if len(rows) == 1:
        return EntityResolution(STATUS_RESOLVED, entity=rows[0])
    return EntityResolution(STATUS_AMBIGUOUS, candidates=tuple(rows))


def flag_needs_review(conn: Any, tenant_id: str, entity_ids: Sequence[int]) -> int:
    """Mark entities ``needs_review`` (an unresolved clash). Caller commits."""
    ids = [int(e) for e in entity_ids]
    if not ids:
        return 0
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_entity SET status = 'needs_review', updated_at = NOW() "
            "WHERE tenant_id = %s AND id = ANY(%s::bigint[]) AND status <> 'needs_review'",
            (tenant_id, ids))
        return cur.rowcount


def add_aliases(conn: Any, tenant_id: str, entity_id: int, aliases: Sequence[str]) -> dict[str, Any] | None:
    """Add aliases to an entity ADDITIVELY (union, no canonical change). Caller commits."""
    new_raw = [str(a).strip() for a in aliases or () if str(a).strip()]
    if not new_raw:
        return get_entity(conn, tenant_id, entity_id)
    row = get_entity(conn, tenant_id, entity_id)
    if row is None:
        return None
    merged_raw = list(row.get("aliases") or [])
    for a in new_raw:
        if a not in merged_raw:
            merged_raw.append(a)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_entity SET aliases = %s, aliases_folded = %s, updated_at = NOW() "
            "WHERE id = %s AND tenant_id = %s",
            (merged_raw, _fold_aliases(merged_raw), int(entity_id), tenant_id))
    return get_entity(conn, tenant_id, entity_id)


def ensure_entity(conn: Any, tenant_id: str, *, type: str, canonical_name: str,
                  aliases: Sequence[str] = (), status: str = "published") -> dict[str, Any]:
    """Resolve or create an entity. Caller commits.

    * resolves to one existing entity ⇒ reuse it (merge new aliases additively);
    * ambiguous (shared alias) ⇒ flag every candidate ``needs_review`` and raise
      :class:`EntityClash` — NEVER merge;
    * no match ⇒ insert. A race / rejected-row collision on the folded-canonical
      UNIQUE is caught and re-resolved rather than silently swallowed.
    """
    name = str(canonical_name or "").strip()
    if not name:
        raise ValueError("ensure_entity requires a non-empty canonical_name")
    res = resolve_entity(conn, tenant_id, type=type, name=name)
    if res.status == STATUS_RESOLVED and res.entity is not None:
        if aliases:
            return add_aliases(conn, tenant_id, int(res.entity["id"]), aliases) or res.entity
        return res.entity
    if res.status == STATUS_AMBIGUOUS:
        ids = [int(c["id"]) for c in res.candidates]
        flag_needs_review(conn, tenant_id, ids)
        raise EntityClash(name, ids)

    import psycopg

    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_entity (tenant_id, type, canonical_name, aliases, "
                "    aliases_folded, status) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (tenant_id, type, name, list(aliases), _fold_aliases(aliases), status))
            entity_id = int(cur.fetchone()["id"])
        return get_entity(conn, tenant_id, entity_id)  # type: ignore[return-value]
    except psycopg.errors.UniqueViolation:
        # A row with the same folded canonical exists but was NOT resolvable (e.g.
        # rejected/archived, or a concurrent insert). Fail-safe: re-resolve across
        # all statuses, flag it needs_review, and refuse to merge.
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {_ENTITY_COLS} FROM kb_entity WHERE tenant_id = %s AND type = %s "
                "AND name_folded = %s ORDER BY id",
                (tenant_id, type, fold(name)))
            rows = [dict(r) for r in cur.fetchall()]
        ids = [int(r["id"]) for r in rows]
        flag_needs_review(conn, tenant_id, ids)
        raise EntityClash(name, ids) from None


# ── relation admission gate (T-2) ────────────────────────────────────────────

REASON_OK = "ok"
REASON_UNKNOWN_PREDICATE = "unknown_predicate"
REASON_NO_OBJECT = "no_object"
REASON_SPAN_EMPTY = "span_empty"
REASON_SPAN_NOT_VERBATIM = "span_not_verbatim"
REASON_OBJECT_NOT_IN_SPAN = "object_not_in_span"


def admit_relation(
    conn: Any, tenant_id: str, *, subject_entity_id: int, predicate: str,
    evidence_span: str, section_text: str,
    object_entity_id: int | None = None, object_literal: str | None = None,
    object_unit: str | None = None, object_type: str | None = None,
    source_document_id: int | None = None, section_id: int | None = None,
    status: str = "published",
) -> RelationAdmission:
    """Admit a ``kb_relation`` iff its evidence span is verbatim in ``section_text``.

    Reuses the FAQ gate's ``verify_spans`` (which wraps ``grounding.verify_span``), so
    the relation layer and the FAQ/fact layers share ONE verbatim-span authority. An
    unknown predicate, a missing object, an empty / non-verbatim span, or a literal
    object absent from the span is REFUSED (no row inserted); an admitted relation is
    inserted with ``status`` and its id returned. Caller commits.
    """
    from services.runtime.knowledge import faq_gate
    from services.runtime.migrations.kb_entity_layer import RELATION_PREDICATES

    if predicate not in RELATION_PREDICATES:
        return RelationAdmission(False, reason=REASON_UNKNOWN_PREDICATE,
                                 detail=f"predicate ngoài vocab đóng: {predicate!r}")
    literal = (object_literal or "").strip()
    if object_entity_id is None and not literal:
        return RelationAdmission(False, reason=REASON_NO_OBJECT,
                                 detail="quan hệ thiếu cả object_entity_id lẫn object_literal")
    span = _norm(evidence_span)
    if not span:
        return RelationAdmission(False, reason=REASON_SPAN_EMPTY, detail="thiếu đoạn bằng chứng")
    outcome = faq_gate.verify_spans(section_text, [span])
    if not outcome.ok:
        return RelationAdmission(False, reason=REASON_SPAN_NOT_VERBATIM, detail=outcome.detail)
    # R-2: a literal object must be grounded INSIDE the (verbatim) evidence span.
    if literal and _norm(literal).casefold() not in span.casefold():
        return RelationAdmission(
            False, reason=REASON_OBJECT_NOT_IN_SPAN,
            detail=f"object_literal {literal[:60]!r} không có trong đoạn bằng chứng")
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_relation (tenant_id, subject_entity_id, predicate, "
            "    object_entity_id, object_literal, object_unit, object_type, "
            "    source_document_id, section_id, evidence_span, status) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (tenant_id, int(subject_entity_id), predicate,
             int(object_entity_id) if object_entity_id is not None else None,
             literal or None, (object_unit or None), (object_type or None),
             int(source_document_id) if source_document_id is not None else None,
             int(section_id) if section_id is not None else None, span, status))
        relation_id = int(cur.fetchone()["id"])
    return RelationAdmission(True, relation_id=relation_id, reason=REASON_OK)


def relation_exists(
    conn: Any, tenant_id: str, *, subject_entity_id: int, predicate: str,
    object_entity_id: int | None = None, object_literal: str | None = None,
    source_document_id: int | None = None,
) -> bool:
    """Is this exact relation already stored? The idempotency guard for re-ingest (T-6).

    Keyed on ``(subject, predicate, object, source_document)`` — the same supersede
    citation re-scanned on a re-ingest resolves to the SAME subject/object entities
    (folded-canonical UNIQUE) and the same source document, so an existing row means
    ``create_doc_relations`` must NOT insert a duplicate. ``status`` is ignored so a
    retracted/needs_review row still suppresses a re-insert (a human owns its state).
    """
    literal = (object_literal or "").strip() or None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM kb_relation WHERE tenant_id = %(tenant)s "
            "  AND subject_entity_id = %(subj)s AND predicate = %(pred)s "
            "  AND object_entity_id IS NOT DISTINCT FROM %(obj)s "
            "  AND object_literal IS NOT DISTINCT FROM %(lit)s "
            "  AND source_document_id IS NOT DISTINCT FROM %(doc)s "
            "LIMIT 1",
            {"tenant": tenant_id, "subj": int(subject_entity_id), "pred": predicate,
             "obj": int(object_entity_id) if object_entity_id is not None else None,
             "lit": literal,
             "doc": int(source_document_id) if source_document_id is not None else None})
        return cur.fetchone() is not None


# ── entity-aware retrieval expansion (T-7) ───────────────────────────────────
# Reliability comes from the harness, not the model: this layer only ever ADDS
# lexical terms the retrieval SQL already filters by ACL/scope/effectivity — it can
# widen recall but can NEVER widen visibility (hybrid.py applies every predicate to
# the expanded candidates too). All caps are module constants (a property of the
# expansion design), not config.

#: Predicates walked to reach a superseded-chain's live document (R-6 relations).
EXPANSION_PREDICATES = ("thay_the", "sua_doi")
#: Entities fetched for question matching (bounded — a word-boundary scan in Python,
#: the same dictionary-lookup discipline as ``kb_scope.match_explicit_scopes``).
MAX_EXPANSION_SEED_SCAN = 2000
#: Question entities used as walk seeds, and the ceiling on added lexical terms.
MAX_EXPANSION_SEEDS = 8
MAX_EXPANSION_TERMS = 24
#: A folded needle shorter than this never matches (kb_scope parity — one-char
#: needles match inside unrelated words once diacritics are gone).
MIN_NEEDLE_LEN = 2


def entity_layer_present(conn: Any) -> bool:
    """True iff ``kb_entity`` + ``kb_relation`` exist. ``to_regclass`` returns NULL
    (never errors) for an absent table, so this is safe to call inside the caller's
    retrieval transaction on a cluster that has not yet applied the entity migration
    — expansion then degrades to base retrieval instead of aborting the transaction."""
    with conn.cursor() as cur:
        cur.execute("SELECT (to_regclass('public.kb_entity') IS NOT NULL "
                    "         AND to_regclass('public.kb_relation') IS NOT NULL) AS ok")
        row = cur.fetchone()
    return bool(row["ok"] if isinstance(row, dict) else row[0])


def get_entities(conn: Any, tenant_id: str, entity_ids: Sequence[int]) -> list[dict[str, Any]]:
    """Batch fetch of entity rows by id (tenant-scoped), order by id."""
    ids = sorted({int(e) for e in entity_ids or []})
    if not ids:
        return []
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_ENTITY_COLS} FROM kb_entity "
            "WHERE tenant_id = %s AND id = ANY(%s::bigint[]) ORDER BY id",
            (tenant_id, ids))
        return [dict(r) for r in cur.fetchall()]


def resolve_question_entities(
    conn: Any, tenant_id: str, question: str, *, limit: int = MAX_EXPANSION_SEEDS,
) -> list[dict[str, Any]]:
    """Known entities the question NAMES by folded canonical or alias (word-boundary).

    A dictionary lookup, not inference (same discipline as
    ``kb_scope.match_explicit_scopes``): nothing here concludes an entity from
    context. Bounded fetch + bounded hits so it is safe to call on every retrieval.
    """
    haystack = fold(question)
    if not haystack:
        return []
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_ENTITY_COLS} FROM kb_entity "
            "WHERE tenant_id = %(tenant)s "
            f"  AND status IN ({', '.join(repr(s) for s in _RESOLVABLE_STATUSES)}) "
            "ORDER BY id LIMIT %(cap)s",
            {"tenant": tenant_id, "cap": MAX_EXPANSION_SEED_SCAN})
        rows = [dict(r) for r in cur.fetchall()]
    hits: list[dict[str, Any]] = []
    for row in rows:
        for needle in (row.get("name_folded"), *(row.get("aliases_folded") or ())):
            if (needle and len(needle) >= MIN_NEEDLE_LEN
                    and re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack)):
                hits.append(row)
                break
        if len(hits) >= limit:
            break
    return hits


def related_entity_ids(
    conn: Any, tenant_id: str, entity_ids: Sequence[int], *,
    predicates: Sequence[str], max_hops: int = 2,
) -> list[int]:
    """Entity ids reachable from ``entity_ids`` in 1..``max_hops`` undirected hops over
    ``kb_relation`` of the given published ``predicates`` (seeds excluded).

    Undirected (either endpoint) so a superseded-chain question that names an OLD
    document reaches the newer one regardless of which side of ``thay_the`` it sits
    on. Cycle-safe by the ``depth < max_hops`` cap (PG16: a ``depth`` column means
    ``UNION`` alone would not stop a cycle — the depth bound is the terminator).
    Unknown predicates are dropped (closed vocab).
    """
    from services.runtime.migrations.kb_entity_layer import RELATION_PREDICATES

    seeds = sorted({int(e) for e in entity_ids or []})
    preds = [p for p in dict.fromkeys(predicates) if p in RELATION_PREDICATES]
    if not seeds or not preds or int(max_hops) < 1:
        return []
    with conn.cursor() as cur:
        cur.execute(
            """
            WITH RECURSIVE walk(entity_id, depth) AS (
                SELECT unnest(%(seeds)s::bigint[]), 0
              UNION
                SELECT CASE WHEN r.subject_entity_id = w.entity_id
                            THEN r.object_entity_id ELSE r.subject_entity_id END,
                       w.depth + 1
                FROM walk w
                JOIN kb_relation r
                  ON (r.subject_entity_id = w.entity_id OR r.object_entity_id = w.entity_id)
                WHERE w.depth < %(hops)s
                  AND r.tenant_id = %(tenant)s
                  AND r.status = 'published'
                  AND r.object_entity_id IS NOT NULL
                  AND r.predicate = ANY(%(preds)s::text[])
            )
            SELECT DISTINCT entity_id FROM walk
            WHERE entity_id IS NOT NULL AND entity_id <> ALL(%(seeds)s::bigint[])
            ORDER BY entity_id
            """,
            {"seeds": seeds, "hops": int(max_hops), "tenant": tenant_id, "preds": preds})
        return [int(r["entity_id"]) for r in cur.fetchall()]


def expansion_terms(
    conn: Any, tenant_id: str, question: str, *, max_hops: int = 2,
) -> list[str]:
    """Extra lexical terms for entity-aware query expansion (T-7), or ``[]``.

    Resolves the entities the question names, then adds each one's canonical name +
    aliases (alias ⇄ canonical expansion) PLUS the canonical/aliases of the entities
    reachable through a 1..``max_hops`` ``thay_the``/``sua_doi`` walk (so a question
    about a superseded document also offers the live successor's name to the lexical
    leg). Returns ``[]`` when the entity layer is absent/empty — the caller then runs
    base retrieval unchanged. Bounded by :data:`MAX_EXPANSION_TERMS`.
    """
    if not (question or "").strip() or not entity_layer_present(conn):
        return []
    seeds = resolve_question_entities(conn, tenant_id, question)
    if not seeds:
        return []
    related = related_entity_ids(
        conn, tenant_id, [int(s["id"]) for s in seeds],
        predicates=EXPANSION_PREDICATES, max_hops=max_hops)
    terms: list[str] = []
    for entity in (*seeds, *get_entities(conn, tenant_id, related)):
        for raw in (entity.get("canonical_name"), *(entity.get("aliases") or ())):
            term = _norm(raw)
            if term and term not in terms:
                terms.append(term)
            if len(terms) >= MAX_EXPANSION_TERMS:
                return terms
    return terms


__all__ = [
    "EXPANSION_PREDICATES", "MAX_EXPANSION_SEEDS", "MAX_EXPANSION_SEED_SCAN",
    "MAX_EXPANSION_TERMS", "MIN_NEEDLE_LEN",
    "STATUS_AMBIGUOUS", "STATUS_NONE", "STATUS_RESOLVED",
    "REASON_NO_OBJECT", "REASON_OBJECT_NOT_IN_SPAN", "REASON_OK",
    "REASON_SPAN_EMPTY", "REASON_SPAN_NOT_VERBATIM", "REASON_UNKNOWN_PREDICATE",
    "EntityClash", "EntityResolution", "RelationAdmission",
    "add_aliases", "admit_relation", "ensure_entity", "entity_layer_present",
    "expansion_terms", "flag_needs_review", "get_entities", "get_entity",
    "related_entity_ids", "relation_exists", "resolve_question_entities",
    "resolve_entity",
]
