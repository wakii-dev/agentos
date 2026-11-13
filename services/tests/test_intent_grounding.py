"""Name grounding in the Intent Gateway (overnight-debt-burndown S1: TD-0614 + the
four intent-golden misses of 2026-10-20 §2.3).

Each test is RED when the change it names is reverted:

* ``router.decide(names=…)`` — a progress question resolves to the workflow it
  NAMES, or to bare ``status`` when it names none (G-A);
* a command typed WITHOUT diacritics is grounded on folded tokens (G-B);
* a command opening with a back-office WORK verb (the class, not one word) is a
  command too, and a question opening with the same verb is not (G-C);
* near-duplicate workflow names ⇒ the gateway CLARIFIES with both, on the T0
  route and on the decision-tier path; a turn that separates them still routes
  (TD-0614).

Pure tests use plain candidates; the gateway tests use the suite's hash-mock
embedder (exact text ⇒ cosine 1.0) and a T1 double, like
``test_intent_chat_kinds.py``.
"""
from __future__ import annotations

import pytest

from services.runtime.intent import grounding, router
from services.runtime.intent import decision as t1
from services.runtime.intent import stage_b
from services.runtime.intent import gateway as intent_gateway
from services.runtime.intent.config import IntentSettings
from services.runtime.intent.schema_ddl import apply_to

S = IntentSettings()
TENANT = "fptshop"
OWNER = "finance.lead"
NAMES = {
    "wf_bank": "Đối soát sao kê ngân hàng",
    "wf_tax": "Đối soát hoá đơn cơ quan thuế",
    "wf_leave": "Tổng hợp đơn nghỉ phép",
}


def _c(label, sim):
    return router.Candidate(label=label, sim=sim)


# ── G-A: status granularity ──────────────────────────────────────────────────

def test_a_progress_question_that_names_a_workflow_gets_that_workflows_status():
    top = [_c("status", 0.93), _c("status:wf_leave", 0.925), _c("kb:default", 0.8)]
    decision = router.decide(top, S, question="sao kê chạy tới đâu rồi em", names=NAMES)
    assert (decision.decision, decision.label) == ("route", "status:wf_bank")


def test_a_progress_question_naming_no_workflow_gets_the_latest_runs():
    top = [_c("status:wf_leave", 0.93), _c("status", 0.925)]
    for text in ("check trang thai giup em voi", "trạng thái thế nào rồi em",
                 "tiến độ mấy việc tự động hôm nay sao rồi"):
        decision = router.decide(top, S, question=text, names=NAMES)
        assert decision.label == "status", text


# ── G-B: unaccented commands ─────────────────────────────────────────────────

def test_an_unaccented_command_is_grounded_on_the_accented_name():
    top = [_c("kb:default", 0.90), _c("workflow:wf_bank", 0.89), _c("status:wf_bank", 0.88)]
    decision = router.decide(top, S, question="chay quy trinh sao ke ngan hang",
                             names=NAMES)
    assert (decision.decision, decision.label, decision.reason) == (
        "route", "workflow:wf_bank", "name_grounded")


# ── G-C: the work-verb class ─────────────────────────────────────────────────

@pytest.mark.parametrize("text,target", [
    ("tổng hợp phép tháng trước luôn nhé", "workflow:wf_leave"),
    ("đối chiếu sao kê với sổ thu chi ngày 15 giùm em", "workflow:wf_bank"),
    ("tải hoá đơn trên cổng thuế rồi đối chiếu giúp em", "workflow:wf_tax"),
    ("em ơi tong hop don nghi phep thang nay", "workflow:wf_leave"),
])
def test_a_command_opening_with_a_work_verb_is_grounded(text, target):
    offered = [_c("kb:default", 0.90), _c("teach", 0.895)] + [
        _c(f"workflow:{wid}", 0.85) for wid in NAMES]
    decision = router.decide(offered, S, question=text, names=NAMES)
    assert (decision.decision, decision.label) == ("route", target)


