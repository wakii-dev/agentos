"""Re-ask the model for a span the publish gate refused (spec kb-harness-hardening R-12).

Until now a FAQ proposal whose ``answer_spans`` were not verbatim was quarantined and the
question went unanswered at T1, even though the SECTION usually did answer it — the model had
simply summarised instead of copying. That is a recall loss we can pay once to recover: ask
the same proposer again, hand it the gate's reason, and keep the retry **only if the same
deterministic gate now passes**.

Three invariants make this safe (rules.md §0 invariant 2 — the harness decides, not the model):

* **The gate still decides.** :func:`revise_proposal` re-runs :func:`faq_gate.verify_spans`
  on the retry and hands back the ORIGINAL proposal untouched when it does not pass, so the
  caller's own verification (``faq_publish._gate_one_faq`` verifies again, deliberately) sees
  exactly today's refusal and quarantines exactly today's row. Nothing here can publish.
* **Bounded.** At most :data:`MAX_REVISIONS` extra calls per proposal, and only for the
  reasons the gate marks fixable (``faq_gate.REVISABLE_REASONS`` — a wrong SPAN, not a
  refusal about the subject such as a conflict or a human's edit).
* **Only the model's own output.** A curated HR Q&A row and the deterministic mock proposer
  are never re-asked (``FaqProposal.proposer``), and a retry may change nothing but the
  spans: the question is carried over with :func:`dataclasses.replace`, so the row the caller
  already matched against an existing FAQ cannot move out from under it.

Every outcome is metered (:data:`REVISE_TOTAL`) because "we spend a second model call on
roughly N% of proposals and win it back in M%" is the only way to tell this loop is worth its
GPU time — and ``exhausted`` climbing is the signal that a corpus needs a prompt, not retries.
"""
from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any


from .faq_gen import FEATURE, MAX_SECTION_CHARS, PROPOSER_LLM
from .metrics_extra import FAQ_REVISE_TOTAL as REVISE_TOTAL  # T-3 owns the series

logger = logging.getLogger(__name__)

#: Extra model calls allowed for ONE proposal (R-12 "tối đa 2 lượt"). Two, because the
#: first retry fixes the common "summarised instead of copied" miss and the second covers
#: a model that copied the wrong sentence; a third has never been asked for, and an
#: unbounded loop would let one bad section burn a document's whole token budget.
MAX_REVISIONS = 2

#: Bounded ``result`` label (rules §6.7 — never free text):
#: ``accepted``    — a retry passed the gate and is what gets written;
#: ``exhausted``   — all :data:`MAX_REVISIONS` used, still refused ⇒ quarantined as before;
#: ``empty``       — the retry carried no span (the model declined, per rule 4 of the
#:                   prompt, or the forced-tool turn came back empty — §4.3);
#: ``error``       — the model call faulted (unavailable / breaker open / timeout).
REVISE_RESULTS: tuple[str, ...] = ("accepted", "exhausted", "empty", "error")


_SYSTEM_PROMPT = (
    "You fix ONE rejected answer extract taken from a Vietnamese internal policy section.\n"
    "A deterministic verifier compared your previous `answer_spans` with the section text "
    "and REFUSED them. Return spans that pass it:\n"
    "1. Copy CHARACTER-FOR-CHARACTER from `section_text`. Never summarise, rephrase, fix a "
    "typo, translate, or stitch two distant places together.\n"
    "2. Answer the SAME `question` — do not change the subject, do not answer a better "
    "question you noticed.\n"
    "3. Prefer the shortest contiguous run that answers it: one whole sentence, list item "
    "or table row at a time.\n"
    "4. If NOTHING in the section answers the question, return an EMPTY `answer_spans` "
    "list. An empty answer is simply left out; a wrong one would be read as policy.\n"
    "Text fields in Vietnamese."
)

_REVISE_TOOL: dict[str, Any] = {
    "name": "revise_kb_answer",
    "description": "Resubmit the answer spans, copied verbatim from the section",
    "input_schema": {
        "type": "object",
        "required": ["answer_spans"],
        "properties": {
            "answer_spans": {
                "type": "array",
                "description": ("Verbatim extracts of the section that answer the "
                                "question; empty when the section does not answer it"),
                "items": {"type": "string"},
            },
        },
    },
}


