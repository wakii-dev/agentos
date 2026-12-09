"""The ``run_result`` chat card of a finished run — ONE builder for every chat door.

Spec ``docs/specs/chat-run-result-tables.html`` §4 (T-2). Harness components:
**Orchestration** (the run-end hook / relay of each door → one card builder),
**Validation** (the card goes through ``run_summary.run_result_card`` → ``validate_card``;
the chat caps the hand validator cannot express — cell length, total bytes — are
enforced HERE) and **Observability** (``agentos_chat_run_results_total{door,outcome}``).

Doors (``door`` label): ``kb_chat`` (``ai/kb_run_message.message_for`` — relay + run-end
hook), ``teach_chat`` (``run_summary._push_chat_card``), ``cowork_chat``
(``services/api/_chat_dispatch.sheet_run_stream``).

Where the numbers come from — the SAME data the run page shows (R-2):

* tables = ``run_result_tables.result_tables(list_steps(run), PINNED definition)``, the
  function ``GET /runs/{id}/summary`` serves (``load_results``), capped to
  :data:`CHAT_RESULT_MAX_ROWS` rows; nothing is recomputed or reworded, no model call;
* numbers = the stored ``run_summaries`` row when it exists, else the "bare" card: the
  same ``compute_numbers`` + the run's artifacts (the summary hook runs IN PARALLEL with
  the chat hook, ``worker.py`` — this builder never waits for, nor writes, that row);
* the definition is always the run's PINNED one (``definition_for_activity``, AD-6).

Chat caps (:func:`chat_results`, constants owned by ``ai/chat_card_run_result``, AD-10):
a table with more than :data:`CHAT_RESULT_MAX_COLUMNS` columns or a cell over
:data:`CHAT_CELL_MAX_CHARS` characters, or the tables that push the whole ``results``
over :data:`CHAT_RESULTS_MAX_BYTES` (UTF-8 JSON, dropped from the LAST table backwards),
is sent as status :data:`TOO_LARGE` with no columns / rows and its ``row_count`` kept —
the client says "see the run page". A cell is NEVER cut (AD-2).

A definition that declares no ``result_steps`` gets a card WITHOUT the ``results`` key
(R-8). Generic on purpose (rules P1.2): no column, domain or use-case name here.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Mapping

from prometheus_client import Counter

from . import run_summary
from .ai.chat_card_run_result import (
    CHAT_CELL_MAX_CHARS, CHAT_RESULT_MAX_COLUMNS, CHAT_RESULT_MAX_ROWS,
    CHAT_RESULT_MAX_TABLES, CHAT_RESULTS_MAX_BYTES, TOO_LARGE,
)
from .ai.chat_card_schema import TERMINAL_RUN_PHASES
from .run_result_tables import declared_result_entries, declared_result_steps, result_tables

logger = logging.getLogger("agentos.runtime.run_result_chat")

#: The chat doors (``door`` label of the counter; closed vocabulary).
DOORS: tuple[str, ...] = ("kb_chat", "teach_chat", "cowork_chat")
#: ``outcome`` label: tables attached · nothing to attach (no ``result_steps`` / an ENDED
#: run with no result status — a run still going, e.g. a kb-chat relay whose window closed
#: first, is not counted) · ≥ 1 table sent as :data:`TOO_LARGE` · the tables could not be
#: built.
OUTCOMES: tuple[str, ...] = ("attached", "none", "too_large", "error")

CHAT_RUN_RESULTS = Counter(
    "agentos_chat_run_results_total",
    "Result tables built for a chat run_result card, by chat door and outcome",
    ["door", "outcome"],
)

#: Keys of a table that only make sense with its rows (dropped on a too-large table so a
#: client never draws a "Kết luận" block over zero rows).
_ROW_BOUND_KEYS = ("value_labels", "headline_column", "key_columns")


def _count(door: str, outcome: str) -> None:
    try:
        CHAT_RUN_RESULTS.labels(door=door, outcome=outcome).inc()
    except Exception:  # noqa: BLE001 - a metric never breaks the card
        logger.debug("chat run results metric failed", exc_info=True)


def _json_bytes(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))


def _cell_too_long(cell: Any) -> bool:
    if isinstance(cell, str):
        return len(cell) > CHAT_CELL_MAX_CHARS
    if isinstance(cell, (list, dict)):
        return len(json.dumps(cell, ensure_ascii=False, default=str)) > CHAT_CELL_MAX_CHARS
    return False


def _too_large(table: dict[str, Any]) -> dict[str, Any]:
    """The table as :data:`TOO_LARGE`: no columns / rows, ``row_count`` kept."""
    out = {k: v for k, v in table.items() if k not in _ROW_BOUND_KEYS}
    out.update(status=TOO_LARGE, columns=[], rows=[],
               truncated=int(table.get("row_count") or 0) > 0)
    for aligned in ("column_labels", "column_sources"):
        if aligned in out:
            out[aligned] = []  # stays aligned with ``columns``
    return out


def _fits(table: dict[str, Any]) -> bool:
    if len(table.get("columns") or []) > CHAT_RESULT_MAX_COLUMNS:
        return False
    rows = table.get("rows") or []
    return len(rows) <= CHAT_RESULT_MAX_ROWS and not any(
        _cell_too_long(cell) for row in rows for cell in row)


#: A machine name (snake_case) in a title: «bảng ams_required_fields».
_MACHINE_NAME = re.compile(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b")
_PAREN = re.compile(r"\s*[(（][^()（）]*[)）]?")
_DASH_TAIL = re.compile(r"\s+[—–]\s+.*$")
GENERIC_TABLE_TITLE = "Kết quả"


#: A step position the team's process sheet uses: «(Bước 4.1 + 4.3 + 4.6)», «(Bước 5 / Bước 8)»,
#: «(Bước 2.1)» anywhere in the title, and a leading «Bước 4.1: ». Not a word for the person.
_STEP_PAREN = re.compile(r"\s*[(（][^()（）]*\bBước\s*\d[^()（）]*[)）]", re.IGNORECASE)
_STEP_LEAD = re.compile(r"^\s*Bước\s*\d[0-9.\s+/→-]*[:.]\s*", re.IGNORECASE)
#: «của Bước 4» / «Bước 5» inside a sentence.
_STEP_BARE = re.compile(r"\s+(?:của\s+)?Bước\s*\d+(?:\.\d+)*", re.IGNORECASE)
#: A bare «(3.1)» / «(4.4)» left behind: a rule number of the sheet.
_NUM_PAREN = re.compile(r"\s*\(\s*\d+(?:\.\d+)*\s*\)")


def _chat_title(title: str) -> str:
    """A table's title for the chat: the step's own title may explain itself with a machine
    name («… (bảng ams_required_fields — một nguồn …)») or point at the team's process sheet
    («(Bước 4.1 + 4.3 + 4.6)», «Bước 4.1: …», #2960). Cut those and keep the Vietnamese in
    front; nothing left ⇒ :data:`GENERIC_TABLE_TITLE`. A title with neither is returned as it
    is (the run page keeps every title)."""
    cut = _STEP_PAREN.sub("", title)
    cut = _STEP_BARE.sub("", _NUM_PAREN.sub("", _STEP_LEAD.sub("", cut))).strip()
    cut = cut.rstrip(" :;,-—–") if cut != title.strip() else cut
    if not _MACHINE_NAME.search(cut):
        return cut or (GENERIC_TABLE_TITLE if title.strip() else title)
    for clause in (_PAREN, _DASH_TAIL):
        for match in list(clause.finditer(cut))[::-1]:
            if _MACHINE_NAME.search(match.group(0)):
                cut = (cut[:match.start()] + cut[match.end():]).strip()
    cut = cut.rstrip(" :;,-—–")
    return cut if cut and not _MACHINE_NAME.search(cut) else GENERIC_TABLE_TITLE


def _declared_view(table: dict[str, Any], declared: list[str] | None) -> dict[str, Any]:
    """The table as chat shows it: when the workflow DECLARES the columns of its result
    (``result_steps[].columns``) only those — the stored columns it did not declare are
    machine columns (``_ticket_row``, raw inputs), not words for the person; the run page
    keeps every column. Rows, labels and sources are cut together, so they stay aligned.
    A table that declares no columns is left as it is."""
    out = dict(table)
    out["title"] = _chat_title(str(table.get("title") or ""))
    columns = list(table.get("columns") or [])
    if not declared or not columns:
        return out
    keep = [i for i, name in enumerate(columns) if name in declared]
    if len(keep) == len(columns):
        return out
    out["columns"] = [columns[i] for i in keep]
    out["rows"] = [[row[i] for i in keep if i < len(row)] for row in table.get("rows") or []]
    for aligned in ("column_labels", "column_sources"):
        if isinstance(table.get(aligned), list):
            out[aligned] = [table[aligned][i] for i in keep if i < len(table[aligned])]
    return out


def _unique_titles(tables: list[dict[str, Any]]) -> None:
    """Two tables of one card never share a title: the later ones read «<title> (2)»."""
    seen: dict[str, int] = {}
    for table in tables:
        title = str(table.get("title") or "")
        seen[title] = seen.get(title, 0) + 1
        if seen[title] > 1:
            table["title"] = f"{title} ({seen[title]})"


def chat_results(tables: list[dict[str, Any]],
                 declared: dict[str, list[str]] | None = None) -> list[dict[str, Any]]:
    """Project ``result_tables(..., max_rows=CHAT_RESULT_MAX_ROWS)`` onto the chat caps
    (module docstring). Pure; the input is not mutated; cell values are never changed.
    ``declared`` = ``step_id → the columns result_steps declares`` (:func:`_declared_view`)."""
    if len(tables) > CHAT_RESULT_MAX_TABLES:
        logger.warning("run result: %d tables, chat shows the first %d",
                       len(tables), CHAT_RESULT_MAX_TABLES)
    shown = [_declared_view(t, (declared or {}).get(str(t.get("step_id") or ""))
                            ) for t in tables[:CHAT_RESULT_MAX_TABLES]]
    _unique_titles(shown)
    out: list[dict[str, Any]] = []
    for table in shown:
        if _fits(table):
            out.append(dict(table))
        else:
            logger.info("result step %r: too large for chat (columns/cell cap)",
                        table.get("step_id"))
            out.append(_too_large(table))
    for index in range(len(out) - 1, -1, -1):  # from the last table backwards
        if _json_bytes(out) <= CHAT_RESULTS_MAX_BYTES:
            break
        if out[index].get("status") != TOO_LARGE:
            logger.info("result step %r: too large for chat (%d bytes in all)",
                        out[index].get("step_id"), _json_bytes(out))
            out[index] = _too_large(out[index])
    return out


def _bare_summary(run_id: str, *, store: Any, steps: list, definition: dict | None
                  ) -> dict[str, Any]:
    """The summary of a run whose ``run_summaries`` row is not written yet: the same
    deterministic numbers ``run_summary.finalize`` stores, the run's own artifacts."""
    artifacts = [{"artifact_id": int(a["id"]), "name": str(a.get("name") or "")}
                 for a in store.list_artifacts(run_id) if a.get("path") and a.get("id")]
    return {"run_id": run_id, "numbers": run_summary.compute_numbers(steps, definition),
            "narrative": None, "narrative_status": "none", "artifacts": artifacts}


def result_card_for(run: Mapping[str, Any], *, store: Any, door: str,
                    summary: dict | None = None, definition: dict | None = None,
                    steps: list | None = None) -> dict[str, Any] | None:
    """The validated ``run_result`` card of ``run`` for ``door``, or ``None`` when the
    run did not end with a result (status ∉ ``run_summary.SUMMARY_STATUSES``).

    ``definition`` — ONLY the run's pinned definition (``None`` ⇒ loaded here with
    ``definition_for_activity``; a caller holding the LIVE one must not pass it).
    ``summary`` — the stored summary when the caller has it (``None`` ⇒
    ``run_summary.load``; no row yet ⇒ the bare card). ``steps`` — ``list_steps(run)``
    when the caller has them. Tables that cannot be built never cost the card: it goes
    without ``results`` (counted ``error``); the card itself fails as before (raises)."""
    if door not in DOORS:
        raise ValueError(f"unknown chat door {door!r}")
    run_id = str(run.get("run_id") or (summary or {}).get("run_id") or "")
    status = str(run.get("status") or "")
    if status not in run_summary.SUMMARY_STATUSES:
        if status in TERMINAL_RUN_PHASES:  # a relay of an unfinished run is not a "none"
            _count(door, "none")
        return None
    if steps is None:
        steps = store.list_steps(run_id)
    results: list[dict[str, Any]] | None = None
    outcome = "none"
    try:
        if definition is None:
            from .workflow_versions.runtime_load import definition_for_activity

            definition, _source = definition_for_activity(
                store, str(run.get("workflow_id") or ""), run_id=run_id)
        if declared_result_steps(definition):
            declared = {e.step_id: e.columns for e in declared_result_entries(definition)
                        if e.columns}
            results = chat_results(result_tables(list(steps), definition,
                                                 max_rows=CHAT_RESULT_MAX_ROWS), declared)
            outcome = "too_large" if any(t.get("status") == TOO_LARGE
                                         for t in results) else "attached"
    except Exception:  # noqa: BLE001 - degrade: the card goes, without tables (logged)
        logger.warning("run result tables for chat failed (run=%s door=%s)", run_id, door,
                       exc_info=True)
        results, outcome = None, "error"
    if summary is None:
        summary = run_summary.load(run_id, store=store)
    if summary is None:
        summary = _bare_summary(run_id, store=store, steps=list(steps),
                                definition=definition if isinstance(definition, dict)
                                else None)
    card = run_summary.run_result_card(summary, results=results)
    _count(door, outcome)
    return card


__all__ = ["CHAT_RUN_RESULTS", "DOORS", "OUTCOMES", "chat_results", "result_card_for"]
