"""S2 — T0 router: kNN over ``intent_example`` with RBAC applied IN THE SQL.

Generalises ``ai/kb_answer_router.route_intent`` from a closed 5-label set to the
open grammar of :mod:`.labels`, and adds the two things the v2 router cannot do:

1. **RBAC before similarity.** The allowed label set (S1, :mod:`.context`) is
   bound into the query as ``label = ANY(%(labels)s)`` together with
   ``(owner_sub IS NULL OR owner_sub = %(sub)s)``. A label the caller may not use
   never gets a score — it is not filtered out after ranking, it is never ranked.
   Filtering afterwards would leak through every path that reports candidates
   (clarify options, ``intent_event.t0_top``, the eval's ``rbac_leak`` metric).
2. **Escalate instead of guessing.** Where v2 fell back to ``policy_question``
   whenever the top score was low, this returns a DECISION — ``route``, ``t1``
   (ask the decision tier) or ``fallback`` — and the gateway acts on it.

``DISTINCT ON (label)`` is kept from v2 and is load-bearing: the corpus is
imbalanced by construction (``kb:*`` grows with the document corpus while a new
workflow has a handful of paraphrases), so a global ``LIMIT k`` would return
mostly KB rows and leave the minority labels with NO score at all. Scoring the
BEST neighbour per label keeps every label comparable.
"""
from __future__ import annotations

import time
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .config import IntentSettings
from .labels import END_TURN_LABELS, FALLBACK_LABEL, is_effectful_prefix

#: Best neighbour PER LABEL, restricted to the labels this caller may use and to
#: rows that are either tenant-wide (``owner_sub IS NULL``) or the caller's own.
_INTENT_SQL = """
    SELECT DISTINCT ON (label) label,
           1 - (embedding <=> %(qvec)s::vector) AS sim,
           source_ref,
           origin
    FROM intent_example
    WHERE tenant_id = %(tenant)s
      AND embedding IS NOT NULL
      AND label = ANY(%(labels)s::text[])
      AND (owner_sub IS NULL OR owner_sub = %(sub)s)
    ORDER BY label, embedding <=> %(qvec)s::vector, id
"""

#: Decisions this tier can reach. ``t1`` is a REQUEST for the decision tier, not
#: an answer — the gateway owns what happens next (SDD 3.5 S3).
DECISION_ROUTE = "route"
DECISION_T1 = "t1"
DECISION_FALLBACK = "fallback"


@dataclass(frozen=True)
class Candidate:
    """One scored label."""

    label: str
    sim: float
    source_ref: str | None = None
    origin: str = "seed"


@dataclass(frozen=True)
class RouterDecision:
    """T0 output. ``label`` is the best candidate even when ``decision`` is not
    ``route`` — the gateway needs it for the clarify options and the audit row."""

    decision: str
    label: str
    score: float
    margin: float
    top: tuple[Candidate, ...] = ()
    #: why T0 did not route on its own (audit + eval grouping); "" when it did.
    reason: str = ""


def _vector_literal(vector: Sequence[float]) -> str:
    """pgvector text literal. Same helper as the KB router (kept local so the
    two modules do not grow an import cycle through ``kb_answer_router``)."""
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def normalize_text(text: str) -> str:
    """The ONE surface form the intent embedder sees (spec kb-chat-intent-access R-5).

    NFC, case-folded, whitespace collapsed: "Chính sách …" and "chính sách …" are the
    same request, yet the embedding scored them 0.9113 vs 0.9055 against the same kb
    label and flipped a decision. Applied on BOTH sides — the turn (:func:`embed`) and
    every corpus writer (:func:`embed`, :func:`embed_many`) — so cosine compares one form.
    """
    folded = unicodedata.normalize("NFC", str(text or "")).casefold()
    return " ".join(folded.split())


def embed(text: str) -> list[float]:
    """Embed a user turn (or one corpus row) with the ``query`` instruction prefix.

    Delegates to the ONE embedding path (``knowledge.ingest._embed_text`` via
    ``kb_answer_router.embed_question``): the corpus in ``intent_example`` and
    the query MUST come from the same model/prefix convention or cosine is
    meaningless (§6.4 — one reader, one embedder). The text is
    :func:`normalize_text`-ed first.
    """
    from services.runtime.ai.kb_answer_router import embed_question

    return embed_question(normalize_text(text))


#: The instruction prefix of EVERY vector in ``intent_example`` and of every turn the
#: router scores (e5 ``query:``). Corpus writers (publish door, confirmed turns, the
#: eval seeding) must embed with this mode, or cosine compares two prefixes.
EMBED_KIND = "query"


def embed_many(texts: Sequence[str]) -> list[list[float]]:
    """Batch twin of :func:`embed` — same provider, same :data:`EMBED_KIND`.

    The one function a bulk corpus writer (the golden runner's seeding) calls, so the
    corpus is embedded exactly as the gateway embeds the query (R2 debt: the runner
    used ``kind='passage'``, which made golden/heldout numbers prefix noise).
    """
    from services.runtime.knowledge.ingest import _embed_batch

    return _embed_batch([normalize_text(t) for t in texts], kind=EMBED_KIND)


