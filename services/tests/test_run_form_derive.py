"""R-3 (spec run-form-inputs-image-preview): blank ``x-agentos-derive`` run-form inputs are
derived at run start by the chat path's deriver, as the caller.

Red when reverted:
  * a blank ``from_slot`` input is not read from the typed source input;
  * a blank ``from_tool`` input is not read through the read door AS THE CALLER (token +
    sub), or the tool is called again for a second input in the same request;
  * a typed value is overwritten, or a tool is called for an input that was typed;
  * a link typed in another field does not fill a ``from_url`` input;
  * a required input still blank is not a 422 ``CodedFieldError`` on THAT field
    (``reason = derive_failed``, ``loc = ["body","inputs",name]``, the source named), in
    declaration order; an optional one fails the run;
  * ``POST /v2/workflows/{id}/run`` starts the run with the blank values, or starts it at
    all when a required input could not be derived; or reads anything when nothing is blank.
Synthetic hosts and data only.
"""
from __future__ import annotations

import contextlib
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from services.api import _run_form_derive as rfd
from services.runtime.intent import slot_derive
from services.runtime.tools.mcp_client_hub import McpCallError

JIRA = "jira.example.test"
WF = "wf_derive_test"
ISSUES = {"FADS-1234": {"key": "FADS-1234", "issuetype": "Service Request"}}

INPUTS = [
    {"name": "issue_key", "label": "Mã ticket Jira", "type": "string", "required": True,
     "pattern": "^[A-Z][A-Z0-9_]+-[A-Z0-9]+$",
     "x-agentos-derive": {"from_url": {"hosts_config": "jira", "path": ["/browse/{value}"]}}},
    {"name": "project_key", "label": "Project Jira", "type": "string", "required": True,
     "x-agentos-derive": {"from_slot": {"slot": "issue_key",
                                        "pattern": "^(?P<value>[A-Z][A-Z0-9_]*)-"}}},
    {"name": "issue_type", "label": "Loại ticket", "type": "string", "required": True,
     "x-agentos-derive": {"from_tool": [{"server": "jira-requester-read",
                                         "tool": "jira_get_issue",
                                         "args": {"issue_key": "{slot.issue_key}"},
                                         "take": "/issuetype"}]}},
    {"name": "order_code", "label": "Mã đơn hàng", "type": "string", "required": True},
    {"name": "note", "type": "string", "required": False},
]


@pytest.fixture
def calls(monkeypatch):
    seen: list = []

    async def fake(conn, step, args, **kw):
        seen.append((step.tool, dict(args), kw))
        if args["issue_key"] not in ISSUES:
            raise McpCallError("Không tìm thấy ticket.", reason="http")
        return ISSUES[args["issue_key"]]

    monkeypatch.setattr(slot_derive, "call_read_tool", fake)
    monkeypatch.setattr(slot_derive, "tenant_today", lambda tenant_id: date(2026, 11, 12))
    return seen


def _derive(given, inputs=INPUTS):
    return rfd.derive_blank_inputs(
        None, inputs, given, wf_id=WF, tenant_id="t1", token="tok", sub="u1",
        hosts_of=lambda tenant, name: frozenset({JIRA}) if name == "jira" else frozenset())


def test_blank_inputs_are_derived_from_the_typed_one_as_the_caller(calls):
    values, errors = _derive({"issue_key": "FADS-1234", "project_key": "", "issue_type": None,
                              "order_code": "ORD123456"})
    assert errors == []
    assert values["project_key"] == "FADS" and values["issue_type"] == "Service Request"
    assert values["order_code"] == "ORD123456"
    ((tool, args, kw),) = calls  # one read, as the caller
    assert (tool, args) == ("jira_get_issue", {"issue_key": "FADS-1234"})
    assert kw["principal_token"] == "tok" and kw["principal_sub"] == "u1"


def test_a_typed_value_wins_and_is_never_read(calls):
    values, errors = _derive({"issue_key": "FADS-1234", "project_key": "OTHER",
                              "issue_type": "Bug", "order_code": "ORD123456"})
    assert errors == [] and calls == []
    assert (values["project_key"], values["issue_type"]) == ("OTHER", "Bug")


def test_a_link_typed_in_another_field_fills_the_link_input_then_the_others(calls):
    values, errors = _derive({"issue_key": "", "order_code": "ORD123456",
                              "note": f"xem https://{JIRA}/browse/FADS-1234"})
    assert errors == []
    assert (values["issue_key"], values["project_key"], values["issue_type"]) == (
        "FADS-1234", "FADS", "Service Request")


def test_a_failed_read_is_a_422_item_on_that_field_naming_the_source(calls):
    values, errors = _derive({"issue_key": "FADS-9", "order_code": "ORD123456"})
    assert values["project_key"] == "FADS"  # the from_slot input still derived
    (item,) = errors
    assert item["loc"] == ["body", "inputs", "issue_type"] and item["key"] == "issue_type"
    assert (item["type"], item["reason"]) == ("param_missing", rfd.DERIVE_FAILED)
    assert item["msg"].startswith("Không tự lấy được «Loại ticket» từ «Mã ticket Jira» qua "
                                  "jira_get_issue: ")
    assert "FADS-9" in item["msg"]


