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
import re
from dataclasses import dataclass, replace
from typing import Any, Sequence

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

#: How many neighbours PER INTENT the router scores. One is enough because the
#: per-intent score is defined as the MAX similarity among that intent's
#: neighbours — see :data:`_INTENT_SQL` for why this is per-intent and not a
#: global top-k.
INTENT_TOP_K = 5

# Best neighbour PER INTENT — deliberately NOT a global ``LIMIT k``.
#
# ``kb_intent_example`` is heavily IMBALANCED by construction: ``policy_question``
# grows with the corpus (``intent_seed.sync_from_published_faq``, measured
# 2026-10-12: 1575 rows for fptshop / 2536 for long_chau) while the hand-written
# minority intents stay at 8-12 rows each. A global top-5 therefore returns mostly
# ``policy_question`` rows and leaves the minority intents with NO score at all —
# measured on the real failing turns: "hoàng sa là của nước nào em" scored only
# {policy_question, smalltalk}, with ``out_of_scope`` missing entirely.
#
# That broke the SHORT-CIRCUIT MARGIN rule in :func:`decide_intent` in BOTH
# directions: a missing minority intent can never win, and a missing
# ``policy_question`` makes the margin compare against ``-1.0`` and short-circuit
# a question it should have retrieved for. ``DISTINCT ON (intent)`` scores every
# label on every turn, which is what the function's contract already claimed.
_INTENT_SQL = """
    SELECT DISTINCT ON (intent) intent,
           1 - (embedding <=> %(qvec)s::vector) AS sim
    FROM kb_intent_example
    WHERE tenant_id = %(tenant)s AND embedding IS NOT NULL
    ORDER BY intent, embedding <=> %(qvec)s::vector, id
"""

# Published + effective FAQ, gated by the SOURCE DOCUMENT's audience, status and
# effective window: an FAQ inherits the lifecycle and visibility of the document
# it was derived from (R-14). The INNER JOIN also means an FAQ with no source
# document is invisible — fail-closed, consistent with "no audience row ⇒ nobody
# sees it" (R-03).
#
# ``NOT f.needs_review`` implements ADR-0055 §6b: when the source section changes
# under a MANUALLY edited FAQ, the row is flagged instead of overwritten, and must
# leave T1 until a human confirms it. A flagged row is still answerable at T2 from
# the document itself, so the capability degrades rather than disappearing.
_FAQ_SQL = """
    SELECT f.id, f.question, f.answer, f.answer_spans, f.section_path,
           f.source_document_id, f.effective_from AS faq_effective_from,
           d.doc_code, d.title, d.owner_contact, d.effective_from,
           1 - (f.embedding <=> %(qvec)s::vector) AS sim,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id)
              FROM kb_applicability ap
             WHERE ap.subject_kind = 'faq' AND ap.subject_id = f.id) AS scope_ids
    FROM kb_faq f
    JOIN kb_document d ON d.id = f.source_document_id
    JOIN kb_collection col ON col.id = d.collection_id
    WHERE f.tenant_id = %(tenant)s
      AND f.status = 'published'
      AND NOT f.needs_review
      AND f.embedding IS NOT NULL
      AND (f.effective_from IS NULL OR f.effective_from <= CURRENT_DATE)
      AND (f.effective_to IS NULL OR f.effective_to >= CURRENT_DATE)
      AND col.tenant_id = %(tenant)s
      AND d.status = 'ready'
      AND (d.effective_from IS NULL OR d.effective_from <= CURRENT_DATE)
      AND (d.effective_to IS NULL OR d.effective_to >= CURRENT_DATE)
      AND EXISTS (
            SELECT 1 FROM kb_document_audience a
            WHERE a.document_id = d.id
              AND (a.kind = 'all'
                   OR (a.kind = 'group' AND a.value = ANY(%(groups)s::text[]))
                   OR (a.kind = 'role'  AND a.value = ANY(%(roles)s::text[])))
      )
      AND (%(scope_ids)s::bigint[] IS NULL OR EXISTS (
            SELECT 1 FROM kb_applicability ap
            WHERE ap.subject_kind = 'faq' AND ap.subject_id = f.id
              AND ap.scope_id = ANY(%(scope_ids)s::bigint[])
      ))
    ORDER BY f.embedding <=> %(qvec)s::vector, f.id
    LIMIT %(top_k)s
"""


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
    #: WHICH formulation matched — see :func:`find_faq_for_turn`.
    matched_question: str = ""


