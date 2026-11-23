"""#2310 — the W1-02 approval card title no longer repeats the ticket NAME (spec
ams-approval-card-ticket-info R-1 / R-6, D-7; owner decision b 2026-11-21). Replaces the #2145 test.
The title keeps the ticket KEY (#2361 R-12 of ams-use-case-contract: "<KEY> · Gắn PL và chuyển
team dự án") but never the ticket summary: ``s05_approval`` / ``s05c_conclusion_approval`` /
``s05h_chat_approval`` take their title straight from ``s00_run_inputs.card_title_run`` and the
#2145 step ``s02g_card_title`` (which appended " — <summary>") is gone.
Red when reverted: each test below.
"""
from __future__ import annotations
import json
from pathlib import Path
import pytest
PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
KEY = "TADS-1"
SUMMARY = "Lỗi thanh toán ví"
TITLE_REF = "${s00_run_inputs.rows_derived.0.card_title_run}"
def _steps() -> dict[str, dict]:
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"]
              if w["id"] == "wf_ams_w1_02")
    return {s["id"]: s for s in wf["definition"]["steps"]}
def _derivations() -> dict[str, str]:
    return {d["as"]: d["expr"] for d in _steps()["s00_run_inputs"]["params"]["derivations"]}
def _titles(run_mode_handoff: str, conclusion: bool) -> tuple[str, str]:
    """(card_title, card_title_run) evaluated with the engine's own expression evaluator.
    The ticket summary is present in the inputs on purpose: it must never reach a title."""
    from services.runtime.specs.expr_engine import evaluate
    d = _derivations()
    col = {"issue_key": KEY, "handoff_parent": run_mode_handoff, "conclusion_run": conclusion,
           "ticket_summary": SUMMARY, "summary": SUMMARY}
    col["run_mode"] = evaluate(d["run_mode"], {"col": col})
    col["card_title"] = evaluate(d["card_title"], {"col": col})
    return col["card_title"], evaluate(d["card_title_run"], {"col": col})
def test_card_titles_read_the_run_title_and_the_summary_step_is_gone():
    steps = _steps()
    assert "s02g_card_title" not in steps
    for sid in ("s05_approval", "s05c_conclusion_approval", "s05h_chat_approval"):
        assert steps[sid]["payload"]["title"] == TITLE_REF, sid
        assert "s02g_card_title" not in steps[sid]["depends_on"], sid
        assert "s00_run_inputs" in steps[sid]["depends_on"], sid
    assert "s02g_card_title" not in json.dumps(steps)
@pytest.mark.parametrize(("handoff", "mode"), [("wfr_parent", "AUTO"), ("", "MANUAL")])
@pytest.mark.parametrize("conclusion", [False, True])
def test_run_title_has_the_key_and_never_the_ticket_summary(handoff, mode, conclusion):
    card_title, run_title = _titles(handoff, conclusion)
    assert card_title == KEY + " · Gắn Monitor và chuyển team dự án"  # #2361 R-12
    assert run_title == (KEY + " · Gắn PL và chuyển team dự án" if conclusion else card_title)
    for title in (card_title, run_title):
        assert SUMMARY not in title and " — " not in title


def test_other_cards_titles_and_ticket_description():
    steps = _steps()
    assert steps["s05t_confirm_approval"]["payload"]["title"] == (
        "Kéo ticket ${issue_key} sang 1. Confirm (đã có xác nhận của TBP)")
    assert steps["s05a_assign_approval"]["payload"]["title"] == (
        "Gắn Assignee = Monitor cho ticket ${issue_key}")
    for sid in ("s05_approval", "s05t_confirm_approval", "s05a_assign_approval",
                "s05c_conclusion_approval", "s05h_chat_approval"):  # s05h: #2380
        assert steps[sid]["payload"]["ticket_view"]["description"] == (
            "${s02a_jira_get_issue.description?}"), sid
