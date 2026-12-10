"""ONE structured diagnosis per KB turn — the :class:`TurnTrace` (spec ``kb-learning-loop`` T-1, R-1).

Harness component 6 (Observability). Before this, WHY a turn stopped was a single
``reason`` string on ``kb_unanswered``; finding out what retrieval, the FAQ tier and
the gates actually saw meant re-running the cascade by hand in a pod (RCA
2026-10-29). The cascade now carries one trace, filled by the stages as they run,
and the trace is the single source of truth every later consumer reads
(``kb_unanswered.diagnosis`` in T-2, grouping rules R-2, the nightly replay R-3).

**Where it lives.** ``turn.trace`` — a plain attribute on the
:class:`~services.runtime.ai.kb_answer_frames.KbTurn` (same parking shape as
``kb_turn_outcome._INFRA_ATTR``: the field belongs on ``KbTurn``, whose module sits
at its LOC budget). :func:`trace_of` is the only accessor; it attaches an empty
trace on first use, so a ``KbTurn`` built anywhere (a test, a diagnostic script)
traces for free. **Contract for T-2:** by the time
``kb_answer_frames.refuse`` writes the ``kb_unanswered`` row, ``turn.trace.stop`` is
set (the cascade calls :meth:`TurnTrace.stop` *before* the refusal door), so the
writer only has to persist ``trace_of(turn).to_dict()``.

**Redaction-safe by construction.** The recorders below take domain objects and
copy ids, scores, enums and counts — never passage text, titles, labels or the
question. :meth:`TurnTrace.to_dict` then re-checks every leaf: numbers and booleans
pass, a string passes only if it is an identifier (:data:`_ENUM_RE`: ASCII, no
spaces, ≤ 64 chars) — anything else becomes ``"<dropped>"``. Vietnamese prose cannot
match, so even a recorder bug cannot write text into the diagnosis column. The
question is represented only by length, word count and a short SHA-256 prefix (to
group identical questions), never by its words.

**JSON shape of** :meth:`TurnTrace.to_dict` (``v`` = :data:`TRACE_VERSION`; every
section key is always present, ``null`` when that stage did not run)::

    {"v": 1, "turn_id": str,
     "query":   {"chars": int, "words": int, "sha12": str, "rewritten": bool,
                 "rewrite_outcome": str|null, "pinned_rewrite": bool,
                 "unaccented": bool},             # T-2: typed with no diacritic
     "stages":  [str, ...],                       # visit order (STAGE_* names)
     "timings_ms": {stage: float},
     "intent":  {"intent": str, "score": float, "path": str} | null,
     "faq":     {"tau": float, "hit_id": int|null, "score": float|null,
                 "near_exact": bool|null, "served": bool, "own_wording": bool,
                 "pinned_ids": [int], "nearest": [{"id": int, "sim": float}]|null}|null,
     "scope":   {"basis": str, "scope_id": int|null, "ambiguous": [int],
                 "retrieval_scope_ids": [int]|null} | null,
     "cache":   {"eligible": bool, "hit": bool} | null,
     "retrieval": {"top_n": int, "count": int,
                   "hits": [{"chunk_id", "document_id", "section_id", "score",
                             "fts_rank", "vector_rank", "vector_score", "lexical",
                             "semantic", "reranked", "rerank_score", "rerank_rank",
                             "faq_pinned"}]} | null,
     "admission": {"admitted": int, "admitted_chunk_ids": [int],
                   "reason": str|null} | null,
     "coverage": {"terms": int, "topk": int, "topk_terms": int,   # stage 3 (R-2):
                  "topk_ratio": float|null, "best_ratio": float|null,  # question topic
                  "pool_terms": int, "pool_ratio": float|null,  # words found in the
                  "documents": int, "score_gap": float|null,    # admitted pool —
                  "top_table": bool|null} | null,               # counts only
     "scope_resolution": {"status": str, "basis": str, "scope_id": int|null,
                          "options": [int]} | null,
     "evidence_gate": {"top_score": float, "min_rrf": float, "heuristic_weak": bool,
                       "weak": bool, "p": float|null, "threshold": float,
                       "path": str} | null,
     "clarify": {"kind": "topics"|"branch", "options": int, "may_ask": bool,
                 "narrowed": bool} | null,
     "conflicts": [int],                          # blocking kb_conflict ids
     "conflict_documents": [int],                 # T-2: their kb_document ids
     "compose": {"outcome": str, "reason": str|null,
                 "cut_chunks": [{"chunk_id": int, "kept": int, "total": int}]  # only if any
                 } | null,
     "backends": {"embedding": str|null, "rerank": "applied"|"not_applied"|"skipped"},
     "redaction": {"placeholders": int, "kinds": [str]} | null,
     "stop": {"stage": str, "reason": str|null, "tier": str|null,
              "verdict": str|null} | null}

``coverage`` is computed by ``kb_answer_evidence.coverage`` at admission (the only
place the question and the passages meet) and handed over as numbers; the recorder
:meth:`TurnTrace.note_coverage` keeps only the keys above and only numbers/booleans.

``faq.nearest`` is filled by ``kb_answer_router.find_faq`` (T-2) through
:func:`note_faq_candidates`: the T1 lookup's top-k FAQ ids + similarity, merged over
the turn's formulations (best similarity per id).
"""
from __future__ import annotations

