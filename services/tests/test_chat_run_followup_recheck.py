"""The «Em đăng nhập rồi, kiểm lại» chip only when the person can fix the stop (GitLab #1828).

Spec access-request-chat-self-service R-8. A ``degraded`` run used to read like a login
failure whatever stopped it — INC-08.1 "Template chưa nêu PL … AMS khai PL rồi chuyển
WF-W1-02" got "Đã dừng giữa chừng", the "anh chị bấm «…kiểm lại»" line and the chip. The
cause is now DATA: the declared skip's ``recheck`` flag, re-derived from the run's own
rows by the engine's terminal rule (``specs/run_terminal.degrade_causes``) — never from
the wording of the reason. Pure: ``compose`` with the rows a store would return.
"""
from __future__ import annotations

from services.runtime.ai import chat_cards
from services.runtime.ai.chat_run_followup import (
    RECHECK_LABEL, compose, recheck_chip_id, recheck_offered,
)

HANDOFF = "Template chưa nêu PL theo kết luận thanh toán: AMS khai PL rồi chuyển WF-W1-02."
#: Shape of INC-08.1 (``ams-w2`` ``s03b_handoff``): a business stop, no ``recheck``.
BUSINESS = {"steps": [
    {"id": "s03a_detect"},
    {"id": "s03b_handoff", "guard": "pl and s03a_detect.decisions.0.check_id",
     "degrade_when_skipped": {"reason": HANDOFF,
                              "unless": "not s03a_detect.decisions.0.check_id"}},
]}
#: Shape of SR-10.1 (``ams-w6``): "account not found — sign in once" is ``recheck``.
SIGN_IN = {"inputs": [{"name": "username"}], "steps": [
    {"id": "s02a_who"},
    {"id": "s04a_grant", "guard": "s02a_who.name",
     "degrade_when_skipped": {"reason": "Chưa cấp quyền Jira.", "cases": [
         {"when": "not s02a_who.name", "recheck": True,
          "reason": "Không tìm thấy tài khoản ${username} trên Jira. Người này cần đăng "
                    "nhập Jira một lần rồi bấm «Em đăng nhập rồi, kiểm lại»."}]}},
]}
SIGN_IN_REASON = ("Không tìm thấy tài khoản 90099 trên Jira. Người này cần đăng nhập Jira "
                  "một lần rồi bấm «Em đăng nhập rồi, kiểm lại».")


def _row(step_id: str, outputs: dict, status: str = "succeeded") -> dict:
    return {"step_id": step_id, "status": status, "outputs_json": outputs}


def _compose(definition, run, steps):
    return compose(run=run, steps=steps, definition=definition, name="Quy trình",
                   turn_id="t1", guard=lambda text: None)


def _chip(message) -> list:
    return [c for c in message.cards if c.get("card") == "next_steps"]


def test_a_business_stop_gets_no_recheck_chip_and_says_a_person_takes_it_on():
    """RED without #1828: the line, the chip and "Đã dừng giữa chừng" came back."""
    run = {"run_id": "run_9f452d27062142be", "status": "degraded", "error": HANDOFF,
           "inputs_json": {"order_code": "123", "pl": ""}}
    # the Temporal path writes no row for the skipped step — only its predecessor
    steps = [_row("s03a_detect", {"decisions": [{"check_id": "paid"}]})]
    assert recheck_offered(BUSINESS, run, steps) is False
    message = _compose(BUSINESS, run, steps)
    # #2997 (owner): an ended card says the part not done on its own line, under the headline
    assert message.text.startswith(
        f"«Quy trình»: {chat_cards.DEGRADED_HANDOFF_TEXT}\nPhần chưa làm được: {HANDOFF}")
    assert "Đã dừng giữa chừng" not in message.text
    assert RECHECK_LABEL not in message.text and not _chip(message)
    status = message.cards[0]
    assert status["phase"] == "degraded" and status["degraded_reason"] == HANDOFF
    assert status["status_text"] == chat_cards.DEGRADED_HANDOFF_TEXT


def test_a_sign_in_stop_keeps_the_recheck_line_and_chip():
    run = {"run_id": "run_ab12", "status": "degraded", "error": SIGN_IN_REASON,
           "inputs_json": {"username": "90099"}}
    for steps in ([_row("s02a_who", {})],                                  # no row (Temporal)
                  [_row("s02a_who", {}), _row("s04a_grant", {}, "skipped")]):  # skipped row
        assert recheck_offered(SIGN_IN, run, steps) is True
        message = _compose(SIGN_IN, run, steps)
        assert message.text.startswith(f"«Quy trình»: Đã dừng giữa chừng. {SIGN_IN_REASON}")
        assert f"anh chị bấm «{RECHECK_LABEL}»" in message.text
        assert _chip(message)[0]["options"] == [
            {"id": recheck_chip_id("run_ab12"), "label": RECHECK_LABEL, "kind": "chip"}]
        assert message.cards[0]["status_text"] == chat_cards._PHASE_TEXT["degraded"]


def test_an_unknown_cause_keeps_todays_chip():
    """Safe default: no definition, nothing declared found, or a sentence the rows do not
    reproduce (another definition / blackboard) ⇒ the chip stays, as before #1828."""
    steps = [_row("s03a_detect", {"decisions": [{"check_id": "paid"}]})]
    run = {"run_id": "run_x1", "status": "degraded", "error": HANDOFF, "inputs_json": {}}
    assert recheck_offered(None, run, steps) is True
    assert recheck_offered({"steps": [{"id": "s03a_detect"}]}, run, steps) is True
    assert recheck_offered(BUSINESS, {**run, "error": "Lý do khác."}, steps) is True
    assert _chip(_compose(None, run, steps))


def test_only_a_degraded_run_offers_the_chip():
    for status in ("succeeded", "failed", "awaiting_approval", "running"):
        run = {"run_id": "run_x2", "status": status, "error": SIGN_IN_REASON,
               "inputs_json": {"username": "90099"}}
        assert recheck_offered(SIGN_IN, run, [_row("s02a_who", {})]) is False
        assert not _chip(_compose(SIGN_IN, run, [_row("s02a_who", {})]))
