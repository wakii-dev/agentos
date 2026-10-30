"""KB regression set + replay runs — the ONE reader/writer of the ``kb_regression_*`` tables.

Spec kb-learning-loop R-3 (OQ-1 ``kb.admin``, OQ-2 redacted + tenant-only, OQ-3 cap).
Harness component: **Validation** (a deterministic expectation per real question) fed
by **Observability** (the backlog + its diagnosis group). Schema and vocabulary:
``migrations.kb_regression``. The run itself: :mod:`.kb_regression_replay`.

* **Cases** come only from a backlog row the caller can see (the route resolves it under
  the backlog's own tenant + department predicate) and keep a SNAPSHOT of its cause group
  and category. The question is the backlog's redacted text, passed through the turn
  redactor once more (rows written before the R-9b recognisers may still hold PII) —
  a redaction failure refuses the mark (fail-closed). Retire = soft delete.
* **Runs** — one ``nightly`` run per tenant and business day (idempotent job), any number
  of ``manual`` ones. A result row per ``(run, case)``; counters on the run row.
* **Report** — pass rate overall and per cause group, and the delta against the
  previous finished run of the tenant: cases that turned green (a fix landed) and cases
  that turned red (a regression).

Every query is parameterized and tenant-scoped; list reads are department-scoped through
:mod:`.read_scope` on the snapshotted category (same rule as the backlog tab).
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
from datetime import date
from typing import Any

from psycopg import errors as pg_errors
from psycopg.rows import dict_row

from services.runtime.migrations.kb_regression import (
    CASE_STATUSES, EXPECTED_KINDS, RESULT_OUTCOMES, RUN_TRIGGERS,
)

from . import read_scope

logger = logging.getLogger("agentos.runtime.knowledge.kb_regression_store")

LIST_DEFAULT_LIMIT, LIST_MAX_LIMIT = 100, 500
RUNS_DEFAULT_LIMIT, RUNS_MAX_LIMIT = 20, 100
#: Group label for a case whose backlog row had no diagnosis (pre-R-1 rows).
UNDIAGNOSED = "undiagnosed"
#: Statuses after which a run counts as "the previous run" for the delta.
FINISHED_STATUSES = ("completed", "stopped")
_CASE_COLUMNS = (
    "c.id, c.question_redacted, c.expected_kind, c.expected_document_id, "
    "c.source_unanswered_id, c.source_group, c.category_id, c.status, c.created_by, "
    "c.created_at, c.updated_at, c.retired_by, c.retired_at, d.title AS expected_document_title")
_CASE_FROM = ("FROM kb_regression_case c LEFT JOIN kb_document d ON d.id = c.expected_document_id "
              "LEFT JOIN kb_category cat ON cat.id = c.category_id")
_RUN_COLUMNS = ("id, trigger, day, status, case_cap, case_count, passed, failed, errored, "
                "stop_reason, requested_by, created_at, started_at, finished_at")


class CaseNotFound(LookupError):
    """No such case in the caller's tenant / departments."""


class CaseExists(ValueError):
    """The backlog row already backs an active case."""

    def __init__(self, case_id: int | None) -> None:
        super().__init__("an active regression case already exists for this row")
        self.case_id = case_id


class InvalidExpectation(ValueError):
    """Unknown expected kind, or an expected document outside the tenant."""


class RedactionFailed(RuntimeError):
    """The turn redactor could not process the question: the mark is refused (OQ-2)."""


class InvalidCursor(ValueError):
    """A list cursor the server did not mint."""


class RunNotFound(LookupError):
    """No such run in the caller's tenant."""


def _rows(conn: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()] if cur.description else []


def _one(conn: Any, sql: str, params: Any) -> dict[str, Any] | None:
    rows = _rows(conn, sql, params)
    return rows[0] if rows else None