import hashlib
import re
import time
import unicodedata
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

#: Bumped on any breaking change of :meth:`TurnTrace.to_dict` (T-2 stores it).
TRACE_VERSION = 1

#: Attribute that holds the trace on the turn (see module docstring).
TRACE_ATTR = "trace"

#: Stage names — the cascade's order lives in :mod:`kb_answer`; these only label it.
STAGE_KILL_SWITCH = "kill_switch"
STAGE_GUARD = "guard_input"
STAGE_CLOSING = "closing_smalltalk"
STAGE_REWRITE = "rewrite"
STAGE_SCOPE = "scope"
STAGE_INTENT = "intent"
STAGE_FAQ = "faq"
STAGE_CACHE = "cache"
STAGE_RETRIEVAL = "retrieval"
STAGE_ADMISSION = "admission"
STAGE_SECTION_PICK = "section_pick"
STAGE_SCOPE_RESOLUTION = "scope_resolution"
STAGE_EVIDENCE_GATE = "evidence_gate"
STAGE_BRANCH = "branch"
STAGE_CONFLICT = "conflict"
STAGE_COMPOSE = "compose"
STAGE_INFRA = "infra"
STAGES = (
    STAGE_KILL_SWITCH, STAGE_GUARD, STAGE_CLOSING, STAGE_REWRITE, STAGE_SCOPE,
    STAGE_INTENT, STAGE_FAQ, STAGE_CACHE, STAGE_RETRIEVAL, STAGE_ADMISSION,
    STAGE_SECTION_PICK, STAGE_SCOPE_RESOLUTION, STAGE_EVIDENCE_GATE, STAGE_BRANCH,
    STAGE_CONFLICT, STAGE_COMPOSE, STAGE_INFRA,
)

#: Keys of :meth:`TurnTrace.note_coverage` (computed by ``kb_answer_evidence.coverage``).
COVERAGE_KEYS = frozenset({
    "terms", "topk", "topk_terms", "topk_ratio", "best_ratio", "pool_terms",
    "pool_ratio", "documents", "score_gap", "top_table",
})

#: Hits kept in the trace (the T2 section pool is ≤ 20, the default pool 5 + pins).
MAX_TRACE_HITS = 20

#: A string leaf survives :meth:`TurnTrace.to_dict` only if it looks like an
#: identifier/enum. Prose (spaces, diacritics, «sentinels») never matches.
_ENUM_RE = re.compile(r"^[A-Za-z0-9_:.\-/]{0,64}$")
DROPPED = "<dropped>"
_SENTINEL_RE = re.compile(r"«([A-Z]+(?:_[A-Z]+)*)_\d+»")
#: rerank.SCORE_KEY / RANK_KEY — literals so this module imports nothing heavy.
_RERANK_SCORE, _RERANK_RANK = "semantic_rerank_score", "semantic_rerank_rank"


def _num(value: Any, digits: int = 4) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return round(out, digits) if out == out else None  # NaN ⇒ None


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _ids(values: Any) -> list[int]:
    return [i for i in (_int(v) for v in (values or ())) if i is not None]


def _unaccented(text: str) -> bool:
    """Letters typed with no Vietnamese diacritic (and no ``đ``) — same predicate as
    ``knowledge.rerank._is_unaccented``, without importing the retrieval stack."""
    low = (text or "").lower()
    if not any(ch.isalpha() for ch in low) or "đ" in low:
        return False
    return not any(unicodedata.combining(ch) for ch in unicodedata.normalize("NFD", low))