def test_only_a_workflow_the_knn_offered_can_be_grounded():
    """RED when grounding reads every allowed name: "kiểm khớp tồn kho" shares more
    syllables with an example-less seed ("Kiểm kê … tồn kho") than with the workflow
    the kNN actually offered (held-out 2026-10-20 ho-042, a false run)."""
    names = {"wf_store": "Đối chiếu tồn kho cửa hàng",
             "wf_seed": "Usecase 4 — Kiểm kê biến động tồn kho"}
    top = [_c("workflow:wf_store", 0.93), _c("kb:default", 0.85)]
    decision = router.decide(top, S, question="Chạy kiểm khớp tồn kho các shop nhé.",
                             names=names)
    assert decision.label == "workflow:wf_store"


def test_shared_single_syllables_do_not_name_a_workflow():
    """"doanh SỐ … cửa HÀNG" is not "SỔ phụ ngân HÀNG" (held-out ho-048)."""
    names = {"wf_mb": "Đối soát sổ phụ ngân hàng MB"}
    assert grounding.named_workflow(
        "tính thưởng doanh số cuối quý cho cửa hàng trưởng", names) is None


@pytest.mark.parametrize("text", [
    "Tạo giúp chị một quy trình tự động tổng hợp chi phí các cửa hàng hằng tháng.",
    "Mình muốn thiết lập quy trình mới đối chiếu tồn kho giữa hai kho nhé.",
    "tao automation moi tinh thuong cuoi quy",
])
def test_a_creation_request_is_teach_never_a_grounded_run(text):
    """RED when creation verbs count as run commands (held-out ho-010/015/048)."""
    names = {"wf_cost": "Tổng hợp chi phí cửa hàng", "wf_stock": "Đối chiếu tồn kho cửa hàng"}
    top = [_c("workflow:wf_cost", 0.93), _c("workflow:wf_stock", 0.92), _c("teach", 0.80)]
    assert not grounding.is_command(text)
    assert router.decide(top, S, question=text, names=names).label == "teach"


@pytest.mark.parametrize("text,label", [
    ("Đối chiếu tồn kho cửa hàng đang ở bước nào rồi?", "status:wf_stock"),
    ("Lần chạy tồn kho vừa rồi có bị lỗi gì không em?", "status:wf_stock"),
    ("Có lần chạy nào đang chờ duyệt hoặc bị kẹt không em?", "status"),
])
def test_run_progress_frames_are_status_questions(text, label):
    """RED without the run-progress frames (held-out ho-008/028/039)."""
    names = {"wf_stock": "Đối chiếu tồn kho cửa hàng", "wf_pay": "Lập bảng lương tháng"}
    top = [_c("workflow:wf_stock", 0.93), _c("status:wf_stock", 0.925)]
    assert router.decide(top, S, question=text, names=names).label == label


def test_a_procedure_question_with_step_words_stays_a_question():
    from services.runtime.intent import mood

    assert not mood.asks_status("đối soát sao kê ngân hàng gồm những bước gì")


@pytest.mark.parametrize("text", [
    "tổng hợp đơn nghỉ phép thì cần chuẩn bị file nào ạ",
    "đối soát sao kê ngân hàng gồm những bước gì",
    "đối soát thuế có bắt buộc làm hằng tháng không",
    "tổng hợp nghỉ phép gửi cho ai vậy?",
    "dạy em cách tổng hợp đơn nghỉ phép",
])
def test_a_question_or_teach_request_opening_with_a_work_verb_is_never_grounded(text):
    assert not grounding.is_command(text)
    decision = router.decide([_c("kb:default", 0.95), _c("teach", 0.80)], S,
                             question=text, names=NAMES)
    assert not decision.label.startswith("workflow:")


def test_a_tie_between_two_names_is_not_grounded():
    names = {**NAMES, "wf_mb": "Đối soát sổ phụ ngân hàng MB"}
    assert grounding.named_workflow("chạy đối soát ngân hàng nha", names) is None


