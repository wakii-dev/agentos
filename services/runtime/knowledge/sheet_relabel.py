"""Re-label ALREADY-INGESTED spreadsheet rows in place (R-3, spec kb-feedback-wave).

``knowledge/sheet_markdown`` now names a data row by its KEY VALUE
(``<sheet> · Bảo vệ ca đêm``) instead of its ordinal (``<sheet> · dòng 12``). New
ingests get that for free; documents already in the KB carry the ordinal in
``kb_section.section_path`` / ``kb_chunk.section_path``, which is what the chat
surface shows as a citation's section label. Re-ingesting a workbook would
re-embed it and break ``content_hash``-based incremental sync for no retrieval
gain, so this walks the LABEL columns only:

    python -m services.runtime.knowledge.sheet_relabel                 # dry-run (default)
    python -m services.runtime.knowledge.sheet_relabel --apply         # write
    python -m services.runtime.knowledge.sheet_relabel --tenant fptshop --apply
    python -m services.runtime.knowledge.sheet_relabel --document-id 41

What it does NOT touch, on purpose:

* ``kb_chunk.text`` / ``kb_chunk.embedding`` / ``kb_section.content_hash`` — the
  stored passage stays byte-for-byte what was embedded and what the verifier
  compares answers against. A legacy row's body therefore still OPENS with its old
  ``### <sheet> · dòng 12`` line, which (a) keeps ``kb_clarify.is_spreadsheet_row``
  recognising it as a row and (b) is why the answer-side coordinate scrub
  (``ai/kb_cell_coords``) exists: the label is fixed here, a coordinate the model
  copied out of the passage is fixed there.
* ``kb_faq.section_path`` — a FAQ is matched to its section BY PATH
  (``faq_promote._section_for_path``), so the two columns must move together; this
  tool keeps them consistent by updating ``kb_faq`` rows that point at the same
  (document, old path).

Idempotent by construction: a re-labelled row no longer matches the ordinal
pattern, so a second run selects nothing. A row whose cells hold no usable label,
or whose every candidate label is already spoken for, is left alone (reported as
``skipped``) — a wrong-but-unique label is better than two sections an FAQ cannot
be told apart by.

Two invariants this tool must hold, both delegated rather than re-implemented
(rules.md §0 "fix at the generic tier", §13.1 "no second path"):

* **Same label as ingest.** The label is NOT decided here. The block body is parsed
  back into the row's ``(column, value)`` cells
  (``sheet_markdown.parse_row_block``) and handed to the producer's own
  ``unique_row_heading`` / ``row_key``, so a re-labelled row carries the label a
  fresh ingest of the same workbook would give it — including the ``STT`` demotion
  (a label-selection heuristic copied into this file instead would drift, and did:
  it read the ``STT`` column and produced 436 numeric labels such as
  ``Q&A 3009 · 18``, the very coordinate R-3 banned).
* **No duplicate labels.** Uniqueness is checked against the paths already in the
  document AND the ones earlier rows of the SAME run are about to take. Checking
  only the DB let 196 rows collapse onto 67 shared paths in one run.
"""
from __future__ import annotations

import argparse
import logging
import re
from contextlib import AbstractContextManager
from typing import Any, Container, NamedTuple

from .sheet_markdown import (
    ROW_ORDINAL_LABEL,
    ROW_SEPARATOR,
    parse_row_block,
    row_key,
    unique_row_heading,
)
from .structure import PATH_SEPARATOR

logger = logging.getLogger("agentos.runtime.knowledge.sheet_relabel")

#: The legacy leaf, DERIVED from the producer's own constants so a change to the
#: label format cannot leave this tool matching a shape nobody emits any more.
_LEGACY_LEAF_RE = re.compile(
    re.escape(ROW_SEPARATOR) + ROW_ORDINAL_LABEL.format(n=r"(\d+)") + r"\s*$")

#: ``LIKE`` prefilter pushed to Postgres (the exact decision stays in Python).
_LEGACY_LIKE = f"%{ROW_SEPARATOR}{ROW_ORDINAL_LABEL.format(n='')}%"

#: One run is an admin action, not a migration — bounded by default.
DEFAULT_LIMIT = 5000

