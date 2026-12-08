"""Deterministic metrics of the FAQ-generation golden (R-1) — pure, no LLM, no network.

Every number the scorer gates on is computed here, over plain dicts, so the same
function grades a run AND the v2-Sonnet reference (the report-only floors are
"≥ v2-Sonnet − 2 points": both sides must be measured by one rule).

* **heading-only** / **self-contained** delegate to the PRODUCTION gate detectors in
  :mod:`services.runtime.knowledge.faq_gate_text` (``is_heading_only``,
  ``missing_qualifiers``) — the golden and the gate cannot disagree about what a
  heading-only answer or an incomplete question is (spec §Design-3, DRY).
* **coverage vs v2** — a reference FAQ is covered when a run FAQ of the same document
  asks the same question (embedding cosine ≥ ``question_cosine_min``, the self-hosted
  embedding in use, ``kind='query'`` like ``faq_store.embed_question``) AND its answer
  span overlaps the reference span on the same source text.
* **intra-document near-duplicate** — the production signal (question↔question cosine
  of the FAQ embedding, τ = ``kb.faq.near_dup_tau`` as recorded by the run) restricted
  to pairs of the SAME document, which is what R-4 forbids publishing.

Embeddings come from an injected :class:`Embedder`; vectors are rounded before use and
cached in the run dir, so scoring the same run twice yields byte-identical output.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping, Protocol, Sequence

from services.runtime.knowledge.faq_span_overlap import spans_overlap

from . import kb_faq_golden_data as gd

#: Digits kept per vector component — enough for cosine to 4 decimals, small enough
#: that a cached vector and a fresh one round to the same bytes.
VECTOR_DIGITS = 6


class Embedder(Protocol):
    model_id: str

    def embed(self, texts: list[str], kind: str) -> list[list[float]]: ...


def _round_unit(vec: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(float(x) * float(x) for x in vec)) or 1.0
    return [round(float(x) / norm, VECTOR_DIGITS) for x in vec]


class VectorCache:
    """Embeds through ``embedder`` once per text; persists to ``path`` (jsonl)."""

    def __init__(self, embedder: Embedder, path: Path | None = None):
        self.embedder = embedder
        self.path = path
        self._vectors: dict[str, list[float]] = {}
        if path is not None and path.is_file():
            for row in gd.read_jsonl(path):
                if row.get("model") == embedder.model_id:
                    self._vectors[row["k"]] = row["v"]

    def _key(self, text: str, kind: str) -> str:
        raw = f"{self.embedder.model_id}\x1f{kind}\x1f{text}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def vectors(self, texts: Iterable[str], kind: str = "query") -> dict[str, list[float]]:
        unique = sorted({str(t) for t in texts if str(t).strip()})
        todo = [t for t in unique if self._key(t, kind) not in self._vectors]
        if todo:
            fresh = self.embedder.embed(todo, kind)
            rows = []
            for text, vec in zip(todo, fresh):
                key = self._key(text, kind)
                self._vectors[key] = _round_unit(vec)
                rows.append({"k": key, "model": self.embedder.model_id,
                             "v": self._vectors[key]})
            if self.path is not None:
                with self.path.open("a", encoding="utf-8") as sink:
                    for row in rows:
                        sink.write(json.dumps(row, separators=(",", ":")) + "\n")
        return {t: self._vectors[self._key(t, kind)] for t in unique}


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    return round(sum(x * y for x, y in zip(a, b)), 4)


# ── text-level checks (gate detectors) ───────────────────────────────────────


class DocText:
    """One document's golden sections, shaped for the gate's context builder."""

    def __init__(self, sections: Sequence[Mapping[str, Any]]):
        self.by_id = {str(s["id"]): s for s in sections}
        self.by_ord = {int(s["ord"]): {"section_path": s.get("path") or "",
                                       "text": s.get("text") or ""} for s in sections}
        self.norm = gd.norm_text("\n".join(str(s.get("text") or "") for s in sections))

    def lines(self, faq: Mapping[str, Any]) -> tuple[str, list[str], str]:
        """``(section text, heading lines, qualifier context)`` — built by the SAME
        functions the publish gate uses (``faq_gen_context``), so golden and gate hold
        an answer / a question to one context."""
        from services.runtime.knowledge.faq_gen_context import (
            build_context, heading_lines, qualifier_context)

        sec = self.by_id.get(str(faq.get("section") or ""))
        if sec is None:
            return "", [], ""
        text = str(sec.get("text") or "")
        spans = [str(s) for s in faq.get("answer_spans") or []]
        ctx = build_context(self.by_ord, int(sec["ord"]))
        return text, heading_lines(ctx, text, spans), qualifier_context(ctx, text, spans)


def heading_only(faq: Mapping[str, Any], doc: DocText, min_words: int | None) -> bool:
    from services.runtime.knowledge.faq_gate_text import is_heading_only

    _, heads, _ = doc.lines(faq)
    return is_heading_only(str(faq.get("answer") or ""), context_lines=heads,
                           min_words=min_words)


def missing(faq: Mapping[str, Any], doc: DocText) -> list[str]:
    """Heading/lead-in qualifiers the question drops (gate R-3), else (#2789) the row of a
    levels block the answer quotes alone — the SAME rules the publish path applies."""
    from services.runtime.knowledge import faq_levels
    from services.runtime.knowledge.faq_gate_text import missing_qualifiers

    text, _, context = doc.lines(faq)
    question, spans = str(faq.get("question") or ""), _spans(faq)
    return missing_qualifiers(question, context) or faq_levels.missing(question, spans, text)


def levels_note(faq: Mapping[str, Any], doc: DocText) -> str | None:
    """#2789: the review screen's note (``over_cap`` / ``prose`` / ``partial``; #2813
    ``section_levels``) — counted, never failed. ``single_row`` is already ``not_self_contained`` (:func:`missing`)."""
    from services.runtime.knowledge import faq_levels

    text, _, _ = doc.lines(faq)
    state = faq_levels.review_state(str(faq.get("question") or ""), _spans(faq), text)
    return None if state in (None, faq_levels.STATE_FULL_BLOCK,
                             faq_levels.REVIEW_SINGLE_ROW) else state


def _spans(faq: Mapping[str, Any]) -> list[str]:
    return [str(s) for s in faq.get("answer_spans") or []]


def grounded(faq: Mapping[str, Any], doc_text_norm: str) -> bool:
    """Every answer span appears verbatim (whitespace/case-normalised) in the source."""
    spans = [gd.norm_text(s) for s in faq.get("answer_spans") or [] if str(s).strip()]
    return bool(spans) and all(span in doc_text_norm for span in spans)


# ── span overlap ─────────────────────────────────────────────────────────────


# ``spans_overlap`` lives in ``knowledge/faq_span_overlap`` (imported above): ONE
# definition shared with the gate's R-4 rule, so "answers the same span" is measured
# exactly the way it is enforced.


# ── per-document metrics ─────────────────────────────────────────────────────


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def structure(faqs: Sequence[Mapping[str, Any]], sections: Sequence[Mapping[str, Any]],
              *, min_words: int | None) -> dict[str, Any]:
    """Counts that need no embedding: per-section yield, heading-only, completeness."""
    doc = DocText(sections)
    covered = {str(f.get("section")) for f in faqs if str(f.get("section")) in doc.by_id}
    heading = [f for f in faqs if heading_only(f, doc, min_words)]
    incomplete = [f for f in faqs if missing(f, doc)]
    noted = [f for f in faqs if levels_note(f, doc)]
    return {"faqs": len(faqs), "sections": len(sections),
            "sections_covered": len(covered),
            "heading_only": len(heading), "not_self_contained": len(incomplete),
            "heading_only_ids": sorted(str(f.get("id")) for f in heading),
            "not_self_contained_ids": sorted(str(f.get("id")) for f in incomplete),
            "levels_notes": len(noted),
            "levels_note_ids": sorted(str(f.get("id")) for f in noted)}


def coverage(run_faqs: Sequence[Mapping[str, Any]], refs: Sequence[Mapping[str, Any]],
             doc_norm: str, cache: VectorCache, *, cosine_min: float,
             token_overlap_min: float) -> dict[str, Any]:
    """How many reference FAQ have a run FAQ asking the same, answering the same span."""
    vecs = cache.vectors([str(f.get("question") or "") for f in [*run_faqs, *refs]])
    hit = 0
    for ref in refs:
        rv = vecs.get(str(ref.get("question") or ""))
        for faq in run_faqs:
            fv = vecs.get(str(faq.get("question") or ""))
            if rv is None or fv is None or cosine(rv, fv) < cosine_min:
                continue
            if spans_overlap(faq.get("answer_spans") or [], ref.get("answer_spans") or [],
                             doc_norm, token_overlap_min):
                hit += 1
                break
    return {"references": len(refs), "covered": hit}


def aspects_covered(faqs: Sequence[Mapping[str, Any]], aspects: Sequence[str],
                    cache: VectorCache, *, cosine_min: float) -> dict[str, Any]:
    vecs = cache.vectors([*(str(f.get("question") or "") for f in faqs), *aspects])
    hit = sum(1 for a in aspects
              if any(cosine(vecs[a], vecs[q]) >= cosine_min
                     for q in (str(f.get("question") or "") for f in faqs) if q in vecs))
    return {"aspects": len(aspects), "covered": hit}


def near_duplicates(faqs: Sequence[Mapping[str, Any]], cache: VectorCache, *,
                    tau: float, doc_norm: str = "",
                    token_overlap_min: float | None = None) -> dict[str, Any]:
    """Served FAQ that R-4 would hold as a same-document duplicate of another served one.

    The policy is the gate's OWN :func:`faq_derived.select_batch_holds` — same τ, same
    best-first order, same "different qualifiers are not duplicates" rule ("level 2" vs
    "level 4") — fed the question↔question cosine of the scorer's embedding. Counted
    are the HELD side of each pair (the redundant FAQ), so the golden and the publish
    gate cannot disagree about which pairs are duplicates. ``doc_norm`` is the source the
    answer spans are located in (R-4 fix: a pair is a duplicate only when the answers
    overlap there too); without it, token containment decides.
    """
    from services.runtime.knowledge.faq_derived import select_batch_holds

    rows = [{"id": int(f["id"]), "question": str(f.get("question") or ""),
             "answer": str(f.get("answer") or ""),
             "answer_spans": list(f.get("answer_spans") or [])} for f in faqs]
    vecs = cache.vectors(r["question"] for r in rows)
    pairs = [{"a": a["id"], "b": b["id"], "sim": cosine(vecs[a["question"]],
                                                        vecs[b["question"]])}
             for i, a in enumerate(rows) for b in rows[i + 1:]
             if a["question"] in vecs and b["question"] in vecs]
    held = select_batch_holds(rows, pairs, tau, document_text=doc_norm,
                              token_overlap_min=token_overlap_min)
    ids = sorted(str(i) for i in held)
    return {"faqs": len(faqs), "near_dup": len(ids), "near_dup_ids": ids}


# ── reference filtering + structural baseline (``build check``) ─────────────


def usable_references(refs: Sequence[Mapping[str, Any]],
                      matching: Mapping[str, Any]) -> list[dict[str, Any]]:
    excluded = set(matching.get("reference_exclude_statuses") or ())
    skip_edited = bool(matching.get("reference_exclude_edited", True))
    return [dict(r) for r in refs
            if r.get("status") not in excluded and not (skip_edited and r.get("edited"))]


def load_config(path: Path = gd.THRESHOLDS_PATH) -> dict[str, Any]:
    """The ``kb_faq_golden`` section of ``thresholds.yaml`` — fail loud when absent."""
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    section = data.get("kb_faq_golden")
    if not isinstance(section, Mapping) or not section.get("gates"):
        raise ValueError(f"{path.name}: missing 'kb_faq_golden' section with 'gates'")
    return dict(section)


def structure_baseline(manifest: Mapping[str, Any], data_dir: Path,
                       config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """FAQ/section + section coverage (+ heading / completeness) of each reference set,
    over the documents carrying that set THEMSELVES (no borrowing for a baseline)."""
    config = config or load_config()
    matching = config.get("matching") or {}
    min_words = None  # ⇒ the gate's own ``kb.faq.answer_min_words`` (seed offline)
    out: dict[str, Any] = {}
    for name in gd.REFERENCE_SETS:
        total = {"faqs": 0, "sections": 0, "sections_covered": 0, "heading_only": 0,
                 "not_self_contained": 0, "documents": 0}
        for doc in gd.documents(manifest, role=gd.ROLE_POSITIVE):
            refs = usable_references(
                gd.read_json(data_dir / gd.rel_references(doc["key"])).get(name) or [],
                matching)
            if not refs:
                continue
            sections = gd.read_json(data_dir / gd.rel_sections(doc["key"]))
            row = structure(refs, sections, min_words=min_words)
            total["documents"] += 1
            for key in ("faqs", "sections", "sections_covered", "heading_only",
                        "not_self_contained"):
                total[key] += row[key]
        out[name] = {**total,
                     "faq_per_section": _rate(total["faqs"], total["sections"]),
                     "section_coverage": _rate(total["sections_covered"], total["sections"]),
                     "heading_only_rate": _rate(total["heading_only"], total["faqs"]),
                     "self_contained_rate": _rate(total["faqs"] - total["not_self_contained"],
                                                  total["faqs"])}
    return out
