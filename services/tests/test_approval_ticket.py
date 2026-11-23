"""spec ams-approval-card-ticket-info R-2 / R-4 / R-8 (T-1) — sources 1-5, domain gate, default
title, metrics and log hygiene. Pure functions + stub store objects: no database."""
from __future__ import annotations

import asyncio
import logging
import re

import pytest
from prometheus_client import REGISTRY

from services.runtime import approval_ticket as at

VIEW = "agentos_approval_ticket_view_total"
FAILED = "agentos_approval_ticket_read_failed_total"
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")
SECRET_SUMMARY, SECRET_DESC = "Lỗi ví SECRET-SUMMARY", "mô tả SECRET-DESC"


class Store:
    def __init__(self, inputs=None, steps=None, approvals=None, workflow_id="wf_ams_t"):
        self.run = {"run_id": "r1", "workflow_id": workflow_id, "inputs": inputs}
        self.steps, self.approvals = steps or [], approvals or []

    def get_run(self, run_id):
        return self.run

    def list_steps(self, run_id):
        return self.steps

    def list_approvals(self, status=None, run_id=None, tenant_id=None):
        return self.approvals


GET_ISSUE = {"id": "s02a", "activity": "mcp_call",
             "inputs": {"tool": "jira_get_issue", "arguments": {"issue_key": "${issue_key}"}}}
DEFN = {"domain": "ams", "steps": [GET_ISSUE]}
ISSUE = {"key": "TADS-1", "summary": "Lỗi ví", "priority": "High", "reporter": "nva",
         "reporter_name": "Nguyễn A", "status": "Open", "description": "chi tiết"}


def _count(name, **labels):
    return REGISTRY.get_sample_value(name, labels) or 0.0


def _run(store, payload=None, **kw):
    kw.setdefault("definition", DEFN)
    return asyncio.run(at.enrich_card(store, "r1", payload, **kw))


def _wf(tag):  # a workflow label unique per test (counters are process-global)
    return f"wf_ams_{tag}"


def test_ticket_key_of_reads_the_closed_input_names_and_validates() -> None:
    assert at.ticket_key_of({"issue_key": " TADS-1 "}) == "TADS-1"
    assert at.ticket_key_of({"ticket_key": "AMS-9"}) == "AMS-9"
    assert at.ticket_key_of({"ticket": {"key": "AMS-9"}}) == "AMS-9"
    assert at.ticket_key_of({"ticket.key": "AMS-9"}) == "AMS-9"
    for bad in ({}, None, {"issue_key": "nope"}, {"issue_key": ""}, {"issue_key": 5},
                {"issue_key": "TADS-1; drop"}, {"other": "TADS-1"}):
        assert at.ticket_key_of(bad) is None


def test_source1_declared_wins_drops_author_captured_at_and_counts() -> None:
    wf = _wf("s1")
    declared = {"issue_key": "TADS-1", "title": "T", "priority": "", "captured_at": "1999-01-01"}
    out = _run(Store({"issue_key": "TADS-1"}, workflow_id=wf), {"ticket_view": declared})
    view = out["ticket_view"]
    assert view["title"] == "T" and view["issue_key"] == "TADS-1"
    assert ISO.match(view["captured_at"]) and view["captured_at"] != "1999-01-01"
    assert _count(VIEW, source="declared", workflow=wf) == 1


def test_source1_empty_declared_block_is_treated_as_absent() -> None:
    steps = [{"step_id": "s02a", "status": "succeeded", "outputs": ISSUE}]
    out = _run(Store({"issue_key": "TADS-1"}, steps), {"ticket_view": {
        "issue_key": "", "title": None, "captured_at": "x"}})
    assert out["ticket_view"]["title"] == "Lỗi ví"  # fell to source 2


def test_source2_step_output_flat_shape_all_six_fields_and_description() -> None:
    wf = _wf("s2")
    steps = [{"step_id": "s02a", "status": "succeeded",
              "outputs": {**ISSUE, "monitor_name": "mon.a"}}]
    view = _run(Store({"issue_key": "TADS-1"}, steps, workflow_id=wf))["ticket_view"]
    assert {k: view[k] for k in ("issue_key", "title", "priority", "reporter", "status",
                                 "monitor", "description")} == {
        "issue_key": "TADS-1", "title": "Lỗi ví", "priority": "High", "reporter": "Nguyễn A",
        "status": "Open", "monitor": "mon.a", "description": "chi tiết"}
    assert _count(VIEW, source="step_output", workflow=wf) == 1


