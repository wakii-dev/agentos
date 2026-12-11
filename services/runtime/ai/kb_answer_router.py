"""T0 intent router + T1 published-FAQ lookup (ADR-0048; spec R-13, R-14, T-11).

System 1 before System 2. Both stages here are **kNN over embeddings** — no text
generation, so they cost ~nothing and cannot fabricate: the router's output is a
label from a closed set, and the FAQ branch returns the source document's own
words (``kb_faq.answer_spans``), never model prose.

Thresholds are module constants, not config, on purpose at this stage: they are
ranking SEMANTICS that must be changed together with a golden-set measurement
(spec T-12 bake-off), not an operational knob. ADR-0048 moves them into
``Settings`` once the bake-off has produced calibrated values.

What is deliberately NOT here: the decision model (ADR-0049). Below the kNN
threshold the router does not escalate — it returns ``policy_question`` and lets
retrieval run. That is safe because the evidence gate and the verifier
(ADR-0050) decide whether an answer may be shown; a mis-routed question
degrades to "retrieve and check", never to a guess.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import Any, Sequence

# The deterministic (non-kNN) half of the T0 decision — ``asks_for_information``
# (mood: a question about a procedure vs a request to run it) and
# ``is_greeting_only`` (R-8: is there anything to look up at all) — lives in
# ``kb_intent_guards``, an internal 500-LOC split re-exported here so
# ``kb_answer_router.*`` stays the ONE import surface.
from .kb_intent_guards import asks_for_information, is_greeting_only
from . import kb_intent_distribution as distribution
# T1 precision gate (margin + symmetric content-word overlap) — an internal
# 500-LOC split, re-exported here so ``kb_answer_router.*`` stays the ONE import
# surface, exactly as ``kb_intent_guards`` and ``kb_faq_sql`` are.
from .kb_faq_gate import (  # noqa: F401  (re-export)
    FAQ_MARGIN,
    FAQ_MIN_OVERLAP,
    _content_words,
    faq_hit_is_relevant,
    faq_hit_is_unambiguous,
    faq_overlap,
    matched_formulation,
)
from services.runtime.knowledge import tenant_scope
from services.runtime.knowledge.soft_wrap import unwrap

logger = logging.getLogger("agentos.runtime.ai.kb_answer_router")

INTENT_POLICY = "policy_question"
INTENT_FAQ = "faq"
INTENT_ACTION_LEAVE = "action:leave_request"
INTENT_OUT_OF_SCOPE = "out_of_scope"
INTENT_SMALLTALK = "smalltalk"

#: The closed label set (ADR-0048 T0). A row in ``kb_intent_example`` carrying
#: anything else is ignored rather than trusted — the router can only ever emit a
#: member of this tuple.
INTENTS: tuple[str, ...] = (
    INTENT_POLICY, INTENT_FAQ, INTENT_ACTION_LEAVE, INTENT_OUT_OF_SCOPE,
    INTENT_SMALLTALK,
)

#: Cosine similarity a nearest intent example must reach before its label is
#: trusted. Below it the router falls back to :data:`INTENT_POLICY` (retrieve +
#: gate + verify), which is the fail-safe direction: a false ``out_of_scope``
#: would refuse a question we could have answered.
TAU_INTENT = 0.82
#: Intents that answer with a canned reply and stop (no retrieval).
SHORT_CIRCUIT_INTENTS = ("smalltalk", "action:leave_request", "out_of_scope")
#: Stricter bar + margin over the best policy neighbour for those intents.
TAU_SHORT_CIRCUIT = 0.88
SHORT_CIRCUIT_MARGIN = 0.02

#: The FOLDED lane's own bars (R-15). A SEPARATE knob on purpose: folding both sides
#: removes the surface mismatch but not the information diacritics carry, so the
#: folded lane's similarity DISTRIBUTION is its own and calibrating it must not move
#: the accented lane. They start AT the accented values — no bake-off has run (spec
#: OQ-19 defers per-tenant calibration to the next wave, and inventing a number here
#: would be the "make the model more accurate" anti-pattern), so this is a knob with
#: an honest default, not a measured threshold. The folded lane still cannot
#: short-circuit (:func:`decide_intent`), so ``*_SHORT_CIRCUIT_FOLDED`` is what a
#: future bake-off would unlock, not what ships today.
TAU_INTENT_FOLDED = TAU_INTENT
TAU_SHORT_CIRCUIT_FOLDED = TAU_SHORT_CIRCUIT

#: Why there is NO lower bar for ``out_of_scope``, although general world knowledge
#: ("quần đảo đó thuộc nước nào", "ai là tổng thống nước Mỹ") never reaches 0.88 —
#: measured 2026-10-12, TWO attempts, both rejected:
#:
#: 1. a flat 0.84 bar for ``out_of_scope`` looked free on the production corpus
#:    (false out_of_scope 3/600 → 4/600 real golden questions) but refused
#:    "khoán ăn trưa một suất là bao nhiêu" in the synthetic gate, because the
#:    nearest out-of-scope seed is "gợi ý quán ăn trưa gần đây";
#: 2. 0.84 paid for with a bigger margin (≥ 0.04 over the best policy neighbour)
#:    refused the SAME question — in a sparse-corpus tenant it really is far from
#:    every policy example.
#:
#: On the production corpus that question survives on 0.013 of margin (out_of_scope
#: 0.855 vs policy 0.842), so any lower bar leaves an answerable HR question one
#: corpus shift away from being refused — the worse failure direction.
#:
#: CONCLUSION (rules.md §0): general knowledge is an OPEN class and the kNN tier
#: cannot own it. Its real backstops are the content guard (``politics`` /
#: ``religion`` — verified to block "hoàng sa là của nước nào em" 8/8 when the
#: model is warm) and the evidence gate. The general-knowledge EXEMPLARS stay,
#: because they raise the whole class' score at no cost, but the bar does not move.
#: A question of this class that the guard allows therefore still degrades to
#: "retrieve, find nothing, refuse" — safe, just not labelled out_of_scope.

#: Intents whose unanswered turn is a DOCUMENTATION GAP, i.e. the only ones that
#: may write a ``kb_unanswered`` row (enforced in
#: :func:`services.runtime.ai.kb_answer_store.log_unanswered`). A greeting, a
#: vent, an unsupported action or an out-of-scope question that we did not answer
#: means nothing is missing from the KB — logging those buries the real gaps under
#: noise (measured 2026-10-12: 2 of the 4 rows written by one 15-turn test
#: conversation were a joke request and a geography question).
BACKLOG_INTENTS: tuple[str, ...] = (INTENT_POLICY, INTENT_FAQ)

#: Cosine similarity a published FAQ must reach to answer at T1 WITHOUT an LLM.
#: Higher than :data:`TAU_INTENT` because a T1 hit returns a specific pre-written
#: answer — a near-miss here is a wrong answer, not just a wrong route.
TAU_FAQ = 0.88

#: How many neighbours the FAQ leg pulls before the margin check.
FAQ_TOP_K = 3

#: How many neighbours PER INTENT the per-intent score averages, and the two lane
#: statements — MEAN of the k nearest per LABEL (not a global top-k, not the single
#: best neighbour), one ANN probe per label, on the accented or the FOLDED surface.
#: The statements and all of their rationale live in ``kb_intent_sql``, re-exported
#: here under their historical names so ``kb_answer_router._INTENT_SQL`` stays the one
#: handle on them (500-LOC budget, §6.2 — exactly as ``_FAQ_SQL`` is).
from .kb_intent_sql import (  # noqa: E402  (re-export)
    INTENT_SQL as _INTENT_SQL,
    INTENT_SQL_FOLDED as _INTENT_SQL_FOLDED,
    INTENT_TOP_K,
)

# Published + effective FAQ for one question vector, scored over EVERY approved way
# of asking (R-5) and gated by the source document's audience, status and effective
# window — the statement and all of its rationale live in ``kb_faq_sql``, re-exported
# here under its historical name so ``kb_answer_router._FAQ_SQL`` stays the one
# handle on it (500-LOC budget, §6.2).
from .kb_faq_sql import FAQ_SQL as _FAQ_SQL  # noqa: E402


@dataclass(frozen=True)
class IntentDecision:
    """Router output. ``path`` is ``knn`` when a label was trusted, ``default``
    when nothing reached :data:`TAU_INTENT` (metric R-13: share stopping at kNN)."""

    intent: str
    score: float = 0.0
    path: str = "default"


@dataclass(frozen=True)
class FaqHit:
    """A published FAQ good enough to answer at T1 without an LLM."""

    id: int
    question: str
    answer: str
    score: float
    document_id: int | None
    doc_code: str | None
    title: str
    section_path: str
    effective_from: str | None
    owner_contact: str
    scope_ids: tuple[int, ...] = ()
    #: WHICH formulation of the TURN matched — see :func:`find_faq_for_turn`.
    matched_question: str = ""
    #: WHICH approved formulation OF THE FAQ earned the score (R-5): its canonical
    #: question or one of its ways of asking (``kb_faq_variant``). ``""`` on a row
    #: shape that predates the variant table.
    matched_text: str = ""
    #: Source SECTION — lets a merely RELATED FAQ ground T2 from its own section
    #: (:mod:`kb_faq_evidence`); ``None`` on a legacy row ⇒ no pin available.
    section_id: int | None = None


def embed_question(question: str) -> list[float]:
    """Embed the question with the ``query`` instruction prefix (T-2, D-4)."""
    from services.runtime.knowledge.ingest import _embed_text

    return _embed_text(question, kind="query")


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def route_intent(conn: Any, tenant_id: str, query_vector: Sequence[float],
                 *, question: str = "") -> IntentDecision:
    """kNN over ``kb_intent_example`` → one label from :data:`INTENTS`.

    Per-intent score is the MEAN similarity of that intent's :data:`INTENT_TOP_K`
    nearest examples, so a label whose neighbourhood is consistently close beats one
    lucky outlier in a 200×-bigger class. Ties break on the :data:`INTENTS` declaration
    order, keeping the decision deterministic.

    **One surface on both sides (R-15, closes TD-0468/TD-0475).** An example row is
    accented Vietnamese, so a question typed WITHOUT diacritics scored against
    ``embedding`` is compared across surfaces and the ranking between labels stops
    meaning anything (:mod:`kb_intent_distribution`). When
    :func:`kb_intent_distribution.comparable` says the question is out of
    distribution, the router re-embeds ``fold(question)`` and scores it against
    ``embedding_folded`` — the vector of the example's own folded text — so both sides
    are folded. The caller's ``query_vector`` is then unused BY DESIGN (it is the
    accented-surface vector; mixing the two is the bug being fixed), and the two lanes
    are never MAXed together either — that would make every ``TAU_*`` meaningless.

    ``question`` is the raw text: it drives the lane choice and the deterministic
    guards in :func:`decide_intent` (the accented lane never embeds it here). Omit it
    and the decision is similarity-only on the accented lane, which is what the
    pure-function tests exercise.
    """
    folded = not distribution.comparable(question)
    if folded:
        from .kb_scope import fold

        # One extra embed, only for a turn that would otherwise be scored on the
        # wrong surface. Cheap next to the retrieval it protects, and off the
        # accented path entirely.
        vector: Sequence[float] = embed_question(fold(question))
    else:
        vector = query_vector
    with conn.cursor() as cur:
        cur.execute(_INTENT_SQL_FOLDED if folded else _INTENT_SQL, {
            "tenant": tenant_id, "qvec": _vector_literal(vector),
            "intents": list(INTENTS),
        })
        rows = [dict(r) for r in cur.fetchall()]
    best: dict[str, float] = {}
    for row in rows:
        intent = str(row.get("intent") or "")
        if intent not in INTENTS:
            # Unreachable while the statement probes ``unnest(INTENTS)``; kept because
            # ``decide_intent`` indexes INTENTS to break ties, so an unknown label
            # reaching it would raise on a user's turn.
            logger.warning("kb_intent_example carries unknown intent %r — ignored", intent)
            continue
        score = float(row.get("sim") or 0.0)
        if score > best.get(intent, -1.0):
            best[intent] = score
    return decide_intent(best, question=question, folded=folded)


def decide_intent(best: dict[str, float], *, question: str = "",
                  folded: bool = False) -> IntentDecision:
    """Per-intent score → decision (pure; see :func:`route_intent`).

    ``folded=True`` reads the scores against :data:`TAU_INTENT_FOLDED` /
    :data:`TAU_SHORT_CIRCUIT_FOLDED`; the ``False`` default keeps every existing
    caller (and the measured-similarity tests) on the accented bars unchanged.
    """
    tau = TAU_INTENT_FOLDED if folded else TAU_INTENT
    tau_short = TAU_SHORT_CIRCUIT_FOLDED if folded else TAU_SHORT_CIRCUIT
    if is_greeting_only(question):
        # R-8: a message with nothing to look up is smalltalk whatever the kNN
        # says — BEFORE the similarity rules, because the failure being fixed is
        # precisely a greeting that scored too low to be labelled. ``score`` keeps
        # the measured similarity so the log/metric still shows what the kNN saw.
        return IntentDecision(INTENT_SMALLTALK,
                              best.get(INTENT_SMALLTALK, 0.0) if best else 0.0,
                              "greeting")
    if not best:
        return IntentDecision(INTENT_POLICY, 0.0, "default")
    intent = min(best, key=lambda name: (-best[name], INTENTS.index(name)))
    score = best[intent]
    if score < tau:
        return IntentDecision(INTENT_POLICY, score, "default")
    if intent in SHORT_CIRCUIT_INTENTS:
        # These labels END the turn with a canned reply, so a false hit refuses an
        # answerable policy question. Measured 2026-10-09 on 250 real HR questions
        # (golden set) against the seeded examples: TAU_INTENT alone short-circuited
        # 24.4% of policy questions; TAU_SHORT_CIRCUIT=0.88 + margin 0.02 → 1.6%,
        # smalltalk still 100% caught. A missed out-of-scope question falls through
        # to retrieval, whose evidence gate refuses it (fail toward the safe path).
        policy = max(best.get(INTENT_POLICY, -1.0), best.get(INTENT_FAQ, -1.0))
        if score < tau_short or score - policy < SHORT_CIRCUIT_MARGIN:
            return IntentDecision(INTENT_POLICY, score, "default")
        if not distribution.comparable(question):
            # WITHHOLD, kept deliberately after R-15 (spec T-6). The folded lane now
            # compares like with like, so the ranking is meaningful — but not yet
            # CALIBRATED (no bake-off), and these tiers have no retrieval, evidence
            # gate or verifier behind them. An unaccented turn therefore still keeps
            # every tier that can CHECK itself and loses only the one that cannot
            # (:mod:`kb_intent_distribution`); what R-15 buys it is a true ``knn``
            # score for the labels that DO get retrieved.
            return IntentDecision(INTENT_POLICY, score, "unaccented")
        if intent.startswith("action:") and asks_for_information(question):
            # "log nghỉ phép ở đâu em?" and "đăng ký nghỉ phép giúp tôi" share
            # every content word, so the embedding puts them ~0.02 apart (measured
            # 2026-10-12: action 0.890 vs policy 0.869) — the margin rule cannot
            # separate a QUESTION about a procedure from a REQUEST to run it, and a
            # genuine request sits at the same distance (0.967 vs 0.945). The mood
            # is what differs, and it is deterministic. Fail-safe direction too:
            # the action tier can only ever refuse (Phase 2, no write tool), so
            # mislabelling a request as informational costs a retrieval the
            # evidence gate still guards, while the reverse costs the answer.
            return IntentDecision(INTENT_POLICY, score, "informational")
    return IntentDecision(intent, score, "knn")


def find_faq(
    conn: Any,
    tenant_id: str,
    query_vector: Sequence[float],
    *,
    groups: Sequence[str],
    roles: Sequence[str],
    scope_ids: Sequence[int] | None = None,
    question_text: str = "",
    for_grounding: bool = False,
    turn: Any = None,
) -> FaqHit | None:
    """Nearest published FAQ at or above :data:`TAU_FAQ`, or ``None``.

    ``turn`` (optional) receives the top-k candidates (ids + similarity only) on its
    :class:`~services.runtime.ai.kb_turn_trace.TurnTrace` — the "FAQ gần nhất" of a
    refused turn's diagnosis (spec ``kb-learning-loop`` R-1). It never changes the result.

    ``for_grounding=True`` asks the SAME question of the SAME statement for a
    DIFFERENT decision: may this FAQ GROUND an answer (the D-4 evidence pin) rather
    than BE one. Then the acceptance test is :func:`faq_hit_is_relevant` — the
    RELEVANCE half of the gate, without the WHICH-of-two tie-break that was measured
    for verbatim precision only (R-3; see :mod:`kb_faq_grounding`). ``TAU_FAQ`` and
    the relevance bar always apply.

    Visibility + lifecycle + applicability are filtered IN SQL (same posture as
    ``knowledge/hybrid.py``) so an FAQ the caller may not see never reaches this
    process; the tenant set is the reader's VISIBLE one (ADR-0067, one canonical
    helper). The returned ``answer`` is assembled from ``answer_spans`` — the
    verbatim extracts the publish gate verified (R-24) — falling back to
    ``answer`` when a row predates spans.

    Each FAQ is scored over EVERY approved way of asking, best one wins (R-5,
    :mod:`kb_faq_sql`); ``FaqHit.matched_text`` says which one did. The threshold and
    the acceptance gate are untouched by that, so the change can only add recall.
    """
    with conn.cursor() as cur:
        cur.execute(_FAQ_SQL, {
            "tenants": tenant_scope.visible_tenants(conn, tenant_id),
            "qvec": _vector_literal(query_vector),
            "groups": [str(g) for g in groups or []],
            "roles": [str(r) for r in roles or []],
            "scope_ids": [int(s) for s in scope_ids] if scope_ids else None,
            "top_k": FAQ_TOP_K,
        })
        rows = [dict(r) for r in cur.fetchall()]
    if turn is not None:
        from . import kb_turn_trace

        kb_turn_trace.note_faq_candidates(turn, rows, k=FAQ_TOP_K)
    if not rows:
        return None
    row = rows[0]
    score = float(row.get("sim") or 0.0)
    if not score >= TAU_FAQ:  # noqa: SIM300 — positive form: a NaN score must REFUSE
        # A degenerate stored vector (all zeros) makes pgvector's cosine distance NaN,
        # and every comparison with NaN is False — so ``score < TAU_FAQ`` would let an
        # unscorable row through and serve it verbatim with no verifier behind it.
        return None
    accepts = faq_hit_is_relevant if for_grounding else faq_hit_is_unambiguous
    if not accepts(question_text, rows):
        # A T1 answer is served VERBATIM with no verifier after it, so a near-miss
        # is a silent-wrong answer. Fall through to T2 (retrieval + grounded
        # composer + verifier), which can still answer from the same source.
        return None
    effective = row.get("faq_effective_from") or row.get("effective_from")
    return FaqHit(
        id=int(row["id"]),
        question=str(row.get("question") or ""),
        answer=_answer_text(row),
        score=score,
        document_id=int(row["source_document_id"]) if row.get("source_document_id") else None,
        doc_code=row.get("doc_code"),
        title=str(row.get("title") or ""),
        section_path=str(row.get("section_path") or ""),
        effective_from=effective.isoformat() if hasattr(effective, "isoformat") else None,
        owner_contact=str(row.get("owner_contact") or ""),
        scope_ids=tuple(int(s) for s in (row.get("scope_ids") or [])),
        matched_text=str(row.get("matched_text") or ""),
        section_id=int(row["section_id"]) if row.get("section_id") else None,
    )


def find_faq_for_turn(
    conn: Any, tenant_id: str, *,
    formulations: Sequence[tuple[str, Sequence[float] | None]],
    groups: Sequence[str], roles: Sequence[str],
    scope_ids: Sequence[int] | None = None,
    for_grounding: bool = False,
    turn: Any = None,
) -> FaqHit | None:
    """First QUESTION FORMULATION that passes the T1 gate, in priority order.

    A follow-up has two phrasings: the employee's own words, and the rewrite
    that resolved it against the thread (R-29). The rewrite is a model HYPOTHESIS, so
    letting it REPLACE the question bets the turn on the model (rules.md §0): measured
    on all 232 rewritten turns of golden ``20261012-dialog-mt150c``, it grafts the
    PREVIOUS turn's premise onto a follow-up that already carried its own subject,
    blocking the right FAQ on the ambiguity gate (28 turns) or serving the previous
    turn's FAQ (10 turns). So each formulation meets the SAME unchanged gate
    (:func:`find_faq`) and the first acceptance wins — recall from more formulations,
    precision still the gate's. **Employee's words first**: their wording is the
    ground truth of what was asked, the rewrite only fills a gap when their words
    identify nothing (golden ``key_facts``: right 12× / wrong 2× vs 2× rewrite-only,
    head-to-head 2-0; see ``docs/_handoff/kb-alpha-release-stage-1-R-done.md``). ``formulations`` is
    ``(question, vector | None)``; a ``None`` vector is embedded here and a repeated
    question is skipped, so a turn with no rewrite runs ONE query with the caller's
    vector — byte-identical to :func:`find_faq`.
    """
    from .kb_scope import fold
    seen: set[str] = set()
    for question, vector in formulations:
        text = (question or "").strip()
        if not text or fold(text) in seen:
            continue
        seen.add(fold(text))
        vec = vector if vector is not None else embed_question(text)
        hit = find_faq(conn, tenant_id, vec, groups=groups, roles=roles,
                       scope_ids=scope_ids, question_text=text,
                       for_grounding=for_grounding, turn=turn)
        if hit is not None:
            return replace(hit, matched_question=text)
    return None



def _answer_text(row: dict[str, Any]) -> str:
    """Verbatim T1 answer: the verified spans joined, else the stored answer.

    ``answer_spans`` is a JSONB array of either strings or ``{"text": …}`` objects
    (the publish gate records the exact extract). Anything else is ignored rather
    than coerced — a malformed row degrades to ``answer``, which the same gate
    already proved verbatim. PDF soft line breaks inside a span are joined
    (``soft_wrap.unwrap``, #3051), as ``faq_store.answer_from_spans`` does.
    """
    spans = row.get("answer_spans")
    parts: list[str] = []
    if isinstance(spans, (list, tuple)):
        for span in spans:
            if isinstance(span, str) and span.strip():
                parts.append(span.strip())
            elif isinstance(span, dict):
                text = str(span.get("text") or span.get("quote") or "").strip()
                if text:
                    parts.append(text)
    if parts:
        return "\n".join(unwrap(p) for p in parts)
    return str(row.get("answer") or "").strip()


__all__ = [
    "BACKLOG_INTENTS", "FAQ_MARGIN", "FAQ_MIN_OVERLAP", "FAQ_TOP_K", "INTENTS",
    "asks_for_information", "faq_hit_is_unambiguous", "faq_overlap", "decide_intent",
    "matched_formulation",
    "is_greeting_only",
    "SHORT_CIRCUIT_INTENTS", "SHORT_CIRCUIT_MARGIN",
    "TAU_SHORT_CIRCUIT", "TAU_INTENT_FOLDED", "TAU_SHORT_CIRCUIT_FOLDED",
    "INTENT_ACTION_LEAVE", "INTENT_FAQ",
    "INTENT_OUT_OF_SCOPE", "INTENT_POLICY", "INTENT_SMALLTALK", "INTENT_TOP_K",
    "TAU_FAQ", "TAU_INTENT", "FaqHit", "IntentDecision", "embed_question",
    "find_faq", "find_faq_for_turn", "route_intent",
]
