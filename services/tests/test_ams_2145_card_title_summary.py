"""#2145 — the W1-02 approval card title tells what the ticket is (key + summary).

``s02g_card_title.card_title`` = the run's card title (``s00``: mode + key) + `` — `` + the Jira
summary (first 120 chars; none ⇒ the old title). ``s05_approval.payload.title`` reads it.

Red when reverted: each test below.
"""
from __future__ import annotations

import json
from pathlib import Path

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
BASE = "TADS-1 · Gắn Monitor và chuyển team dự án"  # #2361: no mode tag, no step number


def _steps() -> dict[str, dict]:
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"]
              if w["id"] == "wf_ams_w1_02")
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _title(summary: str) -> str:
    from services.runtime.specs.expr_engine import evaluate

    expr = next(d["expr"] for d in _steps()["s02g_card_title"]["params"]["derivations"]
                if d["as"] == "card_title")
    return evaluate(expr, {"col": {"card_title_base": BASE, "ticket_summary": summary}})


def test_title_names_the_ticket_by_its_summary():
    assert _title("Lỗi thanh toán ví") == BASE + " — Lỗi thanh toán ví"


def test_long_summary_is_cut_and_empty_summary_keeps_the_old_title():
    assert _title("x" * 300) == BASE + " — " + "x" * 120
    assert _title("") == BASE


def test_card_payload_title_reads_the_built_title_from_the_ticket_summary():
    s = _steps()
    assert s["s05_approval"]["payload"]["title"] == "${s02g_card_title.rows_derived.0.card_title}"
    row = s["s02g_card_title"]["inputs"]["rows"][0]
    assert row["ticket_summary"] == "${s02a_jira_get_issue.summary || ''}"
    assert row["card_title_base"] == "${s00_run_inputs.rows_derived.0.card_title_run}"  # #2226
