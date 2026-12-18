"""The chat approval card says whether THIS viewer may decide (spec chat-inline-approval R-2).

The answer comes from ``decide``'s own gates (``routes_approvals.decide_refusal``), is never
stored, and a settled approval shows its final state on reload. Pure: rows shaped like
``Store``, the route's real gates, no database.
"""
from __future__ import annotations

import pytest

from services.api import _approval_cross_tenant, _kb_chat_viewer, config_flags, routes_approvals
from services.api import routes_runs
from services.api import routes_runs_views
from services.api.auth import Principal
from services.runtime.ai import chat_card_schema, chat_cards, chat_run_followup, kb_run_message
from services.runtime.ai.chat_run_followup import compose
from services.runtime.workers import membership
from services.tests.test_chat_run_chain import _approval, _run, _Store

APPROVER = "ams.approver.one"
RUN = "run_child"


def _who(name: str = APPROVER, roles: tuple = ("finance.approver",),
         tenant: str = "fptshop") -> Principal:
    return Principal(username=name, email="", name="", roles=list(roles), groups=[],
                     tenant_id=tenant)


def _child(**extra) -> dict:
    run = _run(RUN, "awaiting_approval", parent="run_parent", **extra)
    run["inputs_json"] = {"chain": "fptshop"}
    return run


@pytest.fixture()
def store(monkeypatch):
    double = _Store(_child(), approvals=(_approval(RUN),))
    double.approvals[0]["approver_role"] = "finance.approver"
    for module in (routes_runs, routes_runs_views, routes_approvals):
        monkeypatch.setattr(module, "_get_store", lambda: double)
    monkeypatch.setattr(membership, "may_decide", lambda s, p, *, run_id="", worker_id=None, assigned_sub=None:
                        membership.Decision(True, "legacy_no_approvers"))
    # C-3: the card is also gated by the list rule (``visible_to``); the worker has no approvers
    monkeypatch.setattr(membership, "decidable_run_ids", lambda target, p, run_ids: set(run_ids))
    # the per-tenant flag reads the app's DB; its default is what these tests are about
    monkeypatch.setattr(config_flags, "rbac_parameterized_enabled", lambda tenant_id=None: False)
    monkeypatch.setattr(routes_runs_views, "_workflow_owner_of_unattended_run", lambda run: "")
    # decide's cross-tenant gate (#1973/#1984) reads the DB: the viewers here work only in
    # their home tenant and no worker names them by user (as membership above says).
    monkeypatch.setattr(_approval_cross_tenant, "_work_tenants", lambda s, sub: [])
    monkeypatch.setattr(_approval_cross_tenant, "named_approver_run_ids", lambda s, p, ids: set())
    return double


def _stored_card(run_id: str = RUN) -> dict:
    return chat_cards.approval_from_row(_approval(run_id))


def _one(store, who) -> dict:
    (card,) = _kb_chat_viewer.viewer_cards([_stored_card()], who, store=store)
    return card


def test_a_person_the_decide_route_accepts_may_decide(store):
    card = _one(store, _who())
    assert card["can_decide"] is True and card["blocked_reason"] is None
    assert card["approval_id"] == "appr_1" and card["run_id"] == RUN


def test_role_missing_is_read_only_with_a_reason(store):
    card = _one(store, _who("ams.staff", roles=("finance.staff",)))
    assert card["can_decide"] is False and "chưa có quyền duyệt" in card["blocked_reason"]


def test_the_approval_role_of_the_step_is_enforced(store):
    store.approvals[0]["approver_role"] = "ams.approver"     # a platform role this viewer lacks
    card = _one(store, _who())
    assert card["can_decide"] is False and "'ams.approver'" in card["blocked_reason"]


def test_the_initiator_of_a_direct_run_cannot_decide_it(store):
    store.rows[RUN]["initiator"] = APPROVER
    card = _one(store, _who())
    assert card["can_decide"] is False and "không thể tự duyệt" in card["blocked_reason"]


def test_the_person_chatting_may_decide_a_handoff_child(store):
    """B 06/11: a hand-off child's initiator is ``handoff``, so the separation-of-duties gate
    does not stop the person who chatted. A direct run (test above) still does."""
    assert store.rows[RUN]["initiator"] == "handoff"
    assert _one(store, _who())["can_decide"] is True


