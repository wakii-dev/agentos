"""Two-pass, aspect-driven FAQ generation (spec kb-faq-admin-restore R-16, T-17).

B 2026-10-23: "Thử đi, làm nhiều vào để sinh sẵn nhiều FAQ đi" — more FAQ through the
HARNESS, not the model. Harness components: **Context** (each FAQ call is grounded on one
verified span) and **Validation** (pass-1 output is checked deterministically before it is
used). Selected by ``kb.faq.generation_mode=aspect``; ``single`` keeps ``faq_gen._llm_section``.

* **Pass 1 — list aspects.** One forced-tool call per section (:data:`faq_gen_prompts.
  ASPECT_LIST_TOOL`, a plain JSON-schema object the gateway can later pass as
  ``json_schema``): which aspects of the fixed taxonomy (``faq_aspect_taxonomy.fixture.json``,
  data) the section STATES, each with an ``evidence_span``. An aspect is kept only when its
  kind is in the taxonomy and its span passes the SAME verbatim check the publish gate uses
  (``faq_gate.verify_spans``); the rest are dropped deterministically and counted
  (``agentos_kb_faq_aspects_total{outcome}``). At most ``kb.faq.aspect_k`` are kept.
* **Pass 2 — FAQ per aspect.** One call per kept aspect with the SELECTED prompt variant +
  :data:`faq_gen_prompts.ASPECT_FOCUS_RULE`, the SAME proposal tool and parser
  (``faq_gen._coerce_faqs``), the R-2 context and the aspect's span; at most
  ``kb.faq.faqs_per_aspect`` FAQ per aspect and ``kb.faq.max_per_section_aspect`` per section.
* A failed pass-2 call loses only its aspect (logged, ``outcome=failed``); the section
  fails (``DerivedProposals.errors``) only when EVERY pass-2 call raised. Worst case per
  section: 1 + K calls (K ≤ 20), each bounded by the gateway timeout and ``kb.faq.max_tokens``.
* A section whose pass 1 keeps NO aspect falls back to the single-pass call, so aspect mode
  never yields less than single mode for a section the model could not itemise.

Nothing here decides publication: every proposal still goes through ``faq_publish`` (verbatim,
qualifier, heading-only, R-4 v2 hold, conflict) exactly like a single-pass one.
"""
from __future__ import annotations

import functools
import json
import logging
import pathlib
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

TAXONOMY_PATH = pathlib.Path(__file__).with_name("faq_aspect_taxonomy.fixture.json")


@dataclass(frozen=True)
class SectionAspect:
    """One verified aspect of a section."""

    kind: str
    label: str
    evidence_span: str

    def as_payload(self) -> dict[str, str]:
        return {"kind": self.kind, "label": self.label, "evidence_span": self.evidence_span}


@functools.lru_cache(maxsize=1)
def taxonomy() -> tuple[dict[str, str], ...]:
    """The fixed aspect taxonomy (fail-loud on a malformed fixture)."""
    rows = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8")).get("aspects")
    if not isinstance(rows, list) or not rows or any(
            not str(r.get("id") or "").strip() for r in rows):
        raise ValueError(f"aspect taxonomy {TAXONOMY_PATH} needs an 'aspects' list with ids")
    return tuple({"id": str(r["id"]), "label": str(r.get("label") or r["id"]),
                  "instruction": str(r.get("instruction") or "")} for r in rows)


def aspect_list_prompt() -> str:
    from .faq_gen_prompts import ASPECT_LIST_PROMPT

    lines = "\n".join(f"- {t['id']}: {t['label']} — {t['instruction']}" for t in taxonomy())
    return ASPECT_LIST_PROMPT.format(taxonomy=lines)


#: Longest free ``label`` kept from the model (``other`` only). The label is model output
#: echoed into the pass-2 payload: it travels as redacted, injection-wrapped DATA through the
#: gateway like the section text, and is bounded + flattened to one line here.
MAX_LABEL_CHARS = 80


def _clean_label(raw: Any, kind: str, taxonomy_label: str) -> str:
    """Known kinds carry the taxonomy's own label; only ``other`` keeps a free label,
    flattened to one line (control characters/newlines → space) and capped."""
    if kind != "other":
        return taxonomy_label
    text = "".join(ch if ch.isprintable() else " " for ch in str(raw or ""))
    return " ".join(text.split())[:MAX_LABEL_CHARS].strip() or taxonomy_label


