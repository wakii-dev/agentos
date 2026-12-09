"""Full text of the passages a golden run cited — the scorer's one grounding source (#2869).

A run records, per citation, only its ``snippet`` (``kb_citation_compact.snippet_for``):
a ≤220-char window of the stored passage. The PRODUCT verifier grounds an answer on
the whole cited passage (:func:`..kb_number_grounding.passage_claim_set`), so a scorer
that checks the window alone calls a correct figure that lies elsewhere in the same
passage "fabricated" (20 false flags in ``multiturn-final-c``).

A golden fixture that ships its own corpus (``documents.yaml`` beside the
conversations) tells the scorer what those passages are. :func:`load_passages` reads
that corpus, split on the ingest's section unit (a ``##`` heading), and
:func:`expand` hands each citation the section its snippet was cut from, as
``citation["passage"]``. Nothing is widened beyond that section:

* the section is stored RAW (newlines kept: ``strip_list_ordinals`` is line-leading),
  matched by ``section_label`` then by the snippet verbatim in its plain form, and
  only when it fits ONE product chunk — see :func:`expand`;
* no corpus (any golden without ``documents.yaml``) ⇒ ``None`` ⇒ behaviour unchanged.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

import yaml

from services.runtime.knowledge.chunk_pack import _fits_one_chunk
from services.runtime.knowledge.structure import CHUNK_BUDGET_CHARS
from services.runtime.ai.kb_citation_compact import ELLIPSIS, snippet_for

MANIFEST = "documents.yaml"
_SECTION_SPLIT = re.compile(r"(?m)^(?=#{2,6}\s)")
_NO_CAP = 10 ** 9


def _plain(text: str) -> str:
    """The form ``snippet_for`` cuts its window from (whitespace/markers/coords)."""
    return snippet_for(text, limit=_NO_CAP)


class Section(NamedTuple):
    heading: str   # plain first line, e.g. "Điều 2. Nhân viên nam có vợ sinh con"
    raw: str       # the section verbatim, newlines kept (list ordinals are line-leading)
    plain: str     # the form ``snippet_for`` cuts windows from — matching only


def load_passages(golden_path: Path) -> dict[str, list[Section]] | None:
    """``{title: [Section, …]}`` of the corpus beside ``golden_path`` (None: no corpus).

    Fail loud: a duplicate title, a missing file or a row without ``title``/``file``
    raises with the manifest path, never a silently smaller corpus."""
    manifest = Path(golden_path).parent / MANIFEST
    if not manifest.is_file():
        return None
    rows = (yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}).get("documents")
    corpus: dict[str, list[Section]] = {}
    for row in rows or []:
        try:
            title, name = str(row["title"]), str(row["file"])
            body = (manifest.parent / name).read_text(encoding="utf-8")
        except (KeyError, TypeError, OSError) as exc:
            raise ValueError(f"{manifest}: bad document row {row!r}: {exc!r}") from exc
        if title in corpus:
            raise ValueError(f"{manifest}: duplicate document title {title!r}")
        corpus[title] = [
            Section(_plain(part.strip().split("\n", 1)[0]), part, _plain(part))
            for part in _SECTION_SPLIT.split(body) if part.strip()]
    return corpus


def _core(snippet: str) -> str:
    return str(snippet or "").strip().strip(ELLIPSIS).strip()


def expand(citations: list[dict[str, Any]] | None,
           corpus: Mapping[str, list[Section]] | None) -> list[dict[str, Any]]:
    """``citations`` with ``passage`` (RAW section text) where it is provably the chunk.

    All must hold, else the citation keeps its snippet as the only evidence:
    the document is in the corpus by title; the citation's ``section_label`` (when it
    has one) is in the section's heading; the snippet occurs verbatim in exactly one
    such section; and that section fits ONE product chunk
    (``chunk_pack._fits_one_chunk``) — a longer Điều is split into Khoản chunks, so
    the section is then wider than what the answer was grounded on.
    """
    out: list[dict[str, Any]] = []
    for cite in citations or []:
        if not isinstance(cite, dict):
            continue
        core = _core(cite.get("snippet"))
        label = str(cite.get("section_label") or "").strip().casefold()
        pool = [sec for sec in (corpus or {}).get(str(cite.get("title")), ())
                if not label or label in sec.heading.casefold()]
        hits = [sec for sec in pool if core and core in sec.plain]
        fits = len(hits) == 1 and _fits_one_chunk(hits[0].raw, budget=CHUNK_BUDGET_CHARS)
        out.append({**cite, "passage": hits[0].raw} if fits else cite)
    return out


__all__ = ["expand", "load_passages"]