def test_source2_ignores_a_failed_step_and_a_different_key() -> None:
    failed = [{"step_id": "s02a", "status": "failed", "outputs": ISSUE}]
    other = [{"step_id": "s02a", "status": "succeeded", "outputs": {**ISSUE, "key": "TADS-2"}}]
    for steps in (failed, other):
        assert _run(Store({"issue_key": "TADS-1"}, steps))["ticket_view"].keys() == {
            "issue_key", "captured_at"}


def test_source2_nested_fields_description_and_pack_style_step() -> None:
    nested = {"summary": "S", "fields": {"description": "nested text"}}  # no key in output
    pack_step = {"id": "s02a", "skill_ref": {"skill_id": "mcp_jira_jira_get_issue"},
                 "params": {"issue_key": "${issue_key}"}}
    steps = [{"step_id": "s02a", "status": "succeeded", "outputs": nested}]
    out = _run(Store({"issue_key": "TADS-1"}, steps), definition={"domain": "ams",
                                                                  "steps": [pack_step]})
    assert out["ticket_view"]["description"] == "nested text"
    assert out["ticket_view"]["title"] == "S"


def test_source3_view_of_another_approval_in_the_run_same_key_only() -> None:
    wf = _wf("s3")
    card = {"payload": {"ticket_view": {"issue_key": "TADS-1", "title": "from card",
                                        "captured_at": "old"}}}
    elsewhere = {"payload": {"ticket_view": {"issue_key": "TADS-2", "title": "x"}}}
    out = _run(Store({"issue_key": "TADS-1"}, approvals=[elsewhere, card], workflow_id=wf))
    assert out["ticket_view"]["title"] == "from card"
    assert out["ticket_view"]["captured_at"] != "old" and ISO.match(out["ticket_view"]["captured_at"])
    assert _count(VIEW, source="run_card", workflow=wf) == 1
    miss = _run(Store({"issue_key": "TADS-1"}, approvals=[elsewhere]))
    assert miss["ticket_view"].keys() == {"issue_key", "captured_at"}


def test_source4_injected_reader_is_called_once_and_counted() -> None:
    wf, calls = _wf("s4"), []

    async def reader(key):
        calls.append(key)
        return {"summary": "fresh", "priority": {"name": "Low"}, "description": "d"}

    out = _run(Store({"issue_key": "TADS-1"}, workflow_id=wf), reader=reader)
    assert calls == ["TADS-1"]
    assert out["ticket_view"]["title"] == "fresh" and out["ticket_view"]["priority"] == "Low"
    assert _count(VIEW, source="jira_read", workflow=wf) == 1


def test_source4_not_called_when_an_earlier_source_has_content() -> None:
    async def reader(key):
        raise AssertionError("must not read")

    steps = [{"step_id": "s02a", "status": "succeeded", "outputs": ISSUE}]
    _run(Store({"issue_key": "TADS-1"}, steps), reader=reader)


def test_source4_kill_switch_skips_the_reader_but_keeps_other_sources(monkeypatch) -> None:
    monkeypatch.setenv("AGENTOS_APPROVAL_TICKET_READ", "0")
    wf = _wf("kill")

    async def reader(key):
        raise AssertionError("must not read")

    out = _run(Store({"issue_key": "TADS-1"}, workflow_id=wf), reader=reader)
    assert out["ticket_view"].keys() == {"issue_key", "captured_at"}
    assert _count(VIEW, source="key_only", workflow=wf) == 1
    steps = [{"step_id": "s02a", "status": "succeeded", "outputs": ISSUE}]
    assert _run(Store({"issue_key": "TADS-1"}, steps))["ticket_view"]["title"] == "Lỗi ví"


@pytest.mark.parametrize("raiser,reason", [
    (at.TicketReadFailed("no_server"), "no_server"),
    (at.TicketReadFailed("auth"), "auth"),
    (RuntimeError("boom SECRET-SUMMARY"), "error"),
])
def test_source4_failure_degrades_to_key_only_with_metric_and_clean_log(
        raiser, reason, caplog) -> None:
    wf = _wf("f" + reason)

    async def reader(key):
        raise raiser

    with caplog.at_level(logging.DEBUG):
        out = _run(Store({"issue_key": "TADS-1"}, workflow_id=wf), reader=reader)
    assert out["ticket_view"].keys() == {"issue_key", "captured_at"}
    assert _count(VIEW, source="key_only", workflow=wf) == 1
    assert _count(FAILED, reason=reason, workflow=wf) == 1
    warns = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warns) == 1 and f"reason={reason}" in warns[0].getMessage()
    assert "SECRET" not in caplog.text