def embed_question(question: str) -> list[float]:
    """Embed the question with the ``query`` instruction prefix (T-2, D-4)."""
    from services.runtime.knowledge.ingest import _embed_text

    return _embed_text(question, kind="query")


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def route_intent(conn: Any, tenant_id: str, query_vector: Sequence[float],
                 *, question: str = "") -> IntentDecision:
    """kNN over ``kb_intent_example`` → one label from :data:`INTENTS`.

    Per-intent score is the MAX similarity among the neighbours of that intent, so
    a single very close example wins over three mediocre ones. Ties break on the
    :data:`INTENTS` declaration order, keeping the decision deterministic.

    ``question`` is the raw text, used ONLY by the deterministic guards in
    :func:`decide_intent` (never embedded here) — omit it and the decision is
    similarity-only, which is what the pure-function tests exercise.
    """
    with conn.cursor() as cur:
        cur.execute(_INTENT_SQL, {
            "tenant": tenant_id, "qvec": _vector_literal(query_vector),
        })
        rows = [dict(r) for r in cur.fetchall()]
    best: dict[str, float] = {}
    for row in rows:
        intent = str(row.get("intent") or "")
        if intent not in INTENTS:
            logger.warning("kb_intent_example carries unknown intent %r — ignored", intent)
            continue
        score = float(row.get("sim") or 0.0)
        if score > best.get(intent, -1.0):
            best[intent] = score
    return decide_intent(best, question=question)


#: Markers of an INFORMATION-SEEKING question ("where / how / what procedure"),
#: folded (:func:`services.runtime.ai.kb_scope.fold`) so diacritics and casing do
#: not matter. A question carrying one of these asks us to EXPLAIN something; it is
#: never a request to perform an action on the employee's behalf — see
#: :func:`asks_for_information`. Deliberately excludes polite request tails
#: ("được không", "giúp em"), which are how a real action request is phrased.
_INFORMATIONAL = (
    "o dau", "dau ra", "the nao", "nhu the nao", "ra sao", "lam sao", "cach nao",
    "bang cach nao", "quy trinh", "thu tuc", "huong dan", "khi nao", "bao lau",
    "bao nhieu", "may ngay", "gom nhung gi", "can gi", "can nhung gi", "duong link",
    "o trang nao", "trang nao", "he thong nao", "cho ai", "ai duyet", "la gi",
)
_INFORMATIONAL_RE = re.compile(  # + whole-word "gì": "gồm những BƯỚC gì", not "giúp"
    "|".join(re.escape(marker) for marker in _INFORMATIONAL) + r"|\bgi\b")


def asks_for_information(question: str) -> bool:
    """``True`` when ``question`` asks HOW/WHERE/WHEN something works.

    Deterministic, closed marker set — the Validation half of the T0 decision
    (rules.md §0: reliability comes from the harness, not from hoping the
    embedding separates two sentence MOODS that share every content word).
    """
    from .kb_scope import fold

    return bool(_INFORMATIONAL_RE.search(fold(question)))


