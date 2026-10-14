"""Minimal semantic hit for the answer cache (spec R-4; OFF by default — OQ-1).

Exact-key lookup (``answer_cache.get``) covers the common replay. This adds an
OPTIONAL soft hit: when ``answer_cache_semantic_enabled`` is on, a question with
no exact entry can still reuse a stored answer whose question embedding is within
``answer_cache_semantic_tau`` (default 0.97) **in the same scope**. It is kept
deliberately small — candidate set bounded, cosine in pure Python — and the
caller (``answer_cache.get``) still re-validates the matched entry's cited chunk
versions AND re-runs the per-asker ACL before serving, so a semantic match can
never bypass freshness or visibility (R-2/R-3). Split from ``answer_cache`` to
keep both files inside the 500-LOC budget.

The embedding comes through the :func:`_embed` seam (default
``knowledge.faq_store.embed_question`` — the same e5 ``query:`` vector retrieval
uses, fail-safe → ``None``). A missing embedding ⇒ no semantic hit, never an error.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from services.runtime import cache as _cache
from services.runtime import redis_keys as rk

logger = logging.getLogger("agentops.runtime.ai.answer_cache_semantic")

#: Hard cap on candidates scanned per lookup — the scope set is small in practice
#: and this is an off-by-default path, but the bound keeps a pathological scope
#: from turning one miss into a huge cosine sweep. (The index SET itself is bounded
#: at write time by the shared reverse-index helper — R-17.)
_MAX_CANDIDATES = 50


def _scope_tok(scope_id: int | None) -> str:
    return "-" if scope_id is None else str(int(scope_id))


def _sem_index_key(tenant_id: str, scope_id: int | None) -> str:
    return rk.answer_semantic_index_key(tenant_id, _scope_tok(scope_id))


def _emb_key(lookup_key: str) -> str:
    return rk.answer_embedding_key(lookup_key)


def _tau() -> float:
    from services.api.config import settings

    return float(getattr(settings, "answer_cache_semantic_tau", 0.97))


def _embed(question: str) -> list[float] | None:
    """Query embedding, or ``None`` on any provider failure (test seam)."""
    try:
        from services.runtime.knowledge.faq_store import embed_question

        return embed_question(question)
    except Exception as exc:  # noqa: BLE001 — embedding best-effort; no vector ⇒ no semantic hit
        logger.debug("answer_cache_semantic: embed failed: %s", exc)
        return None


def _cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two equal-length vectors; 0.0 on a degenerate input."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = na = nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / ((na ** 0.5) * (nb ** 0.5))


def index_entry(client: Any, *, tenant_id: str, scope_id: int | None,
                lookup_key: str, question: str, ttl: int) -> None:
    """Record the entry's question embedding so a near-duplicate can find it.

    Called by ``answer_cache.put`` only when semantic is enabled. Best-effort: a
    failed embed/write just means this entry is reachable by exact key only.
    """
    vec = _embed(question)
    if not vec:
        return
    try:
        client.setex(_emb_key(lookup_key), int(ttl), json.dumps([float(x) for x in vec]))
        # Bounded semantic index (R-17): size-capped + TTL'd via the shared helper.
        _cache.reverse_index_add(client, _sem_index_key(tenant_id, scope_id), lookup_key,
                                 ttl=int(ttl) + rk.ANSWER_INDEX_TTL_BUFFER_S)
    except Exception as exc:  # noqa: BLE001 — index write best-effort
        logger.debug("answer_cache_semantic: index failed: %s", exc)


def semantic_lookup(client: Any, *, tenant_id: str, question_normalized: str,
                    question: str, scope_id: int | None):
    """Best entry whose question embedding is ≥ τ within the same scope.

    Returns ``(lookup_key, CachedAnswer)`` or ``None``. Does NOT re-validate
    versions / ACL — that is the caller's job (``answer_cache.get``). Fail-safe:
    any fault ⇒ ``None``.
    """
    from .answer_cache import CachedAnswer

    qvec = _embed(question or question_normalized)
    if not qvec:
        return None
    tau = _tau()
    sk = _sem_index_key(tenant_id, scope_id)
    members = list(_cache.reverse_index_members(client, sk))

    best_key: str | None = None
    best_sim = tau  # must strictly reach τ to win
    for lk in members[:_MAX_CANDIDATES]:
        try:
            emb_raw = client.get(_emb_key(lk))
        except Exception:  # noqa: BLE001 — skip a candidate we cannot read
            continue
        if not emb_raw:
            # Entry/embedding gone (evicted/expired) — drop the dangling member.
            _cache.reverse_index_remove(client, sk, lk)
            continue
        try:
            vec = json.loads(emb_raw if isinstance(emb_raw, str) else emb_raw.decode())
        except (TypeError, ValueError):
            continue
        sim = _cosine(qvec, vec)
        if sim >= best_sim:
            best_sim = sim
            best_key = lk

    if best_key is None:
        return None
    try:
        raw = client.get(best_key)
    except Exception:  # noqa: BLE001
        return None
    if not raw:
        return None
    entry = CachedAnswer.from_json(raw if isinstance(raw, str) else raw.decode())
    if entry is None:
        return None
    return best_key, entry


__all__ = ["index_entry", "semantic_lookup"]
