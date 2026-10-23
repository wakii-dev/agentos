"""Context for one FAQ-derivation call (spec kb-faq-admin-restore R-2, RCA F-3).

Harness component **Context**. v2/v3 sent the proposer ``{section_path, section_text}``
only (``faq_gen.py:370-373``). A PDF clause such as ``"1. Đối với CBNV level 2:"`` then
became its own section, and the model wrote questions without their subject and answers
that were only the heading (v3 doc 308: FAQ 3998/3999/4003). Sonnet compensated; Gemma
26B-A4B does not. The fix is grounding, not prompting: the payload now also carries

* ``document_title`` — the ``kb_document.title`` the section belongs to;
* ``heading_chain``  — the FULL text of every heading line above the section, outermost
  first, ending with the section's own heading line (``section_path`` only carries
  labels such as ``"Khoản 1"``, which lose ``"Đối với CBNV level 2:"``);
* ``lead_in``        — the last line of the PRECEDING section when it ends with ``":"``.

The prompt rules are unchanged, and the gate still verifies spans against
``section_text`` ONLY (``faq_gate.verify_spans``), so a span copied from the lead-in or a
heading of another section is refused as ``answer_not_verbatim``: context is evidence for
the QUESTION, never for the answer.

The SAME builder feeds the publish gate (``faq_gate.verify_proposal``), so the context the
model saw and the context the qualifier check holds the question to are one value.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .structure import PATH_SEPARATOR, _marker_for

_COLON_ENDINGS = (":", "：")


@dataclass(frozen=True)
class SectionContext:
    """What a reader of one section knows that the section text alone does not say."""

    document_title: str = ""
    heading_chain: tuple[str, ...] = ()
    lead_in: str = ""
    #: All section texts of the document — NOT sent to the model; it tells the qualifier
    #: check which qualifiers CONTRAST inside this document (see :func:`qualifier_context`).
    document_text: str = ""

    def as_payload(self) -> dict[str, Any]:
        """The R-2 payload fields — empty values are omitted, never sent as noise."""
        out: dict[str, Any] = {}
        if self.document_title:
            out["document_title"] = self.document_title
        if self.heading_chain:
            out["heading_chain"] = list(self.heading_chain)
        if self.lead_in:
            out["lead_in"] = self.lead_in
        return out


def _get(section: Any, name: str, default: Any = "") -> Any:
    if isinstance(section, Mapping):
        return section.get(name, default)
    return getattr(section, name, default)


def _rows(sections: Sequence[Any] | Mapping[int, Any]) -> list[tuple[int, str, str]]:
    """``(ord, section_path, text)`` sorted by ord — from ``Section`` objects (generator)
    or from the gate's ``{ord: {section_path, text, …}}`` map."""
    items = sections.items() if isinstance(sections, Mapping) else (
        (int(_get(s, "ord", 0)), s) for s in sections)
    rows = [(int(ord_), str(_get(s, "section_path", "") or ""), str(_get(s, "text", "") or ""))
            for ord_, s in items]
    return sorted(rows, key=lambda r: r[0])


def _first_line(text: str) -> str:
    return next((ln.strip() for ln in (text or "").splitlines() if ln.strip()), "")


def _last_line(text: str) -> str:
    return next((ln.strip() for ln in reversed((text or "").splitlines()) if ln.strip()), "")


def is_heading_shaped(line: str) -> bool:
    """A lead-in (``…:``) or a structural heading the splitter recognises outside an Điều
    (Markdown ``#``, Chương/Mục/Điều/Khoản/Phụ lục). A bare ``"1. …"`` clause line is
    CONTENT, so an answer equal to it is a real answer (no false ``answer_heading_only``)."""
    text = (line or "").strip()
    if not text:
        return False
    return text.endswith(_COLON_ENDINGS) or _marker_for(text, in_dieu=False) is not None


def build_context(sections: Sequence[Any] | Mapping[int, Any], section_ord: int, *,
                  document_title: str = "") -> SectionContext:
    """The :class:`SectionContext` of section ``section_ord`` within ``sections``."""
    rows = _rows(sections)
    me = next((r for r in rows if r[0] == int(section_ord)), None)
    document_text = "\n".join(r[2] for r in rows)
    if me is None:
        return SectionContext(document_title=str(document_title or "").strip(),
                              document_text=document_text)
    ord_, path, text = me
    parts = [p.strip() for p in path.split(PATH_SEPARATOR) if p.strip()] if path else []
    chain: list[str] = []
    for depth in range(1, len(parts) + 1):
        prefix = PATH_SEPARATOR.join(parts[:depth])
        # The section that OPENED this level: the latest one at or before me whose path is
        # exactly the prefix; its first line is the heading as written (not the label).
        opener = next((r for r in reversed(rows) if r[0] <= ord_ and r[1] == prefix), None)
        line = _first_line(opener[2]) if opener else ""
        chain.append(line or parts[depth - 1])
    previous = next((r for r in reversed(rows) if r[0] < ord_), None)
    lead = _last_line(previous[2]) if previous else ""
    return SectionContext(
        document_title=str(document_title or "").strip(),
        heading_chain=tuple(chain),
        lead_in=lead if lead.endswith(_COLON_ENDINGS) else "",
        document_text=document_text,
    )


