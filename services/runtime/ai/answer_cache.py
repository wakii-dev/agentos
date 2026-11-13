"""Verified-answer cache (spec ``llm-cache-and-serving`` R-1/R-2/R-3/R-4/R-8).

The platform-tier cache for an answer the composer (T2) produced AND the
Verifier + output-guard certified. It is a harness **Orchestration** optimisation
(fewer LLM calls) that keeps every T2 invariant — citations, grounding, ACL,
scope — because the write path only accepts a certified answer and the read path
re-proves freshness + per-asker visibility on every hit. It is **library only**:
wiring into ``kb_answer`` is Stage 2.

Two keys, because the cited set is only known AFTER compose (two-phase):

* :func:`lookup_key` — the Redis storage/retrieval key, derived from
  ``(tenant, normalised standalone question, scope_id, cache schema version)``.
  ``get`` fetches by this because at read time the cited chunks are not yet known.
* :func:`make_key` — the R-1 **version-tagged content signature**
  ``hash(question + scope + sorted(doc_id:chunk_id:doc_version:chunk_hash))``.
  Stamped into the stored entry so a changed retrieval set yields a different
  signature; kept callable because Stage 2 (and R-1) reason about it.

The stored :class:`CachedAnswer` carries the cited chunks' versions — and the
answer's frame-LESS ``body`` (no persona opener/closer: the frame belongs to the
asking CONVERSATION and is re-applied at serve time). On ``get`` we
RE-VALIDATE those versions against the DB (``kb_document.version`` +
``md5(kb_chunk.text)`` + ``kb_document.status``): any changed / superseded /
archived / deleted chunk ⇒ **stale** (the entry is dropped, nobody is served a
bad answer — R-3). Then :mod:`answer_cache_acl` re-runs the retrieval ACL/scope
predicates for the CURRENT asker over the cited chunks: any chunk not visible ⇒
**acl_miss** (fall through to recompute — R-2), the entry is NOT dropped (another
asker may still see it).

FAIL-SAFE (ADR-0031, like :mod:`services.runtime.cache`): Redis unavailable or any
Redis fault ⇒ behave as a miss, never raise — a cache outage must not take a turn
down. ``kind=exact|semantic`` and ``result=hit|miss|stale|acl_miss|error`` are
reported on ``agentos_answer_cache_total``.
"""
from __future__ import annotations

import dataclasses
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Sequence

from prometheus_client import Counter

from services.runtime import cache as _cache
from services.runtime import redis_keys as rk
from services.runtime.knowledge.kb_acl_predicates import chunk_servable

logger = logging.getLogger("agentos.runtime.ai.answer_cache")

#: Mirrors the central answer-cache schema version (:mod:`redis_keys`) so ONE number
#: governs the whole feature: a bump there both rotates the Redis keyspace (old keys
#: age out) AND rejects any old stored-entry shape here (``from_json`` treats a
#: mismatched schema as absent → miss). enterprise-scale-25k bumped it to v2;
#: kb-dialog-quality G1 bumped it to v3 when the stored field became the frame-less
#: ``body`` (a v2 entry's ``reply`` carries another conversation's opener).
CACHE_SCHEMA_VERSION = rk.ANSWER_SCHEMA_VERSION

#: Reverse-index + semantic-index sets outlive their entries by this margin so a
#: set is never GC'd while an entry it points at is still live.
_INDEX_TTL_BUFFER = rk.ANSWER_INDEX_TTL_BUFFER_S

# ── metric (lives in THIS module per task; NOT services/runtime/ai/metrics.py) ──
ANSWER_CACHE_TOTAL = Counter(
    "agentos_answer_cache_total",
    "Verified-answer cache lookups by result and match kind",
    ["result", "kind"],  # result: hit|miss|stale|acl_miss|error · kind: exact|semantic
)


def _count(result: str, kind: str) -> None:
    try:
        ANSWER_CACHE_TOTAL.labels(result=result, kind=kind).inc()
    except Exception:  # noqa: BLE001 — metrics are best-effort, never break a lookup
        logger.debug("answer_cache: metric emit failed", exc_info=True)


