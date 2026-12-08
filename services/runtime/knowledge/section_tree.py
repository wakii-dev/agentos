"""A source section WITH every section nested under it, at any depth (#2749).

``structure.split_sections`` cuts at every marker, so an ``Điều`` whose figures sit in
its ``Khoản`` is a one-line heading section followed by ``Điều 4 › Khoản 1`` … (the same
holds for any heading with sub-headings). An FAQ linked to such a heading is about the
whole run: the grounding gate of a hand-written answer reads the run
(``_kb_faq_db.source_text``) and the staleness tripwire hashes the run
(``faq_publish._reconcile_existing``). The two MUST cover the same text, or a changed
Khoản would leave an old figure serving with no ``needs_review`` (R-28).

Pure functions over the ``{ord: {id, section_path, content_hash, text}}`` map of
``faq_gate.load_sections``.
"""

from __future__ import annotations

import hashlib
from typing import Any

from .structure import is_nested_path

Sections = dict[int, dict[str, Any]]


def nested_run(sections: Sections, section_id: int) -> list[dict[str, Any]] | None:
    """Section ``section_id`` and the contiguous sections right after it whose path is
    strictly inside its path (a child always follows its parent; the pathless preamble
    heads nothing). ``None`` when the section is not in ``sections``. A nested section
    the hash check of ``load_sections`` skipped is simply absent: the run gets shorter,
    so the gate refuses more and the tripwire sees a change — never the reverse."""
    ordered = [sections[ord_] for ord_ in sorted(sections)]
    for index, head in enumerate(ordered):
        if int(head["id"]) != int(section_id):
            continue
        run = [head]
        path = str(head.get("section_path") or "")
        if path:
            for nested in ordered[index + 1 :]:
                if not is_nested_path(nested.get("section_path"), path):
                    break
                run.append(nested)
        return run
    return None


def run_text(run: list[dict[str, Any]]) -> str:
    """The text the gate verifies a hand-written answer against."""
    return "\n".join(str(section["text"]) for section in run)


def run_hash(run: list[dict[str, Any]]) -> str | None:
    """The tripwire hash of a run: the section's own ``content_hash`` when nothing is
    nested under it (a leaf row keeps exactly the hash it stores today), else one hash
    over the run's hashes in order."""
    if len(run) == 1:
        return run[0].get("content_hash")
    joined = "\n".join(str(section.get("content_hash") or "") for section in run)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def current_hashes(sections: Sections, section_id: int, *,
                   own_hash_ok: bool = True) -> tuple[str, ...]:
    """Hashes a row's stored ``source_content_hash`` may equal for its source to count as
    unchanged. ``()`` when the section is gone.

    The run hash always counts (hand-written rows saved since #2749). The section's OWN
    hash counts only when ``own_hash_ok`` — generated rows, which are derived from the
    section itself. A hand-written row checked against a heading's own line before #2749
    cannot tell whether the clauses under it changed since, so on a heading with nested
    sections it is reported as changed (``needs_review`` once, resolved by an edit or an
    acknowledge that stores the run hash), never silently kept. On a leaf the run hash IS
    the own hash, so nothing changes there."""
    run = nested_run(sections, section_id)
    own = run[0].get("content_hash") if run else None
    if not run or not own:
        return ()
    accepted = ((str(own),) if own_hash_ok else ()) + (str(run_hash(run)),)
    return tuple(dict.fromkeys(accepted))


__all__ = ["current_hashes", "nested_run", "run_hash", "run_text"]