#: The row's body comes from its FIRST chunk (``ord`` 0), which is a verbatim
#: PREFIX of the section text — never ``string_agg`` over all chunks: chunking
#: overlaps by ``structure.CHUNK_OVERLAP_CHARS``, so an aggregate would repeat
#: field lines and the tie-break widen (``row_key(..., skip=1)``) would pick a
#: duplicate of the key instead of the next cell, i.e. break the very parity this
#: tool exists to hold. Residual limit (TD-0390): for a section longer than
#: ``CHUNK_BUDGET_CHARS`` whose first label cell sits past the cut, the label is
#: chosen from the visible prefix — still a value of that row, still unique, but
#: not necessarily the cell ingest would have picked.
_SELECT_SQL = """
SELECT s.id, s.document_id, s.tenant_id, s.section_path,
       (SELECT c.text FROM kb_chunk c
         WHERE c.section_id = s.id ORDER BY c.ord LIMIT 1) AS text
  FROM kb_section s
 WHERE s.section_path LIKE %(like)s
   AND (%(tenant)s::text IS NULL OR s.tenant_id = %(tenant)s)
   AND (%(document_id)s::bigint IS NULL OR s.document_id = %(document_id)s)
 ORDER BY s.document_id, s.ord
 LIMIT %(limit)s
"""


def connection() -> AbstractContextManager[Any]:
    """A pooled ``dict_row`` connection — the repo's single door (``db_pool``)."""
    from services.api.config import get_db_url
    from services.runtime._store_base import is_postgres_dsn
    from services.runtime.db_pool import pooled_connection

    dsn = get_db_url()
    if not is_postgres_dsn(dsn):
        raise RuntimeError(f"sheet_relabel needs a postgresql:// DSN, got {dsn!r}")
    return pooled_connection(dsn)


class RowPlan(NamedTuple):
    """What this tool decided about one legacy row section.

    ``reason`` is empty for a row that WILL be re-labelled; otherwise it names why
    the row is left alone (``no_key_value`` / ``label_collision``) and ``new_path``
    is empty. Both outcomes come out of the SAME producer ladder
    (``sheet_markdown.unique_row_heading``), whose last rung is the ordinal label —
    i.e. the label the row already carries, which is exactly "leave it alone".
    """

    old_path: str
    new_path: str
    reason: str


def plan_for(
    section: dict[str, Any], taken: Container[str] | None = None,
) -> RowPlan | None:
    """The plan for one legacy row section, or ``None`` if it is not one.

    ``taken`` holds the case-folded ``section_path``\\ s already spoken for in this
    document — both the ones in the DB and the ones EARLIER ROWS OF THE SAME RUN
    are about to take (without the latter, 196 of 1188 production rows collapsed
    onto 67 shared paths, each of which would have mis-attached a FAQ).

    The label itself is not decided here: the body is parsed back into the row's
    ``(column, value)`` cells and handed to the producer's own
    :func:`~services.runtime.knowledge.sheet_markdown.unique_row_heading`, so a
    re-labelled row lands on the label a fresh ingest of the same workbook would
    have produced (no second heuristic — rules.md §0/§13.1).
    """
    old_path = str(section.get("section_path") or "")
    parts = old_path.split(PATH_SEPARATOR)
    leaf = parts[-1]
    match = _LEGACY_LEAF_RE.search(leaf)
    if match is None:
        return None
    sheet = leaf[: match.start()]
    cells = parse_row_block(str(section.get("text") or ""))
    spoken_for = taken if taken is not None else frozenset()

    def path_of(candidate: str) -> str:
        return PATH_SEPARATOR.join([*parts[:-1], candidate])

    new_leaf = unique_row_heading(
        sheet, cells, int(match.group(1)),
        lambda heading: path_of(heading).casefold() in spoken_for)
    if new_leaf == leaf:
        # The ladder fell through to the ordinal label the row already carries:
        # either no cell was usable as a label, or every candidate is taken.
        return RowPlan(old_path, "", "no_key_value" if not row_key(cells)
                       else "label_collision")
    return RowPlan(old_path, path_of(new_leaf), "")


def _taken_paths(conn: Any, document_ids: list[int]) -> dict[int, dict[str, int]]:
    """Per document, every ``section_path`` already in the DB → its section id.

    One query instead of one per row: a run plans thousands of rows, and the
    answer has to be amendable in memory anyway (a row that moves RELEASES its old
    path, exactly as the renderer never claims a heading it did not emit).
    """
    out: dict[int, dict[str, int]] = {}
    if not document_ids:
        return out
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, document_id, section_path FROM kb_section "
            "WHERE document_id = ANY(%s)", (document_ids,))
        for row in cur.fetchall():
            out.setdefault(int(row["document_id"]), {})[
                str(row["section_path"] or "").casefold()] = int(row["id"])
    return out


