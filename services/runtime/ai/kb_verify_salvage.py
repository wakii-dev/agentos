"""R-7 — one unprovable claim must not kill a whole grounded answer.

Spec ``kb-harness-wave-3`` R-7 · T-15 · harness component 3 (**Validation**).

Measured on the real CI chat log (``kb-quality-wave-2`` E-17 / N8):
``uncited_content_sentence`` was the reason for **10 of 17** ``verify_failed`` turns,
and wave 3 measured **14 of 25** turns unsalvageable over three days. The verifier
was right every time — a sentence without a ``[c:id]`` marker, or a figure no cited
passage holds — but the employee lost an answer whose OTHER sentences were proven.

**The verifier is not relaxed.** Not one assertion is weakened: the grounding rule,
the marker grammar and "every claim must live in a cited chunk" are untouched (§13.3
forbids going green by loosening a check; R-25 forbids it explicitly). This module
changes the TEXT instead — it drops the offending sentence and re-runs the SAME
:func:`kb_answer_verify.verify_answer`, UNCHANGED and in full, on what is left.

**The claim graph (R-7 (2)) — deterministic, no model.** A sentence is not an
island: dropping "Trường hợp nhân viên thử việc thì không áp dụng." leaves a
remainder that still VERIFIES while now saying the opposite of the policy — silently
wrong, which §0 forbids far more firmly than it dislikes a refusal. So the answer is
read as a graph whose **nodes** are the content sentences the verifier itself walks
(:func:`kb_answer_verify.content_sentences` — one walk, so a node is exactly a
sentence the verifier judges) and whose **edges** (``dependent → antecedent``) are
drawn when a sentence is an item of a list lead-in, carries a conditional/exception
marker (:data:`CONDITION_MARKERS`), or opens by pointing back
(:data:`kb_anaphora.DEICTIC`); the last two attach to the nearest preceding content
sentence, the clause they qualify. **ONE definition of "condition", two readers**
(R-7 (2), §6.4): the set lives here and :mod:`kb_condition_audit` imports it.

**The five prune rules (R-7 (3)) — ALL must say YES, else refuse as today:** (a) the
sentence is NOT an item of a list (its lead-in counts it); (b) it is NOT the
condition/exception node of a surviving sentence; (c) NO surviving sentence depends
on it; (d) the remainder re-verifies under the ORIGINAL verifier, in full; (e) the
remainder still ANSWERS the question — ≥1 content sentence AND ≥1 of the question's
own content terms (:mod:`kb_clarify_terms`).

Every refusing branch keeps today's outcome exactly: ``verify_failed`` + the
``kb_unanswered`` backlog row (R-7 (4) — a prune that silently emptied the backlog
would hide the corpus gap the refusal reports). ``claim_not_in_cited_chunk`` becomes
salvageable ONLY when the offence localises to exactly ONE sentence
(``VerifyResult.offending``); ``no_citation_marker`` and
``redaction_sentinel_leftover`` never are.

Behind :func:`enabled` (``AGENTOS_KB_CLAIM_PRUNE``, **default OFF**): R-7's
acceptance demands the conjunction set be measured on real turns before it decides,
and rejected answer text is not persisted yet (Stage-0 §c.1). While OFF the graph is
still built and the decision it WOULD take is counted under ``mode="shadow"`` — that
series IS the missing measurement — while the turn ships today's answer.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Sequence

from . import kb_verify_subject as subject_mod
from . import metrics as _ai_metrics

# ``_LEAD_IN_WINDOW``/``_LINE_SPLIT_RE``/``_is_list_lead_in`` are the verifier's OWN
# layout vocabulary, reused by rule (a) (R-7 (2)): private there only because
# nothing else needed them, and a second definition is what §6.4 forbids.
from .kb_answer_verify import (
    _LEAD_IN_WINDOW,
    _LINE_SPLIT_RE,
    REASON_UNCITED_SENTENCE,
    REASON_UNGROUNDED_CLAIM,
    VerifyResult,
    _is_list_lead_in,
    content_sentences,
    count_content_sentences,
    first_uncited_sentence,
    strip_markers,
    verify_answer,
)
from .kb_persona import PERSONA_FRAME_LINES

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: Hardest bound on the drop/re-verify loop. Each pass removes at least one
#: sentence, so the loop terminates on its own; this caps the WORK (and the log
#: noise) when a model emits a wall of uncited prose — an answer not worth saving.
MAX_DROPS = 8

#: A bullet or an ordinal opening a line — rule (a). A LOOSER superset of the
#: verifier's own item pattern, deliberately NOT imported from it: there it decides
#: whether a lead-in is exempt, here only whether to give up. A disagreement can
#: therefore only make this module more conservative (refuse), never less.
_LIST_ITEM = re.compile(r"^\s*(?:[-*+•–—]|\(?\d{1,2}[.)]|[a-zđ][.)])\s+",
                        re.IGNORECASE)

# ── the ONE conditional/exception vocabulary (R-7 (2)) ───────────────────────
# MEASURED, not guessed. Stage-0 T-1 ran three candidate sets over 5 890 real
# answer sentences and hand-labelled a stratified 120-sentence sample
# (``docs/_handoff/kb-harness-wave-3-stage-0-baseline.md`` §c.3/§c.4): the set the
# spec sketched scored P 0.767 / R 0.730, a precision-tuned set P 0.978 / R 0.698,
# and the WIDE set below **P 0.787 / R 0.937**. WIDE is right because this set is a
# fail-closed VETO: a false NEGATIVE drops a condition sentence silently and ships
# a wrong answer, while a false POSITIVE only refuses the salvage — i.e. today's
# behaviour. Recall is the number to maximise.
#
# **BARE "tru" IS BANNED** and must never be added back: measured 335 matches of
# which 305 (91.0 %) are the second syllable of a domain compound — "giảm trừ" 138,
# "cư trú" 46, "khấu trừ" 46, "nội trú" 25, "lưu trú" 15 — so it would veto a fifth
# of all answers for nothing. Entries are FOLDED ASCII (``kb_scope.fold``) matched
# on word boundaries; the probe's longer forms are subsumed by shorter ones here.

CONDITION_MARKERS: tuple[str, ...] = (
    # condition / hypothesis
    "neu", "truong hop", "khi", "tuy", "dieu kien",
    # exception / exclusion
    "khong ap dung", "khong bao gom", "loai tru", "ngoai tru",
    # audience restriction (R-10 calls this out as a condition too)
    "ap dung cho", "chi ap dung", "danh cho", "doi voi", "chi duoc",
    # bound that changes who the figure applies to
    "toi thieu", "toi da", "tro len",
)

CONDITION_RE = re.compile(
    r"\b(?:%s)\b" % "|".join(re.escape(m) for m in CONDITION_MARKERS))

#: A sentence's OPENING clause for the deictic test: up to the first comma — so
#: "Với trường hợp này, anh chị cần…" counts (the deictic is not at character 0),
#: and a comma-less sentence is ONE clause, hence its own opening. A demonstrative
#: inside a single clause does point back, and flagging it only ADDS a veto.
_OPENING_RE = re.compile(r"^[^,]*")


def _fold(text: str) -> str:
    from . import kb_scope as scope_mod

    return scope_mod.fold(text or "")


def is_condition_clause(text: str) -> bool:
    """Does ``text`` state a condition, an exception or an audience restriction?

    The ONE reader-facing door onto :data:`CONDITION_MARKERS`. Pure, folded, and
    deliberately recall-heavy (see the measurement above)."""
    return bool(CONDITION_RE.search(_fold(text)))


def opens_with_deictic(text: str) -> bool:
    """Does ``text`` OPEN by pointing back into the answer ("Trường hợp này…")?

    Reuses :data:`kb_anaphora.DEICTIC` — the repo's one definition of a
    demonstrative/bare-pronoun reference — over the opening clause."""
    from . import kb_anaphora

    opening = _OPENING_RE.match(_fold(text))
    return bool(opening and kb_anaphora.DEICTIC.search(opening.group(0)))


@dataclass(frozen=True)
class ClaimNode:
    """One sentence, with the three structural facts R-7 reads."""

    line_index: int
    sentence_index: int
    text: str
    cited: bool
    list_item: bool
    condition: bool
    deictic: bool

    @property
    def key(self) -> tuple[int, int]:
        return self.line_index, self.sentence_index

    @property
    def dependent(self) -> bool:
        """Does this sentence lean on an earlier one for its meaning?"""
        return self.condition or self.deictic or self.list_item


@dataclass(frozen=True)
class ClaimGraph:
    """Nodes + ``dependent → antecedent`` edges. Deterministic, no model."""

    nodes: tuple[ClaimNode, ...] = ()
    edges: tuple[tuple[tuple[int, int], tuple[int, int]], ...] = ()

    def node(self, key: tuple[int, int]) -> ClaimNode | None:
        return next((n for n in self.nodes if n.key == key), None)

    def antecedents_of(self, key: tuple[int, int]) -> tuple[tuple[int, int], ...]:
        """What ``key`` leans on — read by rule (b)."""
        return tuple(dst for src, dst in self.edges if src == key)

    def dependents_of(self, key: tuple[int, int]) -> tuple[tuple[int, int], ...]:
        """What leans on ``key`` — read by rule (c)."""
        return tuple(src for src, dst in self.edges if dst == key)

    def locate(self, sentence: str) -> ClaimNode | None:
        """The node whose text IS ``sentence``; ``None`` ⇒ the caller refuses."""
        target = (sentence or "").strip()
        return next((n for n in self.nodes if n.text == target), None) if target else None


def claim_graph(text: str,
                by_id: dict[int, dict[str, Any]] | None = None) -> ClaimGraph:
    """Build the claim graph of ``text`` (R-7 (2)).

    An edge goes to the NEAREST PRECEDING content sentence — what a conditional
    clause or a demonstrative actually qualifies in Vietnamese policy prose. A
    dependent with no predecessor (the answer OPENS with a condition) gets no edge,
    so rules (b)/(c) have nothing to protect and it is judged on its own.

    Rule (a)'s "is this an item?" reuses BOTH of the verifier's own notions (R-7 (2)
    "tái dùng ``_LIST_ITEM``/``_is_list_lead_in``"): a bullet/ordinal on the line, OR
    a line inside the block a lead-in introduces — bounded exactly as the verifier
    bounds it (its window, truncated at the next lead-in). The second leg is
    load-bearing: measured on an answer whose items carry NO bullet glyph ("Anh chị
    có 2 cách nhé:" + two plain lines), the glyph test alone let an item be dropped
    and the remainder — a lead-in counting TWO options above ONE — still verified. A
    closed-list PERSONA line is never a lead-in though several end in a colon
    ("Cái này Tím có sẵn trong văn bản nha:"): it introduces the answer, not an
    enumeration, and counting it vetoed every prune on a turn with an opener.
    """
    lines = [ln for ln in _LINE_SPLIT_RE.split(text or "") if ln.strip()]
    lead_ins = {i for i, line in enumerate(lines)
                if line.strip() not in PERSONA_FRAME_LINES
                and _is_list_lead_in(line, lines[i + 1:], by_id)}
    introduced: set[int] = set()
    for start in lead_ins:
        for j in range(start + 1, min(len(lines), start + 1 + _LEAD_IN_WINDOW)):
            if j in lead_ins:
                break
            introduced.add(j)
    nodes: list[ClaimNode] = []
    for line, index, sentence, cited in content_sentences(text, by_id):
        nodes.append(ClaimNode(
            line_index=line, sentence_index=index, text=sentence, cited=cited,
            list_item=bool(_LIST_ITEM.match(lines[line])) or line in introduced,
            condition=is_condition_clause(sentence),
            deictic=opens_with_deictic(sentence)))
    edges: list[tuple[tuple[int, int], tuple[int, int]]] = []
    for position, node in enumerate(nodes):
        if position and node.dependent:
            edges.append((node.key, nodes[position - 1].key))
    return ClaimGraph(tuple(nodes), tuple(edges))


OUTCOME_PRUNED = "pruned"
OUTCOME_REFUSED_DEPENDENCY = "refused_dependency"
OUTCOME_REFUSED_CONDITION = "refused_condition"
OUTCOME_REFUSED_REMAINDER = "refused_remainder"
OUTCOME_REFUSED_UNSALVAGEABLE = "refused_unsalvageable"

#: Closed label space (R-7's KPI ``salvage_outcome``); an unknown value folds to
#: ``other``, the posture of ``knowledge.metrics_extra.record_infra_error``.
OUTCOMES: tuple[str, ...] = (
    OUTCOME_PRUNED, OUTCOME_REFUSED_DEPENDENCY, OUTCOME_REFUSED_CONDITION,
    OUTCOME_REFUSED_REMAINDER, OUTCOME_REFUSED_UNSALVAGEABLE,
)

#: ``on`` = the prune DECIDED this turn. ``shadow`` = the switch is off, the turn
#: shipped today's behaviour, and this is what the prune WOULD have done — the
#: measurement R-7 requires before the switch may be flipped.
MODE_ON = "on"
MODE_SHADOW = "shadow"

SALVAGE_OUTCOME = _ai_metrics.KB_SALVAGE_OUTCOME  # declared once in ai/metrics.py (T-3)


def record(outcome: str, mode: str) -> None:
    """Count one prune decision (bounded ``outcome``/``mode``, R-7)."""
    SALVAGE_OUTCOME.labels(
        outcome=outcome if outcome in OUTCOMES else "other",
        mode=mode if mode in (MODE_ON, MODE_SHADOW) else "other").inc()


def enabled() -> bool:
    """Whether the prune DECIDES (``AGENTOS_KB_CLAIM_PRUNE``, default OFF)."""
    from services.api.config_tunables import get_kb_claim_prune_enabled

    return get_kb_claim_prune_enabled()


@dataclass(frozen=True)
class Salvage:
    """Outcome of the attempt. ``ok`` false ⇒ the caller refuses exactly as before.

    ``text`` is the RAW remainder (markers intact), so the caller keeps its display
    pipeline. ``result`` is the UNCHANGED verifier's verdict on that remainder — the
    caller reads ``cited_ids`` from it, so citations can only name chunks the
    SURVIVING text cites. ``outcome`` is the R-7 KPI label, ``shadow_outcome`` what
    the prune would have decided while the kill-switch is off."""

    ok: bool
    text: str = ""
    result: VerifyResult = VerifyResult(False)
    dropped: tuple[str, ...] = ()
    outcome: str = OUTCOME_REFUSED_UNSALVAGEABLE
    shadow_outcome: str = ""


def salvageable_reason(failure: VerifyResult, *, strict: bool) -> bool:
    """May a failure of this REASON be pruned at all?

    ``uncited_content_sentence`` and R-3 ``subject_mismatch`` always (the sentence IS it).
    ``claim_not_in_cited_chunk`` only under the prune (``strict``) and only when every
    ungrounded figure localises to exactly ONE sentence — R-7's "chỉ khi offence định
    vị đúng một câu mang figure đó". Never anything else: a marker naming a chunk
    outside this turn's evidence, or a leftover sentinel, are SUBSTANCE defects that
    dropping a sentence would hide."""
    if failure.ok:
        return False
    if failure.reason in (REASON_UNCITED_SENTENCE, subject_mod.REASON_SUBJECT_MISMATCH):
        return True
    if failure.reason != REASON_UNGROUNDED_CLAIM or not strict:
        return False
    located = {(o.sentence_index, o.line_index) for o in failure.offending
               if o.reason == REASON_UNGROUNDED_CLAIM}
    return len(located) == 1 and all(k[0] >= 0 for k in located)


def _target(failure: VerifyResult, remainder: str, hits: Sequence[dict[str, Any]],
            graph: ClaimGraph, question: str) -> str | None:
    """The sentence this pass wants to drop, or ``None`` when nothing is left to do.

    Uncited: the verifier's own "first uncited sentence" (the readings cannot drift).
    Ungrounded: the single node the offences point at (:func:`salvageable_reason`).
    Subject (R-3): the first offence RE-LOCATED on the remainder (a drop shifts lines)."""
    if failure.reason == REASON_UNGROUNDED_CLAIM:
        located = [o for o in failure.offending if o.reason == REASON_UNGROUNDED_CLAIM]
    elif failure.reason == subject_mod.REASON_SUBJECT_MISMATCH:
        located = list(subject_mod.subject_offences(remainder, hits, question=question))
    else:
        return first_uncited_sentence(remainder, _by_id(hits))
    node = graph.node((located[0].line_index, located[0].sentence_index)) if located else None
    return node.text if node else None


def _vetoed(node: ClaimNode, graph: ClaimGraph, *, strict: bool) -> str:
    """Rules (a)–(c) over one candidate node. ``""`` ⇒ it may be dropped.

    "Surviving" is read conservatively — every OTHER node survives this pass, since
    a drop is attempted one sentence at a time. So (b) refuses whenever the
    candidate is a condition node with an antecedent, and (c) whenever anything
    points at it."""
    if node.list_item:
        return OUTCOME_REFUSED_DEPENDENCY        # (a) an enumeration is a UNIT
    if not strict:
        return ""
    if node.condition and graph.antecedents_of(node.key):
        return OUTCOME_REFUSED_CONDITION         # (b) it qualifies a survivor
    if graph.dependents_of(node.key):
        return OUTCOME_REFUSED_DEPENDENCY        # (c) a survivor leans on it
    return ""


def still_answers(remainder: str, question: str) -> bool:
    """Rule (e): does ``remainder`` still answer ``question``?

    ≥1 content sentence AND ≥1 of the question's own content terms, both read through
    the existing deterministic vocabularies (:func:`count_content_sentences` and
    :mod:`kb_clarify_terms`, the R-31 ask-back's notion of "what is this question
    about"). No content terms ⇒ unverifiable ⇒ ``False`` (fail-closed)."""
    from . import kb_clarify_terms as terms

    if not count_content_sentences(remainder):
        return False
    wanted = terms.topic_terms(question)
    if not wanted:
        return False
    return bool(wanted & set(terms.words(strip_markers(remainder))))


def salvage(
    text: str, hits: Sequence[dict[str, Any]], failure: VerifyResult,
    *, question: str = "", tool_numbers: Sequence[Any] = (),
) -> Salvage:
    """Prune ``text`` to its provable remainder, or refuse exactly as today.

    ``failure`` is the verdict :func:`verify_answer` just returned for ``text``;
    anything it cannot handle comes straight back as "not salvageable", so a caller
    may hand every failure here. ``question`` feeds rule (e) and ``tool_numbers`` the
    R-8 re-verify — both must be the SAME values the first verification saw, or the
    remainder would be judged against different evidence. With the kill-switch OFF
    the returned decision is today's (uncited-only, list veto, drop + re-verify)
    while the strict one is computed and counted under ``mode="shadow"``; a failure
    in that shadow pass is logged and swallowed — a measurement never costs an
    answer."""
    subject_mod.record_offence(failure.reason)
    strict = enabled()
    decision = _prune(text, hits, failure, question=question,
                      tool_numbers=tool_numbers, strict=strict)
    if strict:
        record(decision.outcome, MODE_ON)
        return decision
    shadow = ""
    try:
        shadow = _prune(text, hits, failure, question=question,
                        tool_numbers=tool_numbers, strict=True).outcome
        record(shadow, MODE_SHADOW)
    except Exception:  # noqa: BLE001 — a shadow measurement never costs an answer
        logger.warning("kb verify salvage: shadow prune failed", exc_info=True)
    return Salvage(decision.ok, decision.text, decision.result, decision.dropped,
                   decision.outcome, shadow)


def _prune(
    text: str, hits: Sequence[dict[str, Any]], failure: VerifyResult,
    *, question: str, tool_numbers: Sequence[Any], strict: bool,
) -> Salvage:
    """One prune pass. ``strict`` ⇒ the R-7 rules, else the pre-R-7 behaviour. The
    LOOP is identical either way — drop, re-verify with the unchanged verifier,
    repeat — so the modes cannot drift; ``strict`` only widens which reasons are
    eligible and which vetoes apply."""
    if not salvageable_reason(failure, strict=strict):
        return Salvage(False, result=failure)
    remainder = text or ""
    dropped: list[str] = []
    for _ in range(MAX_DROPS):
        graph = claim_graph(remainder, _by_id(hits))
        sentence = _target(failure, remainder, hits, graph, question)
        if sentence is None:
            break
        node = graph.locate(sentence)
        if node is None:
            logger.warning("kb verify salvage: %r is not a graph node", sentence[:80])
            return Salvage(False, result=failure, dropped=tuple(dropped),
                           outcome=OUTCOME_REFUSED_UNSALVAGEABLE)
        veto = _vetoed(node, graph, strict=strict)
        if veto:
            logger.info("kb verify salvage: refusing (%s) — %r", veto, sentence[:80])
            return Salvage(False, result=failure, dropped=tuple(dropped), outcome=veto)
        shorter = _without(remainder, sentence)
        if shorter == remainder:
            # Nothing was removed — refuse rather than loop. Would mean the verifier
            # named a fragment this function cannot locate, which is a defect worth
            # seeing in the log, not worth papering over.
            logger.warning("kb verify salvage: could not remove %r", sentence[:80])
            return Salvage(False, result=failure, dropped=tuple(dropped),
                           outcome=OUTCOME_REFUSED_UNSALVAGEABLE)
        dropped.append(sentence)
        remainder = shorter
        if failure.reason == REASON_UNGROUNDED_CLAIM:
            break  # the offences located ONE sentence; re-verify decides the rest
        if not count_content_sentences(remainder):
            break
    if not count_content_sentences(remainder):
        # Nothing with a claim in it survived — a bare marker or a persona line
        # would verify (no claim, nothing uncited) and ship as an ANSWERED turn with
        # an empty reply. Keep the refusal: R-10 "mọi câu đều thiếu trích dẫn ⇒ giữ
        # nguyên hành vi từ chối".
        return Salvage(False, result=failure, dropped=tuple(dropped),
                       outcome=OUTCOME_REFUSED_UNSALVAGEABLE)
    # (d) the remainder faces the ORIGINAL verifier, in full, on the same evidence.
    result = verify_answer(remainder, hits, question=question, tool_numbers=tool_numbers)
    if not result.ok:
        logger.info("kb verify salvage: remainder still fails (%s)", result.reason)
        return Salvage(False, result=result, dropped=tuple(dropped),
                       outcome=OUTCOME_REFUSED_REMAINDER)
    # (e) and it must still answer the question that was asked.
    if strict and not still_answers(remainder, question):
        logger.info("kb verify salvage: remainder no longer answers the question")
        return Salvage(False, result=failure, dropped=tuple(dropped),
                       outcome=OUTCOME_REFUSED_REMAINDER)
    logger.info("kb verify salvage: dropped %d sentence(s), %d cited ids kept",
                len(dropped), len(result.cited_ids))
    return Salvage(True, remainder, result, tuple(dropped), OUTCOME_PRUNED)


def _by_id(hits: Sequence[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    return {int(h["chunk_id"]): h for h in hits if h.get("chunk_id") is not None}


def _without(text: str, sentence: str) -> str:
    """``text`` with the FIRST occurrence of ``sentence`` removed.

    Operates on the raw text (markers intact) because that is what the verifier
    re-reads, and LINE-PRECISELY: only the line that carried the sentence is
    rewritten, and it is dropped entirely when nothing but whitespace is left.
    Every other line — including the blank lines that separate a persona frame line
    from the body, which the verifier's own segmentation reads — is untouched."""
    target = (sentence or "").strip()
    if not target:
        return text
    lines = (text or "").split("\n")
    for i, line in enumerate(lines):
        if target not in line:
            continue
        rest = line.replace(target, "", 1)
        lines[i] = rest
        if not rest.strip():
            del lines[i]
        return "\n".join(lines).strip()
    return text


__all__ = [
    "CONDITION_MARKERS", "CONDITION_RE", "MAX_DROPS", "MODE_ON", "MODE_SHADOW",
    "OUTCOMES", "OUTCOME_PRUNED", "OUTCOME_REFUSED_CONDITION",
    "OUTCOME_REFUSED_DEPENDENCY", "OUTCOME_REFUSED_REMAINDER",
    "OUTCOME_REFUSED_UNSALVAGEABLE", "SALVAGE_OUTCOME", "ClaimGraph", "ClaimNode",
    "Salvage", "claim_graph", "enabled", "is_condition_clause", "opens_with_deictic",
    "record", "salvage", "salvageable_reason", "still_answers",
]
