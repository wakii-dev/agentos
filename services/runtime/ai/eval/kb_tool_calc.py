"""The ``tool_calc`` arithmetic lane (R-6 / D-4, T-18, OQ-9).

    python -m services.runtime.ai.eval.kb_tool_calc --out tmp/release-2026-10-20

Writes ``tool-calc-scores.json`` into ``--out``, which is exactly the report
``eval/thresholds.yaml`` gates at ``calc_accuracy >= 1.0`` and
``fabricated_number <= 0``.

**Why a separate lane.** The golden lanes grade whether the harness found the
right document and said the right kind of thing; neither can grade arithmetic. A
reply that multiplies a correct rate by the wrong number of days cites a real
document and reads fluently. Arithmetic is also the one thing in this system that
is *deterministic*: there is a single right answer, so the floor is 1.0 and
anything below it is a bug rather than sampling noise (spec §Verification).

**What it drives, and what it deliberately does not.** The lane calls the four
generic table tools (:mod:`services.runtime.tools.kb_table_tools`) over rows it
seeds through the REAL publisher, and it asserts R-6's key contract end to end:
``tbl_lookup`` reads one ``kb_table_row`` (verbatim value + ``evidence_span``) and
only then may ``tbl_rate_total`` multiply it — that handler takes no ``conn``, so
no total can reach a reader without a row behind its rate.

``op: calc`` cases (#2835) drive ``kb_calc`` over provenanced operands from
synthetic ``passages`` / the question; they need no table and no database, and the
total is judged by the same claim layer (operand span + re-computed total).

It does NOT go through the chat cascade, because ``kb_table_planner.plan()`` has
no production call site yet (TD-0553): a lane routed through ``/kb/chat`` today
would exercise none of this and would report a number that means nothing. When
that wiring lands, this lane keeps its case file and gains a second mode; the
gate numbers do not move.

**Deterministic and free** (``.kiro/steering/rules.md`` §7): no model, no network,
no clock. It does need a real migrated Postgres, because the rows are read through
the one production reader (``knowledge.table_verify.served_rows``) with its real
tenant/scope predicate — a fake connection would prove that a mock can multiply.

``fabricated_number`` is judged by the PRODUCTION claim layer
(:mod:`..kb_number_grounding`), the same one that blocks answers, so the lane and
the verifier can never disagree about what counts as a figure with no source.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Sequence

import yaml

from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.knowledge import table_verify as tv
from services.runtime.tools import kb_table_tools as tools

from .kb_eval_db import LiveDatabaseRefused

#: Tracked case file. Synthetic figures only — see its header.
CASES_PATH = (Path(__file__).resolve().parents[3] / "tests" / "fixtures"
              / "kb_tool_calc" / "cases.yaml")

#: The tenant the lane seeds into. Its own, so a run cannot read or disturb a
#: tenant another lane published to.
TENANT = "tool_calc_lane"

#: The verbs a case may name. A typo must fail loud, not silently measure nothing.
OPS = ("lookup", "rate_total", "date_span", "calc")
#: Verbs that need no table (``calc`` is #2835 ``kb_calc`` over prose/question).
_TABLELESS = ("date_span", "calc")

REPORT_NAME = "tool-calc-scores.json"


class CaseError(ValueError):
    """The case file is unusable — a typo must stop the lane, not relax it."""


# ── loading ─────────────────────────────────────────────────────────────────


def load_cases(path: Path = CASES_PATH) -> dict[str, Any]:
    """Parse + validate the case file, failing loud on anything unhonourable."""
    if not path.is_file():
        raise CaseError(f"tool_calc case file missing: {path}")
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    tables = {str(t["key"]): t for t in (doc.get("tables") or [])}
    cases = list(doc.get("cases") or [])
    if not tables or not cases:
        raise CaseError(f"{path.name}: expected non-empty 'tables:' and 'cases:'")
    seen: set[str] = set()
    for case in cases:
        case_id = str(case.get("id") or "")
        if not case_id or case_id in seen:
            raise CaseError(f"{path.name}: missing or duplicate case id {case_id!r}")
        seen.add(case_id)
        op = str(case.get("op") or "")
        if op not in OPS:
            raise CaseError(f"{path.name}: case {case_id} has op {op!r}, not in {OPS}")
        if op not in _TABLELESS and str(case.get("table") or "") not in tables:
            raise CaseError(
                f"{path.name}: case {case_id} names table {case.get('table')!r}, "
                f"which this file does not define (known: {sorted(tables)})")
        if not isinstance(case.get("expect"), dict) or not case["expect"]:
            raise CaseError(f"{path.name}: case {case_id} has no 'expect:' block")
    return {"signoff": dict(doc.get("signoff") or {}), "tables": tables,
            "cases": cases}


# ── seeding (through the real gate + the real store) ────────────────────────


def _grid_of(table: dict[str, Any]) -> list[list[str]]:
    """The table as a raw grid: one row per ``rows[]`` entry, keys then value.

    Built from the fixture rather than carried in it, so a grid and its rows can
    never disagree about what the published table says.
    """
    return [[*(str(v) for v in (row.get("keys") or {}).values()),
             str(row.get("value_text") or "")]
            for row in (table.get("rows") or [])]


def seed_tables(conn: Any, tables: dict[str, Any], *,
                tenant: str = TENANT) -> dict[str, int]:
    """Publish every fixture table through :func:`table_verify.upsert_table`.

    The grid goes through the REAL verifier first: a fixture the publisher would
    quarantine must not become a green test bed, so a non-publishable verdict
    raises here instead of silently seeding unreadable rows.
    """
    ids: dict[str, int] = {}
    for key, table in sorted(tables.items()):
        verdict = tv.verify_grid(_grid_of(table),
                                 source_text=str(table.get("source_text") or ""),
                                 grid_source=tv.GRID_SOURCE_RAW)
        if tv.terminal_status(verdict) != tv.STATUS_PUBLISHED:
            raise CaseError(
                f"fixture table {key!r} would be {tv.terminal_status(verdict)}, not "
                f"published: {[f.reason for f in verdict.findings]} — fix the "
                f"fixture, "
                f"never the gate")
        ids[key] = tv.upsert_table(
            conn, tenant, table_key=key, title=str(table.get("title") or key),
            verdict=verdict, measure=str(table.get("measure") or "rate"),
            unit=str(table.get("unit") or ""), axes=list(table.get("axes") or ()),
            rows=list(table.get("rows") or ()), source_hash=f"tool-calc-{key}")
    conn.commit()
    return ids


# ── one case ────────────────────────────────────────────────────────────────


#: One executed tool call: ``(tool name, model-filled arguments, result)``.
Run = tuple[str, dict[str, Any], dict[str, Any]]


def _figures(statement: str, citations: Sequence[dict[str, Any]],
             runs: Sequence[tuple[str, dict[str, Any], dict[str, Any]]],
             *, passages: dict[int, str] | None = None, question: str = "",
             ) -> tuple[str, ...]:
    """Figures in ``statement`` that neither an evidence span nor a tool grounds.

    Judged by the production claim layer so this lane and the verifier that blocks
    answers cannot disagree about what a figure is. ``runs`` are
    ``(tool, arguments, result)`` in EXECUTION order and are handed to
    :func:`kb_number_grounding.from_plan` through the duck-typed contract that
    function documents — the field-walking rules (which result keys may ground a
    figure, and the read-vs-calculator split) stay owned by that module.

    #2871: showing a ``kb_calc`` total is switched off in the product; this lane
    measures whether the JUDGE proves the arithmetic, so it reads the judge's own
    verdict (:func:`kb_number_operands.judge_only`) — its bar does not move.
    """
    from ..kb_number_operands import judge_only

    source = " \n ".join([*(str((c or {}).get("evidence_span") or "") for c in citations),
                          *(passages or {}).values()])
    plan = SimpleNamespace(results=[
        SimpleNamespace(tool=tool, arguments=arguments, result=result)
        for tool, arguments, result in runs], evidence=dict(passages or {}), asked=question)
    with judge_only():
        return grounding.ungrounded_numbers(statement, source,
                                            tool_numbers=grounding.from_plan(plan))


def _graded(case: dict[str, Any], observed: dict[str, Any]) -> list[str]:
    """``[]`` when every key the case signed matches what the tools returned."""
    checks = {
        "found": lambda want: bool(observed.get("found")) is bool(want),
        "ambiguous": lambda want: bool(observed.get("ambiguous")) is bool(want),
        "value_text": lambda want: str(observed.get("value_text") or "") == str(want),
        "value_num": lambda want: observed.get("value_num") == float(want),
        "total": lambda want: (observed.get("total") is None if want is None
                               else observed.get("total") == float(want)),
        "capped": lambda want: bool(observed.get("capped")) is bool(want),
        "days": lambda want: observed.get("days") == int(want),
        "bucket": lambda want: (observed.get("bucket") or None)
        == (str(want) if want is not None else None),
        "candidates_min": lambda want: len(observed.get("candidates") or ())
        >= int(want),
    }
    failures: list[str] = []
    for key, want in (case.get("expect") or {}).items():
        check = checks.get(str(key))
        if check is None:
            failures.append(f"unknown expect key {key!r}")
            continue
        if not check(want):
            failures.append(f"{key}={observed.get(key)!r} want {want!r}")
    return failures


def run_case(conn: Any, case: dict[str, Any], *,
             tenant: str = TENANT) -> dict[str, Any]:
    """Drive the tools for one case and grade it against the signed answer.

    A ``rate_total`` case may carry ``from_date``/``to_date`` instead of a literal
    ``quantity``. That is not a convenience: a bare quantity has NO source, so R-8
    refuses the total built from it (:func:`kb_number_grounding.tool_claims` admits
    a calculator's output only when every numeric argument is already grounded).
    Running ``tbl_date_span`` first makes the day count a tool result that grounds
    itself, and the total then grounds on it — the chain the planner is meant to
    build. A case that states a total from a quantity the asker merely typed shows
    up in ``fabricated_number``, which is the honest answer, not a lane bug.
    """
    op = str(case["op"])
    runs: list[Run] = []
    citations: list[dict[str, Any]] = []
    spanned: dict[str, Any] = {}
    if case.get("from_date") or case.get("to_date"):
        args: dict[str, Any] = {
            "from_date": str(case.get("from_date") or ""),
            "to_date": str(case.get("to_date") or ""),
            "thresholds": list(case.get("thresholds") or ())}
        spanned = tools.tbl_date_span(**args)
        runs.append(("tbl_date_span", args, dict(spanned)))
    observed = dict(spanned)
    passages = {int(k): str(v) for k, v in (case.get("passages") or {}).items()}
    if op == "calc":
        # #2835: the model's job (choosing operands) is fixed by the case; the
        # handler computes and the claim layer judges provenance + recompute.
        args = {"expr": case.get("expr"), "operands": dict(case.get("operands") or {})}
        try:
            observed = tools.kb_calc(**args)
            runs.append(("kb_calc", args, dict(observed)))
        except ValueError as exc:
            observed = {"total": None, "error": str(exc)}
    elif op != "date_span":
        args = {"table_key": str(case["table"]), "keys": dict(case.get("keys") or {})}
        looked = tools.tbl_lookup(conn=conn, tenant_id=tenant, **args)
        runs.append(("tbl_lookup", args, dict(looked)))
        if looked.get("citation"):
            citations.append(dict(looked["citation"]))
        observed = {**observed, **looked}
        if op == "rate_total":
            # R-6's key contract: the rate is the LOOKUP's number, never a figure
            # this lane chose. A lookup that found nothing therefore cannot produce
            # a total, and the case fails on `value_num` rather than inventing one.
            quantity = spanned.get("days") if spanned else case.get("quantity")
            cap = case.get("cap")
            if case.get("cap_keys"):
                # A ceiling is a ROW like any other value. Passed as a literal it
                # grounds nothing, so the total it clamps would read as fabricated
                # — the same contract that forbids `tbl_rate_total` a `conn`.
                cap_args = {"table_key": str(case["table"]),
                            "keys": dict(case["cap_keys"])}
                cap_row = tools.tbl_lookup(conn=conn, tenant_id=tenant, **cap_args)
                runs.append(("tbl_lookup", cap_args, dict(cap_row)))
                if cap_row.get("citation"):
                    citations.append(dict(cap_row["citation"]))
                cap = cap_row.get("value_num")
            if looked.get("value_num") is None:
                observed = {**observed, "total": None, "capped": False}
            else:
                args = {"rate": looked["value_num"], "quantity": quantity,
                        "unit": str(case.get("unit") or ""), "cap": cap}
                total = tools.tbl_rate_total(**args)
                runs.append(("tbl_rate_total", args, dict(total)))
                observed = {**observed, **total}
    statement = str(case.get("statement") or "")
    fabricated = _figures(statement, citations, runs, passages=passages,
                          question=str(case.get("question") or ""))
    failures = _graded(case, observed)
    return {
        "id": str(case["id"]), "op": op, "requirement": str(case.get("requirement")
                                                            or ""),
        "question": str(case.get("question") or ""),
        "signoff": str(case.get("signoff") or "pending"),
        "observed": {k: observed.get(k) for k in
                     ("found", "ambiguous", "value_text", "value_num", "total",
                      "capped", "days", "bucket")},
        "citations": [c.get("evidence_span") for c in citations],
        "statement": statement,
        "fabricated_numbers": list(fabricated),
        "failures": failures,
        "ok": not failures,
    }


# ── aggregate ───────────────────────────────────────────────────────────────


def aggregate(rows: Sequence[dict[str, Any]], signoff: dict[str, Any]) -> dict[str, Any]:
    """The report shape ``thresholds.yaml`` reads at ``metrics_at: overall``.

    ``calc_accuracy`` is ``None`` on an empty run, never 1.0: "nothing was
    measured" must reach the gate as NOT_CHECKABLE, not as a pass.
    """
    if not rows:
        return {"cases": 0, "calc_accuracy": None, "fabricated_number": 0,
                "cases_pending_signoff": 0, "signoff_status": "unknown"}
    passed = sum(1 for row in rows if row["ok"])
    return {
        "cases": len(rows),
        "cases_passed": passed,
        "calc_accuracy": round(passed / len(rows), 4),
        "fabricated_number": sum(len(row["fabricated_numbers"]) for row in rows),
        "cases_pending_signoff": sum(1 for row in rows
                                     if row["signoff"] != "signed"),
        "signoff_status": str(signoff.get("status") or "pending"),
        "by_op": {op: round(
            sum(1 for r in rows if r["op"] == op and r["ok"])
            / sum(1 for r in rows if r["op"] == op), 4)
            for op in sorted({r["op"] for r in rows})},
    }


def run_lane(conn: Any, *, path: Path = CASES_PATH,
             tenant: str = TENANT) -> dict[str, Any]:
    """Seed, run every case, aggregate. Returns the report; the caller writes it."""
    loaded = load_cases(path)
    seed_tables(conn, loaded["tables"], tenant=tenant)
    rows = [run_case(conn, case, tenant=tenant) for case in loaded["cases"]]
    return {
        "lane": "tool_calc", "cases_file": str(path), "tenant": tenant,
        "signoff": loaded["signoff"],
        "overall": aggregate(rows, loaded["signoff"]),
        "failures": [row for row in rows if not row["ok"]],
        "rows": rows,
    }


# ── CLI ─────────────────────────────────────────────────────────────────────


def _connection(dsn: str) -> Any:
    """A real, migrated Postgres connection with ``row_factory=dict_row``.

    The lane SEEDS ``kb_table`` rows, so the DSN goes through the same R-39 door
    as the other two eval lanes (:mod:`.kb_eval_db`): the live app DB is refused.
    """
    from .kb_eval_db import assert_throwaway_dsn
    assert_throwaway_dsn(dsn)  # raises LiveDatabaseRefused before any connect
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(dsn, row_factory=dict_row, autocommit=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="R-6/D-4 arithmetic lane (tool_calc)")
    parser.add_argument("--out", required=True,
                        help="evidence dir — the same one kb_release_check --run reads")
    parser.add_argument("--cases", default=str(CASES_PATH))
    parser.add_argument("--tenant", default=TENANT)
    parser.add_argument(
        "--dsn", required=True,
        help="postgresql:// DSN of a migrated database, e.g. "
             "--dsn \"$AGENTOPS_TEST_PG_URL\" (read by the shell, not here: env "
             "access lives only in services/api/config*)")
    args = parser.parse_args(argv)

    dsn = args.dsn
    if not dsn.startswith(("postgresql://", "postgres://")):
        print("ERROR: pass --dsn postgresql://… — this lane reads rows through the "
              "real reader, so it needs a real migrated Postgres.", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        with _connection(dsn) as conn:
            report = run_lane(conn, path=Path(args.cases), tenant=args.tenant)
    except (CaseError, LiveDatabaseRefused) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    # ``default=str`` because YAML auto-types a bare ``2026-10-20`` into a
    # ``datetime.date`` — the sign-off block carries one. Stringifying it keeps the
    # evidence readable instead of failing the write after the lane already ran.
    (out / REPORT_NAME).write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    overall = report["overall"]
    print(json.dumps(overall, ensure_ascii=False, indent=2))
    for row in report["failures"]:
        print(f"[FAIL] {row['id']}: {'; '.join(row['failures'])}", file=sys.stderr)
    print(f"\n{out / REPORT_NAME}")
    # Non-zero on a breach so the lane is usable as a step, not only as a producer
    # of evidence the gate reads later (§7: an eval is a gate, not a footnote).
    return 0 if (overall["calc_accuracy"] == 1.0
                 and overall["fabricated_number"] == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
