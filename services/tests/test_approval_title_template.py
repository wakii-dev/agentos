"""#2461 T-10 — approval-card title from the domain's title template (spec
ams-workflow-name-prefix R-9, D-12). AMS default ``[{ticket_key}] - {workflow_name}``: no run-mode
tag, the ticket key only when the run has one, a question title kept (AD-7), a domain without a
template unchanged (R-8). Both engines go through ``approval_ticket.enrich_card``. No database."""
from __future__ import annotations

import asyncio

import pytest

from services.api.config_integrations import get_approval_title_templates
from services.runtime import approval_ticket as at

NAME = "WF-W1-02 - Gắn trường monitor & chuyển team dự án (bước 5)"
ENV = "AGENTOS_APPROVAL_TITLE_TEMPLATES"


class Store:
    def __init__(self, inputs=None):
        self.run = {"run_id": "r1", "workflow_id": "wf_ams_title", "inputs": inputs}

    def get_run(self, run_id):
        return self.run

    def list_steps(self, run_id):
        return []

    def list_approvals(self, status=None, run_id=None, tenant_id=None):
        return []


def _run(payload, *, definition, step_id=None, inputs=None):
    return asyncio.run(at.enrich_card(Store(inputs), "r1", payload, step_id=step_id,
                                      definition=definition, reader=None))


def _ams(steps=()):
    return {"domain": "ams", "name": NAME, "steps": list(steps)}


@pytest.fixture(autouse=True)
def _default_templates(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)


def test_ams_card_with_a_ticket_key_is_key_then_workflow_name() -> None:
    out = _run({"title": "TADS-1 · Gắn Monitor", "summary": "s"}, definition=_ams(),
               inputs={"issue_key": "TADS-1"})
    assert out["title"] == f"[TADS-1] - {NAME}"
    assert out["summary"] == "s" and out["ticket_view"]["issue_key"] == "TADS-1"


def test_ams_card_without_a_ticket_key_is_the_workflow_name_only() -> None:
    assert _run({"title": "Gắn"}, definition=_ams())["title"] == NAME


@pytest.mark.parametrize("tag", ["[AUTO ASSIGN]", "[MANUAL ASSIGN]", "[MANUAL]", "[AUTO REMIND]"])
def test_run_mode_tag_is_dropped(tag) -> None:
    defn = _ams([{"id": "s9", "type": "approval", "title": f"{tag} Theo dõi"}])
    out = _run({"title": f"{tag} Gắn"}, definition=defn, step_id="s9",
               inputs={"ticket_key": "TADS-2"})
    assert out["title"] == f"[TADS-2] - {NAME}" and tag not in out["title"]


def test_a_question_title_is_kept_as_written() -> None:
    """AD-7 still holds under R-9."""
    q = "Chạy tiếp ticket TADS-1?"
    assert _run({"title": q}, definition=_ams(), inputs={"issue_key": "TADS-1"})["title"] == q


def test_domain_without_a_template_keeps_the_r8_title(monkeypatch) -> None:
    monkeypatch.setenv(ENV, '{"hr": "{workflow_name}"}')
    defn = _ams([{"id": "s9", "type": "approval", "title": "[AUTO ASSIGN] x"}])
    out = _run({}, definition=defn, step_id="s9", inputs={"issue_key": "TADS-1"})
    assert out["title"] == f"[AUTO ASSIGN] {NAME}"


def test_definition_without_a_name_falls_back_to_the_step_title() -> None:
    defn = {"domain": "ams", "steps": [{"id": "s9", "type": "approval", "title": "Lấy duyệt: X"}]}
    assert _run({}, definition=defn, step_id="s9", inputs={"issue_key": "TADS-1"})["title"] == "X"


@pytest.mark.parametrize(("template", "key", "expected"), [
    ("[{ticket_key}] - {workflow_name}", "K-1", "[K-1] - N - x"),
    ("[{ticket_key}] - {workflow_name}", None, "N - x"),
    ("[{ticket_key}] - {workflow_name}", "  ", "N - x"),
    ("{workflow_name} - [{ticket_key}]", None, "N - x"),
    ("{workflow_name} - [{ticket_key}]", "K-1", "N - x - [K-1]"),
    ("{workflow_name}", "K-1", "N - x"),
])
def test_render_drops_the_segment_of_an_empty_placeholder(template, key, expected) -> None:
    assert at.render_title_template(template, ticket_key=key, workflow_name="N  - x") == expected


@pytest.mark.parametrize("name", [None, "", "  ", "${x}", 5])
def test_render_blank_or_templated_name_is_none(name) -> None:
    assert at.render_title_template("[{ticket_key}] - {workflow_name}", ticket_key="K-1",
                                    workflow_name=name) is None


def test_templates_default_and_override(monkeypatch) -> None:
    assert get_approval_title_templates() == {"ams": "[{ticket_key}] - {workflow_name}"}
    monkeypatch.setenv(ENV, '{"HR": "{workflow_name}"}')
    assert get_approval_title_templates() == {"hr": "{workflow_name}"}


@pytest.mark.parametrize("raw", ["{not json", "[]", '{"ams": 5}', '{"ams": " "}',
                                 '{"ams": "{ticket_summary} - {workflow_name}"}'])
def test_bad_templates_raise(monkeypatch, raw) -> None:
    monkeypatch.setenv(ENV, raw)
    with pytest.raises(ValueError):
        get_approval_title_templates()
