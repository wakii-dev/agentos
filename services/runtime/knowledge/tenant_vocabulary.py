"""Tenant vocabulary for redaction — the tenant's OWN capitalised wording as data (R-9).

**The gap this closes** (spec ``kb-learning-loop`` R-9 / T-7). ``ai/redactor.py`` masks
every run of ≥ 2 capitalised words as a person's name. A question about "Vũng Tàu",
"Cầu Giấy" or the programme "Giới Thiệu Người Tài" therefore reached the composer as
``«NAME_1»`` while the retrieved passages kept the real words, so the model could not
connect the two. The admin-area gazetteer (``entity_seed_admin_area``) covers only the
places BU AF curated; programme names, wards and branch names are open-ended.

**The rule** (Security component wrapped around Context grounding — never "teach the
model which words are places"): a recognised NAME span is spared iff ALL hold —

1. it has 2–:data:`MAX_TERM_WORDS` words;
2. its folded form (:func:`services.runtime.ai.kb_scope.fold`) occurs VERBATIM as a
   capitalised span in a document of **that tenant** that is **live** (the shared
   serving predicate ``kb_acl_predicates.document_serving``), and no ``removed`` row
   exists for it in that tenant (an admin removal sticks);
3. it carries no independent person signal: it does not start with a Vietnamese
   family name and is not a Title-Case foreign full name (``redactor_ner``'s two name
   signals). "Nguyễn Văn An" printed in a policy as a signatory stays masked.

Extraction is tight in the same direction: a run that starts with, or follows, an
honorific ("anh", "chị", "ông", "Mr" …) is not harvested, and every family-name word
(tone-exact, :data:`ACCENTED_SURNAMES`) opens a :data:`NAME_ZONE_WORDS`-wide zone no
harvested span may overlap, so neither "Văn An" nor "Giám Đốc Nguyễn Văn An" can
enter the vocabulary from "Giám Đốc Nguyễn Văn An".

**Scope.** The vocabulary is consulted ONLY by the name heuristic (regex NAME and
NER PERSON, via the ``allows`` contract the gazetteer already has). Phones, ids,
emails, tax/invoice numbers are untouched. Every failure — table absent, DB down,
cache down, no tenant — yields an EMPTY vocabulary, i.e. more masking (fail-closed);
the redactor's own fail-closed errors (``NerUnavailableError``) are unaffected.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Iterable

from services.runtime.ai.kb_scope import fold

logger = logging.getLogger(__name__)

TABLE = "kb_tenant_vocabulary"
MIN_TERM_WORDS = 2
#: Longest harvested span. A longer question span is simply not spared (masked).
MAX_TERM_WORDS = 5
#: Security cache namespace (short TTL backstop) — the one the gazetteer uses.
CACHE_NAMESPACE = "redaction"
_CACHE_PREFIX = "tenant_vocabulary"
#: Lower-cased words (WITH diacritics — folded, "Cầu" would collide with "cậu") that,
#: opening or right before a capitalised run, mark it as a person reference.
HONORIFICS = frozenset("""
anh chị ông bà em cô chú bác dì thím cậu mr mrs ms miss dr sir madam
""".split())
#: Accented spelling of every ``_vn_lexicon.VN_SURNAMES`` entry. Extraction needs the
#: tone: folded, "Trình"/"Thiệu" collide with Trịnh/Thiều and would cut "Giới Thiệu
#: Người Tài". An UNACCENTED word that folds to a surname still counts (typed without
#: diacritics there is no way to tell). Import-time check below keeps the two in sync.
ACCENTED_SURNAMES = frozenset("""
nguyễn trần lê phạm hoàng huỳnh phan vũ võ đặng bùi đỗ hồ ngô dương lý lí trương đinh
đoàn lâm mai trịnh cao lưu hà tạ chu kiều quách lương tô thái tăng lại la mạc tiêu hứa
vương giang khúc âu ứng bạch bành bối châu chiêm chương đàm diệp giáp hầu khưu kim lạc
lâu mông nghiêm ngũ nông ông phùng quyền sầm thạch thiều triệu uông viên yên
""".split())
#: A Vietnamese full name is at most this many words; a family-name word opens a zone
#: of this width that no harvested span may overlap ("Giám Đốc Nguyễn Văn An").
NAME_ZONE_WORDS = 4
#: Document statuses worth indexing (the read still requires the serving predicate).
INDEX_STATUSES = ("ready", "ocr_review")
_WORD_BEFORE = re.compile(r"(\S+)\s+$")


# ── the rule ─────────────────────────────────────────────────────────────────

def has_person_signal(span: str) -> bool:
    """True when ``span`` looks like a person by a signal OTHER than capitalisation."""
    from services.runtime.ai.redactor_ner import _is_foreign_full_name, _starts_with_vn_surname

    return _starts_with_vn_surname(span) or _is_foreign_full_name(span)


class TenantVocabulary:
    """Immutable, tenant-bound set of folded spans; ``allows`` is the whole rule."""

    __slots__ = ("tenant_id", "_terms")

    def __init__(self, tenant_id: str, terms: Iterable[str]) -> None:
        self.tenant_id = tenant_id or ""
        self._terms = frozenset(
            t for t in (fold(x) for x in terms or ()) if
            MIN_TERM_WORDS <= len(t.split()) <= MAX_TERM_WORDS)

    def allows(self, value: str) -> bool:
        words = str(value or "").split()
        if not MIN_TERM_WORDS <= len(words) <= MAX_TERM_WORDS:
            return False
        if has_person_signal(str(value)):
            return False
        return fold(value) in self._terms

    def __len__(self) -> int:
        return len(self._terms)


EMPTY_VOCABULARY = TenantVocabulary("", ())


class RedactionAllowlist:
    """What the redactor consults for its name heuristic: gazetteer OR vocabulary."""

    __slots__ = ("gazetteer", "vocabulary")

    def __init__(self, gazetteer: Any, vocabulary: TenantVocabulary) -> None:
        self.gazetteer = gazetteer
        self.vocabulary = vocabulary

    def allows(self, value: str) -> bool:
        if self.gazetteer is not None and self.gazetteer.allows(value):
            return True
        return self.vocabulary.allows(value)


# ── extraction ───────────────────────────────────────────────────────────────

def _is_surname_word(word: str) -> bool:
    from services.runtime.ai._vn_lexicon import VN_SURNAMES

    folded = fold(word)
    if folded not in VN_SURNAMES:
        return False
    return word.lower() == folded or word.lower() in ACCENTED_SURNAMES


def _name_zones(words: list[str]) -> set[int]:
    """Word positions a person's name could occupy (from each family-name word on)."""
    zones: set[int] = set()
    for k, word in enumerate(words):
        if _is_surname_word(word):
            zones.update(range(k, min(k + NAME_ZONE_WORDS, len(words))))
    return zones


