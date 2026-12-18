"""Deterministic decision over Stage-A scores (spec R-6b, R-8, R-0).

Pure (no DB, no model, no clock): the same scores, settings and turn always give the
same :class:`Resolution`. Three outcomes the gateway acts on, plus one request:

* ``route``    — one label is confidently best and separated;
* ``fallback`` — hand the turn to the KB cascade. ONLY when the turn is not in the
  task/status family (R-8, amended 2026-10-28 by B, TD-2128: a turn Stage A cannot
  place that is out-of-scope chatter, an injection probe or a general question goes to
  the cascade, never to "Anh chị muốn làm việc nào ạ?"); the cascade's own evidence
  gate (``kb_evidence_admit``) still refuses an answer it cannot ground;
* ``clarify``  — ask with chips: the top options of the best family + the KB chip;
* ``t1``       — ask Stage B (the decision model) to pick among the shortlist. Only
  produced when the decision tier is ENABLED; with the tier off (CI today, TD-0298)
  the same situations resolve deterministically here (R-0: route by default with
  Stage A alone — never a general-LLM classifier).

The deterministic MOOD markers (:mod:`.mood`: asks_how / asks_status / asks_to_teach
/ imperative_over_topic) and name grounding (:mod:`.grounding`) are kept as rules
BEFORE Stage B, through the router's own helpers — one rule set, not a copy.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Sequence

from .config import IntentSettings
from .labels import END_TURN_LABELS, FALLBACK_LABEL, is_effectful_prefix
from .stage_a import (
    FAMILY_QUESTION, FAMILY_STATUS, FAMILY_TASK, Scored, family_of, family_top, shortlist,
)

DECISION_ROUTE = "route"
DECISION_FALLBACK = "fallback"
DECISION_CLARIFY = "clarify"
DECISION_T1 = "t1"

#: Chips offered on a clarify card: the top options of the leading family + KB.
CLARIFY_CHIPS = 3
#: The end-turn label a topic-free meta-turn is answered with (labels.END_TURN_LABELS).
SMALLTALK_LABEL = "smalltalk"
#: The end-turn label of work no capability does (TD-2201, :func:`_end_turn_reading`).
OUT_OF_SCOPE_LABEL = "out_of_scope"


@dataclass(frozen=True)
class Resolution:
    decision: str
    label: str
    score: float
    margin: float
    shortlist: tuple[Scored, ...] = ()
    reason: str = ""
    family: str = ""
    #: clarify chips (labels), best first; the KB chip is always last.
    chips: tuple[str, ...] = ()


def _router():
    from . import router

    return router


def chips_for(scored: Sequence[Scored], family: str, *, n: int = CLARIFY_CHIPS
              ) -> tuple[str, ...]:
    """The ``n`` chips of ``family`` (:func:`.stage_a.family_top`), then the KB chip.

    Read from the FULL ranked list, not the shortlist: the shortlist's own family cap
    must not decide which in-family candidate the user is offered.
    """
    real = [c for c in scored if c.label != FALLBACK_LABEL]
    picked = [c.label for c in family_top(real, family, n)]
    if not picked:
        picked = [c.label for c in scored if c.label != FALLBACK_LABEL][:n]
    return tuple(picked) + (FALLBACK_LABEL,)


def asks_about(question: str) -> bool:
    """The turn is a QUESTION about a topic, not a (polite) request to do it.

    ``asks_how`` (the measured marker set), or a WH turn (``?`` / ai, nào, gì, đâu,
    bao nhiêu — :func:`.grounding.asks_wh`) without a request particle
    (:func:`.mood.has_request_marker`): "rà hộ em xem hoá đơn nào sai" stays a
    request; "ai duyệt kết quả đối soát thuế?" is a question. Deterministic.
    """
    from .grounding import asks_wh
    from .mood import asks_to_do, has_request_marker, request_object

    if _router().asks_how(question):
        # The measured marker set wins even inside a request: a false "question"
        # costs a KB answer, a false "request" can START a run (wrong_route_effectful
        # gate = 0). Measured 2026-10-24 (R2 handoff): letting a request particle
        # override it added 3–4 false runs on question turns.
        return True
    # "rà hộ em xem hoá đơn nào sai": the WH word is EMBEDDED in a request — only a
    # request PARTICLE says so; an opening verb does not ("xuất data … thì cần cấp
    # nào duyệt?" opens with "xuất" and is a question — false run otherwise).
    if not asks_wh(question) or has_request_marker(question):
        return False
    # "check xem có văn bản nào về …": in a request the WH word may be an indefinite
    # ("any") — read the request's object without those frames (mood.request_object).
    return not asks_to_do(question) or asks_wh(request_object(question))


def policy_to_kb(question: str, scored: Sequence[Scored]) -> bool:
    """A policy question (:func:`.mood.asks_about_policy`) AND a KB label among the
    candidates (the caller may ask the KB) — the R-4 rule, shared with ``router.decide``."""
    from .mood import asks_about_policy

    return (any(c.label.startswith("kb:") for c in scored)
            and asks_about_policy(question))


def _topic_free(question: str) -> bool:
    from .mood import topic_free

    return topic_free(question)


def kb_lead(question: str, ranked: Sequence[Scored], margin: float) -> Scored | None:
    """R-5 (spec kb-chat-answer-integrity, OQ-1 decided by B 2026-12-11, #3107): the
    mirror of :func:`effectful_rival` — a QUESTION whose KB reading clearly leads every
    run is answered from the documents.

    Returns the best ``kb:*`` label when the turn is question-shaped (it ends with "?",
    or :func:`asks_about` reads it as a question — a WH word embedded in a request such
    as "rà hộ em xem hoá đơn nào sai" is not), that label is first in ``ranked`` (the
    balanced Stage-A scores BEFORE the request-mood demotion) and it beats EVERY
    effectful label there by ``margin`` (``IntentSettings.effectful_margin``, the same
    threshold a run needs to beat the KB). Otherwise ``None``. The request demotion
    (R-7) still holds for statement-shaped requests and whenever a run leads or sits
    within the margin; a miss costs a KB answer, never a run. A turn carrying a request
    marker in request position ("cho em xin …", "… giúp em được không?") is a polite request,
    not a question, and keeps the R-7 reading.
    """
    if not question or not ranked or not ranked[0].label.startswith("kb:"):
        return None
    if not (question.rstrip().endswith("?") or asks_about(question)):
        return None
    from .mood import has_request_marker

    if has_request_marker(question):  # "cho em xin nghỉ 2 ngày được không?" is a request
        return None
    runs = [c.score for c in ranked if is_effectful_prefix(c.label)]
    if not runs or ranked[0].score - max(runs) < margin:
        return None
    return ranked[0]


def asks_for_work(question: str) -> bool:
    """A request to do something (deterministic; the complement of :func:`asks_about`
    on turns that carry a request signal)."""
    from .mood import asks_to_do

    return asks_to_do(question)


def _end_turn_reading(ranked: Sequence[Scored], settings: IntentSettings) -> bool:
    """The corpus reads the turn as OUT OF SCOPE: the strongest label overall is
    ``out_of_scope`` and its nearest example clears ``tau_short_circuit`` — the bar an
    end-turn label already needs to end a turn.

    Then a request particle ("Dịch … giúp mình với") says HOW the turn is phrased, not
    that it is work, and the request demotion must not hide that reading behind the
    nearest workflow (TD-2201). Data decides (the ``out_of_scope`` examples,
    :data:`.examples.PLATFORM_PACK`), not a marker: a request nearer to a workflow
    keeps its demotion, a workflow within ``margin_clarify`` is still ASKED, and the
    effectful-margin rule is unchanged. ``smalltalk`` is not read here: a request
    carries a topic, and a topic-free turn is already answered as smalltalk above.
    """
    top = ranked[0] if ranked else None
    return (top is not None and top.label == OUT_OF_SCOPE_LABEL
            and top.best >= settings.tau_short_circuit)


_RECORD_RE = re.compile(r"https?://\S+|\b[A-Za-z]{2,}-\d+\b|\b\d{8,}\b")


def names_a_record(question: str) -> bool:
    """The turn carries a concrete record reference: a link, a ticket key (ABC-123) or a
    long code (an order / document number). Pure, no per-use-case vocabulary."""
    return bool(question and _RECORD_RE.search(question))


def work_turn(best: Scored, question: str) -> bool:
    """R-8 (amended 2026-10-28, TD-2128): the turn ITSELF is in the task/status family.

    Read only when Stage A could not place the turn (below ``tau_route``, or inside
    ``margin_clarify`` with the tier off) — the one place where the label family alone
    is not evidence: an out-of-scope or injection turn always lands NEAR some label.
    Deterministic, no new marker set: a request (:func:`asks_for_work`) or a progress
    question (:func:`.mood.asks_status`) is work whatever Stage A found; otherwise the
    turn is work only when its best label is a task/status one AND the turn is not
    phrased as a question — ``?`` or a WH word (:func:`.grounding.asks_wh`), or a
    closing yes/no particle (:func:`.grounding.asks_yes_no`); "không"/"chưa" mid-turn
    are negations, not questions (TD-2205: "phiếu thu chưa lên Bravo" is a complaint
    about a task) — an unregistered command ("đặt phòng họp …") is still ASKED. No text
    to read ⇒ the label family decides.
    """
    from .grounding import asks_wh, asks_yes_no
    from .mood import asks_status

    if not question:
        return best.family in (FAMILY_TASK, FAMILY_STATUS)
    if asks_for_work(question) or asks_status(question):
        return True
    asked = asks_wh(question) or asks_yes_no(question)
    return best.family in (FAMILY_TASK, FAMILY_STATUS) and not asked


def twin_ref(label: str) -> str | None:
    """The workflow id a ``workflow:<id>`` / ``status:<id>`` label refers to."""
    if label.startswith(("workflow:", "status:")):
        return label.split(":", 1)[1]
    return None


def _prefer_run_twin(scored: Sequence[Scored]) -> tuple[Scored, ...]:
    """On a REQUEST, ``workflow:X`` goes before its read-only twin ``status:X`` (the two
    share the generated name, so cosine order between them is noise; a progress
    question was already resolved by the status mood marker before this point)."""
    if not scored or not scored[0].label.startswith("status:"):
        return tuple(scored)
    twin = "workflow:" + scored[0].label.split(":", 1)[1]
    run = next((c for c in scored if c.label == twin), None)
    if run is None:
        return tuple(scored)
    return (run,) + tuple(c for c in scored if c.label != twin)


def _rival(scored: Sequence[Scored]) -> Scored | None:
    """The strongest label that is NOT the best label's run/status twin.

    ``workflow:X`` and ``status:X`` are generated from the SAME name, so cosine cannot
    separate them and they always sit inside the margin. Which of the two a turn means
    is a MOOD question, already answered by the deterministic markers before the
    margin test (:func:`router._mood_label` — "xong chưa" ⇒ status). The margin is
    therefore measured against the nearest OTHER capability: that is the confusion a
    clarify question (or Stage B) has to resolve.
    """
    if not scored:
        return None
    ref = twin_ref(scored[0].label)
    for cand in scored[1:]:
        if ref is not None and twin_ref(cand.label) == ref:
            continue
        return cand
    return None


def effectful_rival(label: str, scores: Mapping[str, float], margin: float) -> str | None:
    """THE effectful-margin rule (AD-R2b-7; R-fix 2026-10-25) — one rule for every path.

    An effectful ``label`` (``workflow:``/``skill:``/``action:``) may be ROUTED only if
    it beats BOTH the best NON-effectful reading and the best OTHER effectful reading
    in ``scores`` by ``margin`` (``IntentSettings.effectful_margin``; orchestrator
    decision on OQ-Rfix-1: two runs within the margin are asked, never one started).
    Returns the blocking label — the non-run one first when both block — so the turn
    is asked showing both readings, or ``None`` when the run may go.

    * The run's own ``status:`` twin is not a rival (same capability, same name).
    * A label that is missing from ``scores`` has no evidence there ⇒ blocked by the
      best non-effectful reading (fail-closed).
    * A non-effectful ``label``, or no other reading in ``scores`` ⇒ ``None``.

    Callers (both MUST call this; no second copy of the rule):

    * Stage A (:func:`resolve`) — ``scores`` = the balanced Stage-A scores, before the
      request-mood demotion;
    * Stage B (:func:`.stage_b.run`) on the decision model's pick — called on BOTH
      evidence sets: the Stage-A shortlist balanced scores (the deterministic
      evidence, which is what binds: the calibrated readout is ≥ 2·t1_min_prob − 1
      apart from every other option in the route band and was measured over-confident,
      E2E-2 ece_t1 0.36) AND the calibrated probabilities. The model may pick the SAFE
      reading freely; it may not start a run that Stage A could not separate from one.
    """
    if not is_effectful_prefix(label):
        return None
    ref = twin_ref(label)
    best: dict[bool, tuple[str, float]] = {}  # effectful? -> strongest other reading
    for lab, score in scores.items():
        if lab == label or (ref is not None and twin_ref(lab) == ref):
            continue
        kind = is_effectful_prefix(lab)
        if kind not in best or float(score) > best[kind][1]:
            best[kind] = (lab, float(score))
    own = scores.get(label)
    for kind in (False, True):  # the non-run reading is reported first
        other = best.get(kind)
        if other is not None and (own is None or float(own) - other[1] < margin):
            return other[0]
    return None


def effectful_chips(scored: Sequence[Scored], label: str, rival: str) -> tuple[str, ...]:
    """Chips of an ``effectful_margin`` clarify: the run first, its best in-family
    neighbour, the blocking non-run reading, then the KB chip."""
    base = chips_for(scored, family_of(label), n=CLARIFY_CHIPS - 1)[:-1]
    lead = (label,) + tuple(x for x in base if x != label)[:CLARIFY_CHIPS - 2]
    extra = () if rival == FALLBACK_LABEL or rival in lead else (rival,)
    return lead + extra + (FALLBACK_LABEL,)


def _as_candidates(short: Sequence[Scored]):
    router = _router()
    return tuple(router.Candidate(label=c.label, sim=c.score, source_ref=c.source_ref,
                                  origin=c.origin) for c in short)


def _to_kb(scored: Sequence[Scored], settings: IntentSettings, out, reason: str
           ) -> Resolution:
    """Hand a QUESTION to the KB: to the best-scoring ``kb:<scope>`` when it clears
    ``tau_route`` on its nearest example (the scope matters to the cascade), else to
    the default cascade. Never to an end-turn label (a canned reply on a coin flip)."""
    kb = next((c for c in scored if c.label.startswith("kb:")), None)
    if kb is not None and kb.best >= settings.tau_route:
        return out(DECISION_ROUTE, kb.label, reason, FAMILY_QUESTION)
    return out(DECISION_FALLBACK, FALLBACK_LABEL, reason, FAMILY_QUESTION)


def resolve(scored: Sequence[Scored], settings: IntentSettings, *, question: str = "",
            names: Mapping[str, str] | None = None, tier_enabled: bool = False
            ) -> Resolution:
    """The deterministic Stage-A decision (see module docstring for the order)."""
    router = _router()
    if not scored:
        return Resolution(DECISION_FALLBACK, FALLBACK_LABEL, 0.0, 0.0, (), "no_candidate",
                          FAMILY_QUESTION)
    if question and _topic_free(question):
        # OQ-R2-3 (decided, safest): a meta-turn with no topic ("cho em hỏi chút được
        # ko ạ", "oke em nhé") is not a KB question and not work — it is answered as
        # smalltalk (the persona invites the actual question), never by the KB
        # cascade and never by a run that happened to sit nearest.
        talk = next((c for c in scored if c.label == SMALLTALK_LABEL), None)
        if talk is not None:
            return Resolution(DECISION_ROUTE, talk.label, talk.score, 0.0,
                              shortlist(scored), "topic_free", FAMILY_QUESTION)
        return Resolution(DECISION_CLARIFY, scored[0].label, scored[0].score, 0.0,
                          shortlist(scored), "topic_free", FAMILY_QUESTION,
                          chips_for(scored, FAMILY_QUESTION))
    ranked = tuple(scored)  # before any mood reordering: the effectful-margin rival
    evidence: dict[str, float] = {}
    for cand in ranked:  # pre-demotion balanced scores: the effectful-margin evidence
        evidence.setdefault(cand.label, cand.score)
    if question and asks_for_work(question) and not _end_turn_reading(ranked, settings):
        # A REQUEST ("… giúp em", "xin nghỉ …"): the family is decided by mood, the
        # label within it by Stage A. Question-family labels stop competing (they
        # stay a clarify chip), so a 2 000-row KB cannot out-vote a workflow on
        # topic words it shares with the request (R-7, R-8). Not when the corpus
        # itself reads the request as end-turn (TD-2201, :func:`_end_turn_reading`).
        work = tuple(c for c in scored if c.family != FAMILY_QUESTION)
        if work:
            scored = work + tuple(c for c in scored if c.family == FAMILY_QUESTION)
        scored = _prefer_run_twin(scored)
    short = shortlist(scored)
    best = scored[0]
    rival = _rival(scored)
    runner_up = rival.score if rival is not None else -1.0
    margin = best.score - runner_up

    def out(decision: str, label: str, reason: str, family: str | None = None,
            chips: tuple[str, ...] = ()) -> Resolution:
        offered = short
        if decision == DECISION_T1:
            # The tier must SEE the best non-run reading (it may pick it), and Stage B
            # re-checks a run pick against it (effectful_rival) — so it is never capped
            # away by the request demotion + the per-family cap.
            # (``status:`` twins keep their own family slots; this is the best
            # KB / teach / end-turn reading, which the request demotion pushes down)
            safe_any = next((c for c in ranked if not is_effectful_prefix(c.label)
                             and twin_ref(c.label) is None), None)
            if safe_any is not None:
                offered = shortlist(scored, always=(FALLBACK_LABEL, safe_any.label))
        return Resolution(decision, label, best.score, margin, offered, reason,
                          family or best.family, chips)

    def clarify(reason: str, family: str | None = None) -> Resolution:
        fam = family or best.family
        return out(DECISION_CLARIFY, best.label, reason, fam, chips_for(scored, fam))

    mood = router._mood_label(best.label, question, names)
    if mood is not None:
        return out(DECISION_ROUTE, mood, "mood_resolved",
                   "teach" if mood == "teach" else "status")
    grounded = router._command_target(question, names, _as_candidates(short))
    if grounded is not None:
        return out(DECISION_ROUTE, grounded, "name_grounded", "task")
    lead = kb_lead(question, ranked, settings.effectful_margin)
    if lead is not None and best.label != lead.label:
        # R-5 (#3107): the request demotion moved a clearly leading KB reading of a
        # QUESTION behind a run (#3052: kb:default 0.917 vs the best workflow 0.859).
        return _to_kb(ranked, settings, out, "kb_lead_question")
    if question and best.family in (FAMILY_TASK, FAMILY_STATUS) and policy_to_kb(question, scored):
        # R-4: "quy định / chính sách / chế độ …" asks what a rule says. With every
        # Stage-A score near 0.90 cosine cannot tell it from the run it resembles
        # (lc-leave 0.9328 vs wf_leave_request 0.9318), so the deterministic mood
        # decides — the KB, never a "which work?" card or the decision tier.
        return _to_kb(scored, settings, out, "policy_question")
    if question and best.family in (FAMILY_TASK, FAMILY_STATUS) and asks_about(question):
        # "… làm thế nào / ở đâu / ai duyệt …?": a question about the procedure — not a
        # run, and not "show my runs" either (a progress question was resolved above
        # by the status mood marker).
        if tier_enabled:
            return out(DECISION_T1, best.label, "mood_conflict")
        return _to_kb(scored, settings, out, "mood_question")
    # Absolute thresholds are read on the best label's NEAREST example (``best.best``,
    # the quantity ``tau_route`` / ``tau_short_circuit`` were measured on); the
    # balanced score ranks labels and sets the margin.
    if best.best < settings.tau_route:
        if best.family == FAMILY_QUESTION:
            return out(DECISION_FALLBACK, FALLBACK_LABEL, "below_tau_route")
        if not work_turn(best, question):
            # R-8 (amended, TD-2128): not a task/status turn ⇒ the cascade, whose
            # evidence gate refuses what it cannot ground.
            return _to_kb(scored, settings, out, "below_tau_route")
        # R-8: a task/status turn the corpus cannot place is ASKED, not sent to KB.
        return clarify(f"below_tau_{best.family}")
    if margin < settings.margin_clarify:
        if tier_enabled:
            return out(DECISION_T1, best.label, "ambiguous")
        second = rival
        # A turn that names a concrete record (link / ticket key / order code) and is not
        # phrased as a question reports a case to handle: when its top label is a KB scope
        # but the nearest rival is a work label, read it as work (#2174). Plain
        # statements without a record stay with the KB cascade (R-8 golden).
        reading = (second if best.family == FAMILY_QUESTION
                   and second.family in (FAMILY_TASK, FAMILY_STATUS)
                   and names_a_record(question) else best)
        if (best.family == FAMILY_QUESTION and second.family == FAMILY_QUESTION) \
                or not work_turn(reading, question):
            # two question labels (KB scopes / end-turn), or a turn that is not in the
            # task/status family (R-8 amended, TD-2128) — the cascade decides; never a
            # canned end-turn reply or a "which work?" card on a coin flip.
            return _to_kb(scored, settings, out, "ambiguous_question")
        # work_turn read the turn as work but the top label is a question one (a KB
        # scope, smalltalk): offer the work family of the nearest rival, never the
        # end-turn chips ("Chào hỏi" / "Ngoài phạm vi") alone (#2169).
        return clarify("ambiguous", second.family if best.family == FAMILY_QUESTION else None)
    if best.label in END_TURN_LABELS and best.best < settings.tau_short_circuit:
        return out(DECISION_FALLBACK, FALLBACK_LABEL, "short_circuit_guard")
    if question and is_effectful_prefix(best.label):
        if router.asks_to_teach(question):
            if tier_enabled:
                return out(DECISION_T1, best.label, "mood_teach")
            return clarify("mood_teach")
        if router.imperative_over_topic(question) and tier_enabled:
            return out(DECISION_T1, best.label, "mood_imperative")
    # A run must win against the best non-run reading by a margin; the request mood
    # demotion alone must not manufacture one (g-0221: kb:hr 0.891 vs a workflow
    # 0.892). Ask, showing both readings — or let the tier arbitrate; its pick is
    # re-checked by the SAME rule in Stage B (:func:`effectful_rival`).
    safe = effectful_rival(best.label, evidence, settings.effectful_margin)
    if safe is not None:
        if tier_enabled:
            return out(DECISION_T1, best.label, "effectful_margin")
        return out(DECISION_CLARIFY, best.label, "effectful_margin", best.family,
                   effectful_chips(scored, best.label, safe))
    return out(DECISION_ROUTE, best.label, "")


__all__ = [
    "CLARIFY_CHIPS", "DECISION_CLARIFY", "DECISION_FALLBACK", "DECISION_ROUTE",
    "DECISION_T1", "Resolution", "chips_for", "effectful_chips", "effectful_rival",
    "kb_lead", "policy_to_kb", "resolve", "work_turn",
]
