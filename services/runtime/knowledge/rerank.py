"""Semantic rerank tier over the FUSED KB candidate pool (spec kb-quality-wave-2 R-1).

Ported from v2 ``frt-aix-bo`` @ ``a51e47ba`` by spec ``kb-v2-port`` T-8 (R-5). v3
deltas: env/metric prefix ``agentos_``; config from ``services.api.config_tunables``
via the KB settings store; the HTTP wire goes through the canonical gateway
(:mod:`rerank_adapters`). The TEI backend was first dropped (card #2 serves
``BAAI/bge-reranker-v2-m3`` on vLLM, ADR-0082) and restored by kb-v2-port S4 for v2
parity: kind's Marketplace key has no rerank entitlement, so the local lane runs TEI
on the dev machine exactly as v2 local does (a kind-only host-reranker Service, removed
with kind in GitLab #1588; dev EKS sets no rerank backend — ``values-dev-eks.yaml``).

**Why a tier and not a better query.** Reciprocal Rank Fusion scores a candidate
from its RANK POSITION in each leg, never from how well the passage answers the
question: the lexical leg ranks by ``ts_rank_cd`` cover density and the vector leg
by cosine distance, so a passage that *contains the answer* can sit at fused rank
6–20 behind look-alikes of the same tenant and be cut by ``top_n = 5`` before any
composer sees it (failure group N1; the same conflation family as TD-0329/TD-0330,
measured again on the wave-2 benchmark: 16 of 105 graded turns cited the wrong
document of the asker's own tenant). Reliability therefore comes from an EXTRA
deterministic ranking stage in the harness — a cross-encoder that reads
``(question, passage)`` together — not from instructing the model better (rules
§0 invariant 2).

**Where it runs — exactly one place.** :func:`rerank_hits` is called from
:func:`services.runtime.knowledge.hybrid._fuse`, AFTER tenant precedence
(ADR-0074, v2 0067, D-2 is a visibility/dedup rule and stays authoritative) and
**immediately BEFORE the ``top_n`` cut**. One insertion point serves both the
chatbot and the MCP ``knowledge.search`` tool, so ACL/lifecycle filtering (all of
it in SQL, upstream) and the ranking order can never diverge between the two
surfaces. Nothing here queries the DB, widens the pool or adds a candidate: it
only REORDERS rows the legs already produced and annotates two additive keys.

**Backends — pure config, no code edit to change model (ADR-0057).**

=========  ====================================================================
``off``    no-op; the fused RRF order reaches the cut byte-identically (default)
``mock``   deterministic lexical-semantic PROXY, bench/CI only — see
           :class:`MockRerankProvider`; NOT representative of model quality
``vllm``   self-hosted vLLM ``POST {base}/rerank`` (Cohere/Jina shape) — card #2
``tei``    self-hosted HF text-embeddings-inference ``POST {base}/rerank`` — kind/CPU
=========  ====================================================================

Both HTTP shapes (vLLM ``documents`` → ``results[].relevance_score``; TEI ``texts`` →
bare ``[{index, score}]``) live in
:mod:`rerank_adapters`; this module owns the Protocol, the backend choice, the budget
and the failure policy. There is deliberately **no external provider**: a reranker outage must
never silently send company text to an outside API (rules §4.1), so the only
fallback is the fused order we already have.

**Failure policy — fail loud, degrade to resolvable.** Any reranker fault
(unreachable endpoint, timeout, unparsable body, wrong result length) counts
``agentos_kb_rerank_degraded_total{reason}``, logs, and returns the input list
UNCHANGED, so the turn still answers from the RRF order (V-18). A *mis-deploy*
(backend switched on with no ``AGENTOS_RERANK_BASE_URL``) is logged at ERROR with
``reason="config"`` — there is no localhost default, mirroring
``config_llm._LLM_NO_DEFAULT_BASE_URL_TIERS`` — while still degrading, because
taking the chatbot down is the worse failure. The one thing this module may never
do is return a *wrongly ordered* pool silently: every reorder is recorded in the
hit itself (:data:`SCORE_KEY` / :data:`RANK_KEY`).

Modelled on :mod:`services.runtime.knowledge.embedding` (Protocol + config-chosen
backend + provider cache + fail-loud on a missing dependency, no silent fallback).
"""
from __future__ import annotations

import logging
import threading
from typing import Any, Protocol, runtime_checkable