def extract_terms(text: str) -> dict[str, str]:
    """Folded span → first surface form, for every harvestable capitalised n-gram."""
    from services.runtime.ai.redactor import _RE_VN_NAME

    found: dict[str, str] = {}
    for line in (text or "").splitlines():
        for m in _RE_VN_NAME.finditer(line):
            before = _WORD_BEFORE.search(line[:m.start()])
            words = m.group(0).split()
            if words[0].lower() in HONORIFICS or (
                    before and before.group(1).strip(".,:;()\"'").lower() in HONORIFICS):
                continue   # "anh Minh Tuấn" / "Anh Minh Tuấn": a person reference
            zones = _name_zones(words)
            for i in range(len(words)):
                for n in range(MIN_TERM_WORDS, MAX_TERM_WORDS + 1):
                    if i + n > len(words) or zones.intersection(range(i, i + n)):
                        break
                    surface = " ".join(words[i:i + n])
                    if has_person_signal(surface):
                        continue
                    found.setdefault(fold(surface), surface)
    return found


def _check_surname_spellings() -> None:
    from services.runtime.ai._vn_lexicon import VN_SURNAMES

    missing = VN_SURNAMES - {fold(s) for s in ACCENTED_SURNAMES}
    if missing:   # fail loud: a lexicon surname with no spelling here would never zone
        raise RuntimeError(f"ACCENTED_SURNAMES lacks {sorted(missing)}")


_check_surname_spellings()


# ── writes ───────────────────────────────────────────────────────────────────

def _table_present(conn: Any) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass(%s) AS r", (f"public.{TABLE}",))
        row = cur.fetchone()
    return (row["r"] if isinstance(row, dict) else row[0]) is not None


def _document_texts(conn: Any, tenant_id: str, document_id: int) -> list[tuple[str, str]]:
    """``(source, text)`` of one document of THIS tenant. Raises if it is not."""
    from .kb_acl_predicates import row_active

    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.title FROM kb_document d JOIN kb_collection col "
            "ON col.id = d.collection_id WHERE d.id = %s AND col.tenant_id = %s",
            (int(document_id), tenant_id))
        doc = cur.fetchone()
        if doc is None:
            raise ValueError(f"document {document_id} is not in tenant {tenant_id!r}")
        # Retired (ETL-archived) sections/chunks are not the document's text any more.
        cur.execute(f"SELECT s.section_path FROM kb_section s WHERE s.document_id = %s "
                    f"AND {row_active('s')} ORDER BY s.ord", (int(document_id),))
        headings = [r["section_path"] for r in cur.fetchall()]
        cur.execute(f"SELECT c.text FROM kb_chunk c WHERE c.document_id = %s "
                    f"AND {row_active('c')} ORDER BY c.ord", (int(document_id),))
        bodies = [r["text"] for r in cur.fetchall()]
    texts = [("title", doc["title"] or "")]
    texts += [("heading", h or "") for h in headings]
    return texts + [("body", b or "") for b in bodies]


