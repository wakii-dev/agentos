"""Labelled set for the evidence-gate bake-off (spec T-12, R-15).

Split out of :mod:`.kb_bakeoff` so each file stays inside the 500-LOC guardrail
and so *what the data is* can be read apart from *what is measured on it*.

Two sources, one shape (:class:`GateItem`):

:func:`load_pack_items`
    The **tracked synthetic pack** (``services/tests/fixtures/kb_golden_synth``).
    No database, no model — the YAML alone. Positives come from the retrieval
    golden, whose ``gold_contains`` marks the paragraph that answers the
    question; negatives come from the pack's ``negative`` cases paired with real
    but unrelated passages of the same tenant. Pairing a negative with plausible
    context is the hard version of the task: a gate that only refuses an EMPTY
    passage list has learned nothing.

:func:`load_jsonl_items`
    A **local export** of the real golden set
    (``data/knowledge-base/golden/…``). That directory is company text and is
    gitignored — it is never committed, and the harness therefore has to work
    without it.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: Shortest block counted as a passage — below this a markdown line is a heading
#: or a table rule, not evidence.
MIN_PASSAGE_CHARS = 40

#: Passages attached to one negative item (a realistic candidate pool slice).
NEGATIVE_PASSAGES = 2


@dataclass(frozen=True)
class GateItem:
    """One labelled question + the passages a retriever handed the gate.

    ``passages`` uses the production hit shape (``chunk_id``/``text``/``title``/
    ``doc_code``/``section_path``) so the same prompt builder the cascade uses
    (``kb_evidence_gate.build_prompt``) can consume it unchanged.
    """

    id: str
    question: str
    passages: tuple[dict[str, Any], ...]
    sufficient: bool
    source: str = "synth"


def passage(text: str, chunk_id: int, *, title: str = "", doc_code: str = "",
            section: str = "") -> dict[str, Any]:
    """A passage in the shape the gate/composer prompt builder expects."""
    return {"chunk_id": chunk_id, "text": text, "title": title,
            "doc_code": doc_code, "section_path": section}


def paragraphs(markdown: str) -> list[str]:
    """Blank-line separated blocks long enough to be evidence."""
    return [block.strip() for block in (markdown or "").split("\n\n")
            if len(block.strip()) > MIN_PASSAGE_CHARS]


def paragraph_with(markdown: str, needle: str) -> str:
    """The first paragraph containing ``needle`` (``''`` when none does)."""
    if not needle:
        return ""
    for block in paragraphs(markdown):
        if needle in block:
            return block
    return ""


def load_pack_items(pack_dir: Path | str | None = None) -> list[GateItem]:
    """Build the labelled set from the tracked synthetic pack — no DB, no model."""
    from .kb_golden_synth_pack import DEFAULT_PACK_DIR, load_pack

    pack = load_pack(Path(pack_dir) if pack_dir else DEFAULT_PACK_DIR)
    by_key = {doc.key: doc for doc in pack.documents}
    items: list[GateItem] = []
    counter = 0

    for spec in pack.retrieval:
        doc = by_key.get(spec.gold_document)
        if doc is None:
            continue
        para = paragraph_with(doc.markdown, spec.gold_contains)
        if not para:
            continue
        counter += 1
        items.append(GateItem(
            id=f"pos:{spec.id}", question=spec.question,
            passages=(passage(para, counter, title=doc.title,
                              doc_code=doc.doc_code),),
            sufficient=True))

    for case in pack.cases:
        if case.kind != "negative":
            continue
        filler = [doc for doc in pack.documents if doc.tenant == case.tenant]
        if not filler:
            continue
        for index, turn in enumerate(case.turns):
            doc = filler[index % len(filler)]
            blocks = paragraphs(doc.markdown)[:NEGATIVE_PASSAGES]
            if not blocks:
                continue
            passages: list[dict[str, Any]] = []
            for block in blocks:
                counter += 1
                passages.append(passage(block, counter, title=doc.title,
                                        doc_code=doc.doc_code))
            items.append(GateItem(
                id=f"neg:{case.id}:{index}", question=turn.question,
                passages=tuple(passages), sufficient=False))
    return items


def load_jsonl_items(path: Path | str) -> list[GateItem]:
    """Load a local JSONL export (never committed — ``data/`` is gitignored).

    One object per line: ``{"id"?, "question", "passages": [{"text", ...}],
    "sufficient": bool}``; ``passages`` may also hold plain strings. A malformed
    or incomplete line is skipped with a note on stderr instead of failing the
    whole run, because these exports are hand-curated.
    """
    source = Path(path)
    out: list[GateItem] = []
    for lineno, raw in enumerate(
            source.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            print(f"kb_bakeoff: {source}:{lineno} is not JSON — skipped",
                  file=sys.stderr)
            continue
        if not isinstance(row, dict):
            print(f"kb_bakeoff: {source}:{lineno} is not an object — skipped",
                  file=sys.stderr)
            continue
        question = str(row.get("question") or "").strip()
        if not question or "sufficient" not in row:
            print(f"kb_bakeoff: {source}:{lineno} missing question/sufficient "
                  "— skipped", file=sys.stderr)
            continue
        passages: list[dict[str, Any]] = []
        for index, entry in enumerate(row.get("passages") or ()):
            if isinstance(entry, str):
                passages.append(passage(entry, index + 1))
            elif isinstance(entry, dict):
                merged = passage(str(entry.get("text") or ""), index + 1)
                merged.update({k: v for k, v in entry.items() if k != "chunk_id"})
                passages.append(merged)
        out.append(GateItem(
            id=str(row.get("id") or f"{source.name}:{lineno}"),
            question=question, passages=tuple(passages),
            sufficient=bool(row["sufficient"]), source="jsonl"))
    return out


__all__ = [
    "MIN_PASSAGE_CHARS", "NEGATIVE_PASSAGES", "GateItem", "load_jsonl_items",
    "load_pack_items", "paragraph_with", "paragraphs", "passage",
]