# ── dataclasses (spec §Design — the stored artifact) ─────────────────────────
@dataclass(frozen=True)
class CitedChunk:
    """Version signature of one cited chunk, stamped at ``put`` and re-checked at
    ``get``. ``kb_chunk`` has no own ``updated_at``/hash, so the content hash is
    ``md5(kb_chunk.text)``; ``doc_version`` is ``kb_document.version``. A changed
    hash OR version OR a non-``ready`` document ⇒ the entry is stale."""

    chunk_id: int
    document_id: int
    doc_version: int
    chunk_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {"chunk_id": self.chunk_id, "document_id": self.document_id,
                "doc_version": self.doc_version, "chunk_hash": self.chunk_hash}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CitedChunk":
        return cls(int(d["chunk_id"]), int(d["document_id"]),
                   int(d["doc_version"]), str(d["chunk_hash"]))


@dataclass(frozen=True)
class CachedAnswer:
    """A certified answer safe to replay (spec R-1). ``cited_chunk_ids`` is always
    ``[cv.chunk_id for cv in chunk_versions]`` (``put`` keeps them in step).

    ``body`` is the verified DISPLAY body **with no persona frame** — no opener,
    no closer (kb-dialog-quality G1). The frame is a function of the CONVERSATION
    (greet once per thread, never repeat a line), so it can never be stored: this
    entry is replayed into OTHER threads, and a v2 entry (field ``reply``, the
    wrapped display) made every cache hit ship the greeting of whichever
    conversation composed it first. The reader re-applies the asking thread's own
    frame — :func:`services.runtime.ai.kb_answer_cache.emit_hit`. The field was
    RENAMED rather than reused so a stale reader fails loud (``AttributeError``)
    instead of silently serving someone else's opener.
    """

    body: str
    verdict: str
    tier: str
    scope: dict[str, Any] | None = None
    citations: tuple[dict[str, Any], ...] = ()
    contact: str = ""
    cited_chunk_ids: tuple[int, ...] = ()
    chunk_versions: tuple[CitedChunk, ...] = ()
    created_at: float = 0.0

    def to_json(self, *, signature: str = "") -> str:
        return json.dumps({
            "body": self.body, "verdict": self.verdict, "tier": self.tier,
            "scope": self.scope, "citations": list(self.citations),
            "contact": self.contact, "cited_chunk_ids": list(self.cited_chunk_ids),
            "chunk_versions": [c.to_dict() for c in self.chunk_versions],
            "created_at": self.created_at, "signature": signature,
            "schema": CACHE_SCHEMA_VERSION,
        }, ensure_ascii=False, default=str)

    @classmethod
    def from_json(cls, raw: str) -> "CachedAnswer | None":
        try:
            d = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(d, dict) or int(d.get("schema", -1)) != CACHE_SCHEMA_VERSION:
            return None  # unknown / old shape → treat as absent (miss)
        try:
            return cls(
                body=str(d["body"]), verdict=str(d["verdict"]), tier=str(d["tier"]),
                scope=d.get("scope"),
                citations=tuple(d.get("citations") or ()),
                contact=str(d.get("contact") or ""),
                cited_chunk_ids=tuple(int(x) for x in d.get("cited_chunk_ids") or ()),
                chunk_versions=tuple(CitedChunk.from_dict(c)
                                     for c in d.get("chunk_versions") or ()),
                created_at=float(d.get("created_at") or 0.0),
            )
        except (KeyError, TypeError, ValueError):
            return None


# ── normalisation + keys ──────────────────────────────────────────────────────
def normalize_question(question: str) -> str:
    """Format-stable form for the lookup key: NFC + casefold + collapsed
    whitespace + trimmed edge punctuation. Diacritics are KEPT — in Vietnamese
    "ma"/"mã"/"má" are different questions, so folding them could serve a wrong
    cached answer (R-1 correctness). Callers should pass the standalone/search
    question (post-rewrite) so the key aligns with what was actually retrieved."""
    import re
    import unicodedata

    s = unicodedata.normalize("NFC", question or "").strip().casefold()
    s = re.sub(r"\s+", " ", s)
    return s.strip(" \t\r\n.?!,;:·…")


def _scope_tok(scope_id: int | None) -> str:
    return "-" if scope_id is None else str(int(scope_id))