def _hit_row(hit: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunk_id": _int(hit.get("chunk_id")), "document_id": _int(hit.get("document_id")),
        "section_id": _int(hit.get("section_id")), "score": _num(hit.get("score"), 6),
        "fts_rank": _int(hit.get("fts_rank")), "vector_rank": _int(hit.get("vector_rank")),
        "vector_score": _num(hit.get("vector_score")),
        "lexical": hit.get("fts_rank") is not None,
        "semantic": hit.get("vector_rank") is not None,
        "reranked": _RERANK_SCORE in hit, "rerank_score": _num(hit.get(_RERANK_SCORE)),
        "rerank_rank": _int(hit.get(_RERANK_RANK)), "faq_pinned": bool(hit.get("faq_pinned")),
    }


def _safe(value: Any) -> Any:
    """Recursive leaf filter — the redaction-safety backstop of :meth:`to_dict`."""
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, float):
        return value if value == value else None
    if isinstance(value, str):
        return value if _ENUM_RE.match(value) else DROPPED
    if isinstance(value, dict):
        return {str(k): _safe(v) for k, v in value.items() if _ENUM_RE.match(str(k))}
    if isinstance(value, list | tuple):
        return [_safe(v) for v in value]
    return DROPPED


@dataclass
class TurnTrace:
    """What every stage of one turn saw and decided. Mutable; one per turn."""

    turn_id: str = ""
    query: dict[str, Any] = field(default_factory=dict)
    stages: list[str] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)
    intent: dict[str, Any] | None = None
    faq: dict[str, Any] | None = None
    scope: dict[str, Any] | None = None
    cache: dict[str, Any] | None = None
    retrieval: dict[str, Any] | None = None
    admission: dict[str, Any] | None = None
    coverage: dict[str, Any] | None = None
    scope_resolution: dict[str, Any] | None = None
    evidence_gate: dict[str, Any] | None = None
    clarify: dict[str, Any] | None = None
    conflicts: list[int] = field(default_factory=list)
    conflict_documents: list[int] = field(default_factory=list)
    compose: dict[str, Any] | None = None
    #: Filled IN PLACE by ``kb_answer_prompt.build_context_block`` (``kb_chunk_fit``): the
    #: passages the prompt had to reduce, ``{chunk_id, kept, total}`` — never silent (R-7).
    cut_chunks: list[dict[str, Any]] = field(default_factory=list)
    backends: dict[str, Any] = field(default_factory=dict)
    redaction: dict[str, Any] | None = None
    stopped: dict[str, Any] | None = None

    # ── stage bookkeeping ──────────────────────────────────────────────────

    @contextmanager
    def stage(self, name: str) -> Iterator[TurnTrace]:
        """Enter a named stage: visit order + wall time (accumulated on re-entry).

        Never wraps a ``yield`` of the cascade: the timing is the stage's own work,
        not the time the consumer spent reading frames."""
        if name not in self.stages:
            self.stages.append(name)
        t0 = time.perf_counter()
        try:
            yield self
        finally:
            spent = (time.perf_counter() - t0) * 1000.0
            self.timings_ms[name] = round(self.timings_ms.get(name, 0.0) + spent, 2)

    def stop(self, stage: str, reason: str | None = None) -> None:
        """Record WHERE and WHY the cascade ended. First call wins (an inner door
        that ends the turn later — e.g. the ask-back budget — cannot rewrite it)."""
        if self.stopped is None:
            self.stopped = {"stage": stage, "reason": reason, "tier": None, "verdict": None}

    def finish(self, done_data: dict[str, Any]) -> None:
        """The terminal ``done`` frame's tier + verdict (called by :func:`tracing`)."""
        tier, verdict = done_data.get("tier"), done_data.get("verdict")
        if self.stopped is None:  # a door outside the cascade body ended the turn
            self.stopped = {"stage": _stage_for_tier(tier), "reason": None,
                            "tier": None, "verdict": None}
        self.stopped.update(tier=tier, verdict=verdict)

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready, redaction-safe (see module docstring for the shape)."""
        return _safe({
            "v": TRACE_VERSION, "turn_id": self.turn_id, "query": self.query,
            "stages": self.stages, "timings_ms": self.timings_ms, "intent": self.intent,
            "faq": self.faq, "scope": self.scope, "cache": self.cache,
            "retrieval": self.retrieval, "admission": self.admission,
            "coverage": self.coverage,
            "scope_resolution": self.scope_resolution, "evidence_gate": self.evidence_gate,
            "clarify": self.clarify, "conflicts": self.conflicts,
            "conflict_documents": self.conflict_documents, "compose": self.compose,
            "backends": self.backends, "redaction": self.redaction, "stop": self.stopped,
        })

    # ── recorders: domain object in, ids/scores/enums out ──────────────────

    def note_query(self, turn: Any, rewrite: Any = None, *, pinned: bool = False) -> None:
        text = str(getattr(turn, "search_question", "") or "")
        self.query = {
            "chars": len(text), "words": len(text.split()),
            "sha12": hashlib.sha256(text.encode("utf-8")).hexdigest()[:12],
            "rewritten": bool(getattr(turn, "standalone_question", "")),
            "rewrite_outcome": getattr(rewrite, "outcome", None), "pinned_rewrite": pinned,
            "unaccented": _unaccented(text),
        }

    def note_intent(self, decision: Any) -> None:
        self.intent = {"intent": getattr(decision, "intent", None),
                       "score": _num(getattr(decision, "score", None)),
                       "path": getattr(decision, "path", None)}

    def note_scope(self, requested: Any) -> None:
        scope = getattr(requested, "scope", None)
        self.scope = {"basis": getattr(requested, "basis", "") or "open",
                      "scope_id": getattr(scope, "id", None),
                      "ambiguous": _ids(s.id for s in getattr(requested, "ambiguous", ())),
                      "retrieval_scope_ids": None}

    def note_faq(self, faq: Any = None, *, tau: float, near_exact: bool | None = None,
                 served: bool = False, own_wording: bool = False) -> None:
        self.faq = {"tau": _num(tau), "hit_id": _int(getattr(faq, "id", None)),
                    "score": _num(getattr(faq, "score", None)), "near_exact": near_exact,
                    "served": served, "own_wording": own_wording,
                    "pinned_ids": list((self.faq or {}).get("pinned_ids") or ()),
                    "nearest": (self.faq or {}).get("nearest")}

    def note_retrieval(self, hits: Sequence[dict[str, Any]], *, top_n: int) -> None:
        rows = [_hit_row(h) for h in list(hits)[:MAX_TRACE_HITS]]
        self.retrieval = {"top_n": int(top_n), "count": len(hits), "hits": rows}
        reranked = any(r["reranked"] for r in rows)
        self.backends["rerank"] = ("applied" if reranked else
                                   "skipped" if len(hits) < 2 else "not_applied")

    def note_sections(self, hits: Sequence[dict[str, Any]]) -> None:
        """Back-fill ``section_id`` once ``annotate_sections`` has run."""
        found = {_int(h.get("chunk_id")): _int(h.get("section_id")) for h in hits}
        for row in (self.retrieval or {}).get("hits", ()):
            if row["section_id"] is None and found.get(row["chunk_id"]) is not None:
                row["section_id"] = found[row["chunk_id"]]

    def note_admission(self, gated: Any) -> None:
        kept = list(getattr(gated, "hits", ()) or ())
        self.admission = {"admitted": len(kept),
                          "admitted_chunk_ids": _ids(h.get("chunk_id") for h in kept),
                          "reason": getattr(gated, "reason", None)}

    def note_coverage(self, numbers: dict[str, Any]) -> None:
        """Evidence coverage (R-2): the :data:`COVERAGE_KEYS` of ``numbers``, numbers
        and booleans only — a string or a list (a word) can never get in."""
        self.coverage = {k: (v if isinstance(v, bool | int) or v is None else _num(v, 6))
                         for k, v in (numbers or {}).items()
                         if k in COVERAGE_KEYS
                         and (v is None or isinstance(v, bool | int | float))}

    def note_resolution(self, resolution: Any) -> None:
        scope = getattr(resolution, "scope", None)
        self.scope_resolution = {
            "status": getattr(resolution, "status", None),
            "basis": getattr(resolution, "basis", "") or "",
            "scope_id": getattr(scope, "id", None),
            "options": _ids(s.id for s in getattr(resolution, "options", ()))}

    def note_gate(self, gate: Any, *, top_score: float, min_rrf: float, weak: bool) -> None:
        self.evidence_gate = {"top_score": _num(top_score, 6), "min_rrf": _num(min_rrf, 6),
                              "heuristic_weak": weak, "weak": bool(getattr(gate, "weak", weak)),
                              "p": _num(getattr(gate, "p", None)),
                              "threshold": _num(getattr(gate, "threshold", None)),
                              "path": getattr(gate, "path", None)}

    def note_clarify(self, kind: str, options: Sequence[Any] | None, *, may_ask: bool,
                     narrowed: bool = False) -> None:
        self.clarify = {"kind": kind, "options": len(options or ()), "may_ask": may_ask,
                        "narrowed": narrowed}

    def note_conflicts(self, conflicts: Sequence[dict[str, Any]]) -> None:
        self.conflicts = _ids(c.get("conflict_id") for c in conflicts or ())
        self.conflict_documents = sorted(set(_ids(
            d for c in conflicts or () for d in (c.get("document_ids") or ()))))

    def note_compose(self, outcome: Any) -> None:
        self.compose = {"outcome": getattr(outcome, "kind", None),
                        "reason": getattr(outcome, "reason", None) or None}
        if self.cut_chunks:  # R-7: only when something was reduced, shape unchanged otherwise
            self.compose["cut_chunks"] = self.cut_chunks

    def note_redaction(self, redacted_question: str) -> None:
        kinds = _SENTINEL_RE.findall(redacted_question or "")
        self.redaction = {"placeholders": len(kinds), "kinds": sorted(set(kinds))}


def _stage_for_tier(tier: Any) -> str:
    """Stop stage of a turn ended by a door outside the cascade body."""
    if tier == "paused":
        return STAGE_KILL_SWITCH
    if tier == "G_input":
        return STAGE_GUARD
    return STAGE_INFRA


def trace_of(turn: Any) -> TurnTrace:
    """The turn's trace, attached on first use (the ONE accessor)."""
    trace = getattr(turn, TRACE_ATTR, None)
    if not isinstance(trace, TurnTrace):
        trace = TurnTrace(turn_id=str(getattr(turn, "turn_id", "") or ""))
        try:
            from services.api.config import get_embedding_backend

            trace.backends["embedding"] = str(get_embedding_backend())
        except Exception:  # noqa: BLE001 — a label must never cost a turn
            trace.backends["embedding"] = None
        trace.backends.setdefault("rerank", "skipped")
        try:
            setattr(turn, TRACE_ATTR, trace)
        except (AttributeError, TypeError):  # a frozen/slotted stand-in: trace detached
            pass
    return trace


