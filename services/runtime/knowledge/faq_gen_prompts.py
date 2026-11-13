"""FAQ-generation prompt variants (spec kb-faq-admin-restore R-5, RCA F-2; OQ-4).

Two complete proposer contracts — system prompt + forced-tool schema — selected by DATA
(``kb.faq.prompt_variant`` in :mod:`services.runtime.kb_settings_store`, panel "Kho văn
bản" on ``/admin/settings``), never by a code edit:

* **A** — the current contract, byte-identical to v2 ``a51e47ba`` (rules 1–4 + 2b + 5,
  aspect checklist from :mod:`faq_aspects`, paraphrase band in the schema).
* **B** — the Sonnet-era contract, byte-identical to v2 ``6cf1bc79`` (rules 1–4, no 2b, no
  5; plain ``paraphrases`` array). Kept WHOLE (prompt + schema) because the schema's
  ``minItems``/description is the other half of rule 2b: B with A's schema would be a third
  variant nobody measured.

Neither variant is "better" here: the choice is made by the FAQ golden (R-1, T-11) on the
H100 tier, and the gate (``faq_gate``) protects correctness under both — a prompt only
moves recall. Moved out of ``faq_gen.py`` (499 LOC, budget 500, AD-2).
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from . import faq_aspects

#: Ways-of-asking per FAQ (R-11 #8) — see ``faq_gen`` (which re-exports both names).
MIN_PARAPHRASES = 3
MAX_PARAPHRASES = 5

_VALUE_TYPES = ("number", "date", "duration", "money", "text")

VARIANT_A = "A"
VARIANT_B = "B"

# ── variant A: v2 a51e47ba (current) ─────────────────────────────────────────

SYSTEM_PROMPT_A = (
    "You extract question/answer pairs and structured facts from ONE section of a "
    "Vietnamese internal policy document.\n"
    "HARD RULES — output violating them is discarded by a deterministic verifier:\n"
    "1. Every string in `answer_spans` MUST be copied CHARACTER-FOR-CHARACTER from "
    "the section text. Never summarise, never rephrase, never fix typos, never "
    "translate. If no span answers the question, omit the FAQ.\n"
    "2. `question` and `paraphrases` are search keys written by you in Vietnamese; "
    "they are never shown as statements.\n"
    f"2b. Give EVERY faq {MIN_PARAPHRASES}–{MAX_PARAPHRASES} `paraphrases`: other "
    "ways a Vietnamese employee would ASK the same thing — everyday spoken phrasing, "
    "common abbreviations ('bn' = bao nhiêu, 'nv' = nhân viên, 'ko' = không), and at "
    "least one with NO diacritics ('nghi phep nam bao nhieu ngay'). Same meaning "
    "only: never add a condition, number, date or audience the question did not "
    "have. Being search keys, they are NOT verified against the section — so a "
    "paraphrase must never carry a claim.\n"
    "3. A fact's `value` (and `unit`, when present) MUST appear inside its "
    "`evidence_span`, and `evidence_span` MUST be copied verbatim from the section.\n"
    "4. Propose nothing the section does not state. Fewer, certain items beat many "
    "uncertain ones.\n"
    # R-12: ASK for a question per aspect the section states. The checklist is DATA
    # (``faq_aspects.ASPECTS``) rendered here, so adding an aspect never touches this
    # module. Rule 4 still outranks it (an aspect the section is silent about must not
    # be invented), and the order is kept because the per-section cap truncates the
    # model's list from the end.
    "5. COVERAGE — for EVERY aspect below that the section ACTUALLY states, propose one "
    "faq asking about that aspect, in the order listed. Skip, silently, every aspect the "
    "section does not state: rule 4 wins over this rule. One aspect may need several "
    "faqs, and one faq may answer several aspects — the list is what to LOOK for, not a "
    "quota.\n"
    f"{faq_aspects.checklist_block()}\n"
    "Text fields in Vietnamese."
)

PROPOSE_TOOL_A: dict[str, Any] = {
    "name": "propose_kb_knowledge",
    "description": "Submit FAQ pairs and structured facts extracted from the section",
    "input_schema": {
        "type": "object",
        "required": ["faqs"],
        "properties": {
            "faqs": {
                "type": "array",
                "description": "Question/answer pairs; answers are verbatim spans only",
                "items": {
                    "type": "object",
                    "required": ["question", "answer_spans"],
                    "properties": {
                        "question": {"type": "string"},
                        # R-11 #8: asked for in the schema AND the system prompt, but
                        # deliberately NOT in `required` — a model that omits them
                        # must still yield its (verified) FAQ, because a row with no
                        # paraphrase answers, while a dropped tool call answers
                        # nothing.
                        "paraphrases": {
                            "type": "array",
                            "minItems": MIN_PARAPHRASES, "maxItems": MAX_PARAPHRASES,
                            "description": (
                                "3–5 other ways to ASK the same question: everyday "
                                "spoken phrasing, common Vietnamese abbreviations, "
                                "and at least one with no diacritics"
                            ),
                            "items": {"type": "string"},
                        },
                        "answer_spans": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            "facts": {
                "type": "array",
                "description": "Structured values with verbatim evidence",
                "items": {
                    "type": "object",
                    "required": ["attribute", "value", "value_type", "evidence_span"],
                    "properties": {
                        "attribute": {"type": "string"},
                        "value": {"type": "string"},
                        "unit": {"type": "string"},
                        "value_type": {"type": "string", "enum": list(_VALUE_TYPES)},
                        "evidence_span": {"type": "string"},
                    },
                },
            },
        },
    },
}


# ── variant B: v2 6cf1bc79 (Sonnet era) — verbatim ─────────────────────────────

SYSTEM_PROMPT_B = (
    "You extract question/answer pairs and structured facts from ONE section of a "
    "Vietnamese internal policy document.\n"
    "HARD RULES — output violating them is discarded by a deterministic verifier:\n"
    "1. Every string in `answer_spans` MUST be copied CHARACTER-FOR-CHARACTER from "
    "the section text. Never summarise, never rephrase, never fix typos, never "
    "translate. If no span answers the question, omit the FAQ.\n"
    "2. `question` and `paraphrases` are search keys written by you in Vietnamese; "
    "they are never shown as statements.\n"
    "3. A fact's `value` (and `unit`, when present) MUST appear inside its "
    "`evidence_span`, and `evidence_span` MUST be copied verbatim from the section.\n"
    "4. Propose nothing the section does not state. Fewer, certain items beat many "
    "uncertain ones.\n"
    "Text fields in Vietnamese."
)

PROPOSE_TOOL_B: dict[str, Any] = {
    "name": "propose_kb_knowledge",
    "description": "Submit FAQ pairs and structured facts extracted from the section",
    "input_schema": {
        "type": "object",
        "required": ["faqs"],
        "properties": {
            "faqs": {
                "type": "array",
                "description": "Question/answer pairs; answers are verbatim spans only",
                "items": {
                    "type": "object",
                    "required": ["question", "answer_spans"],
                    "properties": {
                        "question": {"type": "string"},
                        "paraphrases": {"type": "array", "items": {"type": "string"}},
                        "answer_spans": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            "facts": {
                "type": "array",
                "description": "Structured values with verbatim evidence",
                "items": {
                    "type": "object",
                    "required": ["attribute", "value", "value_type", "evidence_span"],
                    "properties": {
                        "attribute": {"type": "string"},
                        "value": {"type": "string"},
                        "unit": {"type": "string"},
                        "value_type": {"type": "string", "enum": list(_VALUE_TYPES)},
                        "evidence_span": {"type": "string"},
                    },
                },
            },
        },
    },
}

# ── R-16: two-pass aspect generation (``faq_aspect_gen``) ───────────────────────
# Pass 1 lists aspects (its own tool); pass 2 REUSES the selected variant above and only
# appends :data:`ASPECT_FOCUS_RULE` — one generator, one tool, one parser.

ASPECT_LIST_PROMPT = (
    "You read ONE section of a Vietnamese internal policy document and list the ASPECTS it "
    "actually states.\n"
    "HARD RULES — output violating them is discarded by a deterministic verifier:\n"
    "1. `kind` is one id from the list below; use `other` with a short Vietnamese `label` "
    "for an aspect outside it.\n"
    "2. `evidence_span` MUST be copied CHARACTER-FOR-CHARACTER from `section_text`: the "
    "shortest whole sentence or list item that states the aspect.\n"
    "3. One entry per distinct thing stated: a list of products, roles or cases is one "
    "entry PER item when each item has its own rule.\n"
    "4. List nothing the section does not state.\n"
    "{taxonomy}\n"
    "Text fields in Vietnamese."
)

ASPECT_LIST_TOOL: dict[str, Any] = {
    "name": "list_section_aspects",
    "description": "List the aspects the section states, each with a verbatim evidence span",
    "input_schema": {
        "type": "object",
        "required": ["aspects"],
        "properties": {
            "aspects": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["kind", "evidence_span"],
                    "properties": {
                        "kind": {"type": "string"},
                        "label": {"type": "string"},
                        "evidence_span": {"type": "string"},
                    },
                },
            },
        },
    },
}

ASPECT_FOCUS_RULE = (
    "\nASPECT MODE — `aspect` names ONE aspect of the section and its verified "
    "`evidence_span`. Propose at most `max_faqs` faqs about THAT aspect only; every "
    "`answer_spans` entry must come from `evidence_span` or the sentences around it in "
    "`section_text`, copied character-for-character. Each question must name the subject "
    "and condition the span is about. Propose none if the span answers no question."
)


#: variant id → (system prompt, forced-tool schema). Same tool NAME in both, so the
#: response parsing (``faq_gen._coerce_faqs``) is shared.
VARIANTS: dict[str, tuple[str, dict[str, Any]]] = {
    VARIANT_A: (SYSTEM_PROMPT_A, PROPOSE_TOOL_A),
    VARIANT_B: (SYSTEM_PROMPT_B, PROPOSE_TOOL_B),
}


def prompt_for(variant: str) -> tuple[str, dict[str, Any]]:
    """``(system_prompt, tool)`` of ``variant``. Unknown ⇒ ``KeyError`` (fail-loud: the
    setting is validated on write, so an unknown id here is a code/registry drift)."""
    return VARIANTS[str(variant)]


def prompt_version(system_prompt: str, tool: dict[str, Any], *,
                   generation_mode: str = "single") -> str:
    """Stable id of the prompt contract a generation ran with (spec kb-doc-faq-lifecycle
    R-18, D-11 — metrics are sliced by it): ``<variant>[+aspect]-<sha256[:10]>``.

    The NAME says which registered variant it was (``custom`` when the text matches none);
    the HASH covers every text the model is sent — system prompt, forced-tool schema and,
    in aspect mode, the rendered pass-1 prompt + tool and the focus rule — so any edit
    to a prompt or to the data rendered into it (aspect checklist / taxonomy) yields a
    new id, while an unchanged contract keeps the same one across processes."""
    name = next((k for k, (p, t) in VARIANTS.items() if p == system_prompt and t == tool),
                "custom")
    parts = [system_prompt, json.dumps(tool, sort_keys=True, ensure_ascii=False)]
    if generation_mode == "aspect":
        from .faq_aspect_gen import aspect_list_prompt

        name += "+aspect"
        parts += [aspect_list_prompt(), ASPECT_FOCUS_RULE,
                  json.dumps(ASPECT_LIST_TOOL, sort_keys=True, ensure_ascii=False)]
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:10]
    return f"{name}-{digest}"


__all__ = ["ASPECT_FOCUS_RULE", "ASPECT_LIST_PROMPT", "ASPECT_LIST_TOOL", "MAX_PARAPHRASES",
           "MIN_PARAPHRASES", "PROPOSE_TOOL_A", "PROPOSE_TOOL_B", "SYSTEM_PROMPT_A",
           "SYSTEM_PROMPT_B", "VARIANTS", "VARIANT_A", "VARIANT_B", "prompt_for",
           "prompt_version"]