def lookup_key(tenant_id: str, standalone_question_normalized: str,
               scope_id: int | None) -> str:
    """Redis storage/retrieval key, built by the central :mod:`redis_keys`
    (``answer:v<ver>:<tenant>:lk:<scope>:<sha256(q)>``). Does NOT embed the cited set
    (unknown at read time); freshness is re-validated against the stored chunk
    versions on ``get``."""
    return rk.answer_lookup_key(tenant_id, standalone_question_normalized,
                                _scope_tok(scope_id))


def make_key(tenant_id: str, standalone_question_normalized: str,
             scope_id: int | None, cited: Sequence[CitedChunk]) -> str:
    """R-1 version-tagged content signature (built by :mod:`redis_keys`):
    ``hash(question + scope + sorted(doc_id:chunk_id:doc_version:chunk_hash))``.
    Stamped into the stored entry; order-independent (sorted)."""
    parts = sorted(f"{c.document_id}:{c.chunk_id}:{c.doc_version}:{c.chunk_hash}"
                   for c in cited)
    return rk.answer_signature_key(tenant_id, standalone_question_normalized,
                                   _scope_tok(scope_id), parts)


def _doc_index_key(tenant_id: str, document_id: int) -> str:
    """Reverse index doc→lookup-keys, for :func:`evict_documents` (R-3)."""
    return rk.answer_doc_index_key(tenant_id, document_id)


# ── fail-safe Redis seam ───────────────────────────────────────────────────────
def _redis() -> Any | None:
    """Shared CACHE-purpose Redis client or ``None`` (never raises). A test seam —
    the suite monkeypatches this with a FakeRedis, exactly like ``guard.engine._redis``."""
    try:
        return _cache.get_cache_client()
    except Exception as exc:  # noqa: BLE001 — gateway import/connect best-effort
        logger.debug("answer_cache: redis gateway unavailable: %s", exc)
        return None


def _enabled() -> bool:
    from services.api.config import settings

    return bool(getattr(settings, "answer_cache_enabled", True))


def _semantic_enabled() -> bool:
    from services.api.config import settings

    return bool(getattr(settings, "answer_cache_semantic_enabled", False))


def _ttl() -> int:
    from services.api.config import settings

    return int(getattr(settings, "answer_cache_ttl_s", 7 * 24 * 3600))


# ── DB: stamp + re-validate cited chunk versions ──────────────────────────────
def fetch_chunk_versions(conn: Any, tenant_id: str,
                         chunk_ids: Sequence[int]) -> list[CitedChunk]:
    """Current version signature of each READY cited chunk, tenant-scoped.

    A non-``ready`` or missing chunk is simply absent from the result — ``put``
    then sees fewer rows than ids and declines to cache (never caches an answer
    whose evidence is already superseded/archived)."""
    ids = sorted({int(c) for c in chunk_ids if c is not None})
    if not ids:
        return []
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.id AS chunk_id, c.document_id, d.version AS doc_version, "
            "       md5(coalesce(c.text, '')) AS chunk_hash "
            "FROM kb_chunk c JOIN kb_document d ON d.id = c.document_id "
            "JOIN kb_collection col ON col.id = d.collection_id "
            "WHERE c.id = ANY(%(ids)s::bigint[]) AND col.tenant_id = %(t)s "
            "  AND d.status = 'ready' AND " + chunk_servable("c"),
            {"ids": ids, "t": tenant_id},
        )
        return [CitedChunk(int(r["chunk_id"]), int(r["document_id"]),
                           int(r["doc_version"]), str(r["chunk_hash"]))
                for r in cur.fetchall()]