# ONE owner for the Vietnamese normalisation the lexical rule already defines
# (rules §6.4 DRY): ``_ascii_fold`` is the Python mirror of SQL ``kb_unaccent`` and
# ``_TRIM_CHARS`` the punctuation trim, both of which the mock proxy must match
# token-for-token to be comparable with the lexical leg. Imported rather than
# copied; a second fold would drift from ``kb_chunk.tsv``.
from .lexical_leg import _ascii_fold, _TRIM_CHARS, fts_query_text
from .metrics_extra import RERANK_QUERY_FOLD

logger = logging.getLogger(__name__)

#: Accepted ``AGENTOS_RERANK_BACKEND`` values. Anything else is a mis-deploy.
RERANK_BACKENDS = ("off", "mock", "vllm", "tei")

#: Why a turn kept the fused order. Closed set = bounded metric label (rules §6.7).
#:   ``config``   — backend on, endpoint/backend misconfigured (ERROR; mis-deploy)
#:   ``endpoint`` — transport/HTTP/timeout fault talking to the reranker
#:   ``shape``    — a 2xx body that does not match the documented contract
#:   ``empty``    — nothing to score (every candidate passage was blank)
DEGRADE_REASONS = ("config", "endpoint", "shape", "empty", "redaction")

#: Additive hit keys. Deliberately NOT ``rerank_score``/``rerank_rank``: those are
#: owned by the LEGACY vector-only path (``retrieve._cross_encoder_rerank``, which
#: ADR-0047 §2 retired despite its name) and are read by ``citations.py:21`` and
#: ``_builder_v3_helpers.py:186``. Reusing them would make a legacy consumer silently
#: read a different tier's number (boundary contract, spec §8.5).
SCORE_KEY = "semantic_rerank_score"
RANK_KEY = "semantic_rerank_rank"

#: Mock proxy weights. Query COVERAGE dominates (how much of the question this
#: passage accounts for) with a smaller PROXIMITY term (adjacent query pairs kept
#: together), because that is the axis RRF is blind to — not a tuned model.
_COVERAGE_WEIGHT = 0.75
_PROXIMITY_WEIGHT = 0.25

#: Which script the rerank payload went out in (R-6): ``folded`` = the question was
#: typed WITHOUT diacritics, so both sides were sent accent-folded; ``as_typed``
#: otherwise. Declared once in :mod:`metrics_extra` (kb-v2-port T-3), counted here
#: once per rerank ATTEMPT at the payload build (imported at the top as
#: ``RERANK_QUERY_FOLD``).


class RerankConfigError(ValueError):
    """The configured rerank backend cannot be built (unknown id / no base_url).

    A deploy-time fault, never a transient one: raised by :func:`get_rerank_provider`
    so a startup probe or a test sees it, and converted to a ``reason="config"``
    degrade (logged at ERROR) by :func:`rerank_hits` so a mis-deploy does not take
    answering down with it."""


@runtime_checkable
class RerankProvider(Protocol):
    """Structural contract every rerank backend honours.

    ``score`` returns ONE float per input passage **in input order** — the caller
    pairs scores with hits positionally, so an adapter talking to a server that
    reorders or drops results must restore the input order itself (both documented
    wire shapes carry an ``index`` for exactly that). Higher = more relevant; the
    absolute scale is irrelevant (only the order is used).
    """

    backend: str
    model_id: str

    def score(self, query: str, passages: list[str]) -> list[float]:
        ...


def _content_tokens(text: str) -> list[str]:
    """Accent-folded content tokens, in the lexical leg's own normalized space.

    Same pipeline as the lexical leg (question-filler words dropped by
    :func:`fts_query_text`, punctuation trimmed, diacritics folded), so a mock
    score and a ``ts_rank_cd`` score are computed over comparable tokens.
    """
    kept = fts_query_text(text or "")
    out: list[str] = []
    for token in kept.split():
        folded = _ascii_fold(token).strip(_TRIM_CHARS)
        if folded:
            out.append(folded)
    return out


def _bigrams(tokens: list[str]) -> set[tuple[str, str]]:
    """Adjacent token pairs — the proximity signal of the mock proxy."""
    return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}


