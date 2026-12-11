"""#2492 (playbook «Luồng 2 — chat», vận hành TADS-67604 / TADS-67617) — a chat turn routed to a
use case the intake workflow (WF-W1-01) hands tickets to, naming ONE ticket, goes through the intake
workflow: one confirm card with Monitor / PL, the early Monitor + Assignee write, then the use case
— never the use case on its own (which wrote the Monitor only after approval and asked Project /
Loại ticket again).

Red when reverted:
  * ``ticket_ref.find_one`` reads the one ticket key of a free-text turn ("INC 13.1 TADS-1 nhờ check");
  * ``ticket_ref.reroute`` offers the intake workflow only for a target among its steps'
    ``allowed_targets`` (data, no per-use-case code), never for another workflow / the intake / a
    non-workflow label / no or two tickets;
  * ``_intent_chat._route`` re-asks the gateway with that context when Stage A chose such a use
    case, and replaces a use case picked on a clarify card.
Synthetic hosts, keys and workflow ids only.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.intent import config as intent_config
from services.runtime.intent import ticket_ref
from services.runtime.intent.slot_derive_spec import parse
from services.runtime.intent.turn_context import ContextCandidate

JIRA = "jira.example.test"
INTAKE = "wf_intake.t1"
D_TICKET = {"into": "key", "projects": "FADS, TADS",
            "from_url": {"hosts_config": "jira", "path": ["/browse/{value}"]},
            "from_tool": [{"server": "jira", "tool": "jira_get_issue",
                           "args": {"issue_key": "{value}"}, "take": "/key", "verify": True}]}
DERIVE = parse(D_TICKET)
HOSTS = frozenset({JIRA})


@pytest.mark.parametrize(("text", "key"), [
    ("INC 13.1 TADS-67621 Compare Báo Cáo Quỹ nhờ team check giúp", "TADS-67621"),
    ("Nhờ kiểm tra TADS-7.", "TADS-7"),
    (f"xem giúp https://{JIRA}/browse/FADS-52331 với", "FADS-52331"),
    ("TADS-9 và lại TADS-9", "TADS-9"),                 # the same key twice is one ticket
])
def test_find_one_reads_the_ticket_of_a_free_text_turn(text, key):
    assert ticket_ref.find_one(text, DERIVE, HOSTS) == key


@pytest.mark.parametrize("text", ["INC-13.1 lệch quỹ", "TADS-1 và TADS-2", "OTHER-5 giúp em",
                                  "https://jira.other.test/browse/TADS-1", "", "lệch quỹ"])
def test_find_one_gives_nothing_otherwise(text):
    assert ticket_ref.find_one(text, DERIVE, HOSTS) is None


@pytest.fixture
def intake(monkeypatch):
    monkeypatch.setattr(intent_config, "ticket_intake_workflow", lambda tenant: INTAKE)
    monkeypatch.setattr(intent_config, "derive_hosts", lambda tenant, name: HOSTS)
    monkeypatch.setattr("services.runtime.intent.slot_derive.declared",
                        lambda conn, label, tenant_id: {"ticket": D_TICKET}
                        if label == f"workflow:{INTAKE}" else {})
    definition = {"steps": [{"id": "s07c_action", "params": {"allowed_targets": ["wf_uc_a", "wf_uc_b"]}},
                            {"id": "s07e", "params": {"allowed_targets": ["wf_fields"]}}]}
    monkeypatch.setattr("services.runtime.ai.surface_cowork.workflow_context",
                        lambda conn, wid, tenant: {"definition": definition} if wid == INTAKE else {})


def _reroute(target, text="INC 19.1 TADS-67604 huỷ cọc không chi tiền"):
    return ticket_ref.reroute(object(), tenant_id="t1", text=text, target=target)


def test_a_use_case_the_intake_routes_goes_through_it(intake):
    got = _reroute("workflow:wf_uc_a.t1")
    assert isinstance(got, ContextCandidate) and got.label == f"workflow:{INTAKE}"
    assert got.inputs == {"ticket": {"key": "TADS-67604"}}


def test_a_bare_workflow_id_is_read_as_its_label(intake):
    assert _reroute("wf_uc_a.t1") is not None  # plan.target spelled without the prefix


@pytest.mark.parametrize("target", ["workflow:wf_other.t1", f"workflow:{INTAKE}", "kb:hr", "status"])
def test_anything_else_routes_as_before(intake, target):
    assert _reroute(target) is None


def test_no_or_two_tickets_route_as_before(intake):
    assert _reroute("workflow:wf_uc_a.t1", "INC 19.1 huỷ cọc không chi tiền") is None
    assert _reroute("workflow:wf_uc_a.t1", "TADS-1 với TADS-2") is None


def test_the_intake_s_own_siblings_are_no_use_case(monkeypatch, intake):
    monkeypatch.setattr(intent_config, "ticket_intake_workflow", lambda tenant: "wf_ams_w1_01.t1")
    monkeypatch.setattr("services.runtime.intent.slot_derive.declared",
                        lambda conn, label, tenant_id: {"ticket": D_TICKET})
    definition = {"steps": [{"params": {"allowed_targets": ["wf_ams_inc_19_1", "wf_ams_w1_02"]}}]}
    monkeypatch.setattr("services.runtime.ai.surface_cowork.workflow_context",
                        lambda conn, wid, tenant: {"definition": definition})
    assert _reroute("workflow:wf_ams_inc_19_1.t1") is not None
    assert _reroute("workflow:wf_ams_w1_02.t1") is None  # W1-02 run with a ticket stays W1-02


def _stored_w1_01() -> dict:
    """WF-W1-01 as the seed STORES it: each ``skill_ref`` usage embedded the way
    ``skill_library.resolve_step`` does (library spec + ``apply_params``, ``params`` dropped),
    then ``loader.published_definition`` (handoff compile)."""
    from services.runtime.workforce_seed import load_pack
    from services.runtime.workforce_seed.loader import published_definition
    from services.runtime.workforce_seed.skill_library import apply_params

    library = {(d["skill_id"], d["version"]): d["spec"]
               for d in load_pack("library-workflow")["skills"]}
    pack = load_pack("ams-w1-ticket-coordination")
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")
    steps = []
    for step in wf["definition"]["steps"]:
        ref = step.get("skill_ref") or {}
        spec = library.get((ref.get("skill_id"), ref.get("version")))
        if spec is not None:
            step = {**{k: v for k, v in step.items() if k not in ("skill_ref", "params")},
                    "type": "ai_generated",
                    "config": {"skill_spec": apply_params(spec, step.get("params"), "t")}}
        steps.append(step)
    return published_definition(pack, wf, steps)


def test_the_stored_intake_definition_lists_its_use_cases(intake, monkeypatch):
    """CI (TADS-67604, after !815): the stored W1-01 has no ``params`` on its hand-off step —
    the list is in the compiled ``handoff`` step's ``inputs``. Red when only ``params`` is read."""
    definition = _stored_w1_01()
    hand = next(s for s in definition["steps"] if s["id"] == "s07c_action")
    assert hand["type"] == "handoff" and "params" not in hand
    assert "wf_ams_inc_19_1" in ticket_ref._intake_targets(definition)
    monkeypatch.setattr(intent_config, "ticket_intake_workflow", lambda tenant: "wf_ams_w1_01.t1")
    monkeypatch.setattr("services.runtime.intent.slot_derive.declared",
                        lambda conn, label, tenant_id: {"ticket": D_TICKET})
    monkeypatch.setattr("services.runtime.ai.surface_cowork.workflow_context",
                        lambda conn, wid, tenant: {"definition": definition})
    got = _reroute("workflow:wf_ams_inc_19_1.t1")
    assert got is not None and got.inputs == {"ticket": {"key": "TADS-67604"}}


