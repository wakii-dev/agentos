"""R6-I — the R6b recipient policy reaches every door that composes or stores a recipient,
and the analyzer's data source may carry a grounded ``target_url`` (R6c rule 2's data).

Red when removed:
* ``analyze_requirement`` grounds with the TENANT's policy (tenant data / the requester's
  own domain), not the closed default — a same-domain colleague named in the text is kept;
  an outside one is dropped; the requester's address is one policy domain;
* ``chat_requirement_change.prepare_analysis`` does the same on a chat refine;
* the teach activation door refuses an outside extra recipient BEFORE any workflow exists,
  with the coded ``recipient_domain_not_allowed`` 422;
* a data source ``target_url`` survives grounding only when the person wrote its host.
"""
from __future__ import annotations

import pytest

import services.runtime.ai.job_analyzer as ja
from services.runtime.ai._analysis_grounding import ground_analysis
from services.runtime.notify_recipient_policy import set_domains
from services.tests.test_teach_rec_s2l_activation import (  # noqa: F401 - fixtures
    _activate, _env, _patch, _session, activation, client, headers,
)
from services.tests.test_teach_rec_map_param_sets import ROWS
from services.tests.test_teach_rec_map_compile import MAP_ID

TENANT_A = "fptshop"
MATE, EVIL = "dong.nghiep@corp.test", "intruder@evil.test"
TEXT = (f"Tải danh sách đơn tháng trước rồi gửi kết quả cho {MATE} qua FPT Chat.\n"
        f"Gửi thêm cho {EVIL}.")


def _answer() -> dict:
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Đơn hàng",
            "data_sources": [{"name": "Đơn hàng", "type": "file", "role": "input",
                              "access_method": "upload", "description": "File đơn"}],
            "business_rules": [], "decision_points": [], "human_gates": [],
            "notify": {"requested": True, "recipients": [MATE, EVIL],
                       "quote": "gửi kết quả"},
            "detailed_operations": [{"kind": "fetch", "description": "tải",
                                     "quote": "Tải danh sách đơn tháng trước"}]}


def _analyze(monkeypatch, **kw) -> dict:
    monkeypatch.setenv("LLM_MOCK", "0")
    monkeypatch.setattr(ja, "_call_llm", lambda *_a: _answer())
    result = ja.analyze_requirement(TEXT, llm=object(), mock=False, **kw)
    assert result["ok"] is True, result.get("error")
    return result["data"]["analysis"]


def _store():
    from services.runtime.store import Store
    return Store()


def test_analyzer_grounds_recipients_with_the_tenant_policy(monkeypatch):
    set_domains(_store(), TENANT_A, ["corp.test"])
    analysis = _analyze(monkeypatch, tenant_id=TENANT_A)
    assert analysis["notify"]["recipients"] == [MATE]
    assert analysis["grounding"]["recipient_policy"]["source"] == "tenant"


def test_analyzer_requesters_domain_is_a_policy_domain(monkeypatch):
    analysis = _analyze(monkeypatch, tenant_id="long_chau", owner_email="boss@corp.test")
    assert analysis["notify"]["recipients"] == [MATE]
    assert analysis["grounding"]["recipient_policy"]["source"] == "tenant_users"


def test_analyzer_without_tenant_or_owner_is_closed(monkeypatch):
    analysis = _analyze(monkeypatch, tenant_id="")
    assert analysis["notify"]["recipients"] == []
    assert analysis["grounding"]["recipient_policy"]["source"] == "unknown"


def test_unreadable_policy_is_closed_not_open(monkeypatch):
    from services.runtime import notify_recipient_policy as rp

    def boom(*_a, **_k):
        raise RuntimeError("db down")

    monkeypatch.setattr(rp, "for_tenant", boom)
    assert rp.for_tenant_or_closed(TENANT_A, owner_emails=["a@corp.test"]).source == "unknown"


def test_chat_refine_grounds_recipients_with_the_tenant_policy():
    from services.runtime.ai.chat_requirement_change import prepare_analysis

    set_domains(_store(), TENANT_A, ["corp.test"])
    snapshot, _ = ground_analysis(_answer(), TEXT)
    sess = {"analysis": snapshot, "typed_description": TEXT, "chat_history": []}
    analysis, error = prepare_analysis({"analysis": _answer()}, sess, TENANT_A, "", ())
    assert error is None
    assert analysis["notify"]["recipients"] == [MATE]


def test_activation_refuses_an_outside_extra_before_anything_is_created(
        client, headers, activation):  # noqa: F811 - pytest fixtures
    seen, worker = activation
    sid = _session()
    _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": ROWS}},
                                  "notifyExtras": ["ke.toan@corp.test", EVIL]})
    resp = _activate(client, headers, sid, worker)
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["part"] == "notifyExtras"
    assert [e["type"] for e in body["param_errors"]] == ["recipient_domain_not_allowed"]
    assert EVIL not in resp.text                  # the refusal never echoes the address
    assert seen["calls"] == 0                     # no workflow was created


@pytest.mark.parametrize(("text", "kept"), [
    ("Mở https://Portal.Example.test/login tải file doanh thu.", True),
    ("Mở cổng doanh thu tải file.", False),
])
def test_source_target_url_is_kept_only_when_the_person_wrote_its_host(text, kept):
    analysis = {"data_sources": [{"name": "Doanh thu", "type": "api", "role": "input",
                                  "access_method": "device_recording", "description": "x",
                                  "target_url": "https://portal.example.test/"}],
                "detailed_operations": []}
    out, events = ground_analysis(analysis, text)
    assert ("target_url" in out["data_sources"][0]) is kept
    assert any("source address" in e for e in events) is (not kept)