def encode_cursor(last_id: int) -> str:
    raw = json.dumps([int(last_id)], separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> int:
    try:
        (last_id,) = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    except (ValueError, TypeError, binascii.Error) as exc:
        raise InvalidCursor("malformed cursor") from exc
    if not isinstance(last_id, int) or isinstance(last_id, bool) or last_id < 1:
        raise InvalidCursor("cursor payload has the wrong shape")
    return last_id


# ── expectations ─────────────────────────────────────────────────────────────


def _check_expectation(conn: Any, tenant_id: str, kind: str,
                       document_id: int | None) -> None:
    if kind not in EXPECTED_KINDS:
        raise InvalidExpectation(f"expected_kind must be one of {list(EXPECTED_KINDS)}")
    if document_id is None:
        return
    if kind != "answer_from_document":
        raise InvalidExpectation("expected_document_id only applies to answer_from_document")
    if _one(conn, "SELECT 1 AS ok FROM kb_document d JOIN kb_collection col "
                  "ON col.id = d.collection_id WHERE d.id = %s AND col.tenant_id = %s",
            (int(document_id), tenant_id)) is None:
        raise InvalidExpectation("expected_document_id is not a document of this tenant")


def redact_question(tenant_id: str, text: str) -> str:
    """The question as a case may store it: the turn redactor's own door, applied again
    (OQ-2). Raises on any redaction fault — the caller refuses the mark."""
    from services.runtime.ai.chat_turn_redaction import TurnRedaction
    from services.runtime.ai.gateway import capture_spec_policy

    redacted = TurnRedaction(capture_spec_policy(), tenant_id).redact_text(str(text or ""))
    if not redacted.strip():
        raise InvalidExpectation("the backlog row has no question to replay")
    return redacted


# ── cases ────────────────────────────────────────────────────────────────────


def mark_case(conn: Any, tenant_id: str, source: dict[str, Any], *, expected_kind: str,
              expected_document_id: int | None, actor: str) -> dict[str, Any]:
    """Make the backlog row ``source`` (``id, question_redacted, diagnosis_group,
    category_id`` — resolved by the caller under the backlog scope) an active case."""
    _check_expectation(conn, tenant_id, expected_kind, expected_document_id)
    try:
        question = redact_question(tenant_id, source["question_redacted"])
    except InvalidExpectation:
        raise
    except Exception as exc:  # noqa: BLE001 — fail-closed: no case without redaction
        raise RedactionFailed(type(exc).__name__) from exc
    existing = _one(conn, "SELECT id FROM kb_regression_case WHERE tenant_id = %s "
                          "AND source_unanswered_id = %s AND status = 'active'",
                    (tenant_id, int(source["id"])))
    if existing:
        raise CaseExists(int(existing["id"]))
    try:
        with conn.transaction():
            row = _one(conn,
                       "INSERT INTO kb_regression_case (tenant_id, question_redacted, "
                       "expected_kind, expected_document_id, source_unanswered_id, "
                       "source_group, category_id, created_by) "
                       "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                       (tenant_id, question, expected_kind, expected_document_id,
                        int(source["id"]), source.get("diagnosis_group"),
                        source.get("category_id"), actor))
    except pg_errors.UniqueViolation:  # a concurrent mark of the same row
        raise CaseExists(None) from None
    return get_case(conn, tenant_id, int(row["id"]), departments=None)


def get_case(conn: Any, tenant_id: str, case_id: int, *,
             departments: frozenset[str] | None) -> dict[str, Any]:
    row = _one(conn, f"SELECT {_CASE_COLUMNS} {_CASE_FROM} WHERE c.tenant_id = %(t)s "
                     f"AND c.id = %(id)s AND {read_scope.predicate('cat.owner_department_slug')}",
               {"t": tenant_id, "id": int(case_id), "depts": read_scope.bind(departments)})
    if row is None:
        raise CaseNotFound(case_id)
    return row