def index_document(conn: Any, tenant_id: str, document_id: int) -> dict[str, int]:
    """(Re)index one document's vocabulary. Idempotent; caller commits.

    New spans become ``active``; spans the document no longer contains become
    ``stale``; a ``removed`` row stays removed. Returns counts.
    """
    tenant = (tenant_id or "").strip()
    if not tenant:
        raise ValueError("index_document requires a tenant_id")
    if not _table_present(conn):
        logger.warning("%s absent; document %s not indexed", TABLE, document_id)
        return {"terms": 0, "stale": 0}
    terms: dict[str, tuple[str, str]] = {}
    for source, text in _document_texts(conn, tenant, document_id):
        for folded, surface in extract_terms(text).items():
            terms.setdefault(folded, (surface, source))
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO {TABLE} (tenant_id, document_id, term_folded, surface, source) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, document_id, term_folded) DO UPDATE SET "
            f"  status = CASE WHEN {TABLE}.status = 'removed' THEN 'removed' "
            "               ELSE 'active' END, "
            "  surface = EXCLUDED.surface, source = EXCLUDED.source, updated_at = NOW()",
            [(tenant, int(document_id), f, s, src) for f, (s, src) in terms.items()])
        cur.execute(
            f"UPDATE {TABLE} SET status = 'stale', updated_at = NOW() "
            "WHERE tenant_id = %s AND document_id = %s AND status = 'active' "
            "  AND NOT (term_folded = ANY(%s))",
            (tenant, int(document_id), list(terms)))
        stale = int(cur.rowcount or 0)
    return {"terms": len(terms), "stale": stale}


def _count_error(stage: str) -> None:
    """TD-2290: ``agentos_kb_tenant_vocabulary_errors_total{stage}`` (never raises)."""
    try:
        from services.runtime.ai.metrics import KB_TENANT_VOCABULARY_ERRORS

        KB_TENANT_VOCABULARY_ERRORS.labels(stage=stage).inc()
    except Exception:  # noqa: BLE001 - a counter must never turn a fallback into a fault
        logger.debug("tenant vocabulary error counter unavailable", exc_info=True)


def index_document_safely(conn: Any, tenant_id: str, document_id: int) -> None:
    """The ingest hook: index inside a SAVEPOINT so a vocabulary fault can never fail
    (or poison the transaction of) an ingest. A miss means MORE masking, the safe side;
    it is logged, and the backfill re-indexes."""
    try:
        with conn.transaction():
            index_document(conn, tenant_id, document_id)
    except Exception as exc:  # noqa: BLE001 - fail-closed: unindexed ⇒ masked as before
        _count_error("index")
        logger.warning("tenant vocabulary index failed for document %s: %s",
                       document_id, exc)


def remove_term(conn: Any, tenant_id: str, term: str) -> int:
    """Data-level removal: the term never spares a span in this tenant again (sticky,
    survives re-index). Caller commits, then :func:`invalidate_vocabulary`."""
    with conn.cursor() as cur:
        cur.execute(f"UPDATE {TABLE} SET status = 'removed', updated_at = NOW() "
                    "WHERE tenant_id = %s AND term_folded = %s", (tenant_id, fold(term)))
        return int(cur.rowcount or 0)


def backfill(conn: Any, *, tenant_id: str | None = None) -> dict[str, int]:
    """One-time (re-runnable) index of every existing document. Commits per document."""
    marks = ", ".join(f"'{s}'" for s in INDEX_STATUSES)   # fixed constants, not input
    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.id, col.tenant_id FROM kb_document d JOIN kb_collection col "
            f"ON col.id = d.collection_id WHERE d.status IN ({marks}) "
            "AND (%s::text IS NULL OR col.tenant_id = %s::text) ORDER BY d.id",
            (tenant_id, tenant_id))
        docs = [(int(r["id"]), r["tenant_id"]) for r in cur.fetchall()]
    totals = {"documents": 0, "terms": 0, "failed": 0}
    for doc_id, tenant in docs:
        try:
            counts = index_document(conn, tenant, doc_id)
            conn.commit()
        except Exception as exc:  # noqa: BLE001 - one bad document must not stop the run
            _count_error("backfill")
            conn.rollback()
            totals["failed"] += 1
            logger.warning("backfill: document %s failed: %s", doc_id, exc)
            continue
        totals["documents"] += 1
        totals["terms"] += counts["terms"]
    invalidate_vocabulary()
    return totals