class MockRerankProvider:
    """Deterministic **lexical-semantic proxy** — bench/CI only, NOT model quality.

    Scores ``0.75 × query-coverage + 0.25 × bigram-proximity``: the share of the
    question's distinct content tokens the passage contains, plus the share of the
    question's adjacent token pairs it keeps adjacent. Dependency-free, stable and
    reproducible run to run, so the hermetic benchmark lane can measure *that the
    tier is wired and cuts after it* (V-1 red-when-removed) without a GPU.

    **Honest limits — do not read a gain here as a model result.**

    * It is LEXICAL. It cannot see a synonym ("tăng lương" ⇄ "lên lương"), an
      abbreviation, or a paraphrase with no shared surface form — exactly the
      benchmark shapes a real cross-encoder is expected to win. Conversely its
      coverage term is a signal RRF lacks, so it CAN move a passage that answers a
      long question above a dense look-alike.
    * It is NOT a bake-off candidate. Choosing between
      ``BAAI/bge-reranker-v2-m3`` and ``Qwen3-Reranker-0.6B`` (B-1) requires the
      real-embedding lane through ingress (spec §7.1 / stage 5); this backend's
      numbers say nothing about either model.
    * The mock embedding backend makes the vector leg hash noise, so on that lane
      the pool this reranks is mostly the lexical leg's own candidates.
    """

    backend = "mock"
    model_id = "mock-lexical-proxy"

    def score(self, query: str, passages: list[str]) -> list[float]:
        q_tokens = _content_tokens(query)
        if not q_tokens:
            return [0.0] * len(passages)
        q_set, q_bigrams = set(q_tokens), _bigrams(q_tokens)
        return [self._score_one(q_set, q_bigrams, p) for p in passages]

    @staticmethod
    def _score_one(
        q_set: set[str], q_bigrams: set[tuple[str, str]], passage: str,
    ) -> float:
        p_tokens = _content_tokens(passage)
        if not p_tokens:
            return 0.0
        coverage = len(q_set & set(p_tokens)) / len(q_set)
        proximity = (len(q_bigrams & _bigrams(p_tokens)) / len(q_bigrams)
                     if q_bigrams else 0.0)
        # Rounded so two passages with arithmetically equal signals compare EQUAL
        # and keep the fused order (the sort is stable) instead of being split by
        # float noise.
        return round(_COVERAGE_WEIGHT * coverage + _PROXIMITY_WEIGHT * proximity, 9)


# ── Factory ──────────────────────────────────────────────────────────────────
# Cache keyed by (backend, base_url, model, timeout_s) so a monkeypatched env in tests yields
# a fresh provider (different key) without an explicit reset, while production
# reuses one warm client. Mirrors ``embedding._provider_cache``.
_provider_cache: dict[tuple[str, str, str, float], RerankProvider] = {}
_cache_lock = threading.Lock()


def get_rerank_provider() -> RerankProvider | None:
    """The configured rerank provider, or ``None`` when the tier is ``off``.

    Raises :class:`RerankConfigError` for an unknown backend id or an HTTP backend
    with no ``AGENTOS_RERANK_BASE_URL`` — deliberately NOT falling back to a
    localhost guess (a tier believed live while pointing at a host that serves no
    reranker is the failure ``_LLM_NO_DEFAULT_BASE_URL_TIERS`` exists to prevent).
    """
    # Initialise the config home first, so a process whose very first config touch is
    # a retrieval call (worker entrypoint, ops CLI) never meets a partially-initialised
    # config module (v2 lesson; pinned by the fresh-interpreter test).
    import services.api.config  # noqa: F401 - initialise the config home first

    from services.api.config_tunables import get_rerank_base_url

    from ..kb_settings_store import effective  # DB override → env seed (R-23)

    backend = str(effective("kb.rerank.backend"))
    if backend == "off":
        return None
    if backend not in RERANK_BACKENDS:
        raise RerankConfigError(
            f"unknown rerank backend={backend!r} (expected one of {RERANK_BACKENDS})")
    base_url, model = get_rerank_base_url(), str(effective("kb.rerank.model"))
    # The timeout is baked into the provider, so it is part of the key: an admin edit
    # builds a fresh provider instead of the cached one keeping the old budget.
    timeout_s = float(effective("kb.rerank.timeout_s"))
    key = (backend, base_url, model, timeout_s)
    cached = _provider_cache.get(key)
    if cached is not None:
        return cached
    with _cache_lock:
        cached = _provider_cache.get(key)
        if cached is not None:
            return cached
        if backend == "mock":
            provider: RerankProvider = MockRerankProvider()
        else:
            from .rerank_adapters import http_rerank_provider

            provider = http_rerank_provider(backend, base_url=base_url, model=model,
                                            timeout_s=timeout_s)
        _provider_cache[key] = provider
        return provider


def reset_provider_cache() -> None:
    """Test hook: drop cached providers so a changed backend takes effect."""
    with _cache_lock:
        _provider_cache.clear()