def list_cases(conn: Any, tenant_id: str, *, status: str | None, limit: int,
               cursor: str | None, departments: frozenset[str] | None) -> dict[str, Any]:
    """One page, newest first (``status=None`` = every status)."""
    if status is not None and status not in CASE_STATUSES:
        raise InvalidExpectation(f"status must be one of {list(CASE_STATUSES)}")
    size = max(1, min(int(limit or LIST_DEFAULT_LIMIT), LIST_MAX_LIMIT))
    rows = _rows(conn,
                 f"SELECT {_CASE_COLUMNS} {_CASE_FROM} WHERE c.tenant_id = %(t)s "
                 "AND (%(status)s::text IS NULL OR c.status = %(status)s::text) "
                 "AND (%(before)s::bigint IS NULL OR c.id < %(before)s::bigint) "
                 f"AND {read_scope.predicate('cat.owner_department_slug')} "
                 "ORDER BY c.id DESC LIMIT %(n)s",
                 {"t": tenant_id, "status": status, "n": size + 1,
                  "before": decode_cursor(cursor) if cursor else None,
                  "depts": read_scope.bind(departments)})
    more = len(rows) > size
    rows = rows[:size]
    return {"cases": rows, "has_more": more,
            "next_cursor": encode_cursor(rows[-1]["id"]) if more else None}


def update_case(conn: Any, tenant_id: str, case_id: int, *, expected_kind: str,
                expected_document_id: int | None,
                departments: frozenset[str] | None) -> dict[str, Any]:
    """Change the expectation of an ACTIVE case (the question itself is never edited)."""
    current = get_case(conn, tenant_id, case_id, departments=departments)
    if current["status"] != "active":
        raise CaseNotFound(case_id)
    _check_expectation(conn, tenant_id, expected_kind, expected_document_id)
    _rows(conn, "UPDATE kb_regression_case SET expected_kind = %s, expected_document_id = %s, "
                "updated_at = NOW() WHERE id = %s AND tenant_id = %s",
          (expected_kind, expected_document_id, int(case_id), tenant_id))
    return get_case(conn, tenant_id, case_id, departments=departments)


def retire_case(conn: Any, tenant_id: str, case_id: int, *, actor: str,
                departments: frozenset[str] | None) -> dict[str, Any]:
    """Soft delete (idempotent: retiring a retired case changes nothing)."""
    get_case(conn, tenant_id, case_id, departments=departments)
    _rows(conn, "UPDATE kb_regression_case SET status = 'retired', retired_by = %s, "
                "retired_at = NOW(), updated_at = NOW() "
                "WHERE id = %s AND tenant_id = %s AND status = 'active'",
          (actor, int(case_id), tenant_id))
    return get_case(conn, tenant_id, case_id, departments=departments)


def cases_to_replay(conn: Any, tenant_id: str, cap: int) -> list[dict[str, Any]]:
    """Up to ``cap`` active cases, least recently replayed first (a set larger than the
    nightly cap rotates instead of starving the newest cases), then oldest first."""
    if cap <= 0:
        return []
    return _rows(conn,
                 "SELECT c.id, c.question_redacted, c.expected_kind, c.expected_document_id, "
                 "c.source_group FROM kb_regression_case c "
                 "LEFT JOIN LATERAL (SELECT max(r.run_id) AS last_run FROM kb_regression_result r "
                 "WHERE r.case_id = c.id) lr ON TRUE "
                 "WHERE c.tenant_id = %s AND c.status = 'active' "
                 "ORDER BY lr.last_run ASC NULLS FIRST, c.id ASC LIMIT %s",
                 (tenant_id, int(cap)))


# ── runs ─────────────────────────────────────────────────────────────────────


