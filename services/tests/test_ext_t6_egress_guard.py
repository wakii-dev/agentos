"""mcp-external-gateway T-6 — the outbound data guard (R-6) on a real PG clone.

One case per block reason, each asserting the block is metered and audited with its
reason; the approved-then-edited case; a guard endpoint error ⇒ blocked. The guard
model is doubled at its LLM seam (``engine._llm_service``), everything else is real:
redactor (NER required), data-class table, guard policy rows, ``approvals`` table.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime.ai.guard import engine
from services.runtime.tools import mcp_egress_guard as eg

TENANT = "t-ext6"
RUN = "run-ext6"
STEP = "reply"
PROFILE_DIR = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/vendor_profiles"


def _tool(vendor: str, tool: str) -> dict:
    with open(PROFILE_DIR / f"{vendor}.json", encoding="utf-8") as fh:
        return json.load(fh)["tools"][tool]


REPLY = eg.ToolEgressPolicy.from_profile_tool(_tool("meta-pages", "reply_comment"))
SEND_TEXT = eg.ToolEgressPolicy.from_profile_tool(_tool("meta-whatsapp", "send_text"))
SEND_TEMPLATE = eg.ToolEgressPolicy.from_profile_tool(_tool("meta-whatsapp", "send_template"))
MARKETING = "Cảm ơn anh chị đã quan tâm! Tuần này giảm 10% cho phụ kiện tại cửa hàng."


class _GuardLLM:
    def __init__(self, text: str = '{"label":"allow","category":"none"}', exc=None):
        self.text, self.exc, self.calls = text, exc, 0

    def complete(self, **_kw):
        self.calls += 1
        if self.exc is not None:
            raise self.exc
        return SimpleNamespace(text=self.text, model="test-guard", provider="openai_compat")


@pytest.fixture
def llm(monkeypatch):
    double = _GuardLLM()
    monkeypatch.setattr(engine, "_llm_service", lambda: double)
    monkeypatch.setattr(engine, "_redis", lambda: None)
    return double


@pytest.fixture
def db(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO workflows (id, tenant_id, name, definition_json) "
                    "VALUES ('wf-ext6', %s, 'Trả lời bình luận', '{}'::jsonb)", (TENANT,))
        cur.execute("INSERT INTO runs (run_id, tenant_id, workflow_id, status) "
                    "VALUES (%s, %s, 'wf-ext6', 'running')", (RUN, TENANT))
    pg_conn.commit()
    return pg_conn


class _Audit:
    def __init__(self):
        self.events: list[tuple[str, dict]] = []

    def __call__(self, event_type, payload):
        self.events.append((event_type, payload))


def _approve(conn, *, args, policy_tool=("meta-pages", "reply_comment"), decided_by="hr.lead",
             untrusted=(), approval_id="ap-1", step_id=STEP):
    server, tool = policy_tool
    binding = eg.approval_binding(step_id=step_id, server_key=server, tool_name=tool,
                                  arguments=args, untrusted_sources=untrusted)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO approvals (approval_id, run_id, step_id, approver_role, status, "
            "payload_json, decided_by, decided_at, created_at) "
            "VALUES (%s, %s, 'approve', 'lead', 'approved', %s::jsonb, %s, NOW(), NOW())",
            (approval_id, RUN, json.dumps({eg.BINDINGS_KEY: [binding]}), decided_by))
    conn.commit()


def _req(args=None, *, policy=REPLY, classes=("marketing_public",), server="meta-pages",
         tool="reply_comment", **kw) -> eg.EgressRequest:
    args = {"comment_id": "CMT-1001_2002", "text": MARKETING} if args is None else args
    return eg.EgressRequest(tenant_id=TENANT, server_key=server, tool_name=tool,
                            arguments=args, policy=policy, data_classes=tuple(classes),
                            delegation_level=kw.pop("level", "L3"), run_id=RUN, step_id=STEP,
                            **kw)


def _blocked_count(stage: str, reason: str) -> float:
    return eg.GUARD_BLOCKS.labels(stage=stage, reason=reason)._value.get()


def _assert_blocked(conn, req, stage, reason) -> eg.EgressBlocked:
    audit = _Audit()
    before = _blocked_count(stage, reason)
    with pytest.raises(eg.EgressBlocked) as exc:
        eg.enforce_egress(conn, req, audit=audit)
    assert (exc.value.stage, exc.value.reason) == (stage, reason)
    assert _blocked_count(stage, reason) == before + 1
    assert [e for e, _ in audit.events] == [eg.AUDIT_EVENT_BLOCKED]
    payload = audit.events[0][1]
    assert (payload["stage"], payload["reason"]) == (stage, reason)
    assert payload["content_hash"] == eg.egress_content_hash(req.server_key, req.tool_name,
                                                             req.arguments)
    assert MARKETING not in json.dumps(payload, ensure_ascii=False)  # no content in audit
    return exc.value


# ── allow paths ──────────────────────────────────────────────────────────────
def test_public_marketing_reply_with_bound_human_approval_leaves(db, llm):
    req = _req()
    _approve(db, args=req.arguments)
    decision = eg.enforce_egress(db, req, audit=_Audit())
    assert decision.approval_id == "ap-1" and decision.approved_by == "hr.lead"
    assert decision.guard_checked and llm.calls == 1
    assert decision.audit_fields["data_classes"] == ["marketing_public"]


def test_direct_message_may_carry_the_recipients_own_number(db, llm):
    args = {"to": "84901234567", "text": "Đơn của anh chị (SĐT 0901234567) đã sẵn sàng."}
    req = _req(args, policy=SEND_TEXT, server="meta-whatsapp", tool="send_text",
               classes=("order", "marketing_public"), recipient_args=("to",))
    _approve(db, args=args, policy_tool=("meta-whatsapp", "send_text"))
    assert eg.enforce_egress(db, req, audit=_Audit()).approval_id == "ap-1"


def test_trusted_low_level_write_without_audience_needs_no_approval(db, llm):
    policy = eg.ToolEgressPolicy(audience="none", egress_classes=("marketing_public",))
    req = _req({"campaign_id": "C-1", "status": "DISABLE"}, policy=policy, level="L1",
               server="tiktok-ads", tool="update_campaign_status")
    decision = eg.enforce_egress(db, req, audit=_Audit())
    assert decision.approval_id is None
    assert not eg.needs_approval(req)
    assert eg.needs_approval(_req(policy=policy, level="L1", untrusted_sources=("read",)))


# ── one case per block reason ────────────────────────────────────────────────
@pytest.mark.parametrize("classes,reason", [
    ((), "unclassified"),
    (("marketing_public", "sales_data"), "internal_only"),
    (("internal_only",), "internal_only"),
    (("salary_data",), "sensitive_class"),
    (("customer_personal_data",), "personal_class"),
    (("purchase_order_x",), "unknown_class"),
])
def test_data_class_blocks(db, llm, classes, reason):
    _assert_blocked(db, _req(classes=classes), eg.STAGE_DATA_CLASS, reason)
    assert llm.calls == 0  # stopped before the content guard


def test_class_not_in_the_tools_egress_classes_is_blocked(db, llm):
    policy = eg.ToolEgressPolicy(audience="none", egress_classes=())
    _assert_blocked(db, _req(policy=policy), eg.STAGE_DATA_CLASS, "class_not_allowed")


def test_consent_tool_without_consent_ref_is_blocked(db, llm):
    args = {"to": "84901234567", "template_name": "promo_t11", "language_code": "vi"}
    req = _req(args, policy=SEND_TEMPLATE, server="meta-whatsapp", tool="send_template",
               recipient_args=("to",))
    _assert_blocked(db, req, eg.STAGE_CONSENT, "consent_missing")


@pytest.mark.parametrize("text", [
    "Liên hệ chị Lan qua 0912345678 để nhận quà",
    "Gửi email cho khach.a@example.com nhé",
    "Khách CCCD 079123456789 đã nhận thưởng",
])
def test_public_text_with_an_identifier_is_blocked(db, llm, text):
    req = _req({"comment_id": "CMT-1", "text": text})
    _assert_blocked(db, req, eg.STAGE_REDACTOR, "personal_identifier")


def test_direct_message_with_another_persons_number_is_blocked(db, llm):
    args = {"to": "84901234567", "text": "Số của khách trước là 0987654321."}
    req = _req(args, policy=SEND_TEXT, server="meta-whatsapp", tool="send_text",
               classes=("order",), recipient_args=("to",))
    _assert_blocked(db, req, eg.STAGE_REDACTOR, "foreign_identifier")


def test_redactor_fault_blocks(db, llm, monkeypatch):
    from services.runtime.ai.redactor import Redactor

    def _boom(*_a, **_k):
        raise RuntimeError("ner down")

    monkeypatch.setattr(Redactor, "redact", _boom)
    _assert_blocked(db, _req(), eg.STAGE_REDACTOR, "redactor_error")


def test_guard_block_names_the_policy_group(db, llm):
    llm.text = '{"label":"block","category":"confidential"}'
    blocked = _assert_blocked(db, _req(), eg.STAGE_GUARD, "confidential")
    assert blocked.detail["category"] == "confidential"


def test_guard_endpoint_error_blocks(db, llm):
    llm.exc = ConnectionError("guard endpoint down")
    _assert_blocked(db, _req(), eg.STAGE_GUARD, "guard_error")


def test_unparseable_guard_verdict_blocks(db, llm):
    llm.text = "ờ thì chắc là được"
    _assert_blocked(db, _req(), eg.STAGE_GUARD, "guard_error")


def test_no_approval_blocks(db, llm):
    _assert_blocked(db, _req(), eg.STAGE_APPROVAL, "approval_missing")


def test_system_auto_approval_is_not_enough(db, llm):
    req = _req()
    _approve(db, args=req.arguments, decided_by="system:policy")
    _assert_blocked(db, req, eg.STAGE_APPROVAL, "approval_not_human")


def test_content_edited_after_approval_is_blocked(db, llm):
    approved = {"comment_id": "CMT-1001_2002", "text": MARKETING}
    _approve(db, args=approved)
    edited = {**approved, "text": MARKETING + " Inbox để nhận mã giảm thêm."}
    blocked = _assert_blocked(db, _req(edited), eg.STAGE_APPROVAL, "content_changed")
    assert blocked.detail["approval_id"] == "ap-1"


def test_untrusted_lineage_needs_a_flagged_approval(db, llm):
    req = _req(untrusted_sources=("read_comments",))
    _approve(db, args=req.arguments, untrusted=())  # card did not show the flag
    _assert_blocked(db, req, eg.STAGE_APPROVAL, "approval_unflagged")


def test_unreadable_approvals_block(db, llm, monkeypatch):
    def _fail(*_a, **_k):
        raise OSError("db gone")

    monkeypatch.setattr(eg, "load_approval_evidence", _fail)
    _assert_blocked(db, _req(), eg.STAGE_APPROVAL, "approval_unreadable")


def test_unexpected_fault_blocks(db, llm, monkeypatch):
    monkeypatch.setattr(eg, "_check_consent", lambda _r: 1 / 0)
    _assert_blocked(db, _req(), eg.STAGE_INTERNAL, "guard_fault")


def test_a_failing_audit_never_turns_a_block_into_a_pass(db, llm):
    def _audit(*_a):
        raise RuntimeError("audit down")

    with pytest.raises(eg.EgressBlocked):
        eg.enforce_egress(db, _req(classes=()), audit=_audit)


# ── contract pieces ──────────────────────────────────────────────────────────
def test_profile_policy_reads_audience_classes_consent_and_id_args():
    assert REPLY.audience == "public" and REPLY.egress_classes == ("marketing_public",)
    assert "comment_id" in REPLY.id_args
    assert SEND_TEMPLATE.requires_consent and SEND_TEMPLATE.audience == "direct"
    assert eg.ToolEgressPolicy.from_profile_tool({"audience": "weird"}).audience == "public"


def test_content_hash_is_canonical_and_covers_every_argument():
    a = eg.egress_content_hash("s", "t", {"x": 1, "y": "a"})
    assert a == eg.egress_content_hash("s", "t", {"y": "a", "x": 1})
    assert a != eg.egress_content_hash("s", "t", {"x": 1, "y": "b"})
    assert a.startswith("sha256:")


def test_approval_evidence_matches_only_this_step(db):
    _approve(db, args={"text": "x"}, step_id="other")
    assert eg.load_approval_evidence(db, run_id=RUN, step_id=STEP) == []
    _approve(db, args={"text": "x"}, approval_id="ap-2")
    rows = eg.load_approval_evidence(db, run_id=RUN, step_id=STEP)
    assert [r["approval_id"] for r in rows] == ["ap-2"]


# ── auto-approve rule (spec auto-approve-and-access-confirmation, owner 2026-11-03) ──
def _auto_approve(conn, req, *, on_behalf_of="hr.lead", flag=True, editable=False):
    """An approval decided ``system:auto`` by a rule; the run definition's approval step
    ``approve`` carries (or not) the ``auto_approve_allowed`` allowlist flag."""
    step = {"id": "approve", "type": "approval"}
    if flag:
        step["auto_approve_allowed"] = True
    if editable:
        step["editable_inputs"] = ["text"]
    definition = {"steps": [step, {"id": STEP, "type": "mcp_call", "depends_on": ["approve"]}]}
    with conn.cursor() as cur:
        cur.execute("UPDATE workflows SET definition_json = %s::jsonb WHERE id = 'wf-ext6'",
                    (json.dumps(definition),))
    conn.commit()
    _approve(conn, args=req.arguments, decided_by="system:auto")
    if on_behalf_of is not None:
        with conn.cursor() as cur:
            cur.execute("UPDATE approvals SET payload_json = payload_json || %s::jsonb "
                        "WHERE approval_id = 'ap-1'",
                        (json.dumps({"on_behalf_of": on_behalf_of}),))
        conn.commit()


def test_rule_auto_approval_on_behalf_of_a_person_on_a_flagged_step_leaves(db, llm):
    req = _req()
    _auto_approve(db, req)
    decision = eg.enforce_egress(db, req, audit=_Audit())
    assert decision.approval_id == "ap-1"


@pytest.mark.parametrize("kw", [
    {"on_behalf_of": None}, {"on_behalf_of": ""}, {"flag": False}, {"editable": True}])
def test_rule_auto_approval_without_person_or_flag_is_not_human(db, llm, kw):
    req = _req()
    _auto_approve(db, req, **kw)
    _assert_blocked(db, req, eg.STAGE_APPROVAL, "approval_not_human")


def test_policy_decision_with_on_behalf_of_on_a_flagged_step_is_still_not_human(db, llm):
    req = _req()
    _auto_approve(db, req)
    with db.cursor() as cur:
        cur.execute("UPDATE approvals SET decided_by = 'system:policy'")
    db.commit()
    _assert_blocked(db, req, eg.STAGE_APPROVAL, "approval_not_human")