def test_nothing_to_read_from_gives_every_required_input_its_item_in_order(calls):
    _, errors = _derive({"order_code": "ORD123456"})
    assert [e["key"] for e in errors] == ["issue_key", "project_key", "issue_type"]
    assert all(e["reason"] == rfd.DERIVE_FAILED for e in errors)
    assert "link anh chị dán vào form" in errors[0]["msg"] and calls == []


def test_an_optional_input_that_cannot_be_derived_stays_blank(calls):
    inputs = [dict(i, required=False) if i["name"] == "issue_type" else i for i in INPUTS]
    values, errors = _derive({"issue_key": "FADS-9", "order_code": "ORD123456"}, inputs)
    assert errors == [] and not values.get("issue_type")


def test_an_input_that_does_not_say_required_is_optional_like_the_run_form(calls):
    """Same rule as the run path (``run_param_check``) and the form: no ``required`` ⇒ optional."""
    inputs = [{k: v for k, v in i.items() if k != "required"} if i["name"] == "issue_type"
              else i for i in INPUTS]
    values, errors = _derive({"issue_key": "FADS-9", "order_code": "ORD123456"}, inputs)
    assert errors == [] and not values.get("issue_type")


def test_a_handoff_only_input_is_never_derived_nor_refused(calls):
    inputs = [dict(i, handoff_only=True) if i["name"] in ("project_key", "issue_type") else i
              for i in INPUTS]
    assert not rfd.needs_derive(inputs, {"issue_key": "FADS-1234", "order_code": "O1"})
    values, errors = _derive({"issue_key": "FADS-1234", "order_code": "O1"}, inputs)
    assert errors == [] and "project_key" not in values and calls == []


class _Store:
    def __init__(self):
        self.opened = 0

    @contextlib.contextmanager
    def _conn(self):
        self.opened += 1
        yield None


@pytest.mark.asyncio
async def test_run_start_derives_then_starts_the_run_with_the_values(calls, monkeypatch):
    from services.api import _v2_upload_access, routes_runs, routes_v2_workflows, routes_workflows

    monkeypatch.setattr("services.runtime.workers.membership.has_permission",
                        lambda *_a, **_k: True)  # a runs.trigger holder (R-9 gate: non-holders)
    started: list = []

    async def get_workflow(wf_id, p):
        return {"id": wf_id, "inputs": INPUTS}

    async def start_run(req, p, creds=None):
        started.append(req.inputs)
        return {"run_id": "r1"}

    store = _Store()
    monkeypatch.setattr(routes_workflows, "get_workflow", get_workflow)
    monkeypatch.setattr(routes_runs, "start_run", start_run)
    monkeypatch.setattr(_v2_upload_access, "require_owned_uploads", lambda *a, **k: None)
    monkeypatch.setattr(routes_v2_workflows, "_get_store", lambda: store)
    p = SimpleNamespace(username="u1", tenant_id="t1")
    body = routes_v2_workflows.V2RunBody(inputs={"issue_key": "FADS-1234",
                                                 "order_code": "ORD123456"})
    out = await routes_v2_workflows.v2_run_workflow(WF, body, p,
                                                    SimpleNamespace(credentials="tok"))
    assert out == {"run_id": "r1"}
    assert started[0]["issue_type"] == "Service Request" and started[0]["project_key"] == "FADS"
    assert calls[0][2]["principal_token"] == "tok"

    with pytest.raises(HTTPException) as err:
        await routes_v2_workflows.v2_run_workflow(
            WF, routes_v2_workflows.V2RunBody(inputs={"issue_key": "FADS-9",
                                                      "order_code": "ORD123456"}),
            p, SimpleNamespace(credentials="tok"))
    assert err.value.status_code == 422 and len(started) == 1  # no run started
    assert [e["reason"] for e in err.value.detail] == [rfd.DERIVE_FAILED]


@pytest.mark.asyncio
async def test_nothing_blank_reads_nothing(calls):
    given = {"issue_key": "FADS-1", "project_key": "FADS", "issue_type": "Bug"}
    assert await rfd.derive_run_inputs(lambda: pytest.fail("store opened"), {"inputs": INPUTS},
                                       given, wf_id=WF, principal=object(),
                                       token="tok") == given
    assert calls == []


def test_form_from_slot_ignores_handoff_opt_in_flag(calls):
    import copy

    inputs = copy.deepcopy(INPUTS)
    for item in inputs:
        if 'x-agentos-derive' in item:
            item['x-agentos-derive']['on_handoff'] = False
    values, errors = _derive({'issue_key': 'FADS-1234', 'order_code': 'ORD123456'}, inputs)
    assert not errors
    assert values['project_key'] == 'FADS' and values['issue_type'] == 'Service Request'