def test_source4_timeout_is_reason_timeout(monkeypatch) -> None:
    monkeypatch.setattr(at, "READ_TIMEOUT_S", 0.01)
    wf = _wf("to")

    async def reader(key):
        await asyncio.sleep(1)

    out = _run(Store({"issue_key": "TADS-1"}, workflow_id=wf), reader=reader)
    assert out["ticket_view"].keys() == {"issue_key", "captured_at"}
    assert _count(FAILED, reason="timeout", workflow=wf) == 1


def test_source5_key_only_without_reader_and_workflow_label_unknown() -> None:
    before = _count(VIEW, source="key_only", workflow="unknown")
    store = Store({"issue_key": "TADS-1"}, workflow_id="")
    out = _run(store)
    assert out["ticket_view"].keys() == {"issue_key", "captured_at"}
    assert _count(VIEW, source="key_only", workflow="unknown") == before + 1


def test_issue_keys_set_gets_captured_at_and_counts_declared() -> None:
    wf = _wf("set")
    out = _run(Store({"issue_key": "TADS-1"}, workflow_id=wf),
               {"ticket_view": {"issue_keys": ["TADS-1", "TADS-2"], "captured_at": "x"}})
    view = out["ticket_view"]
    assert view["issue_keys"] == ["TADS-1", "TADS-2"] and ISO.match(view["captured_at"])
    assert _count(VIEW, source="declared", workflow=wf) == 1


def test_domain_gate_default_ams_and_configurable(monkeypatch) -> None:
    payload = {"summary": "x"}
    hr = {"domain": "hr", "steps": []}
    assert _run(Store({"issue_key": "TADS-1"}), dict(payload), definition=hr) == payload
    assert _run(Store({"issue_key": "TADS-1"}), dict(payload), definition={}) == payload
    monkeypatch.setenv("AGENTOS_APPROVAL_TICKET_DOMAINS", "hr, AMS")
    assert "ticket_view" in _run(Store({"issue_key": "TADS-1"}), dict(payload), definition=hr)
    monkeypatch.setenv("AGENTOS_APPROVAL_TICKET_DOMAINS", "")
    assert _run(Store({"issue_key": "TADS-1"}), dict(payload)) == payload


def test_invalid_or_missing_key_means_untouched_and_no_reader_call() -> None:
    async def reader(key):
        raise AssertionError("must not read")

    for inputs in ({}, {"issue_key": "not a key"}, {"issue_key": ["TADS-1"]}):
        out = _run(Store(inputs), {"summary": "x"}, reader=reader, step={"title": "T"})
        # no ticket_view and no read; the R-4 default title is independent of the ticket
        assert out == {"summary": "x", "title": "T"}


def test_enrichment_never_raises_and_returns_the_payload() -> None:
    class Boom(Store):
        def get_run(self, run_id):
            raise RuntimeError("db down")

    before = _count(FAILED, reason="error", workflow="unknown")
    assert _run(Boom(), {"summary": "x"}) == {"summary": "x"}
    assert _count(FAILED, reason="error", workflow="unknown") == before + 1


@pytest.mark.parametrize("title,expected", [
    ("Lấy duyệt: Gắn Assignee\n  cho   ticket", "Gắn Assignee cho ticket"),
    ("Lấy duyệt:", None),
    ("   ", None),
    ("Cấp quyền ${system}", None),
    ("Tiêu đề thường", "Tiêu đề thường"),
    (None, None),
    (7, None),
    ("x" * 300, "x" * 120),
])
def test_default_title_cases(title, expected) -> None:
    assert at.default_title({"title": title}) == expected
    assert at.default_title(None) is None and at.default_title({}) is None


def test_default_title_applied_only_when_payload_has_none() -> None:
    step = {"title": "Lấy duyệt: AMS xác nhận\nphản hồi"}
    store = Store({"issue_key": "TADS-1"})
    assert _run(store, {"summary": "s"}, step=step)["title"] == "AMS xác nhận phản hồi"
    assert _run(store, {"title": "Tác giả", "summary": "s"}, step=step)["title"] == "Tác giả"
    assert _run(store, {"summary": "s"}, step={})["summary"] == "s"
    assert "title" not in _run(store, {"summary": "s"}, step={})