def _apply(conn: Any, section: dict[str, Any], old_path: str, new_path: str) -> None:
    """Move the three LABEL columns that must agree on a section's path."""
    section_id, document_id = int(section["id"]), int(section["document_id"])
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_section SET section_path = %s WHERE id = %s",
                    (new_path, section_id))
        cur.execute("UPDATE kb_chunk SET section_path = %s WHERE section_id = %s",
                    (new_path, section_id))
        cur.execute(
            "UPDATE kb_faq SET section_path = %s "
            "WHERE source_document_id = %s AND section_path = %s",
            (new_path, document_id, old_path))


def relabel(
    conn: Any, *, tenant_id: str | None = None, document_id: int | None = None,
    limit: int = DEFAULT_LIMIT, dry_run: bool = True,
) -> dict[str, Any]:
    """Re-label legacy spreadsheet-row sections. Returns a report; caller prints it.

    ``dry_run=True`` (the default, so an accidental call changes nothing) reads and
    plans only — and plans EXACTLY what an apply would do, because the uniqueness
    bookkeeping is the same in both modes. Writes are committed once, at the end,
    so a failure leaves every label consistent with its chunks.
    """
    with conn.cursor() as cur:
        cur.execute(_SELECT_SQL, {
            "like": _LEGACY_LIKE, "tenant": tenant_id, "document_id": document_id,
            "limit": max(1, int(limit)),
        })
        sections = [dict(r) for r in cur.fetchall()]
    taken = _taken_paths(conn, sorted({int(s["document_id"]) for s in sections}))
    changes: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for section in sections:
        section_id, doc_id = int(section["id"]), int(section["document_id"])
        spoken_for = taken.setdefault(doc_id, {})
        plan = plan_for(section, spoken_for)
        if plan is None:
            skipped.append({"section_id": section_id, "reason": "not_a_row",
                            "section_path": section["section_path"]})
            continue
        if plan.reason:
            skipped.append({"section_id": section_id, "reason": plan.reason,
                            "section_path": plan.old_path})
            continue
        # Claim the new path and RELEASE the old one for the rest of the run: the
        # renderer's ``taken`` set likewise only ever holds headings it emitted.
        if spoken_for.get(plan.old_path.casefold()) == section_id:
            del spoken_for[plan.old_path.casefold()]
        spoken_for[plan.new_path.casefold()] = section_id
        changes.append({"section_id": section_id, "document_id": doc_id,
                        "old_path": plan.old_path, "new_path": plan.new_path})
        if not dry_run:
            _apply(conn, section, plan.old_path, plan.new_path)
    if dry_run:
        conn.rollback()
    else:
        conn.commit()
    logger.info("sheet_relabel scanned=%d relabelled=%d skipped=%d dry_run=%s",
                len(sections), len(changes), len(skipped), dry_run)
    return {"scanned": len(sections), "relabelled": len(changes),
            "skipped": len(skipped), "changes": changes, "skipped_rows": skipped,
            "dry_run": bool(dry_run)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m services.runtime.knowledge.sheet_relabel",
        description="Re-label ingested spreadsheet rows from 'dòng N' to their key value.")
    # Dry-run is the DEFAULT (``faq_clean`` / ``fact_normalize`` do the same): this
    # rewrites the labels employees cite, so writing must be an explicit ask.
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True,
                      help="plan only, write nothing (default)")
    mode.add_argument("--apply", action="store_true",
                      help="write the planned labels (kb_section + kb_chunk + kb_faq)")
    parser.add_argument("--tenant", default=None, help="limit to one tenant_id")
    parser.add_argument("--document-id", type=int, default=None,
                        help="limit to one kb_document.id")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                        help=f"max sections scanned (default {DEFAULT_LIMIT})")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with connection() as conn:
        report = relabel(conn, tenant_id=args.tenant, document_id=args.document_id,
                         limit=args.limit, dry_run=not args.apply)
    verb = "would re-label" if report["dry_run"] else "re-labelled"
    print(f"scanned {report['scanned']} · {verb} {report['relabelled']} · "
          f"skipped {report['skipped']}")
    for change in report["changes"]:
        print(f"  #{change['section_id']}  {change['old_path']}"
              f"  →  {change['new_path']}")
    for row in report["skipped_rows"]:
        print(f"  #{row['section_id']}  SKIP ({row['reason']})  {row['section_path']}")
    if report["dry_run"]:
        print("dry-run: nothing was written — re-run with --apply to write")
    return 0


__all__ = ["DEFAULT_LIMIT", "RowPlan", "connection", "main", "plan_for", "relabel"]


if __name__ == "__main__":  # pragma: no cover — CLI entry point
    raise SystemExit(main())