def test_feature_off_routes_as_before(intake, monkeypatch):
    monkeypatch.setattr(intent_config, "ticket_intake_workflow", lambda tenant: None)
    assert _reroute("workflow:wf_uc_a.t1") is None


# ── _route ────────────────────────────────────────────────────────────────────

@pytest.fixture
def routed(monkeypatch):
    from services.runtime.intent import context as intent_context
    from services.runtime.intent import gateway as intent_gateway

    seen: list = []
    uc_plan = SimpleNamespace(kind="run_workflow", target="workflow:wf_uc_a.t1")  # compile_plan: the label

    def fake_turn(conn, **kw):
        seen.append(kw)
        if kw["context"] is None and kw["chosen_label"] is None:  # Stage A chose the use case
            return intent_gateway.GatewayOutcome(intent_gateway.OUTCOME_BLOCKED, plan=uc_plan,
                                                 reason="target_not_allowed")
        return intent_gateway.GatewayOutcome(intent_gateway.OUTCOME_BLOCKED,
                                             reason="target_not_allowed")

    monkeypatch.setattr(intent_gateway, "gateway_turn", fake_turn)
    monkeypatch.setattr(intent_context, "allowed_labels",
                        lambda *a, **k: intent_context.AllowedLabels(labels=()))
    monkeypatch.setattr(ticket_ref, "propose", lambda conn, tenant_id, text: None)
    return seen