# ── TD-0614: near-duplicate names (pure) ─────────────────────────────────────

def test_near_duplicate_names_are_confusable_unless_the_turn_separates_them():
    names = {**NAMES, "wf_dup": "e2e-ui-mvgrcehu Đối soát sao kê"}
    assert grounding.confusable_with(
        "chạy quy trình đối soát sao kê", "wf_dup", ["wf_bank", "wf_tax"], names) == (
        "wf_bank",)
    assert grounding.confusable_with(
        "chạy đối soát sao kê ngân hàng", "wf_bank", ["wf_dup"], names) == ()
    # Different work that shares only the verb is not a near-duplicate.
    assert grounding.confusable_with(
        "chạy đối soát", "wf_bank", ["wf_tax"], NAMES) == ()


# ── TD-0614 through the gateway ──────────────────────────────────────────────

WF_A, WF_B = "wf_neardup_bank", "wf_neardup_copy"


class FakePrincipal:
    username = OWNER
    departments = ("finance",)
    tenant_id = TENANT
    roles = ("finance.operator",)
    groups = ("fin-ops",)
    domain = "finance"
    is_admin = False


@pytest.fixture
def intent_db(pg_conn):
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    with pg_conn.cursor() as cur:
        for wid, name in ((WF_A, "Đối soát sao kê ngân hàng"),
                          (WF_B, "e2e-ui-mvgrcehu Đối soát sao kê")):
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
                " visibility, status, definition_json) VALUES (%s, %s, %s, '', %s,"
                " 'tenant', 'published', '{\"inputs\": []}'::jsonb)"
                " ON CONFLICT (id) DO NOTHING", (wid, TENANT, name, OWNER))
    pg_conn.commit()
    return pg_conn


def _example(conn, label, text):
    from services.runtime.intent import events

    events.upsert_example(conn, tenant_id=TENANT, label=label, text=text,
                          embedding=router.embed(text))
    conn.commit()


def _turn(conn, text, monkeypatch, *, choose):
    def _choose(**kw):
        options = kw["options"]
        assert choose in options.values()
        return t1.T1Choice(label=choose, probs={choose: 0.99}, raw_mass=0.99,
                           calibrated=True, model="double", latency_ms=1.0,
                           symbol_map=dict(options))

    monkeypatch.setattr(t1, "choose_label", _choose)
    monkeypatch.setattr(t1, "wants_action", lambda **kw: 1.0)
    monkeypatch.setattr(stage_b, "tier_enabled", lambda: True)  # a deployed tier (R-0)
    # … switched on for the tenant (intent.decision_enabled, T-21; default off)
    from services.runtime.intent import config as intent_config_
    monkeypatch.setattr(intent_config_, "DEFAULT_DECISION_ENABLED", True)
    return intent_gateway.gateway_turn(conn, principal=FakePrincipal(),
                                       surface="kb_chat", text=text, tenant_id=TENANT)


def test_the_decision_tier_picking_one_of_two_near_duplicates_becomes_a_clarify(
        intent_db, monkeypatch):
    """T1 picked the copy with p≈0.99 (intent golden over the ingress, 2026-10-20,
    cr-033). Since R-fix (OQ-Rfix-1) the tier's pick is held by the effectful-margin
    rule itself — two runs within the margin are asked — before ``gateway._confusable``
    (which the T0 test below still pins). RED when Stage B's re-check is removed."""
    text = "chạy quy trình đối soát sao kê"
    _example(intent_db, f"workflow:{WF_A}", text)
    _example(intent_db, f"workflow:{WF_B}", text)
    outcome = _turn(intent_db, text, monkeypatch, choose=f"workflow:{WF_B}")
    assert outcome.outcome == "clarify" and outcome.reason == "effectful_margin"
    assert {f"workflow:{WF_A}", f"workflow:{WF_B}"} <= {o["label"] for o in outcome.options}
    assert outcome.plan is None


