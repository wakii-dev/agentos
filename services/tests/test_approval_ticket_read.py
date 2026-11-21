"""spec ams-approval-card-ticket-info R-2 (b)(c)(d)(f), R-8, AD-5, AD-10 (T-5): source 4, the
fresh ``jira_get_issue`` read with the workflow owner's credential. Fake hub/policy injected into
the real ``mcp_options.call_read``; no database, no ``services.api.app`` import."""
from __future__ import annotations

import asyncio
import contextlib
import logging
from types import SimpleNamespace

import pytest
from prometheus_client import REGISTRY

from services.runtime import approval_ticket as at
from services.runtime import approval_ticket_read as atr
from services.runtime.tools import mcp_options
from services.runtime.tools.mcp_client_hub import McpCallError

VIEW = "agentos_approval_ticket_view_total"
FAILED = "agentos_approval_ticket_read_failed_total"
SUMMARY, DESC = "SECRET-SUMMARY lỗi", "SECRET-DESC mô tả"
ISSUE = {"key": "TADS-1", "summary": SUMMARY, "priority": "High", "reporter_name": "Nguyễn A",
         "status": "Open", "description": DESC}
APPROVAL = {"id": "appr", "type": "approval"}
USE = {"id": "w1", "activity": "mcp_call", "depends_on": ["appr"],
       "inputs": {"server": "jira-write", "tool": "jira_add_comment", "arguments": {}}}
DEFN = {"domain": "ams", "steps": [APPROVAL, USE]}


class Store:
    def __init__(self, workflow_id, approvals=None, tenant="t1"):
        self.run = {"run_id": "r1", "workflow_id": workflow_id, "tenant_id": tenant,
                    "inputs": {"issue_key": "TADS-1"}}
        self.approvals = approvals if approvals is not None else []

    def get_run(self, run_id):
        return self.run

    def list_steps(self, run_id):
        return []

    def list_approvals(self, status=None, run_id=None, tenant_id=None):
        return self.approvals

    @contextlib.contextmanager
    def _conn(self):
        yield object()


class Hub:
    """Fake ``call_tool`` + ``resolve_tool_policy`` for the real ``call_read``."""

    def __init__(self, output=ISSUE, error=None, delay=0.0):
        self.calls, self.output, self.error, self.delay = [], output, error, delay

    def resolve(self, conn, *, tenant_id, server_key, tool_name):
        return SimpleNamespace(effects="read", delegation_level="L0")

    async def call(self, conn, **kw):
        self.calls.append(kw)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return SimpleNamespace(output=self.output)


@pytest.fixture
def env(monkeypatch):
    """server_serving_read → 'jira' ; owner_usage → owner usage (switchable)."""
    state = SimpleNamespace(server="jira", usage={"run_id": "r1", "workflow_id": "w",
                                                  "usage_id": "w1"},
                            serve_error=None, usage_error=None)

    def serving(conn, *, tenant_id, write_server, tool):
        if state.serve_error:
            raise state.serve_error
        return state.server

    def owner(conn, **kw):
        if state.usage_error:
            raise state.usage_error
        return state.usage

    monkeypatch.setattr(mcp_options, "server_serving_read", serving)
    monkeypatch.setattr(mcp_options, "owner_usage", owner)
    monkeypatch.setattr("services.runtime.workers.membership.worker_of_run",
                        lambda target, run_id: "wk1")
    monkeypatch.setattr("services.runtime.session_vault.runtime_vault", lambda: object())
    monkeypatch.setattr("services.api.config_integrations.get_approval_ticket_read_enabled",
                        lambda: True)
    return state


def _count(name, **labels):
    return REGISTRY.get_sample_value(name, labels) or 0.0


def _enrich(store, hub, payload=None, defn=DEFN, step_id="appr"):
    def reader(key):
        return atr.build_reader(store, store.run, "r1", step_id, defn,
                                call=hub.call, resolve=hub.resolve)(key)

    return asyncio.run(at.enrich_card(store, "r1", payload, step_id=step_id, reader=reader,
                                      definition=defn))


def test_success_reads_once_as_owner_without_a_person_token(env) -> None:
    wf, hub = "wf_ams_rd_ok", Hub()
    out = _enrich(Store(wf), hub)
    view = out["ticket_view"]
    assert view["title"] == SUMMARY and view["description"] == DESC and view["status"] == "Open"
    assert len(hub.calls) == 1
    call = hub.calls[0]
    assert call["server_key"] == "jira" and call["tool_name"] == "jira_get_issue"
    assert call["arguments"] == {"issue_key": "TADS-1"}
    assert call["principal_token"] is None and call["usage_id"] == "w1"
    assert call["compiled_effects"] == "read" and call["worker_id"] == "wk1"
    assert _count(VIEW, source="jira_read", workflow=wf) == 1


def test_description_from_fresh_read_is_clipped_to_2000(env) -> None:
    hub = Hub(output={**ISSUE, "description": "x" * 5000})
    out = _enrich(Store("wf_ams_rd_clip"), hub)
    assert len(out["ticket_view"]["description"]) <= at.DESCRIPTION_MAX


@pytest.mark.parametrize("mcp_reason,expected", [("auth", "auth"), ("sso_required", "auth"),
                                                 ("timeout", "timeout"), ("http", "error")])