# ── reads ────────────────────────────────────────────────────────────────────

def vocabulary_terms(conn: Any, tenant_id: str) -> list[str]:
    """Folded active terms of this tenant's LIVE documents, minus removed terms."""
    from .kb_acl_predicates import document_serving

    if not _table_present(conn):
        logger.warning("%s absent; tenant vocabulary empty (masking as before)", TABLE)
        return []
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT DISTINCT v.term_folded FROM {TABLE} v "
            "JOIN kb_document d ON d.id = v.document_id "
            "JOIN kb_collection col ON col.id = d.collection_id "
            "WHERE v.tenant_id = %(t)s AND col.tenant_id = %(t)s AND v.status = 'active' "
            f"  AND {document_serving('d')} "
            f"  AND NOT EXISTS (SELECT 1 FROM {TABLE} r WHERE r.tenant_id = v.tenant_id "
            "      AND r.term_folded = v.term_folded AND r.status = 'removed') "
            "ORDER BY v.term_folded", {"t": tenant_id})
        rows = cur.fetchall()
    return [r["term_folded"] if isinstance(r, dict) else r[0] for r in rows]


def _load_terms(tenant_id: str) -> list[str]:
    """Durable read on this module's own pooled connection. FAIL-CLOSED to ``[]``."""
    try:
        from services.api.config import get_db_url
        from services.runtime._store_base import is_postgres_dsn
        from services.runtime.db_pool import pooled_connection

        dsn = get_db_url()
        if not is_postgres_dsn(dsn):
            return []
        with pooled_connection(dsn) as conn:
            return vocabulary_terms(conn, tenant_id)
    except Exception as exc:  # noqa: BLE001 - fail-CLOSED: no terms ⇒ mask as before
        _count_error("read")
        logger.warning("tenant vocabulary read failed for tenant %r: %s", tenant_id, exc)
        return []


def vocabulary_for(tenant_id: str) -> TenantVocabulary:
    """This tenant's :class:`TenantVocabulary`, cached in the security namespace."""
    tenant = (tenant_id or "").strip()
    if not tenant:
        return EMPTY_VOCABULARY
    try:
        from services.runtime.sot_cache import cached_get

        terms = cached_get(CACHE_NAMESPACE, f"{_CACHE_PREFIX}\x1f{tenant}",
                           lambda: _load_terms(tenant))
    except Exception as exc:  # noqa: BLE001 - cache fault ⇒ direct read
        _count_error("cache")
        logger.warning("tenant vocabulary cache unavailable (%s); reading directly", exc)
        terms = _load_terms(tenant)
    return TenantVocabulary(tenant, terms or ())


def invalidate_vocabulary(tenant_id: str | None = None) -> None:
    """Drop the cached vocabulary after a write. Call AFTER the commit."""
    try:
        from services.runtime.sot_cache import invalidate

        key = (f"{_CACHE_PREFIX}\x1f{tenant_id.strip()}"
               if (tenant_id or "").strip() else None)
        invalidate(CACHE_NAMESPACE, key)
    except Exception as exc:  # noqa: BLE001 - best-effort (the TTL backstops)
        _count_error("invalidate")
        logger.warning("tenant vocabulary invalidate failed: %s", exc)


def redaction_allowlist_for(tenant_id: str) -> RedactionAllowlist:
    """Admin-area gazetteer + tenant vocabulary, the ONE object the redactor consults.

    A gazetteer failure propagates (the redactor's caller turns it into "no allowlist"
    — fail-closed); the vocabulary never raises.
    """
    from . import entity_seed_admin_area

    return RedactionAllowlist(entity_seed_admin_area.gazetteer_for(tenant_id),
                              vocabulary_for(tenant_id))


def main(argv: list[str] | None = None) -> int:
    """``python -m services.runtime.knowledge.tenant_vocabulary [--tenant T]`` (backfill)."""
    import argparse

    from .kb_reingest import connection

    parser = argparse.ArgumentParser(description="Backfill kb_tenant_vocabulary (R-9).")
    parser.add_argument("--tenant", default=None, help="only this tenant (default: all)")
    args = parser.parse_args(argv)
    with connection() as conn:
        totals = backfill(conn, tenant_id=args.tenant)
    print(totals)
    return 1 if totals["failed"] else 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())


__all__ = [
    "EMPTY_VOCABULARY", "HONORIFICS", "MAX_TERM_WORDS", "MIN_TERM_WORDS",
    "RedactionAllowlist", "TenantVocabulary", "backfill", "extract_terms",
    "has_person_signal", "index_document", "index_document_safely",
    "invalidate_vocabulary", "redaction_allowlist_for", "remove_term",
    "vocabulary_for", "vocabulary_terms",
]