def _metered(proposal: Any, result: str) -> Any:
    """Count one revise outcome (bounded label) and return ``proposal`` unchanged."""
    REVISE_TOTAL.labels(result=result if result in REVISE_RESULTS else "other").inc()
    return proposal


def _ask(proposal: Any, section_text: str, reason: str, detail: str,
         tenant_id: str) -> Any | None:
    """One forced-tool retry through the redacting gateway; ``None`` when it yields no span.

    Same canonical path as the first proposal (``ai.gateway.call_tool``), so the section
    text is redacted, injection-defended and cost-audited identically — and the leftover
    sentinel check is repeated here, because a masked token the gateway could not restore
    would otherwise be published as part of a "verbatim" span.
    """
    from services.runtime.ai.gateway import call_tool, capture_spec_policy
    from services.runtime.ai.llm_service import LLMService

    outcome = call_tool(
        LLMService(),
        feature=FEATURE,
        system_prompt=_SYSTEM_PROMPT,
        payload={
            "question": str(getattr(proposal, "question", "")),
            "rejected_spans": [str(s) for s in getattr(proposal, "answer_spans", ())],
            "reject_reason": reason,
            "reject_detail": detail,
            "section_text": str(section_text)[:MAX_SECTION_CHARS],
        },
        tool=_REVISE_TOOL,
        policy=capture_spec_policy(),
        tenant_id=tenant_id,
    )
    if outcome.leftover_tokens():
        logger.warning("kb_derive revise: %d unrestored redaction tokens — dropped",
                       len(outcome.leftover_tokens()))
        return None
    spans = tuple(s.strip() for s in ((outcome.data or {}).get("answer_spans") or [])
                  if isinstance(s, str) and s.strip())
    if not spans:
        return None
    # Spans only: the question is the search key the caller already matched an existing
    # row against, and ``replace`` also carries ``paraphrases`` / ``proposer`` forward.
    return replace(proposal, answer_spans=spans)


def revise_proposal(proposal: Any, outcome: Any, section_text: str,
                    tenant_id: str = "", *, verify: Any = None) -> Any:
    """``proposal`` with gate-passing spans, or ``proposal`` unchanged — never ``None``.

    ``outcome`` is the :class:`faq_gate.GateOutcome` that refused it. Returning the original
    on every failure path is what keeps the caller's reject identical to the pre-R-12 one:
    it re-verifies and records the same reason, detail and quarantined row.

    ``verify`` (``proposal -> GateOutcome``) is the caller's FULL check — the publish path
    passes ``faq_gate.verify_proposal`` (spans + the R-3 answer-quality reasons, which are
    revisable too). A retry is ``accepted`` only when THAT check passes, so a span that is
    verbatim but still only a heading spends the second round instead of being reported
    as fixed. Omitted, the span check alone decides (the historical R-12 contract).

    Never raises: a model fault is a *recall* problem, so it degrades to the historical
    reject rather than failing the whole document's gate run (the same exception tuple
    ``faq_gen.propose_for_sections`` uses — anything unexpected still propagates).
    """
    from ..ai.llm_errors import PromptBlockedError
    from . import faq_clean, faq_gate, faq_levels

    if getattr(proposal, "proposer", "") != PROPOSER_LLM:
        return proposal
    if getattr(outcome, "reason", "") not in faq_gate.REVISABLE_REASONS:
        return proposal
    current, reason, detail = proposal, outcome.reason, outcome.detail
    for _ in range(MAX_REVISIONS):
        try:
            candidate = _ask(current, section_text, reason, detail, tenant_id)
            if candidate is None:
                return _metered(proposal, "empty")
            candidate = faq_levels.complete(faq_clean.clean_proposal(candidate), section_text)
            check = (verify(candidate) if verify is not None
                     else faq_gate.verify_spans(section_text, candidate.answer_spans))
        except (PromptBlockedError, RuntimeError, ValueError, TimeoutError,
                OSError) as exc:
            logger.warning("kb_derive revise failed (%s: %s) — keeping the reject",
                           type(exc).__name__, exc)
            return _metered(proposal, "error")
        if check.ok:
            logger.info("kb_derive revise: span fixed after a %s reject", reason)
            return _metered(candidate, "accepted")
        current, reason, detail = candidate, check.reason, check.detail
    return _metered(proposal, "exhausted")


__all__ = ["MAX_REVISIONS", "REVISE_RESULTS", "REVISE_TOTAL", "revise_proposal"]