def decide_intent(best: dict[str, float], *, question: str = "") -> IntentDecision:
    """Per-intent best similarity → decision (pure; see :func:`route_intent`)."""
    if not best:
        return IntentDecision(INTENT_POLICY, 0.0, "default")
    intent = min(best, key=lambda name: (-best[name], INTENTS.index(name)))
    score = best[intent]
    if score < TAU_INTENT:
        return IntentDecision(INTENT_POLICY, score, "default")
    if intent in SHORT_CIRCUIT_INTENTS:
        # These labels END the turn with a canned reply, so a false hit refuses an
        # answerable policy question. Measured 2026-10-09 on 250 real HR questions
        # (golden set) against the seeded examples: TAU_INTENT alone short-circuited
        # 24.4% of policy questions; TAU_SHORT_CIRCUIT=0.88 + margin 0.02 → 1.6%,
        # smalltalk still 100% caught. A missed out-of-scope question falls through
        # to retrieval, whose evidence gate refuses it (fail toward the safe path).
        policy = max(best.get(INTENT_POLICY, -1.0), best.get(INTENT_FAQ, -1.0))
        if score < TAU_SHORT_CIRCUIT or score - policy < SHORT_CIRCUIT_MARGIN:
            return IntentDecision(INTENT_POLICY, score, "default")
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
) -> FaqHit | None:
    """Nearest published FAQ at or above :data:`TAU_FAQ`, or ``None``.

    Visibility + lifecycle + applicability are filtered IN SQL (same posture as
    ``knowledge/hybrid.py``) so an FAQ the caller may not see never reaches this
    process. The returned ``answer`` is assembled from ``answer_spans`` — the
    verbatim extracts the publish gate verified (R-24) — falling back to
    ``answer`` when a row predates spans.
    """
    with conn.cursor() as cur:
        cur.execute(_FAQ_SQL, {
            "tenant": tenant_id, "qvec": _vector_literal(query_vector),
            "groups": [str(g) for g in groups or []],
            "roles": [str(r) for r in roles or []],
            "scope_ids": [int(s) for s in scope_ids] if scope_ids else None,
            "top_k": FAQ_TOP_K,
        })
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return None
    row = rows[0]
    score = float(row.get("sim") or 0.0)
    if score < TAU_FAQ:
        return None
    if not faq_hit_is_unambiguous(question_text, rows):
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
    )


def find_faq_for_turn(
    conn: Any, tenant_id: str, *,
    formulations: Sequence[tuple[str, Sequence[float] | None]],
    groups: Sequence[str], roles: Sequence[str],
    scope_ids: Sequence[int] | None = None,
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
                       scope_ids=scope_ids, question_text=text)
        if hit is not None:
            return replace(hit, matched_question=text)
    return None


#: T1 precision guard (measured 2026-10-09 on 400 real HR questions, exact source
#: row as label): cosine alone at TAU_FAQ served the wrong FAQ ~70% of the time —
#: e5 similarities of same-domain Vietnamese questions sit in a narrow band. A
#: clear margin over the runner-up (when the runner-up says something else) plus
#: content-word overlap with the FAQ question lifts precision to ~80% at the cost
#: of recall, and recall is recovered by T2.
FAQ_MARGIN = 0.02
#: Minimum SYMMETRIC (Jaccard) content-word overlap — see :func:`faq_overlap`.
#:
#: TD-0323 (measured 2026-10-12 on all 2352 servable published FAQs): the previous
#: rule divided the intersection by the FAQ's own word count only, so a SHORT query
#: against a LONG FAQ question passed on coincidental words. Real failure —
#: "nhân viên bình thường thì nhận lương ngày nào?" was served the verbatim FAQ
#: "Lương tính bao nhiêu ngày nếu sinh thường?" because {lương, ngày, thường}
#: covered 3/7 = 0.43 ≥ 0.34, even though "thường" matched "bình thường" against
#: "sinh thường" (childbirth) — a silent-wrong T1 answer, served with no verifier.
#:
#: Jaccard counts BOTH sides' uncovered words (that pair scores 3/10 = 0.30) and is
#: 1.0 for an exact question, so the primary recall leg does not move at all.
#: Measured before → after at 0.35:
#:   * self-recall (each FAQ's own question as the query): 94.0% → 94.0% (unchanged),
#:     wrong FAQ 0.5% → 0.5%;
#:   * paraphrase leg (606 stored paraphrases): hit 50.0% → 45.4%, WRONG FAQ
#:     8.6% → 7.4%.
#: The 4.6-point paraphrase cost is accepted on purpose: a blocked T1 falls through
#: to T2 (retrieval + grounded composer + verifier), which answers the same question
#: from the same source WITH a proof, so the trade is "slower but provable" against
#: "fast and silently wrong". Alternatives measured and rejected: max-ratio 0.45
#: closed the same trap but cost 5.8 points, Jaccard 0.30/0.32 left too little
#: headroom over the failing pair.
FAQ_MIN_OVERLAP = 0.35
_FAQ_STOP = frozenset(
    "la gi thi sao co khong duoc nao the nhu toi em minh ban cho hoi hay va cua cac "
    "nhung mot khi neu ve voi o tai de da se dang bi can phai lam nhe a ak vay roi ma "
    "chi anh chu ai lien he muon biet".split())