def test_an_assigned_approver_elsewhere_makes_it_read_only(store, monkeypatch):
    monkeypatch.setattr(membership, "may_decide", lambda s, p, *, run_id="", worker_id=None, assigned_sub=None:
                        membership.Decision(False, "approver_not_assigned",
                                            "phiếu này thuộc người duyệt được giao của nhân viên số"))
    card = _one(store, _who())
    assert card["can_decide"] is False and "người duyệt được giao" in card["blocked_reason"]


def test_another_tenant_is_read_only_and_says_nothing_internal(store):
    card = _one(store, _who(tenant="long_chau"))
    assert card["can_decide"] is False
    assert card["blocked_reason"] == routes_approvals._NOT_YOURS  # noqa: SLF001


@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_a_settled_card_shows_its_final_state_on_reload(store, status):
    """The row in the transcript still says ``pending``. RED when the card is not rebuilt
    from the live row: the button would come back after the decision."""
    store.approvals[0].update(status=status, decided_by="ai.do", decided_at="2026-11-06T03:00:00",
                              comment="Đủ điều kiện")
    card = _one(store, _who())
    assert card["state"] == status and card["decided_by"] == "ai.do"
    assert card["can_decide"] is False and card["blocked_reason"] is None
    assert card["comment"] == "Đủ điều kiện"


def test_a_withdrawn_or_missing_approval_is_read_only(store):
    store.approvals[0]["status"] = "withdrawn"
    assert _one(store, _who())["can_decide"] is False
    store.approvals.clear()
    assert _one(store, _who())["blocked_reason"] == _kb_chat_viewer._GONE  # noqa: SLF001