def _versions_current(conn: Any, tenant_id: str,
                      versions: Sequence[CitedChunk]) -> bool:
    """True iff every stored cited chunk still has the SAME doc version + content
    hash AND its document is still ``ready``. Any drift ⇒ stale (R-3)."""
    if not versions:
        return False  # an entry with no evidence to prove ⇒ never serve it
    ids = [v.chunk_id for v in versions]
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.id AS chunk_id, d.version AS doc_version, "
            "       md5(coalesce(c.text, '')) AS chunk_hash, d.status AS status "
            "FROM kb_chunk c JOIN kb_document d ON d.id = c.document_id "
            "JOIN kb_collection col ON col.id = d.collection_id "
            "WHERE c.id = ANY(%(ids)s::bigint[]) AND col.tenant_id = %(t)s "
            # an ETL-retired chunk counts as gone ⇒ the entry is stale (AD-S4-3)
            "  AND " + chunk_servable("c"),
            {"ids": ids, "t": tenant_id},
        )
        cur_map = {int(r["chunk_id"]): (int(r["doc_version"]),
                                        str(r["chunk_hash"]), str(r["status"]))
                   for r in cur.fetchall()}
    for v in versions:
        info = cur_map.get(v.chunk_id)
        if info is None:
            return False  # chunk deleted / re-ingested with a new id
        doc_version, chunk_hash, status = info
        if status != "ready":
            return False  # superseded / archived / processing
        if doc_version != int(v.doc_version) or chunk_hash != str(v.chunk_hash):
            return False  # document re-versioned / chunk text changed
    return True


# ── Redis helpers (fail-safe) ─────────────────────────────────────────────────
def _load(client: Any, lk: str) -> "CachedAnswer | None":
    raw = client.get(lk)
    if not raw:
        return None
    return CachedAnswer.from_json(raw if isinstance(raw, str) else raw.decode())


# ── public read/write ─────────────────────────────────────────────────────────
def get(conn: Any, *, tenant_id: str, question: str, scope_id: int | None,
        groups: Sequence[str], roles: Sequence[str]) -> "CachedAnswer | None":
    """Return a replayable certified answer, or ``None`` (miss/stale/acl_miss/off).

    Order: config gate → fetch by lookup key (then semantic, if enabled) →
    re-validate cited chunk versions (stale ⇒ drop) → re-run retrieval ACL/scope
    for THIS asker (acl_miss ⇒ fall through). Fail-safe: Redis absent/fault ⇒ miss.
    """
    if not _enabled():
        return None
    client = _redis()
    if client is None:
        _count("miss", "exact")
        return None
    norm = normalize_question(question)
    lk = lookup_key(tenant_id, norm, scope_id)
    kind = "exact"
    try:
        entry = _load(client, lk)
    except Exception as exc:  # noqa: BLE001 — Redis fault ⇒ miss (fail-safe)
        logger.debug("answer_cache: get load failed: %s", exc)
        _count("error", kind)
        return None

    if entry is None and _semantic_enabled():
        try:
            from .answer_cache_semantic import semantic_lookup

            found = semantic_lookup(client, tenant_id=tenant_id,
                                    question_normalized=norm, question=question,
                                    scope_id=scope_id)
        except Exception as exc:  # noqa: BLE001 — semantic is best-effort, never raises out
            logger.debug("answer_cache: semantic lookup failed: %s", exc)
            found = None
        if found is not None:
            lk, entry = found
            kind = "semantic"

    if entry is None:
        _count("miss", kind)
        return None

    try:
        fresh = _versions_current(conn, tenant_id, entry.chunk_versions)
    except Exception as exc:  # noqa: BLE001 — DB fault ⇒ do NOT serve unvalidated
        logger.warning("answer_cache: version re-validate failed: %s", exc)
        _count("error", kind)
        return None
    if not fresh:
        _discard_scoped(client, tenant_id, lk, entry)
        _count("stale", kind)
        return None

    try:
        from .answer_cache_acl import acl_visible_chunk_ids

        visible = acl_visible_chunk_ids(
            conn, tenant_id=tenant_id, chunk_ids=entry.cited_chunk_ids,
            groups=groups, roles=roles, scope_id=scope_id,
        )
    except Exception as exc:  # noqa: BLE001 — ACL fault ⇒ fail-closed to recompute
        logger.warning("answer_cache: acl re-check failed: %s", exc)
        _count("error", kind)
        return None
    if not set(entry.cited_chunk_ids) <= visible:
        _count("acl_miss", kind)  # NOT dropped — another asker may still see it
        return None

    _count("hit", kind)
    return entry


def _discard_scoped(client: Any, tenant_id: str, lk: str,
                    entry: "CachedAnswer") -> None:
    try:
        client.delete(lk)
        for doc_id in {v.document_id for v in entry.chunk_versions}:
            _cache.reverse_index_remove(client, _doc_index_key(tenant_id, doc_id), lk)
    except Exception as exc:  # noqa: BLE001 — cleanup best-effort
        logger.debug("answer_cache: discard failed: %s", exc)