def test_metric_labels_hold_no_ticket_key_or_content() -> None:
    wf = _wf("lbl")
    steps = [{"step_id": "s02a", "status": "succeeded",
              "outputs": {**ISSUE, "summary": SECRET_SUMMARY, "description": SECRET_DESC}}]
    _run(Store({"issue_key": "TADS-1"}, steps, workflow_id=wf))
    for metric in REGISTRY.collect():
        if metric.name.startswith("agentos_approval_ticket"):
            for s in metric.samples:
                text = " ".join(s.labels.values())
                assert "TADS" not in text and "SECRET" not in text
                assert set(s.labels) <= {"source", "workflow", "reason"}


def test_logs_never_carry_summary_or_description(caplog) -> None:
    steps = [{"step_id": "s02a", "status": "succeeded",
              "outputs": {**ISSUE, "summary": SECRET_SUMMARY, "description": SECRET_DESC}}]
    with caplog.at_level(logging.DEBUG):
        _run(Store({"issue_key": "TADS-1"}, steps))
    assert "SECRET" not in caplog.text


def test_config_getters_defaults(monkeypatch) -> None:
    from services.api import config_integrations as ci
    monkeypatch.delenv("AGENTOS_APPROVAL_TICKET_DOMAINS", raising=False)
    monkeypatch.delenv("AGENTOS_APPROVAL_TICKET_READ", raising=False)
    assert ci.get_approval_ticket_domains() == ("ams",)
    assert ci.get_approval_ticket_read_enabled() is True
    for off in ("0", "false", "OFF", "no"):
        monkeypatch.setenv("AGENTOS_APPROVAL_TICKET_READ", off)
        assert ci.get_approval_ticket_read_enabled() is False


def test_declared_set_without_a_run_key_still_gets_captured_at_and_no_read() -> None:
    """W1-03: the run has no ticket-key input but the step declares ``issue_keys`` (AD-12)."""
    async def reader(key):
        raise AssertionError("must not read")

    wf = _wf("nokey")
    out = _run(Store({}, workflow_id=wf),
               {"ticket_view": {"issue_keys": ["TADS-1", "TADS-2"], "captured_at": "x"}},
               reader=reader)
    assert out["ticket_view"]["issue_keys"] == ["TADS-1", "TADS-2"]
    assert ISO.match(out["ticket_view"]["captured_at"])
    assert _count(VIEW, source="declared", workflow=wf) == 1


def test_empty_reader_answer_counts_as_error_reason() -> None:
    wf = _wf("emptyans")

    async def reader(key):
        return {}

    out = _run(Store({"issue_key": "TADS-1"}, workflow_id=wf), reader=reader)
    assert out["ticket_view"].keys() == {"issue_key", "captured_at"}
    assert _count(FAILED, reason="error", workflow=wf) == 1
    assert _count(VIEW, source="key_only", workflow=wf) == 1


def test_temporal_path_gets_default_title_from_definition_by_step_id() -> None:
    """Review pass 1 P1: the activity passes only ``step_id`` (no ``step``); R-4 title must still apply."""
    defn = {"domain": "ams", "steps": [GET_ISSUE, {"id": "s9", "type": "approval",
                                                  "title": "Lấy duyệt: AMS xác nhận\nphản hồi"}]}
    store = Store({"issue_key": "TADS-1"}, workflow_id=_wf("tt"))
    out = _run(store, {"summary": "s"}, definition=defn, step_id="s9", reader=None)
    assert out["title"] == "AMS xác nhận phản hồi" and out["summary"] == "s"
    assert out["ticket_view"]["issue_key"] == "TADS-1"
    keyless = _run(Store({}, workflow_id=_wf("tt2")), {"summary": "s"}, definition=defn, step_id="s9")
    assert keyless["title"] == "AMS xác nhận phản hồi" and "ticket_view" not in keyless
    hr = _run(Store({}, workflow_id=_wf("tt3")), {"summary": "s"}, step_id="s9",
              definition={"domain": "hr", "steps": defn["steps"]})
    assert "title" not in hr


def test_declared_issue_keys_are_sanitised() -> None:
    declared = {"issue_keys": ["A-1", " ", 5, None, "B-2"]}
    out = _run(Store({}, workflow_id=_wf("ik")), {"ticket_view": declared})
    assert out["ticket_view"]["issue_keys"] == ["A-1", "B-2"]
    bad = _run(Store({}, workflow_id=_wf("ik2")), {"ticket_view": {"issue_keys": "x", "title": "T"}})
    assert bad["ticket_view"]["issue_keys"] == []