def _route(text, chosen=None):
    from services.api import _intent_chat

    return _intent_chat._route(None, SimpleNamespace(username="u1"), "t1", text=text,
                               turn_id="turn_1", conversation_id=None, chosen_label=chosen)


def test_stage_a_s_use_case_is_asked_again_through_the_intake(routed, monkeypatch):
    found = ContextCandidate(f"workflow:{INTAKE}", INTAKE, {"ticket": {"key": "TADS-1"}})
    monkeypatch.setattr(ticket_ref, "reroute", lambda conn, tenant_id, text, target:
                        found if target == "workflow:wf_uc_a.t1" else None)
    _route("INC 19.1 TADS-1 huỷ cọc")
    assert len(routed) == 2 and routed[0]["context"] is None
    assert routed[1]["chosen_label"] is None and routed[1]["context"].propose() is found
    assert routed[1]["context"].request == ""  # the person already chose the work


def test_a_use_case_picked_on_the_clarify_card_is_replaced(routed, monkeypatch):
    found = ContextCandidate(f"workflow:{INTAKE}", INTAKE, {"ticket": {"key": "TADS-1"}})
    monkeypatch.setattr(ticket_ref, "reroute", lambda conn, tenant_id, text, target: found)
    _route("INC 19.1 TADS-1 huỷ cọc", chosen="workflow:wf_uc_a.t1")
    assert routed[0]["chosen_label"] is None  # first ask: the intake, not the pick
    assert routed[0]["context"].propose() is found and routed[0]["context"].request == ""


def test_a_refused_intake_keeps_the_use_case_outcome(monkeypatch):
    """A person who may run the use case but not the intake keeps the first outcome."""
    from services.runtime.intent import context as intent_context
    from services.runtime.intent import gateway as intent_gateway

    uc_plan = SimpleNamespace(kind="run_workflow", target="workflow:wf_uc_a.t1")
    calls: list = []

    def fake_turn(conn, **kw):
        calls.append(kw)
        if kw["context"] is None:
            return intent_gateway.GatewayOutcome(intent_gateway.OUTCOME_BLOCKED, plan=uc_plan,
                                                 reason="x")
        return intent_gateway.GatewayOutcome(intent_gateway.OUTCOME_BLOCKED,
                                             reason="target_not_allowed")

    monkeypatch.setattr(intent_gateway, "gateway_turn", fake_turn)
    monkeypatch.setattr(intent_context, "allowed_labels",
                        lambda *a, **k: intent_context.AllowedLabels(labels=()))
    monkeypatch.setattr(ticket_ref, "propose", lambda conn, tenant_id, text: None)
    monkeypatch.setattr(ticket_ref, "reroute", lambda conn, tenant_id, text, target:
                        ContextCandidate(f"workflow:{INTAKE}", INTAKE, {"ticket": {"key": "TADS-1"}}))
    out = _route("INC 19.1 TADS-1 huỷ cọc")
    assert len(calls) == 2
    assert out is not None and out[0]["data"]["intent"] == "workflow:wf_uc_a.t1"  # the use case's own card


def test_a_refused_intake_on_a_clarify_pick_runs_the_pick(monkeypatch):
    from services.runtime.intent import context as intent_context
    from services.runtime.intent import gateway as intent_gateway

    calls: list = []

    def fake_turn(conn, **kw):
        calls.append(kw)
        return intent_gateway.GatewayOutcome(intent_gateway.OUTCOME_BLOCKED, reason="target_not_allowed")

    monkeypatch.setattr(intent_gateway, "gateway_turn", fake_turn)
    monkeypatch.setattr(intent_context, "allowed_labels",
                        lambda *a, **k: intent_context.AllowedLabels(labels=()))
    monkeypatch.setattr(ticket_ref, "reroute", lambda conn, tenant_id, text, target:
                        ContextCandidate(f"workflow:{INTAKE}", INTAKE, {"ticket": {"key": "TADS-1"}}))
    _route("INC 19.1 TADS-1 huỷ cọc", chosen="workflow:wf_uc_a.t1")
    assert [c["chosen_label"] for c in calls] == [None, "workflow:wf_uc_a.t1"]
    assert calls[1]["context"] is None


def test_without_a_ticket_nothing_changes(routed, monkeypatch):
    monkeypatch.setattr(ticket_ref, "reroute", lambda conn, tenant_id, text, target: None)
    _route("INC 19.1 huỷ cọc không chi tiền")
    assert len(routed) == 1 and routed[0]["context"] is None


