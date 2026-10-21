"""Deterministic ingest gate for TABLE data — R-1 of ``docs/specs/kb-harness-wave-3.html``.

The failure this exists for (#33, the root of the whole "bao nhiêu" class)
------------------------------------------------------------------------
``knowledge/pdf_text.py`` reads a PDF table through ``Table.to_markdown()``, and
PyMuPDF 1.28.2 defaults that call to ``fill_empty=True``: *"cell content None is
replaced by values above/left"*. A rate row written ``|4|…|…|`` therefore lands in
the KB as ``|4|4|4|4|4|4|`` — six confident numbers, five invented by the parser. In
doc 227 (*Quy định_Đi công tác trong nước v1.2*) only the "7 trở lên" row kept its
real rates; the rates for levels 1–6 do not exist in the KB at all. Watermark debris
landed in cells too (``600.000<br> ail``, ``:04``, ``FP P2 2``) and :mod:`.doc_quality`
still reported ``broken_ratio=0.0`` / ``hollow=False``, because nothing in the harness
had ever looked at a table as a GRID. That is silent-wrong at a boundary (rules §0
invariant 4): the number the employee is shown is not the number the document says,
and no planner, prompt or tool can recover it. The gate belongs at INGEST,
deterministically, where a human can still act on it.

The rules (all pure — no LLM anywhere in this module)
-----------------------------------------------------
Base law, the same one :func:`ai.kb_condition_audit.accepted_quotes` enforces on
model output: **a cell must be a whitespace-folded substring of its own source
text**. Folding is whitespace ONLY — never case, never accents — so the cell keeps
the source's own characters. Three rules then name the three ways this corpus breaks:
:data:`REASON_DUPLICATE_RUN` (≥ :data:`DUPLICATE_RUN_MIN` consecutive equal non-empty
cells in a row — the fingerprint of ``fill_empty``), :data:`REASON_MEASURE_NOT_NUMERIC`
(a declared measure column holds a cell the verifier's own numeric reading cannot
parse) and :data:`REASON_NOISE_TOKEN` (a cell carries a token nowhere in the source).
A cell failing the base law with no identifiable foreign token is
:data:`REASON_CELL_NOT_IN_SOURCE`, so the metric never conflates the two.

THE ORDERING CONSTRAINT, ENFORCED BY CODE (not by a comment)
-----------------------------------------------------------
Measured on the real corpus before a line of this was written (T-1 probe (a),
``docs/_handoff/kb-harness-wave-3-stage-0-baseline.md``): the duplicate-run rule
trips **301 / 1 112 tables (27.1 %)** on the ``fill_empty=True`` rendering ingest
produces today and **4 / 1 112 (0.36 %)** on the raw grid T-10 will produce. Arming
quarantine before the grid source is fixed would hold 27 % of the corpus for a defect
the PARSER introduced — 297 false positives.

So "flip first, arm second" is not documentation here, it is :func:`terminal_status`:
a verdict carries the PROVENANCE of the grid it was computed on, and quarantine is
reachable only from :data:`GRID_SOURCE_RAW`. While ingest still renders with
``fill_empty`` the identical gate runs in **report-only** mode — every finding
measured, counted and written to ``kb_document.quality_flags`` (so a broken table
stops reporting ``broken_ratio=0.0``) with the status left ``candidate``. When T-10
switches the source to ``knowledge/table_grid.extract()`` the same gate becomes
enforcing with no change here: the caller declares a different provenance. A future
ingest path cannot get the order wrong, because the wrong order is not expressible.

Status (OQ-5): ``published`` on a clean verdict (auto-publish — a grid has no human
edit round-trip; HITL is the ``quarantined`` rows), ``quarantined`` on a dirty one,
``candidate`` for everything measured report-only. Under today's provenance NO table
reaches a terminal state — that is what "T-5 does not serve yet" means. Tenant/scope is
``kb_applicability`` + :func:`.tenant_scope.visible_tenants`, the predicate
:func:`.fact_store.served_facts` uses; ``kb_fact`` is untouched (D-19).
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple

from services.runtime.migrations.kb_table import QUARANTINE_REASONS, TABLE_STATUSES

from . import tenant_scope
from .metrics_extra import TABLE_FINDINGS, TABLE_QUARANTINED  # declared once (T-3)

# The ONE numeric reading in the KB layer: how the FAQ/fact verifier reads a declared
# value out of a quote ("1.500.000" grouped, "7,5" decimal). Rule (b) asks exactly that
# question, so it imports the existing reader rather than minting a second number
# parser that could drift from it (§6 DRY).
from .faq_gate import _numeric as _parse_numeric

logger = logging.getLogger(__name__)

# ── vocabulary (mirrored by the CHECKs in migrations/kb_table.py) ────────────

#: ``kb_table.status``. ``archived`` is the soft-delete (rules §5.3) — a table is
#: never hard-deleted; ``kb_table_row`` cascades with its table because the rows are
#: DERIVED data, rebuilt wholesale by every re-ingest.
STATUS_CANDIDATE = "candidate"
STATUS_PUBLISHED = "published"
STATUS_QUARANTINED = "quarantined"
STATUS_ARCHIVED = "archived"
# ``TABLE_STATUSES`` is owned by ``migrations.kb_table`` (the CHECK's one writer) and
# imported above; these names are the readable aliases of its members.

#: ``kb_table.quarantine_reason`` / metric label values — machine reasons, bounded
#: (they reach an admin worklist and a Prometheus label, never free text). Ordered by
#: how much each tells an operator, so :attr:`TableVerdict.reason` picks the most
#: actionable one when a table trips several rules.
REASON_DUPLICATE_RUN = "duplicate_run"
REASON_NOISE_TOKEN = "noise_token"
REASON_CELL_NOT_IN_SOURCE = "cell_not_in_source"
REASON_MEASURE_NOT_NUMERIC = "measure_not_numeric"
# ``QUARANTINE_REASONS`` (same order) is owned by ``migrations.kb_table``; imported above.

#: Provenance of the grid a verdict was computed on — see the module docstring.
#: ``fill_empty`` = ``Table.to_markdown()`` (PyMuPDF default, what ingest renders
#: today); ``raw_grid`` = ``Table.extract()`` with ``None`` kept as ``None``, which
#: ``knowledge/table_grid.py`` (T-10, NOT YET WRITTEN) will provide.
GRID_SOURCE_FILLED = "fill_empty"
GRID_SOURCE_RAW = "raw_grid"
GRID_SOURCES = (GRID_SOURCE_FILLED, GRID_SOURCE_RAW)

#: Measure kinds rule (b) checks. Anything else (incl. ``None``) ⇒ the header declared
#: no numeric measure and the rule does not run — it must never invent a numeric
#: expectation for a text column.
MEASURE_NUMERIC_KINDS = ("number", "money", "percent", "duration")

# ── thresholds (DATA in the owning module — rules §13.1 Core) ────────────────

#: Rule (a): consecutive equal non-empty cells in one row that make ``fill_empty`` the
#: likelier explanation than the document. 3 is the value T-1 measured the 301 → 4
#: collapse on; 2 is ordinary in a real table (a value repeated across two neighbouring
#: brackets) and 4 would miss the 5-column annex rows of doc 227.
DUPLICATE_RUN_MIN = 3

#: A cell longer than this is prose that happens to sit in a grid (a note row, a legal
#: caveat); rule (b) skips it — "not a number" is not a defect there.
MEASURE_CELL_MAX_CHARS = 80

#: Tokens shorter than this are not evidence of debris: ``:04`` matters, ``a`` does
#: not, and a 1-char fragment occurs inside too many legitimate words.
NOISE_TOKEN_MIN_CHARS = 2

#: Per-table finding cap, and how much of a cell a finding may quote. The gate's job
#: is to hold the table and name WHY; an unbounded list would put a whole document
#: into one JSONB column, and the cell itself stays in ``kb_table_row.value_text``.
MAX_FINDINGS = 20
FINDING_DETAIL_MAX_CHARS = 60

_WS = re.compile(r"\s+")
#: PyMuPDF's encoding of a line break INSIDE a cell under ``to_markdown()`` (today's
#: ingest). It stands where the source has a newline, which :func:`fold` already turns
#: into a space. Measured: without folding it the substring law fires on 97.4 % of the
#: corpus (1 083/1 112) because a wrapped cell can never be a substring — an avalanche
#: of false positives, not a corpus defect.
_MD_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
#: Token split for rule (c). Keeps digit groups ("600.000", "7,5") and Vietnamese
#: words whole, so a foreign token is a real foreign token and not a fragment of a
#: number the splitter cut in half.
_TOKEN = re.compile(r"[0-9]+(?:[.,][0-9]+)*|[^\W\d_]+", re.UNICODE)

# ── metrics (bounded labels — never tenant text, never cell content) ─────────

# The spec's companion gauge ("tables in quarantine now, per tenant") is deliberately
# NOT here: nothing in T-5 populates quarantine (report-only mode), so the series
# would only ever publish zero and the setter would be dead code. It belongs with
# T-10, which does the real re-ingest and has a live population to count.


# ── pure gate ────────────────────────────────────────────────────────────────

def fold(text: str | None) -> str:
    """Collapse whitespace, incl. :data:`_MD_BREAK`. Nothing else.

    Case and accents are deliberately NOT folded — the base law is "the cell is the
    source's own characters", and ``kb_condition_audit.accepted_quotes`` draws the line
    in the same place: folding more would let a cell the parser rewrote pass as a quote.
    """
    plain = _MD_BREAK.sub(" ", str(text or "").replace("\u00a0", " "))
    return _WS.sub(" ", plain).strip()


class Finding(NamedTuple):
    """One rule violation, addressed to a cell. ``row``/``col`` are 0-based grid
    coordinates; ``row == -1`` means the finding is about the table as a whole."""

    reason: str
    row: int
    col: int
    detail: str


@dataclass(frozen=True)
class TableVerdict:
    """What the gate measured, and what it is ALLOWED to decide.

    Separating the two IS the ordering constraint: :attr:`findings` is a pure
    function of the grid, while the status also depends on :attr:`grid_source`.
    """

    grid_source: str
    findings: tuple[Finding, ...]
    cells: int
    rows: int
    truncated: bool = False

    @property
    def ok(self) -> bool:
        """No rule tripped. Says nothing about whether the table may be published —
        that is :meth:`status`, which also weighs provenance."""
        return not self.findings

    @property
    def report_only(self) -> bool:
        """True while the grid still comes from a ``fill_empty`` rendering: findings
        are measured and counted but may NOT quarantine anything."""
        return self.grid_source == GRID_SOURCE_FILLED

    @property
    def reasons(self) -> tuple[str, ...]:
        """Distinct reasons in :data:`QUARANTINE_REASONS` order — a stable key for a
        metric, a test and an admin list alike."""
        seen = {f.reason for f in self.findings}
        return tuple(r for r in QUARANTINE_REASONS if r in seen)

    @property
    def reason(self) -> str | None:
        """The single reason written to ``kb_table.quarantine_reason``."""
        return self.reasons[0] if self.reasons else None

    def status(self) -> str:
        """Terminal ``kb_table.status``. See :func:`terminal_status`."""
        return terminal_status(self)

    def flags(self) -> dict[str, Any]:
        """The ``quality_flags`` fragment :mod:`.doc_quality` merges onto the
        document row, so "why was this table held?" is answerable from the row."""
        return {
            "grid_source": self.grid_source, "report_only": self.report_only,
            "cells": self.cells, "rows": self.rows,
            "reasons": list(self.reasons),
            "findings": [f._asdict() for f in self.findings[:5]],
            "findings_total": len(self.findings), "truncated": self.truncated,
        }


def _detail(text: str) -> str:
    """A bounded, source-derived quote for a finding."""
    return fold(text)[:FINDING_DETAIL_MAX_CHARS]


def _duplicate_runs(row: Sequence[Any]) -> list[tuple[int, int, str]]:
    """``[(start_col, run_length, value)]`` for every run of ≥
    :data:`DUPLICATE_RUN_MIN` consecutive equal non-empty cells.

    Horizontal, and anywhere in the row — NOT only a run anchored at the key cell.
    ``fill_empty`` copies left→right from whichever cell precedes the gap, so the
    damage starts wherever the first ``None`` sat; the key-anchored reading measured
    174 of the 301 damaged tables and would leave 127 unflagged.
    """
    out: list[tuple[int, int, str]] = []
    values = [fold(c) for c in row]
    start = 0
    while start < len(values):
        end = start
        while end + 1 < len(values) and values[end + 1] == values[start]:
            end += 1
        if values[start] and (end - start + 1) >= DUPLICATE_RUN_MIN:
            out.append((start, end - start + 1, values[start]))
        start = end + 1
    return out


def _foreign_tokens(cell: str, source_folded: str) -> list[str]:
    """Tokens of ``cell`` that are nowhere in the source (rule (c) evidence)."""
    return [t for t in _TOKEN.findall(cell)
            if len(t) >= NOISE_TOKEN_MIN_CHARS and t not in source_folded]


def verify_grid(
    grid: Sequence[Sequence[Any]], *, source_text: str, grid_source: str,
    measure_columns: Sequence[int] = (), measure_kind: str | None = None,
    header_rows: int = 0,
) -> TableVerdict:
    """Run every rule over one table. Pure: no I/O, no model, no clock.

    ``grid`` is row-major with ``None`` for an empty cell (the shape
    ``Table.extract()`` returns); ``source_text`` is the text the table was read from
    — page, section or sheet; ``header_rows`` excludes synthesized header names
    (PyMuPDF's ``Table.header.external``) from the substring law, since those are the
    library's words, not the document's. Raises ``ValueError`` on an unknown
    ``grid_source``: a caller that cannot say where its grid came from gets no verdict
    at all (fail-loud §0.4), because that answer decides whether quarantine is
    reachable.
    """
    if grid_source not in GRID_SOURCES:
        raise ValueError(
            f"verify_grid needs a declared grid provenance, one of {GRID_SOURCES!r}, "
            f"got {grid_source!r} — quarantine eligibility depends on it")
    source_folded = fold(source_text)
    measure_cols = {int(c) for c in measure_columns}
    numeric_measure = (measure_kind or "").strip().lower() in MEASURE_NUMERIC_KINDS
    findings: list[Finding] = []
    cells = 0
    truncated = False

    def add(reason: str, row: int, col: int, detail: str) -> None:
        nonlocal truncated
        if len(findings) >= MAX_FINDINGS:
            truncated = True
            return
        findings.append(Finding(reason, row, col, detail))

    for r, row in enumerate(grid or ()):
        for run_start, run_len, value in _duplicate_runs(row or ()):
            add(REASON_DUPLICATE_RUN, r, run_start, f"{run_len}× {_detail(value)}")
        for c, raw in enumerate(row or ()):
            cell = fold(raw)
            if not cell:
                continue            # an empty cell is DATA (R-1: None stays None)
            cells += 1
            if r < header_rows:
                continue
            if source_folded and cell not in source_folded:
                foreign = _foreign_tokens(cell, source_folded)
                add(REASON_NOISE_TOKEN if foreign else REASON_CELL_NOT_IN_SOURCE,
                    r, c, _detail(" ".join(foreign[:4]) if foreign else cell))
            if (numeric_measure and c in measure_cols
                    and len(cell) <= MEASURE_CELL_MAX_CHARS
                    and _parse_numeric(cell) is None):
                add(REASON_MEASURE_NOT_NUMERIC, r, c, _detail(cell))

    verdict = TableVerdict(grid_source=grid_source, findings=tuple(findings),
                           cells=cells, rows=len(grid or ()), truncated=truncated)
    for reason in verdict.reasons:
        TABLE_FINDINGS.labels(reason=reason, grid_source=grid_source).inc()
    return verdict


def terminal_status(verdict: TableVerdict) -> str:
    """The ``kb_table.status`` a verdict is ALLOWED to produce.

    THE ordering gate (module docstring). ``raw_grid`` ⇒ ``published`` when clean
    (OQ-5 auto-publish) or ``quarantined`` when not. ``fill_empty`` ⇒ always
    ``candidate``: those findings measure the RENDERING, and T-1 measured that 297 of
    301 of them disappear once the grid source is fixed, so neither terminal state
    may be reached from here. Nothing serves from ``candidate``, so report-only mode
    can only ever be as good as today.
    """
    if verdict.grid_source == GRID_SOURCE_FILLED:
        return STATUS_CANDIDATE
    if verdict.grid_source != GRID_SOURCE_RAW:   # unreachable via verify_grid
        raise ValueError(f"unknown grid provenance {verdict.grid_source!r}")
    return STATUS_PUBLISHED if verdict.ok else STATUS_QUARANTINED


# ── store (writes; the read below is deliberately not wired to any answer path) ──

_UPSERT_TABLE = """
    INSERT INTO kb_table (tenant_id, section_id, table_key, title, measure, unit,
                          axes, row_count, status, quarantine_reason, source_hash)
    VALUES (%(tenant)s, %(section)s, %(key)s, %(title)s, %(measure)s, %(unit)s,
            %(axes)s::jsonb, %(row_count)s, %(status)s, %(reason)s, %(hash)s)
    ON CONFLICT (tenant_id, table_key, COALESCE(section_id, 0)) DO UPDATE
        SET title = EXCLUDED.title, measure = EXCLUDED.measure, unit = EXCLUDED.unit,
            axes = EXCLUDED.axes, row_count = EXCLUDED.row_count,
            status = EXCLUDED.status, quarantine_reason = EXCLUDED.quarantine_reason,
            source_hash = EXCLUDED.source_hash, updated_at = NOW()
    RETURNING id
"""

_SERVED_SQL = """
    SELECT r.id, r.table_id, r.tenant_id, r.keys, r.keys_folded, r.value_text,
           r.value_num, r.evidence_span, r.row_ord,
           t.table_key, t.title, t.measure, t.unit, t.section_id
    FROM kb_table_row r
    JOIN kb_table t ON t.id = r.table_id
    WHERE t.tenant_id = ANY(%(tenants)s::text[]) AND t.status = %(status)s
"""

_INSERT_ROW = """
    INSERT INTO kb_table_row (table_id, tenant_id, keys, keys_folded, value_text,
                              value_num, evidence_span, row_ord)
    VALUES (%s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s)
"""


def folded_keys(keys: dict[str, Any]) -> dict[str, str]:
    """``keys_folded`` — the accent-insensitive match key for ``kb_table_row``.

    Uses the retrieval side's own folding (:func:`ai.kb_scope.fold`, which mirrors
    ``kb_unaccent`` + ``simple``) so a lookup typed without diacritics matches the
    stored row. Imported lazily: this module is on the ingest path and must not drag
    the answer package in at import time.
    """
    from services.runtime.ai.kb_scope import fold as fold_accent

    return {str(k): fold_accent(str(v)) for k, v in (keys or {}).items()}


def _scalar(row: Any) -> Any:
    """``id`` from a RETURNING row, for both dict and tuple row factories."""
    if row is None:
        raise RuntimeError("expected a RETURNING row from the kb_table upsert")
    return row["id"] if isinstance(row, dict) else row[0]


def upsert_table(
    conn: Any, tenant_id: str, *, table_key: str, title: str, verdict: TableVerdict,
    section_id: int | None = None, measure: str | None = None, unit: str | None = None,
    axes: Sequence[dict[str, Any]] = (), rows: Sequence[dict[str, Any]] = (),
    source_hash: str = "", scope_ids: Sequence[int] = (),
) -> int:
    """Write one verified table + its rows. Returns ``kb_table.id``. Caller commits.

    The status comes from :func:`terminal_status`, never from an argument — a caller
    cannot publish a table the gate did not clear, nor quarantine one whose grid
    provenance makes the finding meaningless. ``rows`` are DERIVED, so they are
    replaced wholesale (delete + insert), never merged: a re-ingest that produced fewer
    rows must not leave the old ones behind. A quarantined table KEEPS its rows — the
    HITL worklist (OQ-5) must show an operator what the parser produced, and nothing
    serves from a non-``published`` row.
    """
    status = terminal_status(verdict)
    with conn.cursor() as cur:
        cur.execute(_UPSERT_TABLE, {
            "tenant": str(tenant_id), "section": section_id, "key": str(table_key),
            "title": str(title), "measure": measure, "unit": unit,
            "axes": json.dumps(list(axes), ensure_ascii=False),
            "row_count": len(rows), "status": status,
            "reason": verdict.reason if status == STATUS_QUARANTINED else None,
            "hash": str(source_hash or ""),
        })
        table_id = int(_scalar(cur.fetchone()))
        cur.execute("DELETE FROM kb_table_row WHERE table_id = %s", (table_id,))
        for ord_, row in enumerate(rows):
            keys = dict(row.get("keys") or {})
            text = str(row.get("value_text") or "")
            cur.execute(_INSERT_ROW, (
                table_id, str(tenant_id),
                json.dumps(keys, ensure_ascii=False),
                json.dumps(folded_keys(keys), ensure_ascii=False),
                text, _parse_numeric(text), str(row.get("evidence_span") or ""),
                int(row.get("row_ord", ord_))))
        for scope_id in sorted({int(s) for s in scope_ids}):
            # Same row shape, same table, same vocabulary as a fact —
            # ``kb_applicability`` stays the ONE place scope is recorded.
            cur.execute(
                "INSERT INTO kb_applicability (subject_kind, subject_id, scope_id, "
                "tenant_id) VALUES ('table', %s, %s, %s) ON CONFLICT DO NOTHING",
                (table_id, scope_id, str(tenant_id)))
    if status == STATUS_QUARANTINED:
        TABLE_QUARANTINED.labels(reason=verdict.reason or "unknown").inc()
        logger.warning(
            "kb ingest quarantined table %s (%s) of tenant %s: %s — %d finding(s) %s",
            table_id, table_key, tenant_id, verdict.reason, len(verdict.findings),
            [f.reason for f in verdict.findings[:3]])
    return table_id


def served_rows(
    conn: Any, tenant_id: str, *, table_key: str | None = None,
    scope_ids: Sequence[int] | None = None, limit: int = 100,
) -> list[dict[str, Any]]:
    """Rows of ``published`` tables this reader may see. Read-only.

    NOT WIRED INTO ANY ANSWER PATH IN THIS TASK (T-5 does not serve) — it exists so
    the tenant/scope rule is executed and testable where it is written, and so T-14's
    tool reads tables through one function instead of minting its own SQL. Identity is
    server-side and the predicate is the one :func:`.fact_store.served_facts` uses:
    ``tenant_id = ANY(visible_tenants)`` in SQL, never a Python filter (ADR-0047 D-6:
    a Python filter is fail-open on a bug), optionally narrowed by scope.
    """
    clauses: list[str] = []
    params: dict[str, Any] = {
        "tenants": tenant_scope.visible_tenants(conn, tenant_id),
        "status": STATUS_PUBLISHED, "limit": max(1, min(int(limit), 500)),
    }
    if table_key:
        clauses.append(" AND t.table_key = %(key)s")
        params["key"] = str(table_key)
    if scope_ids:
        clauses.append(
            " AND EXISTS (SELECT 1 FROM kb_applicability ap"
            " WHERE ap.subject_kind = 'table' AND ap.subject_id = t.id"
            "   AND ap.scope_id = ANY(%(scopes)s::bigint[]))")
        params["scopes"] = sorted({int(s) for s in scope_ids})
    with conn.cursor() as cur:
        cur.execute(_SERVED_SQL + "".join(clauses)
                    + " ORDER BY t.id, r.row_ord LIMIT %(limit)s", params)
        return [dict(r) for r in cur.fetchall()]


__all__ = [
    "DUPLICATE_RUN_MIN", "Finding", "GRID_SOURCES", "GRID_SOURCE_FILLED",
    "GRID_SOURCE_RAW", "MAX_FINDINGS", "MEASURE_NUMERIC_KINDS", "QUARANTINE_REASONS",
    "REASON_CELL_NOT_IN_SOURCE", "REASON_DUPLICATE_RUN", "REASON_MEASURE_NOT_NUMERIC",
    "REASON_NOISE_TOKEN", "STATUS_ARCHIVED", "STATUS_CANDIDATE", "STATUS_PUBLISHED",
    "STATUS_QUARANTINED", "TABLE_STATUSES", "TableVerdict", "fold", "folded_keys",
    "served_rows", "terminal_status", "upsert_table", "verify_grid"]