def create_run(conn: Any, tenant_id: str, *, trigger: str, day: date | None, cap: int,
               actor: str) -> int | None:
    """A ``queued`` run, or ``None`` when the tenant's nightly run for ``day`` exists."""
    if trigger not in RUN_TRIGGERS:
        raise ValueError(f"unknown run trigger {trigger!r}")
    row = _one(conn,
               "INSERT INTO kb_regression_run (tenant_id, trigger, day, case_cap, requested_by) "
               "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (tenant_id, day) "
               "WHERE trigger = 'nightly' DO NOTHING RETURNING id",
               (tenant_id, trigger, day, int(cap), actor))
    return int(row["id"]) if row else None


def start_run(conn: Any, tenant_id: str, run_id: int, case_count: int) -> bool:
    """``queued`` → ``running``; ``False`` when the run is not queued (already ran)."""
    row = _one(conn, "UPDATE kb_regression_run SET status = 'running', started_at = NOW(), "
                     "case_count = %s WHERE id = %s AND tenant_id = %s AND status = 'queued' "
                     "RETURNING id", (int(case_count), int(run_id), tenant_id))
    return row is not None


def record_result(conn: Any, tenant_id: str, run_id: int, case: dict[str, Any],
                  result: dict[str, Any]) -> None:
    """One ``(run, case)`` row + the run counters (idempotent on the pair)."""
    outcome = result["outcome"]
    if outcome not in RESULT_OUTCOMES:
        raise ValueError(f"unknown result outcome {outcome!r}")
    inserted = _one(conn,
                    "INSERT INTO kb_regression_result (run_id, tenant_id, case_id, expected_kind, "
                    "outcome, passed, verdict, tier, cited_document_ids, reason, "
                    "diagnosis_group, latency_ms) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (run_id, case_id) DO NOTHING RETURNING id",
                    (int(run_id), tenant_id, int(case["id"]), case["expected_kind"], outcome,
                     outcome == "pass", result.get("verdict"), result.get("tier"),
                     [int(d) for d in result.get("cited_document_ids") or []],
                     str(result["reason"]), case.get("source_group"),
                     result.get("latency_ms")))
    if inserted:
        column = {"pass": "passed", "fail": "failed", "error": "errored"}[outcome]
        _rows(conn, f"UPDATE kb_regression_run SET {column} = {column} + 1 "
                    "WHERE id = %s AND tenant_id = %s", (int(run_id), tenant_id))


def finish_run(conn: Any, tenant_id: str, run_id: int, *, status: str,
               stop_reason: str | None = None) -> None:
    _rows(conn, "UPDATE kb_regression_run SET status = %s, stop_reason = %s, "
                "finished_at = NOW() WHERE id = %s AND tenant_id = %s",
          (status, stop_reason, int(run_id), tenant_id))


def get_run(conn: Any, tenant_id: str, run_id: int) -> dict[str, Any]:
    row = _one(conn, f"SELECT {_RUN_COLUMNS} FROM kb_regression_run "
                     "WHERE id = %s AND tenant_id = %s", (int(run_id), tenant_id))
    if row is None:
        raise RunNotFound(run_id)
    return row


def list_runs(conn: Any, tenant_id: str, *, limit: int) -> list[dict[str, Any]]:
    size = max(1, min(int(limit or RUNS_DEFAULT_LIMIT), RUNS_MAX_LIMIT))
    rows = _rows(conn, f"SELECT {_RUN_COLUMNS} FROM kb_regression_run WHERE tenant_id = %s "
                       "ORDER BY id DESC LIMIT %s", (tenant_id, size))
    for row in rows:
        row["pass_rate"] = _rate(row["passed"], row["passed"] + row["failed"] + row["errored"])
    return rows


def _rate(passed: int, total: int) -> float | None:
    return round(passed / total, 4) if total else None


def _previous_run_id(conn: Any, tenant_id: str, run_id: int) -> int | None:
    row = _one(conn, "SELECT id FROM kb_regression_run WHERE tenant_id = %s AND id < %s "
                     "AND status = ANY(%s) ORDER BY id DESC LIMIT 1",
               (tenant_id, int(run_id), list(FINISHED_STATUSES)))
    return int(row["id"]) if row else None


