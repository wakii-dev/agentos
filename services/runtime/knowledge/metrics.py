"""Prometheus observability for the knowledge / RAG path (Wave B1, R-10).

One latency histogram + one error counter per concern (embedding, retrieval),
mirroring :mod:`services.runtime.metrics.ops_metrics`. Label cardinality is
bounded on purpose — we label by ``backend`` (mock|local) and retrieval ``path``
(pgvector|brute_force|hybrid_vector|hybrid_fts), never by tenant or query text
(that would blow up the time-series count and risk leaking PII into label values).
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from prometheus_client import Counter, Histogram

EMBED_LATENCY = Histogram(
    "agentos_embedding_seconds",
    "Latency of an embedding batch call",
    ["backend"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10],
)
EMBED_ERRORS = Counter(
    "agentos_embedding_errors_total",
    "Errors raised while embedding text",
    ["backend"],
)
RETRIEVAL_LATENCY = Histogram(
    "agentos_retrieval_seconds",
    "Latency of a knowledge retrieval query",
    ["path"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5],
)
RETRIEVAL_ERRORS = Counter(
    "agentos_retrieval_errors_total",
    "Errors raised while retrieving knowledge",
    ["path"],
)

# Serving-tier vector search (ADR-0031). One latency histogram + error counter
# per (backend, namespace) — bounded labels: backend ∈ {pgvector,memory,qdrant},
# namespace ∈ {knowledge,semantic}. Never tenant/worker/query (R-10). This sits
# ABOVE the pgvector|brute_force `path` label so we can compare backends and, at
# nhịp 2, watch the Qdrant cutover.
VECTOR_SEARCH_LATENCY = Histogram(
    "agentos_vector_search_seconds",
    "Latency of a serving-tier vector search",
    ["backend", "namespace"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5],
)
VECTOR_SEARCH_ERRORS = Counter(
    "agentos_vector_search_errors_total",
    "Errors raised by a serving-tier vector search",
    ["backend", "namespace"],
)


@contextmanager
def measure_embedding(backend: str) -> Iterator[None]:
    """Time an embedding batch and count any exception (re-raised, never swallowed)."""
    start = time.perf_counter()
    try:
        yield
    except Exception:
        EMBED_ERRORS.labels(backend=backend).inc()
        raise
    finally:
        EMBED_LATENCY.labels(backend=backend).observe(time.perf_counter() - start)


@contextmanager
def measure_retrieval(path: str) -> Iterator[None]:
    """Time a retrieval query on a given ``path``.

    ``path`` ∈ pgvector | brute_force (legacy vector-only) | hybrid_vector |
    hybrid_fts (the two RRF legs of :mod:`services.runtime.knowledge.hybrid`) |
    hybrid_lexical_support (the lexical-support probe,
    :mod:`services.runtime.knowledge.lexical_leg`).
    """
    start = time.perf_counter()
    try:
        yield
    except Exception:
        RETRIEVAL_ERRORS.labels(path=path).inc()
        raise
    finally:
        RETRIEVAL_LATENCY.labels(path=path).observe(time.perf_counter() - start)


@contextmanager
def measure_vector_search(backend: str, namespace: str) -> Iterator[None]:
    """Time a serving-tier vector search; count any exception (re-raised)."""
    start = time.perf_counter()
    try:
        yield
    except Exception:
        VECTOR_SEARCH_ERRORS.labels(backend=backend, namespace=namespace).inc()
        raise
    finally:
        VECTOR_SEARCH_LATENCY.labels(backend=backend, namespace=namespace).observe(
            time.perf_counter() - start
        )


# Semantic rerank tier over the fused pool (v2 kb-quality-wave-2 R-1, ported by
# kb-v2-port T-3). Labels bounded: ``backend`` ∈ ``rerank.RERANK_BACKENDS`` minus
# ``off``; ``reason`` ∈ :data:`RERANK_DEGRADE_REASONS`, unknown → ``other``.
RERANK_LATENCY = Histogram(
    "agentos_kb_rerank_seconds",
    "Latency of one semantic rerank call over the fused KB candidate pool",
    ["backend"], buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.4, 0.8, 1.5, 2.5, 5])
RERANK_TOTAL = Counter(
    "agentos_kb_rerank_total",
    "Turns whose candidate pool was reordered by the semantic rerank tier", ["backend"])
RERANK_DEGRADED = Counter(
    "agentos_kb_rerank_degraded_total",
    "Turns that kept the fused RRF order because the rerank tier could not run",
    ["reason"])
#: Mirror of ``rerank.DEGRADE_REASONS`` (literal: this module stays import-light).
RERANK_DEGRADE_REASONS = ("config", "endpoint", "shape", "empty", "redaction")


@contextmanager
def measure_rerank(backend: str) -> Iterator[None]:
    """Time one rerank call; observed even on failure, exception propagates."""
    start = time.perf_counter()
    try:
        yield
    finally:
        RERANK_LATENCY.labels(backend=backend).observe(time.perf_counter() - start)


def record_rerank_done(backend: str) -> None:
    RERANK_TOTAL.labels(backend=backend or "unknown").inc()


def record_rerank_degraded(reason: str) -> None:
    RERANK_DEGRADED.labels(
        reason=reason if reason in RERANK_DEGRADE_REASONS else "other").inc()


# KB document ingest (spec kb-policy-chatbot T-3, R-10). ``stage`` is a bounded set
# — activity | fetch | parse | structure | embed | store — never tenant/document/
# collection.
INGEST_LATENCY = Histogram(
    "agentos_kb_ingest_seconds",
    "Latency of a KB document ingest stage",
    ["stage"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120],
)
INGEST_ERRORS = Counter(
    "agentos_kb_ingest_errors_total",
    "Errors raised while ingesting a KB document",
    ["stage", "code"],
)


@contextmanager
def measure_ingest(stage: str) -> Iterator[None]:
    """Time a KB ingest stage; count any exception (re-raised, never swallowed).

    The error label uses the exception CLASS name (bounded by the code paths that
    raise — ``SourceParseError``/``ValueError``/``ObjectKeyError``/driver errors),
    not the message, so cardinality stays bounded and no PII reaches a label.
    """
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - observe-and-RE-RAISE; never swallowed
        INGEST_ERRORS.labels(stage=stage, code=type(exc).__name__).inc()
        raise
    finally:
        INGEST_LATENCY.labels(stage=stage).observe(time.perf_counter() - start)


# KB answer cascade (spec kb-policy-chatbot T-5, R-10; ADR-0048). The share of
# questions stopping at each tier is the EVIDENCE that the cascade saves money —
# ADR-0048 requires it to be measured, not estimated.
#
# Label cardinality is bounded by construction: ``tier`` ∈ the fixed set below and
# ``verdict`` ∈ answered|abstained|verify_failed|needs_scope (the kb_message CHECK
# constraint). Never tenant, user, intent-free-text or question content (R-10).
ANSWER_TIERS = (
    "S_scope",        # stopped at the scope resolver (needs_scope)
    "T0_smalltalk",   # router: greeting / chit-chat
    "T0_out_of_scope",  # router: outside the KB
    "T0_action",      # router: action intent — Phase 2 placeholder
    "T1_faq",         # published FAQ answered verbatim, no LLM
    "T1_gate",        # evidence gate refused before any LLM call
    "T2",             # composer ran (answered or verify_failed)
    "T2_cache",       # verified-answer cache replay (R-1) — a prior T2, 0 GPU tokens
    "G_input",        # platform content guard blocked the input (R-1/R-3)
    "T1_clarify",     # R-31: ask back inside one scope (section ambiguity)
    "S_ask_limit",    # R-31: ask-back budget spent
    "T1_conflict",    # R-25: an open kb_conflict blocked the evidence (TD-0292)
)
# Every ``TIER_*`` constant in ``ai/kb_answer_frames`` MUST be listed above (pinned by
# ``test_s26f_kb_tier_labels``) — an unlisted tier silently folds into ``other``.

ANSWER_TIER_TOTAL = Counter(
    "agentos_kb_answer_tier_total",
    "KB answer turns by cascade tier and verdict",
    ["tier", "verdict"],
)
ANSWER_LATENCY = Histogram(
    "agentos_kb_answer_seconds",
    "End-to-end latency of a KB answer turn, by the tier it stopped at",
    ["tier"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30],
)
ANSWER_ERRORS = Counter(
    "agentos_kb_answer_errors_total",
    "KB answer turns terminated by an error, by error code",
    ["code"],
)


def record_answer(tier: str, verdict: str, elapsed_seconds: float) -> None:
    """Record one completed KB turn (tier + verdict + latency).

    Unknown tiers are folded into ``other`` rather than creating a new series, so
    a future tier added without updating :data:`ANSWER_TIERS` cannot grow the
    label space unnoticed.
    """
    safe_tier = tier if tier in ANSWER_TIERS else "other"
    ANSWER_TIER_TOTAL.labels(tier=safe_tier, verdict=verdict or "unknown").inc()
    ANSWER_LATENCY.labels(tier=safe_tier).observe(max(0.0, float(elapsed_seconds)))


#: TD-0292 (R-25): turns refused because an OPEN ``kb_conflict`` covers their
#: evidence. Unlabelled on purpose — the conflict ids are logged, never a label.
CONFLICT_BLOCKED_TOTAL = Counter(
    "agentos_kb_conflict_blocked_total",
    "KB turns blocked by an open kb_conflict on their evidence (R-25)",
)


def record_conflict_blocked() -> None:
    """Count one turn the conflict gate refused (R-25)."""
    CONFLICT_BLOCKED_TOTAL.inc()


def record_answer_error(code: str) -> None:
    """Count a KB turn that ended as ``event: error`` (bounded error codes)."""
    ANSWER_ERRORS.labels(code=code or "UNKNOWN").inc()


# Per-tenant SLO latency (spec enterprise-scale-25k R-1/R-2/R-4, R-14 T-8). These
# sit at the HTTP/SSE BOUNDARY (``routes_kb_chat``), NOT inside the cascade, so they
# measure what the USER actually experienced — the time to the first visible SSE
# frame (R-1 TTFT) and the full turn (R-2) — and they carry the ``tenant`` dimension
# the SLO dashboard needs (R-14 "per tenant"). This is DELIBERATELY distinct from
# ``agentos_kb_answer_seconds`` above (tier-only, cascade-internal, no tenant): that
# one measures the engine, these measure the delivered experience. Stage 2 wires the
# recorders into the route (this module does NOT import or edit the route).
#
# Label cardinality is bounded BY CONSTRUCTION:
#   * ``tenant`` ∈ :data:`KNOWN_TENANTS` + ``"other"`` — the chain list is a closed
#     2-set; an unknown/absent tenant folds to ``"other"`` (never the raw value), so
#     a malformed token can never grow the series space. Tenant is a routing
#     attribute (the Keycloak ``chain`` claim), not PII.
#   * ``tier``   ∈ :data:`ANSWER_TIERS` + ``"other"`` (same closed set as record_answer).
#   * ``code``   = a short error code (``STREAM_FAILED`` / the error-frame ``error``),
#     NEVER a message — same discipline as :func:`record_answer_error`.
# Never user, question, conversation id, or any free text (R-10 / rules §6.7).

#: Canonical tenant (chain) ids — mirrors ``migrations.teams_tenant_backfill.
#: _VALID_CHAINS`` / ``runtime.tenant_registry`` (the SoT). Kept as a literal tuple
#: here so this metrics module stays import-light (no DB / registry import on the
#: scrape path); unknowns fold to ``"other"`` to keep the label space closed.
KNOWN_TENANTS = ("fptshop", "long_chau")

FIRST_FRAME_LATENCY = Histogram(
    "agentos_kb_first_frame_seconds",
    "Time from KB turn start to the first user-visible SSE frame (R-1 TTFT)",
    ["tenant", "tier"],
    buckets=[0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0],
)
TURN_LATENCY = Histogram(
    "agentos_kb_turn_seconds",
    "End-to-end latency of a KB turn as the user experienced it (R-2 full answer)",
    ["tenant", "tier"],
    buckets=[0.1, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 10.0, 15.0, 20.0, 30.0, 60.0],
)
TURN_ERRORS = Counter(
    "agentos_kb_turn_errors_total",
    "KB turns that ended in a transport/stream error, by tenant + error code (R-4)",
    ["tenant", "code"],
)


def _safe_tier(tier: str) -> str:
    """Fold an unknown tier into ``other`` so the label space stays closed.

    Mirrors the inline fold in :func:`record_answer`; kept as a named helper for the
    SLO recorders below (and so a tier added without updating :data:`ANSWER_TIERS`
    cannot grow the series space unnoticed)."""
    return tier if tier in ANSWER_TIERS else "other"


def _safe_tenant(tenant: str | None) -> str:
    """Fold an unknown/absent tenant into ``other`` (bounded label, R-10)."""
    return tenant if tenant in KNOWN_TENANTS else "other"


def record_first_frame(tenant: str | None, tier: str, elapsed_seconds: float) -> None:
    """Observe time-to-first-frame (R-1 TTFT). ``tier`` = the tier the turn stopped at."""
    FIRST_FRAME_LATENCY.labels(
        tenant=_safe_tenant(tenant), tier=_safe_tier(tier)
    ).observe(max(0.0, float(elapsed_seconds)))


def record_turn(tenant: str | None, tier: str, elapsed_seconds: float) -> None:
    """Observe the full user-visible turn latency (R-2)."""
    TURN_LATENCY.labels(
        tenant=_safe_tenant(tenant), tier=_safe_tier(tier)
    ).observe(max(0.0, float(elapsed_seconds)))


def record_turn_error(tenant: str | None, code: str) -> None:
    """Count a turn that ended in a transport/stream error (R-4 error rate)."""
    TURN_ERRORS.labels(tenant=_safe_tenant(tenant), code=code or "UNKNOWN").inc()


class KbTurnTimer:
    """Stateful SLO timer for ONE KB SSE turn — the Stage-2 wiring handle for
    ``routes_kb_chat`` (the route calls this; the route is NOT edited here).

    The route cannot label the first-frame histogram at emit time because the
    cascade TIER is only known at the ``done`` frame. So the timer CAPTURES the
    first-frame elapsed on :meth:`mark_first_frame` and DEFERS the histogram
    observation to :meth:`finish`, when the tier is known::

        timer = KbTurnTimer(tenant_of(p))
        ...                                   # for each SSE frame yielded:
        timer.mark_first_frame()              #   (no-op after the first call)
        ...
        timer.finish(done_data["tier"])       # on the done frame
        # or, on an error frame / torn stream:
        timer.error("STREAM_FAILED")

    Holds NO request/PII state — only a monotonic start, the first-frame elapsed,
    and the already-bounded tenant — so it is safe to keep for the turn's lifetime.
    """

    __slots__ = ("_tenant", "_start", "_first_frame_elapsed")

    def __init__(self, tenant: str | None) -> None:
        self._tenant = _safe_tenant(tenant)
        self._start = time.perf_counter()
        self._first_frame_elapsed: float | None = None

    def mark_first_frame(self) -> None:
        """Record (once) the moment the first user-visible frame is emitted."""
        if self._first_frame_elapsed is None:
            self._first_frame_elapsed = time.perf_counter() - self._start

    def finish(self, tier: str) -> None:
        """Observe first-frame (if marked) + full-turn latency with the resolved ``tier``."""
        safe_tier = _safe_tier(tier)
        if self._first_frame_elapsed is not None:
            FIRST_FRAME_LATENCY.labels(tenant=self._tenant, tier=safe_tier).observe(
                max(0.0, self._first_frame_elapsed))
        TURN_LATENCY.labels(tenant=self._tenant, tier=safe_tier).observe(
            max(0.0, time.perf_counter() - self._start))

    def error(self, code: str) -> None:
        """Count a turn that ended in a transport/stream error (no latency sample)."""
        TURN_ERRORS.labels(tenant=self._tenant, code=code or "UNKNOWN").inc()


# Derived knowledge: generation + the automatic publish gate (spec T-17, R-24;
# ADR-0055). There is NO human approval queue, so the gate's decision mix IS the
# quality signal — ADR-0055 §3.7 requires the rejected-by-reason rate to be a metric.
#
# Labels are bounded by construction: ``proposer`` ∈ mock|llm, ``subject`` ∈
# faq|fact, ``decision`` ∈ published|rejected|retracted|restored|superseded,
# ``reason`` ∈ faq_gate.REASONS (a fixed tuple). Never tenant/document/question.
DERIVE_LATENCY = Histogram(
    "agentos_kb_derive_seconds",
    "Latency of proposing derived knowledge for one document section",
    ["proposer"],
    buckets=[0.001, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30],
)
DERIVE_ERRORS = Counter(
    "agentos_kb_derive_errors_total",
    "Errors raised while proposing derived knowledge, by exception class",
    ["proposer", "code"],
)
#: TD-0287: a section the proposer answered with ZERO faqs and ZERO facts (no error).
#: Errors are counted above; a silent empty answer was invisible until now.
DERIVE_EMPTY_SECTIONS = Counter(
    "agentos_kb_derive_empty_sections_total",
    "Document sections for which the proposer returned no FAQ and no fact",
    ["proposer"],
)
#: TD-0294: documents whose own date could not be proved (so they never auto-supersede).
#: ``reason`` ∈ doc_dates.MISSING_REASONS (fixed tuple) — coverage of the marker list is
#: measured from this before it is extended.
DOC_DATE_MISSING = Counter(
    "agentos_kb_doc_date_missing_total",
    "Documents whose effective/issued date extraction returned none, by reason",
    ["reason"],
)
GATE_DECISION_TOTAL = Counter(
    "agentos_kb_gate_decision_total",
    "Publish-gate decisions on derived knowledge, by subject/decision/reason",
    ["subject", "decision", "reason"],
)


@contextmanager
def measure_derive(proposer: str) -> Iterator[None]:
    """Time one derive call (``proposer`` ∈ mock|llm); count any exception (re-raised)."""
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - observe-and-RE-RAISE; never swallowed
        DERIVE_ERRORS.labels(proposer=proposer, code=type(exc).__name__).inc()
        raise
    finally:
        DERIVE_LATENCY.labels(proposer=proposer).observe(time.perf_counter() - start)


def record_gate_decision(subject: str, decision: str, reason: str = "") -> None:
    """Count one publish-gate outcome. ``reason`` is '' for a clean publish."""
    GATE_DECISION_TOTAL.labels(
        subject=subject or "unknown", decision=decision or "unknown",
        reason=reason or "none",
    ).inc()


# spec kb-doc-faq-lifecycle D-11: one count per FAQ decision; bounded labels (level 1|2, decision,
# catalogue cancel code or "none", origin_kind). Write via faq_quality_metrics.record_decision.
FAQ_DECISION_TOTAL = Counter("agentos_kb_faq_decision_total", "FAQ decisions in the chain",
                             ["level", "decision", "reason_code", "origin_kind"])


# Multisource ingest connectors (spec T-15/T-16, R-19; ADR-0055 §1 "mỗi lần gọi
# ngoài có metric latency + error counter"). Every call to an OUTSIDE system is
# measured here — this is the only observability an operator has on a source that
# quietly stopped answering.
#
# Label cardinality is bounded by construction: ``kind`` ∈ the connector kinds
# (``rest`` today), ``op`` ∈ list|fetch, ``code`` = exception CLASS name,
# ``outcome`` ∈ ``migrations.knowledge_policy_kb_sources.SYNC_OUTCOMES``,
# ``status`` ∈ SYNC_RUN_STATUSES. Never tenant, source id, URL or record content.
CONNECTOR_LATENCY = Histogram(
    "agentos_kb_connector_seconds",
    "Latency of one KB source connector call to an external system",
    ["kind", "op"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60],
)
CONNECTOR_ERRORS = Counter(
    "agentos_kb_connector_errors_total",
    "Errors raised by a KB source connector call, by exception class",
    ["kind", "op", "code"],
)
SYNC_RECORD_TOTAL = Counter(
    "agentos_kb_sync_record_total",
    "External records processed by a KB source sync, by outcome",
    ["outcome"],
)
SYNC_RUN_TOTAL = Counter(
    "agentos_kb_sync_run_total",
    "Completed KB source sync runs, by terminal status",
    ["status"],
)


@contextmanager
def measure_connector(kind: str, op: str) -> Iterator[None]:
    """Time one external connector call; count any exception (re-raised).

    ``op`` ∈ list | fetch. Latency is observed even on failure (a timeout IS the
    measurement that matters), and the error class is counted before the re-raise.
    """
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - observe-and-RE-RAISE; never swallowed
        CONNECTOR_ERRORS.labels(kind=kind, op=op, code=type(exc).__name__).inc()
        raise
    finally:
        CONNECTOR_LATENCY.labels(kind=kind, op=op).observe(time.perf_counter() - start)


def record_sync_outcome(outcome: str, count: int = 1) -> None:
    """Count ``count`` records that ended with ``outcome`` (new/updated/unchanged/
    archived/failed). A zero/negative count is a no-op so a report can be fed in
    wholesale without the caller filtering empty buckets."""
    if count > 0:
        SYNC_RECORD_TOTAL.labels(outcome=outcome or "unknown").inc(count)


def record_sync_run(status: str) -> None:
    """Count one finished sync run (ok / partial / failed)."""
    SYNC_RUN_TOTAL.labels(status=status or "unknown").inc()