def _content_words(text: str) -> set[str]:
    import unicodedata

    folded = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "D"))
    folded = "".join(c for c in folded if not unicodedata.combining(c)).lower()
    return {w for w in re.findall(r"\w+", folded) if len(w) > 1 and w not in _FAQ_STOP}


def faq_overlap(question: str, faq_question: str) -> float:
    """Jaccard overlap of the two questions' content words (0.0 when either is empty).

    SYMMETRIC on purpose: the asker's uncovered words matter as much as the FAQ's.
    "nhân viên bình thường …" vs "… nếu sinh thường?" share 3 words but each side
    carries 3-4 the other does not, which is exactly what makes them different
    questions (see :data:`FAQ_MIN_OVERLAP`).
    """
    asked = _content_words(question)
    faq = _content_words(faq_question)
    if not asked or not faq:
        return 0.0
    return len(asked & faq) / len(asked | faq)


def faq_hit_is_unambiguous(question: str, rows: Sequence[dict[str, Any]]) -> bool:
    """Deterministic acceptance test for the top FAQ candidate (pure)."""
    top = rows[0]
    if len(rows) > 1:
        second = rows[1]
        same_answer = (_content_words(str(second.get("answer") or ""))
                       == _content_words(str(top.get("answer") or "")))
        if not same_answer and float(top.get("sim") or 0) - float(second.get("sim") or 0) < FAQ_MARGIN:
            return False
    if question and _content_words(str(top.get("question") or "")):
        if faq_overlap(question, str(top.get("question") or "")) < FAQ_MIN_OVERLAP:
            return False
    return True


def _answer_text(row: dict[str, Any]) -> str:
    """Verbatim T1 answer: the verified spans joined, else the stored answer.

    ``answer_spans`` is a JSONB array of either strings or ``{"text": …}`` objects
    (the publish gate records the exact extract). Anything else is ignored rather
    than coerced — a malformed row degrades to ``answer``, which the same gate
    already proved verbatim.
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
        return "\n".join(parts)
    return str(row.get("answer") or "").strip()


__all__ = [
    "BACKLOG_INTENTS", "FAQ_MARGIN", "FAQ_MIN_OVERLAP", "FAQ_TOP_K", "INTENTS",
    "asks_for_information", "faq_hit_is_unambiguous", "faq_overlap", "decide_intent",
    "SHORT_CIRCUIT_INTENTS", "SHORT_CIRCUIT_MARGIN",
    "TAU_SHORT_CIRCUIT",
    "INTENT_ACTION_LEAVE", "INTENT_FAQ",
    "INTENT_OUT_OF_SCOPE", "INTENT_POLICY", "INTENT_SMALLTALK", "INTENT_TOP_K",
    "TAU_FAQ", "TAU_INTENT", "FaqHit", "IntentDecision", "embed_question",
    "find_faq", "find_faq_for_turn", "route_intent",
]