def _degrade(reason: str, detail: object, *, fault: BaseException | None = None,
             provider: RerankProvider | None = None) -> None:
    """Count + log one fall-back to the fused order (never raises).

    ``fault`` = a COMPONENT fault (config / endpoint / shape) — it is also recorded in
    :mod:`component_health` so the Dashboard AI health card turns red (R-6) instead of
    the fault living only in a per-turn warning. ``empty``/``redaction`` are about the
    turn's input, not the reranker, and pass no fault."""
    from . import component_health
    from .metrics import record_rerank_degraded

    record_rerank_degraded(reason)
    if fault is not None:
        component_health.note_fault(
            "rerank", fault, backend=getattr(provider, "backend", ""),
            model=getattr(provider, "model_id", ""), source="turn")
    if reason == "config":  # a mis-deploy: louder than a transient fault
        logger.error("kb rerank DISABLED by config fault (%s); keeping RRF order", detail)
    else:
        logger.warning("kb rerank degraded (%s: %s); keeping RRF order", reason, detail)


def _is_unaccented(text: str) -> bool:
    """True when ``text`` carries no Vietnamese diacritic (and no ``đ``).

    Decided BY THE FOLD ITSELF — a string is unaccented exactly when folding it
    changes nothing but case — so the predicate and the transform can never
    disagree about what "accented" means, and there is no second character table
    to keep in sync with ``kb_unaccent``.

    A PARTIALLY accented question ("đi làm som") is therefore *accented* and is
    sent unchanged, which is what R-6 asks for ("chỉ khi câu hỏi không dấu"): the
    user demonstrably has a Vietnamese keyboard, so the diacritics they did type
    are signal, not noise.
    """
    return _ascii_fold(text) == text.lower()


def _fold_payload_if_unaccented(
    query_text: str, passages: list[str],
) -> tuple[str, list[str]]:
    """The ``(query, passages)`` actually sent over the wire (R-6).

    **Why both sides or neither.** A cross-encoder scores ``(question, passage)``
    JOINTLY, and the corpus is written WITH diacritics. A question typed "nghi phep
    nam" therefore arrives as a different script from every passage it is compared
    against, and folding only the question would make the pair *more* mismatched,
    not less. Folding both puts the pair back into one script — exactly the
    normalisation the lexical leg already gets server-side for free (its tsvector
    and its query both go through ``kb_unaccent``, :func:`lexical_leg.or_tsquery`),
    which is why an unaccented question still RETRIEVES accented text today but
    ranks it badly once the tier re-scores the pool (spec G5(b)).

    **Why only when the question is unaccented.** Folding is lossy in Vietnamese —
    distinct words collapse onto one syllable ("tăng"/"tặng" → "tang", the same
    conflation :data:`lexical_leg.UBIQUITOUS_SYLLABLES` reasons about) — so an
    accented question, already in the corpus's script, keeps every mark it came
    with. The fold is a recovery for a script mismatch, never a default.

    **What this never touches.** Only the REQUEST payload. ``passages`` is a list
    of local strings built by :func:`_passage`; the hit dicts (and therefore the
    answer's quote, its citation and the UI) keep their original diacritics —
    :func:`rerank_hits` writes nothing back but :data:`SCORE_KEY` /
    :data:`RANK_KEY`. Folding also runs AFTER the per-passage char cap, so it can
    only ever shrink what the cap already bounded.
    """
    if not _is_unaccented(query_text):
        RERANK_QUERY_FOLD.labels(mode="as_typed").inc()
        return query_text, passages
    RERANK_QUERY_FOLD.labels(mode="folded").inc()
    return _ascii_fold(query_text), [_ascii_fold(p) for p in passages]


def _passage(hit: dict[str, Any], max_chars: int) -> str:
    """The text handed to the reranker for one hit, length-capped.

    The section label is prepended because a chunk's own text often does not repeat
    the topic it sits under ("Điều 7. …" under "Chế độ nghỉ phép"), and the cap is a
    COST bound (tokens per pair) applied before the wire, per spec D-1.
    """
    label = str(hit.get("section_path") or "").strip()
    text = str(hit.get("text") or "").strip()
    joined = f"{label}\n{text}" if label else text
    return joined[:max_chars]


def _redacted(text: str) -> str:
    """``text`` through the canonical redactor + shared capture policy (the policy the
    KB turn's ``TurnRedaction`` uses). Raises on any fault — the caller degrades."""
    from ..ai.gateway import capture_spec_policy
    from ..ai.redactor import Redactor

    redacted, _map = Redactor().redact(text, capture_spec_policy())
    return str(redacted)