def verify_aspects(raw: Any, section_text: str, k: int) -> tuple[list[SectionAspect],
                                                                  dict[str, int]]:
    """Deterministic pass-1 check: known kind, verbatim span (the gate's own matcher),
    distinct (kind, span), first ``k`` kept. Returns ``(kept, counts_by_outcome)``."""
    from .faq_gate import verify_spans

    kinds = {t["id"]: t["label"] for t in taxonomy()}
    counts = {"kept": 0, "unverified": 0, "over_k": 0, "invalid": 0, "duplicate": 0}
    kept: list[SectionAspect] = []
    seen: set[tuple[str, str]] = set()
    for item in raw if isinstance(raw, list) else []:
        kind = str((item or {}).get("kind") or "").strip() if isinstance(item, dict) else ""
        span = str(item.get("evidence_span") or "").strip() if isinstance(item, dict) else ""
        if kind not in kinds or not span:
            counts["invalid"] += 1
            continue
        if not verify_spans(section_text, [span]).ok:
            counts["unverified"] += 1
            continue
        if (kind, span) in seen:
            counts["duplicate"] += 1
            continue
        if len(kept) >= max(0, int(k)):
            counts["over_k"] += 1
            continue
        seen.add((kind, span))
        kept.append(SectionAspect(kind, _clean_label(item.get("label"), kind, kinds[kind]), span))
        counts["kept"] += 1
    return kept, counts


def propose_section_by_aspect(section: Any, *, tenant_id: str, options: Any,
                              context: Any = None) -> tuple[list[Any], list[Any]]:
    """Pass 1 + pass 2 for one section — the ``faq_gen._llm_section`` contract."""
    from . import faq_gen
    from .faq_gen_context import SectionContext, derive_payload
    from .faq_gen_prompts import ASPECT_FOCUS_RULE, ASPECT_LIST_TOOL
    from .faq_store import question_key
    from .metrics_extra import record_aspect_outcome, record_derive_calls

    ctx = context or SectionContext()
    text = str(getattr(section, "text", "") or "")
    section_ord = int(getattr(section, "ord", 0))
    from ..ai.llm_errors import PromptBlockedError

    base = derive_payload(section, ctx, include_context=options.include_context,
                          max_chars=faq_gen.MAX_SECTION_CHARS)
    listed = faq_gen._derive_call(base, tenant_id=tenant_id, system_prompt=aspect_list_prompt(),
                                  tool=ASPECT_LIST_TOOL, opts=options, section_ord=section_ord)
    aspects, counts = verify_aspects((listed or {}).get("aspects"), text, options.aspect_k)
    for outcome, n in counts.items():
        record_aspect_outcome(outcome, n)
    if counts["unverified"] or counts["invalid"]:
        logger.info("kb_derive aspect: section %s dropped %d unverified / %d invalid aspects",
                    section_ord, counts["unverified"], counts["invalid"])
    if not aspects:
        faqs, facts = faq_gen._llm_section(section, tenant_id=tenant_id, context=ctx,
                                           options=options)
        record_derive_calls("aspect", 2)
        return faqs, facts

    per_aspect = max(1, int(options.faqs_per_aspect))
    cap = max(1, int(options.aspect_section_cap))
    faqs: list[Any] = []
    facts: list[Any] = []
    seen_q: set[str] = set()
    seen_fact: set[tuple[str, str, str]] = set()
    failures: list[BaseException] = []
    for aspect in aspects:
        # Fail loud PER ASPECT: one failed pass-2 call (LLM down, timeout, unrestored
        # redaction token) costs that aspect only — the others' FAQ are kept, the loss is
        # logged + counted. Same exception set as the per-section handler in
        # ``faq_gen.propose_for_sections``; anything else still propagates.
        try:
            data = faq_gen._derive_call(
                {**base, "aspect": aspect.as_payload(), "max_faqs": per_aspect},
                tenant_id=tenant_id, system_prompt=options.system_prompt + ASPECT_FOCUS_RULE,
                tool=options.tool, opts=options, section_ord=section_ord)
        except (PromptBlockedError, RuntimeError, ValueError, TimeoutError,
                OSError) as exc:
            failures.append(exc)
            record_aspect_outcome("failed")
            logger.warning("kb_derive aspect: section %s aspect %s failed (%s)",
                           section_ord, aspect.kind, type(exc).__name__)
            continue
        if data is None:  # fail-closed in _derive_call (unrestored redaction token)
            record_aspect_outcome("failed")
            continue
        for faq in faq_gen._coerce_faqs(data.get("faqs"), section_ord)[:per_aspect]:
            key = question_key(faq.question)
            if key in seen_q or len(faqs) >= cap:
                continue
            seen_q.add(key)
            faqs.append(faq_gen._with_full_sentences(faq, text))
        for fact in faq_gen._coerce_facts(data.get("facts"), section_ord):
            fkey = (fact.attribute, fact.value, fact.evidence_span)
            if fkey not in seen_fact and len(facts) < faq_gen.MAX_FACTS_PER_SECTION:
                seen_fact.add(fkey)
                facts.append(fact)
    # Observed exactly once per section (also when every pass-2 call raised: the calls
    # were made and cost tokens).
    record_derive_calls("aspect", 1 + len(aspects))
    if failures and len(failures) == len(aspects):
        # Every pass-2 call raised: surface it as a failed section (the caller records it
        # in ``DerivedProposals.errors``), never as a silent empty section.
        raise failures[-1]
    return faqs, facts


__all__ = ["MAX_LABEL_CHARS", "SectionAspect", "TAXONOMY_PATH", "aspect_list_prompt", "propose_section_by_aspect",
           "taxonomy", "verify_aspects"]