def test_a_confident_t0_route_to_one_of_two_near_duplicates_becomes_a_clarify(
        intent_db, monkeypatch):
    text = "làm đối soát sao kê hôm nay đi"
    _example(intent_db, f"workflow:{WF_B}", text)
    _example(intent_db, f"workflow:{WF_A}", "đối soát sao kê ngân hàng")
    outcome = _turn(intent_db, text, monkeypatch, choose=f"workflow:{WF_B}")
    assert outcome.outcome == "clarify" and outcome.reason == "near_duplicate"


def test_a_turn_that_separates_the_near_duplicates_still_routes(intent_db, monkeypatch):
    text = "chạy quy trình đối soát sao kê ngân hàng"
    _example(intent_db, f"workflow:{WF_A}", text)
    _example(intent_db, f"workflow:{WF_B}", text)
    outcome = _turn(intent_db, text, monkeypatch, choose=f"workflow:{WF_A}")
    assert outcome.outcome == "plan"
    assert outcome.plan.target == f"workflow:{WF_A}"


def test_a_pinned_choice_from_the_clarify_card_is_not_asked_again(intent_db, monkeypatch):
    monkeypatch.setattr(t1, "choose_label", lambda **kw: None)
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="kb_chat",
        text="chạy quy trình đối soát sao kê", tenant_id=TENANT,
        chosen_label=f"workflow:{WF_B}")
    assert outcome.outcome == "plan" and outcome.plan.target == f"workflow:{WF_B}"


def test_a_status_label_from_any_stage_is_resolved_by_what_the_turn_names():
    """RED when only the T0 mood path resolves status granularity: the decision tier
    picked bare ``status`` for a turn naming a workflow, and ``status:<id>`` for one
    naming none (held-out ho-028 / ho-039)."""
    from services.runtime.intent.context import AllowedLabels

    allowed = AllowedLabels(labels=(), names={"wf_pay": "Lập bảng lương tháng",
                                             "wf_stock": "Đối chiếu tồn kho cửa hàng"})
    assert intent_gateway._status_of(
        "status", "lần chạy bảng lương vừa rồi có lỗi không", allowed) == "status:wf_pay"
    assert intent_gateway._status_of(
        "status:wf_stock", "có lần chạy nào bị kẹt không em", allowed) == "status"


def test_an_effectful_pick_on_a_question_goes_through_the_mood_readout(monkeypatch):
    """RED when only the marker set triggers the mood readout: a question without one
    of its markers ("… ở bước nào rồi?") was routed to a RUN (held-out ho-008)."""
    from services.runtime.intent.context import AllowedLabels

    label = "workflow:wf_stock"
    monkeypatch.setattr(t1, "choose_label", lambda **kw: t1.T1Choice(
        label=label, probs={label: 0.99}, raw_mass=0.99, calibrated=True,
        model="double", latency_ms=1.0, symbol_map=dict(kw["options"])))
    asked: list = []
    monkeypatch.setattr(t1, "wants_action",
                        lambda **kw: asked.append(kw) or 0.1)
    from services.runtime.intent import stage_a, stage_a_decide

    short = (stage_a.Scored(label, 0.9, "task", 0.9, 0.9),
             # the run clears intent.effectful_margin, so the mood readout is what
             # must catch the question (a near-tie is held earlier: test_intent_router_rfix)
             stage_a.Scored("kb:default", 0.85, "question", 0.85, 0.85))
    resolution = stage_a_decide.Resolution(stage_a_decide.DECISION_T1, label, 0.9, 0.0,
                                           short, "ambiguous", "task")
    chosen, _src, _payload, clarify, _chips = intent_gateway._run_t1(
        None, resolution, AllowedLabels(labels=()),
        "tồn kho cửa hàng xử lý ở khâu nào rồi?", S, tenant_id="t")
    assert asked and chosen == "kb:default" and clarify is None
