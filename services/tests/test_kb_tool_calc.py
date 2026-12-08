"""kb-v2-port T-18 — the ``tool_calc`` arithmetic lane (R-6 / D-4) on real Postgres.

The release gate holds this lane at ``calc_accuracy >= 1.0`` and
``fabricated_number <= 0`` (``thresholds.yaml`` → ``tool_calc``). The lane is
deterministic and free, so it runs here on the per-test PG clone exactly as the
CLI runs it: the tracked case file, seeded through the real grid gate + store and
read back through the real reader. A wrong answer key or a figure with no source
must turn it red.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

from services.runtime.ai.eval import kb_eval_db
from services.runtime.ai.eval import kb_tool_calc as calc


def test_the_tracked_cases_score_one_with_no_fabricated_figure(pg_conn):
    """The spec lane bar: 30/30 (25 table + 5 kb_calc, #2835) and 0 fabricated."""
    report = calc.run_lane(pg_conn)
    overall = report["overall"]
    assert report["failures"] == [], report["failures"]
    assert overall["cases"] == 30
    assert overall["calc_accuracy"] == 1.0
    assert overall["fabricated_number"] == 0


def test_a_wrong_answer_key_is_a_failure_not_noise(pg_conn, tmp_path: Path):
    """RED when grading is a no-op: change ONE expected total and the lane drops
    under 1.0 and names the case."""
    doc = yaml.safe_load(calc.CASES_PATH.read_text(encoding="utf-8"))
    case = next(c for c in doc["cases"] if c["op"] == "rate_total")
    case["expect"]["total"] = float(case["expect"]["total"]) + 1000
    bad = tmp_path / "cases.yaml"
    bad.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    report = calc.run_lane(pg_conn, path=bad)
    assert report["overall"]["calc_accuracy"] < 1.0
    assert [row["id"] for row in report["failures"]] == [case["id"]]


def test_a_figure_with_no_source_counts_as_fabricated(pg_conn, tmp_path: Path):
    """D-4 "không bịa số": a statement carrying a number no row or tool produced."""
    doc = yaml.safe_load(calc.CASES_PATH.read_text(encoding="utf-8"))
    case = next(c for c in doc["cases"] if c.get("statement"))
    case["statement"] = f"{case['statement']} Thêm 987.654 đồng."
    bad = tmp_path / "cases.yaml"
    bad.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    report = calc.run_lane(pg_conn, path=bad)
    assert report["overall"]["fabricated_number"] >= 1


@pytest.mark.parametrize("mutate, message", [
    (lambda d: d["cases"][0].update(op="multiply"), "not in"),
    (lambda d: d["cases"][1].update(id=d["cases"][0]["id"]), "duplicate"),
    (lambda d: d["cases"][0].update(table="nope"), "does not define"),
])
def test_a_malformed_case_file_fails_loud(tmp_path: Path, mutate, message):
    doc = yaml.safe_load(calc.CASES_PATH.read_text(encoding="utf-8"))
    mutate(doc)
    bad = tmp_path / "cases.yaml"
    bad.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    with pytest.raises(calc.CaseError, match=message):
        calc.load_cases(bad)


def test_the_cli_refuses_the_live_app_database(tmp_path: Path, monkeypatch):
    """R-39: the lane seeds rows, so the live DB is refused before any connect
    (exit 2, no evidence written). RED when ``_connection`` skips the guard."""
    live = "postgresql://u:p@db.internal:5432/agentos"
    monkeypatch.setattr("services.api.config.get_db_url", lambda *_a, **_k: live)
    code = calc.main(["--out", str(tmp_path), "--dsn", live])
    assert code == 2
    assert not (tmp_path / calc.REPORT_NAME).exists()
    with pytest.raises(kb_eval_db.LiveDatabaseRefused):
        calc._connection(live)


def test_the_cli_writes_the_report_the_gate_reads(pg_store, tmp_path: Path):
    """Boundary: the file name + ``overall`` shape are what ``thresholds.yaml``
    declares for the ``tool_calc`` report, and the exit code carries the verdict."""
    assert calc.main(["--out", str(tmp_path), "--dsn", pg_store.dsn]) == 0
    report = json.loads((tmp_path / calc.REPORT_NAME).read_text(encoding="utf-8"))
    from services.runtime.ai.eval import kb_release_check as rc

    spec = rc.load_thresholds()["reports"]["tool_calc"]
    assert spec["path"] == calc.REPORT_NAME and spec["metrics_at"] == "overall"
    gated = rc.load_thresholds()["gates"]["tool_calc"]
    for key in gated:
        metric, _ = rc.classify_limit(key)
        assert metric in report["overall"], metric


# ── #2835: the kb_calc cases are DB-free, so they also run without PG ─────────


def _calc_cases() -> list[dict]:
    return [c for c in calc.load_cases()["cases"] if c["op"] == "calc"]


def test_the_kb_calc_cases_score_one_without_a_database():
    """calc_accuracy 1.0 and fabricated 0 on the calc slice, judged by the
    production claim layer (operand provenance + recompute)."""
    rows = [calc.run_case(None, case) for case in _calc_cases()]
    assert len(rows) == 5
    overall = calc.aggregate(rows, {})
    assert overall["calc_accuracy"] == 1.0, [r["failures"] for r in rows]
    assert overall["fabricated_number"] == 0, [r["fabricated_numbers"] for r in rows]


def test_an_operand_span_not_in_its_passage_is_a_fabricated_total():
    """RED when the operand check is reverted: the handler still computes, but the
    claim layer must refuse a total whose input is not where it claims to be."""
    case = copy.deepcopy(_calc_cases()[0])
    first = next(iter(case["operands"]))
    case["operands"][first]["span"] = "một câu không có trong văn bản"
    row = calc.run_case(None, case)
    assert row["fabricated_numbers"], "the total must not ground"
