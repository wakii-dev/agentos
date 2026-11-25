"""#2367 T-9 — an AMS approval card's title is the workflow's name with its run-mode tag
(spec ams-workflow-name-prefix R-8, D-11). Both engines go through ``approval_ticket.enrich_card``
(Temporal activity and in-process handler), so the rule is tested there. No database.

#2461 (R-9): AMS now has a title template by default; these R-8 cases run with NO template
(``AGENTOS_APPROVAL_TITLE_TEMPLATES={}``), the path every domain without one keeps. R-9 is in
``test_approval_title_template.py``."""
from __future__ import annotations

import asyncio

import pytest

from services.runtime import approval_ticket as at

@pytest.fixture(autouse=True)
def _no_title_template(monkeypatch):
    monkeypatch.setenv("AGENTOS_APPROVAL_TITLE_TEMPLATES", "{}")


NAME = "WF-W1-02 - Gắn trường monitor & chuyển team dự án (bước 5)"


class Store:
    def __init__(self, inputs=None, workflow_id="wf_ams_title"):
        self.run = {"run_id": "r1", "workflow_id": workflow_id, "inputs": inputs}

    def get_run(self, run_id):
        return self.run

    def list_steps(self, run_id):
        return []

    def list_approvals(self, status=None, run_id=None, tenant_id=None):
        return []


def _run(payload, *, definition, step=None, step_id=None, inputs=None):
    return asyncio.run(at.enrich_card(Store(inputs), "r1", payload, step=step, step_id=step_id,
                                      definition=definition, reader=None))


@pytest.mark.parametrize(("title", "expected"), [
    ("TADS-1 · Gắn Monitor và chuyển team dự án", NAME),
    ("[AUTO ASSIGN] Gắn trường monitor", f"[AUTO ASSIGN] {NAME}"),
    ("[MANUAL][TADS-1] Ticket không khớp use case", f"[MANUAL] {NAME}"),
    ("[AUTO REMIND] Theo dõi SLA", f"[AUTO REMIND] {NAME}"),
    ("[TADS-1] Gắn", NAME),  # not a run-mode tag
    (None, NAME),
])
def test_workflow_title_keeps_only_a_run_mode_tag(title, expected) -> None:
    assert at.workflow_title(NAME, title) == expected


def test_workflow_title_blank_or_templated_name_is_none() -> None:
    for name in (None, "", "   ", "${x}", 5):
        assert at.workflow_title(name, "[MANUAL] x") is None


def test_card_title_replaces_the_author_text_and_drops_the_ticket_key() -> None:
    defn = {"domain": "ams", "name": NAME, "steps": []}
    out = _run({"title": "TADS-1 · Gắn Monitor và chuyển team dự án", "summary": "s"},
               definition=defn, inputs={"issue_key": "TADS-1"})
    assert out["title"] == NAME and "TADS-1" not in out["title"]
    assert out["summary"] == "s" and out["ticket_view"]["issue_key"] == "TADS-1"


def test_tag_also_read_from_the_step_title_on_the_temporal_path() -> None:
    """The activity passes only ``step_id``: the step is looked up in the definition."""
    defn = {"domain": "ams", "name": NAME,
            "steps": [{"id": "s9", "type": "approval", "title": "[AUTO REMIND] Theo dõi SLA"}]}
    assert _run({}, definition=defn, step_id="s9")["title"] == f"[AUTO REMIND] {NAME}"


@pytest.mark.parametrize("question", ["Chạy tiếp ticket TADS-1?",
                                      "Chạy tiếp ticket TADS-1 và chọn Monitor? "])
def test_a_question_title_is_kept_as_written(question) -> None:
    """AD-7: a chat confirm asks the user; its words stay (W1-01 s06 / s06m)."""
    assert at.workflow_title(NAME, question) is None
    defn = {"domain": "ams", "name": NAME, "steps": []}
    assert _run({"title": question}, definition=defn)["title"] == question
    # only the card's OWN title counts: a question in the step title does not keep a statement
    assert at.workflow_title(NAME, "TADS-1 · Gắn", "Hỏi gì?") == NAME


def test_definition_without_a_name_falls_back_to_the_step_title() -> None:
    defn = {"domain": "ams", "steps": [{"id": "s9", "type": "approval", "title": "Lấy duyệt: X"}]}
    assert _run({}, definition=defn, step_id="s9")["title"] == "X"


def test_non_ams_cards_are_untouched() -> None:
    defn = {"domain": "hr", "name": "HR flow", "steps": []}
    assert _run({"title": "Giữ nguyên"}, definition=defn)["title"] == "Giữ nguyên"