def test_a_gate_that_cannot_answer_fails_closed_and_the_card_still_renders(store, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("db down: postgres://secret")

    monkeypatch.setattr(routes_approvals, "decide_refusal", boom)
    card = _one(store, _who())
    assert card["can_decide"] is False and "postgres" not in card["blocked_reason"]


def test_can_decide_never_leaks_across_viewers_or_into_the_row(store):
    """The same stored card, two viewers, two answers; the stored card stays clean. RED when
    the answer is written into ``next_step`` or the overlay mutates the row."""
    stored = {"id": "m1", "role": "assistant", "next_step": {
        "run_id": RUN, "kind": "run_follow", "phase": "awaiting_approval",
        "cards": [_stored_card()]}}
    yes = _kb_chat_viewer.with_viewer_state([stored], _who())[0]
    no = _kb_chat_viewer.with_viewer_state([stored], _who("ams.staff", ("finance.staff",)))[0]
    assert yes["next_step"]["cards"][0]["can_decide"] is True
    assert no["next_step"]["cards"][0]["can_decide"] is False
    assert "can_decide" not in stored["next_step"]["cards"][0]


def test_a_composed_message_stores_nothing_about_a_viewer(store):
    message = compose(run=store.rows[RUN], steps=[], definition={}, name="N",
                      approval_card=_stored_card(), guard=lambda t: None)
    blob = str(kb_run_message.envelope(message))
    assert "can_decide" not in blob and "blocked_reason" not in blob


def test_a_message_without_run_cards_costs_no_read(monkeypatch):
    def boom():
        raise AssertionError("no store for a plain KB answer")

    monkeypatch.setattr(routes_approvals, "_get_store", boom)
    plain = [{"id": "m1", "role": "assistant", "next_step": None}, {"id": "m2", "role": "user"}]
    assert _kb_chat_viewer.with_viewer_state(plain, _who()) == plain


def test_a_waiting_status_follows_the_run_after_the_decision(store):
    """Approved, then the run parks for the approver's PAT: without this the reload still says
    "đang chờ duyệt". Only a ``run_follow`` row moves; the reason stays with the result row."""
    status = chat_cards.run_status(run_id=RUN, workflow_id="wf", phase="awaiting_approval")
    store.rows[RUN].update(status="awaiting_login", error="Anh/chị chưa đăng ký PAT Jira.")
    row = {"next_step": {"run_id": RUN, "kind": "run_follow", "phase": "awaiting_approval",
                         "cards": [status]}}
    (live,) = _kb_chat_viewer.with_viewer_state([row], _who())
    card = live["next_step"]["cards"][0]
    assert card["phase"] == "awaiting_login" and card["degraded_reason"] is None
    assert live["next_step"]["phase"] == "awaiting_approval"  # the poll rule keeps its input
    result = {"next_step": {**row["next_step"], "kind": "run_result"}}
    assert _kb_chat_viewer.with_viewer_state([result], _who())[0]["next_step"]["cards"] == [status]


def test_the_viewer_fields_are_optional_and_typed_in_the_contract():
    """Additive: a stored card without them is valid; a wrong type is refused."""
    bare = _stored_card()
    assert "can_decide" not in bare
    with_fields = chat_cards.approval_for_viewer(bare, can_decide=True, blocked_reason=None)
    assert chat_card_schema.validate_card(with_fields)["can_decide"] is True
    with pytest.raises(chat_card_schema.CardSchemaError):
        chat_card_schema.validate_card({**bare, "can_decide": "yes"})
    required = chat_card_schema.card_schema("approval")["required"]
    assert "can_decide" not in required and "blocked_reason" not in required


def test_the_decide_route_itself_is_the_gate_that_was_read(store):
    """No new decide route (R-3), and the read side calls the route's own gate."""
    paths = [r.path for r in routes_approvals.router.routes if "decide" in r.path]
    assert paths == ["/approvals/{approval_id}/decide"]
    import inspect
    assert "_decidable(" in inspect.getsource(routes_approvals.decide_refusal)


def _follow_row(status: str = "running", *cards, **extra) -> dict:
    card = chat_cards.run_status(run_id=RUN, workflow_id="wf", phase=status)
    return {"role": "assistant", "verdict": "answered", **extra, "next_step": {
        "run_id": RUN, "kind": "run_follow", "phase": status, "cards": [card, *cards]}}


def _kinds(message: dict) -> list[str]:
    return [c["card"] for c in message["next_step"]["cards"]]


def test_a_run_that_parked_after_its_row_was_written_still_gets_the_button(store):
    """The relay window closed (or the parent's hook wrote the row) while the child ran; nothing
    writes on a park. RED when only stored cards are overlaid: "chờ duyệt", no way to decide."""
    (live,) = _kb_chat_viewer.with_viewer_state([_follow_row("running")], _who())
    assert _kinds(live) == ["run_status", "approval"]
    card = live["next_step"]["cards"][1]
    assert card["approval_id"] == "appr_1" and card["can_decide"] is True
    assert live["next_step"]["cards"][0]["phase"] == "awaiting_approval"


def test_a_late_card_goes_through_the_same_gates(store):
    (live,) = _kb_chat_viewer.with_viewer_state([_follow_row()], _who("ams.staff", ("finance.staff",)))
    assert live["next_step"]["cards"][1]["can_decide"] is False


def test_a_second_approval_of_the_same_run_gets_its_own_card(store):
    """RED when any approval card is taken to mean "already shown"."""
    first = chat_cards.approval_from_row(_approval(RUN))
    store.approvals[0].update(status="approved", decided_by="ai.do")
    store.approvals.append({**_approval(RUN, "appr_2"), "approver_role": "finance.approver"})
    (live,) = _kb_chat_viewer.with_viewer_state([_follow_row("awaiting_approval", first)], _who())
    states = {c["approval_id"]: (c["state"], c["can_decide"])
              for c in live["next_step"]["cards"] if c["card"] == "approval"}
    assert states == {"appr_1": ("approved", False), "appr_2": ("pending", True)}


def test_a_shown_pending_card_costs_no_extra_read_and_is_not_doubled(store, monkeypatch):
    def boom(*a, **kw):
        raise AssertionError("no list read when the pending card is on the row")

    monkeypatch.setattr(store, "list_approvals", boom)
    row = _follow_row("awaiting_approval", _stored_card())
    assert _kinds(_kb_chat_viewer.with_viewer_state([row], _who())[0]) == ["run_status", "approval"]


def test_a_held_message_or_a_result_row_never_gains_a_card(store):
    held = _follow_row("running", verdict="abstained")
    assert _kinds(_kb_chat_viewer.with_viewer_state([held], _who())[0]) == ["run_status"]
    result = _follow_row("running")
    result["next_step"]["kind"] = "run_result"
    assert _kinds(_kb_chat_viewer.with_viewer_state([result], _who())[0]) == ["run_status"]


def test_a_refused_run_reads_as_refused_on_the_transcript(store):
    """The reject path on reload. RED when the live status falls back to "Xong việc."."""
    store.rows[RUN].update(status="succeeded", outcome="rejected")
    store.approvals[0].update(status="rejected", decided_by="ai.do")
    (live,) = _kb_chat_viewer.with_viewer_state([_follow_row("awaiting_approval")], _who())
    card = live["next_step"]["cards"][0]
    assert card["phase"] == "succeeded" and card["status_text"] == chat_cards.REJECTED_TEXT


def test_after_a_partial_signature_the_card_says_so_instead_of_offering_it_again(store):
    """A second approve is a no-op (``compute_decision``). RED when the button comes back."""
    store.approvals[0].update(signatures=[{"approver": APPROVER, "decision": "approved"}])
    card = _one(store, _who())
    assert card["state"] == "pending" and card["can_decide"] is False
    assert card["blocked_reason"] == _kb_chat_viewer._SIGNED  # noqa: SLF001
    assert _one(store, _who("ams.approver.two"))["can_decide"] is True


def test_an_overlay_that_cannot_run_leaves_the_transcript_read_only(monkeypatch):
    """Fail-closed: the stored card has no ``can_decide``. RED when it raises (a 500 on reload)."""
    def boom():
        raise RuntimeError("store down")

    monkeypatch.setattr(routes_approvals, "_get_store", boom)
    row = _follow_row("awaiting_approval", _stored_card())
    (live,) = _kb_chat_viewer.with_viewer_state([row], _who())
    assert "can_decide" not in live["next_step"]["cards"][1]


def test_a_card_read_stays_out_of_the_enforcement_telemetry(store, monkeypatch):
    """Read on every poll of every open transcript. RED when it counts as a decision."""
    from services.api import authz_evaluator

    calls: list[dict] = []
    real = authz_evaluator.authorize
    monkeypatch.setattr(authz_evaluator, "authorize",
                        lambda p, key, **kw: calls.append(kw) or real(p, key, **kw))
    _one(store, _who())
    assert calls == [{"_telemetry": False}]


# ── #2961: the text of a run_follow follows the run (not only its card) ──────

def _written(phase: str, *, definition=None, steps=(), inputs=None, chain=None, tool_reply=None,
             name="Phản hồi kết quả", **extra):
    """The row ``kb_run_message.write`` stores: REAL ``compose`` output for a run still at ``phase``."""
    run = _run(RUN, phase, **extra)
    run["inputs_json"] = inputs or {}
    msg = compose(run=run, steps=list(steps), definition=definition or {}, name=name,
                  guard=lambda text: None, chain=chain, tool_reply=tool_reply)
    assert msg.kind == "run_follow"
    return {"role": "assistant", "verdict": "answered", "content": msg.text,
            "next_step": {"run_id": RUN, "kind": msg.kind, "phase": msg.phase,
                          "cards": list(msg.cards)}}


def _overlay(monkeypatch, row: dict, **now) -> dict:
    live = _Store(_run(RUN, **now))
    monkeypatch.setattr(routes_approvals, "_get_store", lambda: live)
    (out,) = _kb_chat_viewer.with_viewer_state([row], _who())
    return out


@pytest.mark.parametrize("live", ["succeeded", "failed", "cancelled", "partially_failed"])
def test_a_finished_run_is_not_still_running_in_the_text(monkeypatch, live):
    """RED when ``content`` is left as stored: «…: Đang chạy…» over a card that says it is done."""
    row = _written("running", inputs={"ticket": "FADS-1"})
    assert row["content"].splitlines()[0] == "«Phản hồi kết quả»: Đang chạy…"
    out = _overlay(monkeypatch, row, status=live)
    card = out["next_step"]["cards"][0]
    before, after = row["content"].splitlines(), out["content"].splitlines()
    assert after[0] == f"«Phản hồi kết quả»: {card['status_text']}"
    assert "Đang chạy" not in out["content"]
    assert chat_run_followup.FOLLOW_PROMISE not in after
    assert after[1:] == [line for line in before[1:] if line != chat_run_followup.FOLLOW_PROMISE]
    assert out["next_step"]["phase"] == "running" and out["next_step"]["kind"] == "run_follow"


def test_a_refused_run_reads_refused_in_the_text(monkeypatch):
    out = _overlay(monkeypatch, _written("awaiting_approval"), status="succeeded",
                   outcome="rejected")
    assert out["content"].splitlines()[0] == f"«Phản hồi kết quả»: {chat_cards.REJECTED_TEXT}"


_SKIP_DEFINITION = {"steps": [
    {"id": "s01_read", "type": "transform", "inputs": {}},
    {"id": "s02_check", "type": "transform", "inputs": {}, "depends_on": ["s01_read"],
     "guard": "s01_read.ok",
     "degrade_when_skipped": {"reason": "Chưa tra được PIM.", "cases": [
         {"when": "not s01_read.ok", "reason": "Chưa tra được PIM — AMS kiểm tra lại."}]}}]}
_SKIP_ROWS = [{"step_id": "s01_read", "status": "succeeded", "outputs_json": {"ok": False}}]


def test_a_business_stop_keeps_its_skip_notice_line(monkeypatch):
    """The notice is business wording kept only here for a mid-chain run: never dropped."""
    row = _written("running", definition=_SKIP_DEFINITION, steps=_SKIP_ROWS)
    assert "Phần chưa làm được: Chưa tra được PIM — AMS kiểm tra lại." in row["content"]
    out = _overlay(monkeypatch, row, status="degraded")
    assert "Phần chưa làm được: Chưa tra được PIM — AMS kiểm tra lại." in out["content"].splitlines()
    assert out["content"].splitlines()[0].endswith(out["next_step"]["cards"][0]["status_text"])


def test_a_hand_off_message_keeps_its_chain_lines_and_cards(monkeypatch):
    from services.runtime.ai.chat_run_chain import ChainContext

    chain = ChainContext(from_name="INC-18.1", note="Lượt trước đã xong.")
    row = _written("running", inputs={"ticket": "FADS-1"}, chain=chain, tool_reply="Đã nhận.")
    table = {"card": "run_result", "title": "t"}
    row["next_step"]["cards"].append(table)
    out = _overlay(monkeypatch, row, status="succeeded")
    before, after = row["content"].splitlines(), out["content"].splitlines()
    assert "Việc này được chuyển tiếp từ «INC-18.1»." in after and "Đã nhận." in after
    assert "Lượt trước đã xong." in after
    assert after[1:] == [line for line in before[1:] if line != chat_run_followup.FOLLOW_PROMISE]
    assert out["next_step"]["cards"][1] == table


def test_a_waiting_run_text_follows_the_waiting_card(monkeypatch):
    out = _overlay(monkeypatch, _written("running"), status="awaiting_login")
    assert out["content"].splitlines()[0] == (
        f"«Phản hồi kết quả»: {out['next_step']['cards'][0]['status_text']}")
    assert chat_run_followup.FOLLOW_PROMISE in out["content"].splitlines()  # still to come


def test_the_same_wait_for_another_person_reads_as_the_card_does(monkeypatch):
    """#2418: stored as «anh chị đăng nhập», now the card says whose sign-in it waits for."""
    row = _written("awaiting_login")
    monkeypatch.setattr(_kb_chat_viewer, "_login_wait", lambda run_id, store: ("session", "Nguyễn A"))
    out = _overlay(monkeypatch, row, status="awaiting_login")
    text = out["next_step"]["cards"][0]["status_text"]
    assert "Nguyễn A" in text and out["content"].splitlines()[0] == f"«Phản hồi kết quả»: {text}"


def test_an_unchanged_phase_or_unknown_first_line_or_unreadable_run_stay_as_stored(monkeypatch):
    row = _written("running")
    assert _overlay(monkeypatch, row, status="running")["content"] == row["content"]
    odd = {**row, "content": "Em chưa rõ.\n" + row["content"]}
    assert _overlay(monkeypatch, odd, status="succeeded")["content"] == odd["content"]
    held = {**row, "verdict": "abstained"}
    assert _overlay(monkeypatch, held, status="succeeded")["content"] == held["content"]

    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(routes_approvals, "_get_store", boom)
    (out,) = _kb_chat_viewer.with_viewer_state([row], _who())
    assert out["content"] == row["content"]


def test_a_result_row_keeps_its_text(monkeypatch):
    row = _written("running")
    row["next_step"]["kind"] = "run_result"
    assert _overlay(monkeypatch, row, status="succeeded")["content"] == row["content"]
