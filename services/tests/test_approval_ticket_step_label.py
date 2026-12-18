"""#3287 T-8 — ``payload.step_label`` on an AMS approval card (spec ams-w1-02-monitor-stale-guard
R-8). When ``approval_ticket.enrich_card`` replaces the card title with the workflow's name (R-8
name + run-mode tag, or the R-9 domain template), every card of one run shares that title; the
step's own static title (``default_title``) is then kept as ``step_label`` so the list and the
decision dialog can tell them apart. A card that keeps its own words (a question) or falls back to
the step title gets none. No database."""
from __future__ import annotations

import asyncio

import pytest

from services.runtime import approval_ticket as at

NAME = "WF-W1-02 - Gắn trường monitor & chuyển team dự án (bước 5)"
ENV = "AGENTOS_APPROVAL_TITLE_TEMPLATES"
STEP_M = {"id": "s05m_monitor_confirm_approval", "type": "approval",
          "title": "Lấy duyệt: [AUTO ASSIGN] Xác nhận Monitor"}
STEP_C = {"id": "s05c_conclusion_approval", "type": "approval", "title": "Kết luận ticket"}


class Store:
    def __init__(self, inputs=None):
        self.run = {"run_id": "r1", "workflow_id": "wf_ams_w1_02", "inputs": inputs}

    def get_run(self, run_id):
        return self.run

    def list_steps(self, run_id):
        return []

    def list_approvals(self, status=None, run_id=None, tenant_id=None):
        return []


def _run(payload, *, definition, step_id=None, inputs=None):
    return asyncio.run(at.enrich_card(Store(inputs), "r1", payload, step_id=step_id,
                                      definition=definition, reader=None))


def _ams(name=NAME):
    defn = {"domain": "ams", "steps": [STEP_M, STEP_C]}
    if name is not None:
        defn["name"] = name
    return defn


@pytest.mark.parametrize("templates", [None, "{}"], ids=["r9_template", "r8_name"])
def test_workflow_name_title_carries_the_step_label(monkeypatch, templates) -> None:
    """Two cards of one run: same title, different ``step_label`` (both title paths)."""
    if templates is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, templates)
    m = _run({"title": "x"}, definition=_ams(), step_id=STEP_M["id"],
             inputs={"issue_key": "TADS-69016"})
    c = _run({"title": "y"}, definition=_ams(), step_id=STEP_C["id"],
             inputs={"issue_key": "TADS-69016"})
    assert m["title"] == c["title"] and NAME in m["title"]
    assert m["step_label"] == "[AUTO ASSIGN] Xác nhận Monitor"  # "Lấy duyệt:" dropped
    assert c["step_label"] == "Kết luận ticket"


def test_a_question_card_keeps_its_title_and_gets_no_step_label(monkeypatch) -> None:
    monkeypatch.delenv(ENV, raising=False)
    q = "Chạy tiếp ticket TADS-1?"
    out = _run({"title": q}, definition=_ams(), step_id=STEP_M["id"],
               inputs={"issue_key": "TADS-1"})
    assert out["title"] == q and "step_label" not in out


def test_no_workflow_name_falls_back_to_the_step_title_without_step_label(monkeypatch) -> None:
    monkeypatch.delenv(ENV, raising=False)
    out = _run({}, definition=_ams(name=None), step_id=STEP_C["id"])
    assert out["title"] == "Kết luận ticket" and "step_label" not in out


def test_a_step_without_a_static_title_gets_no_step_label(monkeypatch) -> None:
    monkeypatch.setenv(ENV, "{}")
    defn = {"domain": "ams", "name": NAME,
            "steps": [{"id": "s9", "type": "approval", "title": "Duyệt ${ticket_key}"}]}
    out = _run({}, definition=defn, step_id="s9")
    assert out["title"] == NAME and "step_label" not in out


def test_non_ams_cards_are_untouched() -> None:
    out = _run({"title": "Giữ nguyên"}, definition={"domain": "hr", "name": "HR", "steps": []})
    assert out == {"title": "Giữ nguyên"}