def rerank_hits(
    hits: list[dict[str, Any]], *, query_text: str,
) -> list[dict[str, Any]]:
    """Reorder the fused pool by semantic relevance. **Never raises into retrieval.**

    Returns ``hits`` unchanged — same objects, same order — when the tier is off,
    when there is nothing to rerank, or when the reranker fails for any reason, so
    the caller's ``top_n`` cut then sees exactly the pre-R-1 RRF order
    (degrade-to-resolvable, V-18).

    Only the first ``AGENTOS_RERANK_TOP_K`` candidates are scored (the fused pool
    can hold up to both legs' ``top_k``): that bounds the cost per turn, and a
    candidate the fusion placed beyond the budget is neither promoted nor lost — the
    tail keeps its relative order behind the reranked head.

    A question typed without diacritics is sent — with its passages — accent-folded
    (R-6, :func:`_fold_payload_if_unaccented`); the hits themselves, and therefore
    every quoted/cited string, are never rewritten.
    """
    if len(hits) < 2 or not (query_text or "").strip():
        return hits
    try:
        provider = get_rerank_provider()
    except Exception as exc:  # noqa: BLE001 - resolving a provider is a DEPLOY fault
        # Includes RerankConfigError (unknown backend / no base_url) and anything
        # else resolution can hit (a bad config module import, a broken client
        # construction). All of it is "this deployment cannot rerank", which is
        # loud + degraded — never an exception raised into a user's turn.
        _degrade("config", f"{type(exc).__name__}: {exc}",
                 fault=exc if isinstance(exc, ValueError) else RerankConfigError(str(exc)))
        return hits
    if provider is None:
        return hits

    from ..kb_settings_store import effective  # DB override → env seed (R-23)
    from .metrics import measure_rerank, record_rerank_done

    budget = int(effective("kb.rerank.top_k"))
    head, tail = hits[:budget], hits[budget:]
    max_chars = int(effective("kb.rerank.max_doc_chars"))
    passages = [_passage(h, max_chars) for h in head]
    if not any(passages):
        _degrade("empty", f"{len(head)} candidates with no text")
        return hits
    try:
        # §4.6: the user's words leave for the rerank backend only REDACTED (the
        # backend may be external, TD-0709). Passages are KB documents (B: TD-0709).
        # Fail-closed: a redaction fault skips rerank — never the raw question.
        safe_query = _redacted(query_text)
    except Exception as exc:  # noqa: BLE001 - observed + degraded, never re-raised
        _degrade("redaction", type(exc).__name__)
        return hits
    wire_query, wire_passages = _fold_payload_if_unaccented(safe_query, passages)
    try:
        with measure_rerank(provider.backend):
            scores = provider.score(wire_query, wire_passages)
    except Exception as exc:  # noqa: BLE001 - observed + degraded, never re-raised
        from .rerank_adapters import RerankWireError  # lazy: adapters import this module

        # A malformed body is a SHAPE fault (the backend answered), not an outage.
        reason = "shape" if isinstance(exc, RerankWireError) else "endpoint"
        _degrade(reason, f"{type(exc).__name__}: {exc}", fault=exc, provider=provider)
        return hits
    if len(scores) != len(head):
        from .rerank_adapters import RerankWireError

        _degrade("shape", f"got {len(scores)} scores for {len(head)} passages",
                 fault=RerankWireError("wrong result length"), provider=provider)
        return hits

    for hit, score in zip(head, scores):
        hit[SCORE_KEY] = float(score)
    # Stable sort on the score ALONE: candidates the reranker cannot separate keep
    # the fused order, so the tier can only ever add an opinion, never scramble one.
    reordered = sorted(head, key=lambda h: -h[SCORE_KEY])
    for position, hit in enumerate(reordered, start=1):
        hit[RANK_KEY] = position
    record_rerank_done(provider.backend)
    from . import component_health

    component_health.note_ok("rerank", backend=provider.backend,
                             model=getattr(provider, "model_id", ""), source="turn")
    return reordered + tail


__all__ = [
    "DEGRADE_REASONS", "RANK_KEY", "RERANK_BACKENDS", "RERANK_QUERY_FOLD",
    "SCORE_KEY", "MockRerankProvider", "RerankConfigError", "RerankProvider",
    "get_rerank_provider", "rerank_hits", "reset_provider_cache",
]