def knn(
    conn: Any, *, tenant_id: str, query_vector: Sequence[float],
    labels: Sequence[str], owner_sub: str, top_k: int,
) -> tuple[Candidate, ...]:
    """Best neighbour per ALLOWED label, strongest first, truncated to ``top_k``.

    Returns ``()`` when the caller has no labels (a principal with nothing they
    may run is a legitimate state, not an error) — the gateway then falls back.
    """
    allowed = [str(label) for label in labels if label]
    if not allowed:
        return ()
    started = time.perf_counter()
    with conn.cursor() as cur:
        cur.execute(_INTENT_SQL, {
            "tenant": tenant_id,
            "qvec": _vector_literal(query_vector),
            "labels": allowed,
            "sub": owner_sub,
        })
        rows = list(cur.fetchall())
    from .metrics import observe

    observe("t0_knn", time.perf_counter() - started)
    scored = [
        Candidate(label=str(row["label"]), sim=float(row["sim"]),
                  source_ref=row["source_ref"],
                  origin=str(row["origin"] or "seed"))
        for row in rows
    ]
    # Deterministic order: similarity desc, then label asc so equal scores never
    # depend on the planner's row order (the eval must be reproducible).
    scored.sort(key=lambda c: (-c.sim, c.label))
    return tuple(scored[: max(1, int(top_k))])


def decide(
    top: Sequence[Candidate], settings: IntentSettings, *, question: str = "",
    names: Mapping[str, str] | None = None,
) -> RouterDecision:
    """Pure T0 decision over scored candidates (no DB, no LLM, no clock).

    Rules, in order:
      * nothing scored, or top < ``tau_route`` ⇒ ``fallback`` to the KB cascade —
        the safe direction (its evidence gate can still refuse);
      * top1 − top2 < ``margin_clarify`` ⇒ ``t1``: two labels are too close to
        separate by cosine, which is exactly where the decision tier earns its
        cost (SDD 3.5 S3);
      * an END-TURN label below ``tau_short_circuit`` ⇒ ``fallback``: these
        labels end the turn with a canned reply, so a false hit REFUSES an
        answerable question (measured on the v2 router: tau alone short-circuited
        24.4% of real policy questions, tau+margin 1.6%);
      * an effectful label on a turn that ASKS HOW something works ⇒ ``t1``:
        "log nghỉ phép ở đâu" and "log nghỉ phép giúp em" share every content
        word, so the embedding cannot separate the two MOODS — the deterministic
        marker set says they differ, and T1 arbitrates;
      * an effectful label on a COMMAND that names a procedure ("chạy quy trình
        X") ⇒ ``t1`` as well, but as a command (:mod:`.mood`): the noun no longer
        reads as "asks how", so T1 picks the label without overturning the mood;
      * otherwise ⇒ ``route``.

    ``names`` (workflow id → name, the caller's ALLOWED workflows) switches on name
    grounding (:mod:`.grounding`): a progress question resolves to the workflow it
    names, or to bare ``status`` when it names none; a COMMAND that names exactly
    one workflow routes to it (folded tokens, so an unaccented command matches an
    accented name). Without ``names`` the rules above apply unchanged.
    """
    if not top:
        return RouterDecision(DECISION_FALLBACK, FALLBACK_LABEL, 0.0, 0.0, (),
                              "no_candidate")
    best = top[0]
    runner_up = top[1].sim if len(top) > 1 else -1.0
    margin = best.sim - runner_up
    if best.sim < settings.tau_route:
        return RouterDecision(DECISION_FALLBACK, FALLBACK_LABEL, best.sim,
                              margin, tuple(top), "below_tau_route")
    mood_label = _mood_label(best.label, question, names)
    if mood_label is not None:
        # Deterministic mood decides between a label and its READ-ONLY sibling before
        # any margin test: a run/status twin pair always sits inside the margin, and
        # the decision tier measured 6/11 "dạy em …" turns as KB (intent golden over
        # the ingress, 2026-10-20). Only non-effectful labels are produced here.
        return RouterDecision(DECISION_ROUTE, mood_label, best.sim, margin,
                              tuple(top), "mood_resolved")
    grounded = _command_target(question, names, top)
    if grounded is not None:
        # A command that names exactly one of the caller's workflows: Context
        # grounding decides, not the decision tier (which read the unaccented
        # "chay quy trinh sao ke ngan hang" as a KB question). The gateway still
        # applies the near-duplicate check and the S5 gate.
        return RouterDecision(DECISION_ROUTE, grounded, best.sim, margin,
                              tuple(top), "name_grounded")
    if question and is_effectful_prefix(best.label):
        from .stage_a_decide import policy_to_kb

        if policy_to_kb(question, top):  # R-4: a policy question goes to the KB
            return RouterDecision(DECISION_FALLBACK, FALLBACK_LABEL, best.sim, margin,
                                  tuple(top), "policy_question")
    if margin < settings.margin_clarify:
        return RouterDecision(DECISION_T1, best.label, best.sim, margin,
                              tuple(top), "ambiguous")
    if best.label in END_TURN_LABELS and best.sim < settings.tau_short_circuit:
        return RouterDecision(DECISION_FALLBACK, FALLBACK_LABEL, best.sim,
                              margin, tuple(top), "short_circuit_guard")
    if question and is_effectful_prefix(best.label):
        if asks_how(question):
            return RouterDecision(DECISION_T1, best.label, best.sim, margin,
                                  tuple(top), "mood_conflict")
        if asks_to_teach(question):
            # "dạy em quy trình …", "thêm việc tự động …": a request to CREATE an
            # automation that happens to resemble an existing one. T1 chooses
            # (``teach`` is in the candidates); the marker never decides alone.
            return RouterDecision(DECISION_T1, best.label, best.sim, margin,
                                  tuple(top), "mood_teach")
        if imperative_over_topic(question):
            # "chạy quy trình X": the procedure noun is not a question, but it is
            # also not proof of WHICH procedure — the decision tier chooses among
            # the candidates (spec tax-reconciliation-onboarding R-2). Its mood
            # check then stays silent because ``asks_how`` is False.
            return RouterDecision(DECISION_T1, best.label, best.sim, margin,
                                  tuple(top), "mood_imperative")
    return RouterDecision(DECISION_ROUTE, best.label, best.sim, margin,
                          tuple(top))