def span_lead_in(section_text: str, span: str) -> str:
    """The nearest line ending in ``:`` ABOVE ``span`` inside the section ("" if none).

    A flat section that holds several ``"Đối với CBNV level N:"`` blocks has no heading per
    block; the line introducing the block the answer sits in is its qualifier."""
    text = section_text or ""
    at = text.find((span or "").strip()) if span else -1
    if at <= 0:
        return ""
    for line in reversed(text[:at].splitlines()):
        stripped = line.strip()
        if stripped.endswith(_COLON_ENDINGS):
            return stripped
    return ""


def _context_lines(ctx: SectionContext, section_text: str, spans: Sequence[str]) -> list[str]:
    """Heading chain + preceding-section lead-in + the lead-in above the answer span."""
    first = next((s for s in spans or () if str(s).strip()), "")
    lines = [*ctx.heading_chain, ctx.lead_in, span_lead_in(section_text, str(first))]
    return [ln for ln in lines if ln]


def qualifier_context(ctx: SectionContext, section_text: str, spans: Sequence[str], *,
                      scopes: Sequence[Any] = ()) -> str:
    """The qualifiers the question is held to (R-3), one label per line — the ``context``
    argument of :func:`faq_gate_text.missing_qualifiers`.

    Read from the heading chain + lead-ins above the answer, then kept only for a category
    the DOCUMENT contrasts (two or more values of it somewhere in ``ctx.document_text``):
    "level 2" matters in a policy that also has a "level 4" block (v3 doc 308, FAQ 3999),
    while an audience the whole article or document is about — "cán bộ quản lý" in an
    article only managers have, "dược sĩ" in a pharmacist-only salary table — does not
    separate one answer from another, and the v2-Sonnet questions rightly omit it (OQ-8:
    0 false-block, golden 2026-10-22). With no document text every category is kept.

    The document title is deliberately NOT part of it: a title naming the business unit
    ("… Long Châu") applies to every section, and the unit is carried by applicability
    (``kb_applicability``), not by each question."""
    from .faq_gate_text import qualifiers_of

    wanted: dict[str, dict[str, str]] = {}
    for line in _context_lines(ctx, section_text, spans):
        for category, values in qualifiers_of(line, scopes=scopes).items():
            wanted.setdefault(category, {}).update(values)
    if ctx.document_text:
        present = qualifiers_of(ctx.document_text, scopes=scopes)
        wanted = {c: v for c, v in wanted.items() if len(present.get(c, {})) >= 2}
    return "\n".join(label for c in sorted(wanted) for _, label in sorted(wanted[c].items()))


def heading_lines(ctx: SectionContext, section_text: str, spans: Sequence[str]) -> list[str]:
    """Heading-shaped lines an answer must not merely repeat (R-3 ``answer_heading_only``)."""
    return [ln for ln in _context_lines(ctx, section_text, spans) if is_heading_shaped(ln)]


@dataclass(frozen=True)
class DeriveOptions:
    """Per-call settings of the derive call, read from ``kb_settings_store`` (R-5, OQ-4)."""

    system_prompt: str
    tool: dict[str, Any]
    include_context: bool
    extra_body: dict[str, Any]
    max_tokens: int
    #: R-16 (``faq_aspect_gen``): ``single`` keeps the one-call path byte-identical.
    generation_mode: str = "single"
    aspect_k: int = 8
    faqs_per_aspect: int = 2
    aspect_section_cap: int = 16


def derive_options() -> DeriveOptions:
    """Resolve the variant ONCE per document (DB override → code seed); never raises for
    a missing store — :func:`kb_settings_store.effective` falls back to the seed."""
    from ..kb_settings_store import effective
    from .faq_gen_prompts import prompt_for

    system_prompt, tool = prompt_for(str(effective("kb.faq.prompt_variant")))
    return DeriveOptions(
        system_prompt=system_prompt, tool=tool,
        include_context=bool(effective("kb.faq.context")),
        extra_body={"reasoning_effort": str(effective("kb.faq.reasoning_effort"))},
        max_tokens=int(effective("kb.faq.max_tokens")),
        generation_mode=str(effective("kb.faq.generation_mode")),
        aspect_k=int(effective("kb.faq.aspect_k")),
        faqs_per_aspect=int(effective("kb.faq.faqs_per_aspect")),
        aspect_section_cap=int(effective("kb.faq.max_per_section_aspect")),
    )


def derive_payload(section: Any, ctx: SectionContext, *, include_context: bool,
                   max_chars: int) -> dict[str, Any]:
    """The JSON the proposer reads. With context off it is exactly the v2 payload."""
    base = {
        "section_path": str(_get(section, "section_path", "")),
        "section_text": str(_get(section, "text", ""))[:max_chars],
    }
    return {**ctx.as_payload(), **base} if include_context else base


__all__ = ["DeriveOptions", "SectionContext", "build_context", "derive_options",
           "derive_payload", "heading_lines", "is_heading_shaped", "qualifier_context",
           "span_lead_in"]