@pytest.mark.parametrize(("target", "wording"), [
    ("wf_ams_sr_23_1", "Kiểm tra thao tác"),
    ("wf_ams_sr_23_3", "Kiểm tra việc phát hành hóa đơn điện tử"),
])
def test_a_pasted_fads_ticket_goes_through_intake_for_the_order_dispatch(target, wording):
    definition = _stored_w1_01()
    dispatch = next(s for s in definition["steps"] if s["id"] == "s07c_order_action")
    assert dispatch["type"] == "handoff" and dispatch["inputs"]["allowed_targets"] == ["wf_ams_sr_23_1", "wf_ams_sr_23_3"]
    assert {"wf_ams_sr_23_1", "wf_ams_sr_23_3"} <= set(ticket_ref._intake_targets(definition))

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(intent_config, "ticket_intake_workflow", lambda tenant: "wf_ams_w1_01.fptshop")
        patch.setattr(intent_config, "derive_hosts", lambda tenant, name: HOSTS)
        patch.setattr("services.runtime.intent.slot_derive.declared",
                      lambda conn, label, tenant_id: {"ticket": D_TICKET})
        patch.setattr("services.runtime.ai.surface_cowork.workflow_context",
                      lambda conn, wid, tenant: {"definition": definition})
        for ref in ("FADS-98001", f"https://{JIRA}/browse/FADS-98001"):
            got = ticket_ref.reroute(object(), tenant_id="fptshop", text=f"{wording} {ref}",
                                     target=f"workflow:{target}.fptshop")
            assert got is not None and got.label == "workflow:wf_ams_w1_01.fptshop"
            assert got.inputs == {"ticket": {"key": "FADS-98001"}}


# ── #3077: the chat REFUSES a ticket of another chain (no run, no Jira read, no use case) ────

def test_3077_a_vads_ticket_on_fptshop_is_refused_with_the_right_chain(monkeypatch):
    from services.api import _intent_chat
    from services.runtime.intent import gateway as intent_gateway

    calls: list = []
    monkeypatch.setattr(intent_gateway, "gateway_turn", lambda conn, **kw: calls.append(kw))
    monkeypatch.setattr(ticket_ref, "other_chain", lambda conn, tenant_id, text:
                        ticket_ref.OtherChain("VADS-35416", "long_chau") if "VADS" in text else None)
    monkeypatch.setattr("services.runtime.tenant_registry.get_tenant",
                        lambda slug: {"sub_label": "FRT · Long Châu"})
    monkeypatch.setattr("services.runtime.intent.context.allowed_labels",
                        lambda *a, **k: pytest.fail("a refused ticket reads no labels"))
    for text in ("https://reqs.frt.vn/browse/VADS-35416", "VADS-35416"):
        out = _intent_chat._route(object(), SimpleNamespace(username="u1"), "fptshop", text=text,
                                  turn_id="turn_1", conversation_id=None, chosen_label=None)
        data = out[0]["data"]
        assert data["reply"] == ("Ticket VADS-35416 thuộc chuỗi Long Châu. Anh/chị đăng nhập bằng "
                                 "tài khoản Long Châu rồi dán lại ticket.")
        assert data["verdict"] == "abstained" and data["cards"][0]["card"] == "held"
    assert calls == []                                    # no gateway ⇒ no plan, no run

def test_3077_the_own_chain_ticket_still_reaches_the_gateway(monkeypatch):
    from services.api import _intent_chat
    from services.runtime.intent import context as intent_context
    from services.runtime.intent import gateway as intent_gateway

    calls: list = []

    def fake_turn(conn, **kw):
        calls.append(kw)
        return intent_gateway.GatewayOutcome(intent_gateway.OUTCOME_BLOCKED, reason="x")

    monkeypatch.setattr(intent_gateway, "gateway_turn", fake_turn)
    monkeypatch.setattr(ticket_ref, "other_chain", lambda conn, tenant_id, text: None)
    monkeypatch.setattr(ticket_ref, "propose", lambda conn, tenant_id, text: None)
    monkeypatch.setattr(ticket_ref, "reroute", lambda conn, tenant_id, text, target: None)
    monkeypatch.setattr(ticket_ref, "intake", lambda conn, tenant_id, text: None)
    monkeypatch.setattr(intent_context, "allowed_labels",
                        lambda *a, **k: intent_context.AllowedLabels(labels=()))
    _intent_chat._route(object(), SimpleNamespace(username="u1"), "fptshop", text="FADS-1",
                        turn_id="turn_1", conversation_id=None, chosen_label=None)
    assert len(calls) == 1