def _results(conn: Any, tenant_id: str, run_id: int,
             departments: frozenset[str] | None) -> list[dict[str, Any]]:
    """The run's results the caller may see: the SAME department predicate as the case
    list (review Pass 1 — a report must not show another department's questions)."""
    return _rows(conn,
                 "SELECT r.case_id, r.expected_kind, r.outcome, r.passed, r.verdict, r.tier, "
                 "r.cited_document_ids, r.reason, r.diagnosis_group, r.latency_ms, "
                 "c.question_redacted, c.expected_document_id FROM kb_regression_result r "
                 "JOIN kb_regression_case c ON c.id = r.case_id "
                 "LEFT JOIN kb_category cat ON cat.id = c.category_id "
                 "WHERE r.run_id = %(run)s AND r.tenant_id = %(t)s "
                 f"AND {read_scope.predicate('cat.owner_department_slug')} "
                 "ORDER BY r.case_id",
                 {"run": int(run_id), "t": tenant_id, "depts": read_scope.bind(departments)})


def _by_group(results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for r in results:
        g = groups.setdefault(r["diagnosis_group"] or UNDIAGNOSED, {"total": 0, "passed": 0})
        g["total"] += 1
        g["passed"] += int(bool(r["passed"]))
    for g in groups.values():
        g["pass_rate"] = _rate(g["passed"], g["total"])
    return dict(sorted(groups.items()))


def run_report(conn: Any, tenant_id: str, run_id: int, *,
               departments: frozenset[str] | None = None) -> dict[str, Any]:
    """The run, its results, pass rate by cause group and the delta vs the previous
    finished run (only cases present in both are compared). ``departments`` scopes the
    results, groups and delta like the case list (``None`` = all)."""
    run = get_run(conn, tenant_id, run_id)
    results = _results(conn, tenant_id, run_id, departments)
    groups = _by_group(results)
    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    report: dict[str, Any] = {"run": run, "results": results, "groups": groups,
                              "pass_rate": _rate(passed, total), "previous_run_id": None,
                              "delta": None}
    prev_id = _previous_run_id(conn, tenant_id, run_id)
    if prev_id is None:
        return report
    prev = {r["case_id"]: r for r in _results(conn, tenant_id, prev_id, departments)}
    prev_groups = _by_group(list(prev.values()))
    common = [r for r in results if r["case_id"] in prev]
    fixed = [r["case_id"] for r in common if r["passed"] and not prev[r["case_id"]]["passed"]]
    broke = [r["case_id"] for r in common if not r["passed"] and prev[r["case_id"]]["passed"]]
    prev_rate = _rate(sum(1 for r in prev.values() if r["passed"]), len(prev))
    report["previous_run_id"] = prev_id
    report["delta"] = {
        "pass_rate": (None if report["pass_rate"] is None or prev_rate is None
                      else round(report["pass_rate"] - prev_rate, 4)),
        "previous_pass_rate": prev_rate,
        "turned_green": fixed, "turned_red": broke, "compared_cases": len(common),
        "groups": {
            code: {"pass_rate": None if g["pass_rate"] is None or code not in prev_groups
                   or prev_groups[code]["pass_rate"] is None
                   else round(g["pass_rate"] - prev_groups[code]["pass_rate"], 4),
                   "previous_pass_rate": prev_groups.get(code, {}).get("pass_rate")}
            for code, g in groups.items()},
    }
    return report


__all__ = [
    "CaseExists", "CaseNotFound", "InvalidCursor", "InvalidExpectation", "RedactionFailed",
    "RunNotFound",
    "UNDIAGNOSED", "cases_to_replay", "create_run", "finish_run", "get_case", "get_run",
    "list_cases", "list_runs", "mark_case", "record_result", "redact_question",
    "retire_case", "run_report", "start_run", "update_case",
]