def note_faq_candidates(turn: Any, rows: Sequence[dict[str, Any]], *, k: int = 3) -> None:
    """The k nearest FAQ rows the T1 lookup saw (id + similarity only).

    A rewritten follow-up runs one lookup per formulation; the candidates MERGE (best
    similarity per FAQ id, highest first) instead of the last lookup overwriting the
    first — the employee's own wording is the one most worth keeping (T-2)."""
    trace = trace_of(turn)
    best: dict[int, float | None] = {}
    for r in [*((trace.faq or {}).get("nearest") or ()), *rows]:
        fid, sim = _int(r.get("id")), _num(r.get("sim"))
        if fid is not None and (fid not in best or (sim or 0.0) > (best[fid] or 0.0)):
            best[fid] = sim
    ranked = sorted(best.items(), key=lambda kv: -(kv[1] or 0.0))[:k]
    trace.faq = {**(trace.faq or {}), "nearest": [{"id": i, "sim": s} for i, s in ranked]}


def redaction_safe(value: Any) -> Any:
    """The :meth:`TurnTrace.to_dict` leaf filter, for a consumer that ADDS fields to a
    trace dict (the T-2 diagnosis): numbers/bools/identifiers pass, prose is dropped."""
    return _safe(value)


def tracing(turn: Any, frames: Iterator[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Pass ``frames`` through untouched; copy the ``done`` tier/verdict onto the trace.

    Same generator contract as ``kb_turn_outcome.recording``: frames in order, no
    exception swallowed, ``GeneratorExit`` propagates."""
    trace = trace_of(turn)
    for frame in frames:
        if frame.get("event") == "done":
            trace.finish(frame.get("data") or {})
        yield frame


__all__ = [
    "COVERAGE_KEYS", "DROPPED", "MAX_TRACE_HITS", "STAGES", "TRACE_ATTR", "TRACE_VERSION", "TurnTrace",
    "note_faq_candidates", "redaction_safe", "trace_of", "tracing",
    "STAGE_ADMISSION", "STAGE_BRANCH", "STAGE_CACHE", "STAGE_CLOSING", "STAGE_COMPOSE",
    "STAGE_CONFLICT", "STAGE_EVIDENCE_GATE", "STAGE_FAQ", "STAGE_GUARD", "STAGE_INFRA",
    "STAGE_INTENT", "STAGE_KILL_SWITCH", "STAGE_RETRIEVAL", "STAGE_REWRITE", "STAGE_SCOPE",
    "STAGE_SCOPE_RESOLUTION", "STAGE_SECTION_PICK",
]