def put(conn: Any, *, tenant_id: str, question: str, scope_id: int | None,
        answer: CachedAnswer, verified_and_guarded: bool,
        cited_chunk_ids: Sequence[int] | None = None) -> bool:
    """Store a certified answer. **Only** valid for ``verdict=='answered'`` with
    ``verified_and_guarded=True`` — otherwise raises ``ValueError`` (never cache
    an un-certified answer; this is a programmer contract, fail-loud).

    Returns ``False`` (no raise) when caching is off, Redis is down, or there are
    no resolvable cited chunks. Stamps the current chunk versions + ``created_at``
    and keeps ``cited_chunk_ids`` in step with ``chunk_versions``.
    """
    if answer.verdict != "answered":
        raise ValueError(
            f"answer_cache.put stores only verdict=='answered' (got {answer.verdict!r})")
    if not verified_and_guarded:
        raise ValueError(
            "answer_cache.put requires verified_and_guarded=True (Verifier + output guard)")
    if not _enabled():
        return False
    client = _redis()
    if client is None:
        return False

    cids = (list(cited_chunk_ids) if cited_chunk_ids is not None
            else [c["chunk_id"] for c in answer.citations if c.get("chunk_id") is not None])
    cids = sorted({int(x) for x in cids if x is not None})
    if not cids:
        return False  # nothing to version/validate ⇒ do not cache
    try:
        versions = fetch_chunk_versions(conn, tenant_id, cids)
    except Exception as exc:  # noqa: BLE001 — DB fault at write ⇒ skip caching
        logger.debug("answer_cache: put version stamp failed: %s", exc)
        return False
    if len(versions) != len(cids):
        return False  # a cited chunk is not ready / missing ⇒ do not cache

    norm = normalize_question(question)
    entry = dataclasses.replace(
        answer, cited_chunk_ids=tuple(v.chunk_id for v in versions),
        chunk_versions=tuple(versions), created_at=time.time(),
    )
    lk = lookup_key(tenant_id, norm, scope_id)
    ttl = _ttl()
    try:
        client.setex(lk, ttl, entry.to_json(
            signature=make_key(tenant_id, norm, scope_id, versions)))
        for doc_id in sorted({v.document_id for v in versions}):
            # Bounded reverse index (R-17): size-capped + TTL'd via the shared helper
            # so a hot doc's doc→keys SET can never grow into an unbounded bigkey.
            _cache.reverse_index_add(client, _doc_index_key(tenant_id, doc_id), lk,
                                     ttl=ttl + _INDEX_TTL_BUFFER)
        if _semantic_enabled():
            from .answer_cache_semantic import index_entry

            index_entry(client, tenant_id=tenant_id, scope_id=scope_id,
                        lookup_key=lk, question=question, ttl=ttl)
    except Exception as exc:  # noqa: BLE001 — a cache write fault must not break the turn
        logger.debug("answer_cache: put store failed: %s", exc)
        return False
    return True


def evict_documents(tenant_id: str, document_ids: Sequence[int]) -> int:
    """Invalidate every cached answer that cited any of ``document_ids`` (R-3,
    for Stage-2 supersede/archive/conflict hooks). Returns the number of entries
    dropped. Fail-safe: Redis down ⇒ 0, never raises."""
    client = _redis()
    if client is None:
        return 0
    ids = sorted({int(d) for d in document_ids if d is not None})
    if not ids:
        return 0
    removed: set[str] = set()
    try:
        for doc_id in ids:
            dk = _doc_index_key(tenant_id, doc_id)
            removed |= _cache.reverse_index_members(client, dk)
            _cache.reverse_index_drop(client, dk)
        if removed:
            client.delete(*removed)
    except Exception as exc:  # noqa: BLE001 — eviction best-effort
        logger.debug("answer_cache: evict failed: %s", exc)
    return len(removed)


__all__ = [
    "CACHE_SCHEMA_VERSION", "ANSWER_CACHE_TOTAL", "CachedAnswer", "CitedChunk",
    "evict_documents", "fetch_chunk_versions", "get", "lookup_key", "make_key",
    "normalize_question", "put",
]