def _mood_label(best_label: str, question: str,
                names: Mapping[str, str] | None = None) -> str | None:
    """The read-only label a turn's MOOD selects, or ``None`` (pure, no model).

    * asks how far a run has got ("xong chưa", "chạy tới đâu") and the best label
      is a workflow or its status twin ⇒ ``status:<id>`` (or bare ``status``).
      With ``names`` the WORKFLOW comes from the turn, not from the neighbour: the
      one workflow the turn names, else bare ``status`` (the caller's latest runs);
    * asks to CREATE an automation and is not a question ⇒ ``teach``.
    Neither can start anything, so a wrong mood costs a card, never a run.
    """
    if not question:
        return None
    from .mood import asks_status

    family, _, ident = best_label.partition(":")
    if family in ("workflow", "status") and asks_status(question):
        if names is not None:
            from .grounding import named_workflow

            named = named_workflow(question, names, prefer=ident or None)
            return f"status:{named}" if named else "status"
        return f"status:{ident}" if ident else "status"
    from .mood import asks_beyond_topic

    if asks_to_teach(question) and not asks_beyond_topic(question):
        # The procedure noun is the OBJECT of the creation verb ("thiết lập quy trình
        # mới …"), so only a marker other than that noun makes it a question.
        return "teach"
    return None


def _command_target(question: str, names: Mapping[str, str] | None,
                    top: Sequence[Candidate] = ()) -> str | None:
    """``workflow:<id>`` when the turn is a command naming exactly one workflow.

    Only workflows the kNN OFFERED for this turn (``top``) may be grounded — the same
    "choose within the candidates" rule the decision tier follows. A workflow with no
    examples (never offered) cannot win on a shared word alone.
    """
    if not question or not names:
        return None
    from .grounding import is_command, named_workflow

    if not is_command(question):
        return None
    offered = {c.label.split(":", 1)[1] for c in top
               if c.label.startswith(("workflow:", "status:"))}
    named = named_workflow(question, {w: n for w, n in names.items() if w in offered})
    return f"workflow:{named}" if named else None


def asks_how(question: str) -> bool:
    """``True`` when the turn asks HOW/WHERE/WHEN something works.

    Reuses the deterministic, diacritic-folded marker set already measured and
    tuned on real HR turns (``kb_answer_router.asks_for_information``) through
    :mod:`.mood`, which only stops a procedure NOUN in a command ("chạy quy
    trình X") from reading as a question (spec tax-reconciliation-onboarding R-2).
    """
    from .mood import asks_how as _asks_how

    return _asks_how(question)


def asks_to_teach(question: str) -> bool:
    """See :func:`services.runtime.intent.mood.asks_to_teach`."""
    from .mood import asks_to_teach as _teach

    return _teach(question)


def asks_status(question: str) -> bool:
    """See :func:`services.runtime.intent.mood.asks_status`."""
    from .mood import asks_status as _status

    return _status(question)


def leads_with_imperative(question: str) -> bool:
    """See :func:`services.runtime.intent.mood.leads_with_imperative`."""
    from .mood import leads_with_imperative as _leads

    return _leads(question)


def imperative_over_topic(question: str) -> bool:
    """See :func:`services.runtime.intent.mood.imperative_over_topic`."""
    from .mood import imperative_over_topic as _imperative

    return _imperative(question)


__all__ = [
    "DECISION_FALLBACK", "DECISION_ROUTE", "DECISION_T1", "Candidate",
    "RouterDecision", "asks_how", "asks_to_teach", "decide", "embed",
    "imperative_over_topic",
    "knn", "normalize_text",
]