def test_mcp_call_error_reasons_degrade_to_key_only(env, mcp_reason, expected) -> None:
    wf = f"wf_ams_rd_err_{mcp_reason}"
    hub = Hub(error=McpCallError("boom", reason=mcp_reason))
    view = _enrich(Store(wf), hub)["ticket_view"]
    assert set(view) == {"issue_key", "captured_at"}
    assert _count(FAILED, reason=expected, workflow=wf) == 1
    assert _count(VIEW, source="key_only", workflow=wf) == 1


def test_options_source_error_from_policy_is_error(env) -> None:
    wf = "wf_ams_rd_policy"
    hub = Hub()
    hub.resolve = lambda *a, **k: SimpleNamespace(effects="write", delegation_level="L3")
    view = _enrich(Store(wf), hub)["ticket_view"]
    assert set(view) == {"issue_key", "captured_at"} and not hub.calls
    assert _count(FAILED, reason="error", workflow=wf) == 1


def test_slow_read_times_out_at_the_cap(env, monkeypatch) -> None:
    monkeypatch.setattr(at, "READ_TIMEOUT_S", 0.05)
    wf, hub = "wf_ams_rd_slow", Hub(delay=2.0)
    view = _enrich(Store(wf), hub)["ticket_view"]
    assert set(view) == {"issue_key", "captured_at"}
    assert _count(FAILED, reason="timeout", workflow=wf) == 1


def test_no_server_serving_the_read(env) -> None:
    wf, hub = "wf_ams_rd_noserver", Hub()
    env.serve_error = mcp_options.OptionsSourceError("none")
    _enrich(Store(wf), hub)
    assert not hub.calls and _count(FAILED, reason="no_server", workflow=wf) == 1


def test_non_owner_server_is_never_called(env) -> None:
    wf, hub = "wf_ams_rd_nonowner", Hub()
    env.usage = None  # owner_usage → None: runner_pat / approver_pat / item_actor_pat
    view = _enrich(Store(wf), hub)["ticket_view"]
    assert not hub.calls and set(view) == {"issue_key", "captured_at"}
    assert _count(FAILED, reason="not_owner_server", workflow=wf) == 1


def test_owner_server_without_gated_usage_is_no_usage(env) -> None:
    wf, hub = "wf_ams_rd_nousage", Hub()
    env.usage_error = mcp_options.OptionsSourceError("no gated usage")
    _enrich(Store(wf), hub)
    assert not hub.calls and _count(FAILED, reason="no_usage", workflow=wf) == 1


def test_approval_gating_no_mcp_usage_is_no_usage(env) -> None:
    wf, hub = "wf_ams_rd_nogate", Hub()
    _enrich(Store(wf), hub, defn={"domain": "ams", "steps": [APPROVAL]})
    assert not hub.calls and _count(FAILED, reason="no_usage", workflow=wf) == 1


def test_a_later_owner_server_is_tried_after_a_non_owner_one(env, monkeypatch) -> None:
    wf, hub = "wf_ams_rd_two", Hub()
    other = {**USE, "id": "w2", "inputs": {**USE["inputs"], "server": "jira"}}
    defn = {"domain": "ams", "steps": [APPROVAL, USE, other]}
    seen = []

    def owner(conn, *, server, approval_step, **kw):
        seen.append(approval_step)
        return None if len(seen) == 1 else {"run_id": "r1", "workflow_id": "w", "usage_id": "w2"}

    monkeypatch.setattr(mcp_options, "owner_usage", owner)
    view = _enrich(Store(wf), hub, defn=defn)["ticket_view"]
    assert len(hub.calls) == 1 and view["title"] == SUMMARY
    assert _count(FAILED, reason="not_owner_server", workflow=wf) == 0


def test_kill_switch_off_skips_the_read(env, monkeypatch) -> None:
    monkeypatch.setattr("services.api.config_integrations.get_approval_ticket_read_enabled",
                        lambda: False)
    wf, hub = "wf_ams_rd_off", Hub()
    view = _enrich(Store(wf), hub)["ticket_view"]
    assert not hub.calls and set(view) == {"issue_key", "captured_at"}
    assert _count(VIEW, source="key_only", workflow=wf) == 1
    assert _count(FAILED, reason="error", workflow=wf) == 0


def test_default_reader_none_without_tenant() -> None:
    assert at._reader_for(Store("wf", tenant=""), {"tenant_id": ""}, "r1", "appr", DEFN) is None


def test_two_cards_same_run_make_exactly_one_read(env) -> None:
    wf, hub = "wf_ams_rd_twice", Hub()
    store = Store(wf)
    first = _enrich(store, hub)
    store.approvals.append({"approval_id": "a1", "payload": first})  # card 1 was stored
    second = _enrich(store, hub, step_id="appr2")
    assert len(hub.calls) == 1
    assert second["ticket_view"]["title"] == SUMMARY
    assert _count(VIEW, source="run_card", workflow=wf) == 1


def test_failed_read_is_not_retried_by_the_second_card(env) -> None:
    wf, hub = "wf_ams_rd_twice_fail", Hub(error=McpCallError("x", reason="auth"))
    store = Store(wf)
    first = _enrich(store, hub)
    store.approvals.append({"approval_id": "a1", "payload": first})
    _enrich(store, hub, step_id="appr2")
    assert len(hub.calls) == 1


def test_logs_never_hold_summary_or_description(env, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    _enrich(Store("wf_ams_rd_log1"), Hub())
    _enrich(Store("wf_ams_rd_log2"), Hub(error=McpCallError(f"{SUMMARY} {DESC}", reason="auth")))
    _enrich(Store("wf_ams_rd_log3"), Hub(delay=0), payload=None)
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "SECRET" not in text
    assert any("reason=auth" in r.getMessage() for r in caplog.records)
