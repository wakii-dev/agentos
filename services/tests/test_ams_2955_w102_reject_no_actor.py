"""#2955 — W1-02: a refused card of a ticket with NO Monitor must not end the run ``failed``.

Offline, no DB: the shipped pack file, the real guards (``eval_guard_tristate``) and the real
actor derivations (``column_derive`` expressions). The three refusal lanes (review, chat,
conclusion) write «Assignee + Monitor = the person who refused», acting as the Monitor of the
ticket. With no Monitor chosen on the card and none on the ticket nobody can be named as the
writer (``McpCallActivityError … acting_as null``, run_4b299c88977e402c), so the write — and the
conclusion lane's ask-the-reporter comment — is skipped on purpose: a refusal on AgentOS writes
nothing to Jira without a writer (playbook). A ticket that HAS a Monitor but whose email cannot be
read keeps failing loud (the actor row's ``no_actor`` is about the Monitor, not the email).

Red when reverted: the ``no_actor`` column or the ``not <actor>.rows_derived.0.no_actor`` guard.
"""
from __future__ import annotations

import pytest

from services.tests.test_2259_w1_pack import _actor
from services.tests.test_ams_w1_02_conclusion_approval import (
    CARD, KEY, OLD_CARD, _derive, _guard, _run_vars, _steps,
)

CHAT_CARD = "s05h_chat_approval"
#: lane → (card, actor step, writes that need a writer, run inputs, rejecter step)
LANES = {
    "review": (OLD_CARD, "s05rz_actor", ("s05r_jira_update_issue",), {"handoff": False},
               "s05r_rejecter"),
    "chat": (CHAT_CARD, "s05hrz_actor", ("s05hr_jira_update_issue",),
             {"fields_only": True, "chat_decided": True}, "s05hr_rejecter"),
    "conclusion": (CARD, "s05krz_actor", ("s05kr_jira_update_issue", "s05kt_jira_add_comment"),
                   {}, "s05kr_rejecter"),
}
FIELDS = {"fields": {"assignee": {"name": "106123"}}}


def _vars(lane: str, actor_row: dict) -> dict:
    card, actor, _writes, inputs, rejecter = LANES[lane]
    vars_ = _run_vars(**inputs)
    vars_.update({rejecter: {"rows_derived": [FIELDS]},
                  card: {"status": "rejected"},
                  # the «hỏi lại Reporter» switch of the conclusion lane's comment
                  "reject_asks_reporter": True,
                  actor: {"rows_derived": [actor_row]}})
    return vars_


NOBODY = dict(chosen="", now_monitor="")
TICKET_MONITOR_NO_EMAIL = dict(chosen="", card_monitor="", now_monitor="106123", now_email="")
TICKET_MONITOR = dict(chosen="", card_monitor="", now_monitor="106123", now_email="m@example.com")
CHOSEN = dict(chosen="106123", chosen_email="c@example.com", card_monitor="", now_monitor="")


@pytest.mark.parametrize("actor", ["s05rz_actor", "s05hrz_actor", "s05krz_actor"])
@pytest.mark.parametrize(("case", "row", "no_actor"), [
    ("nobody_named", NOBODY, True),
    ("ticket_monitor", TICKET_MONITOR, False),
    ("ticket_monitor_without_email", TICKET_MONITOR_NO_EMAIL, False),
    ("chosen_on_the_card", CHOSEN, False),
], ids=lambda v: v if isinstance(v, str) else None)
def test_no_actor_is_only_true_when_no_monitor_is_named_anywhere(actor, case, row, no_actor):
    assert _actor(actor, **row)["no_actor"] is no_actor, case


@pytest.mark.parametrize("lane", sorted(LANES))
def test_a_refusal_without_a_writer_skips_the_jira_write_instead_of_failing(lane):
    _card, actor, writes, _inputs, _rejecter = LANES[lane]
    steps = _steps()
    nobody = _actor(actor, **NOBODY)
    for sid in writes:
        # the chain's own first clauses are true on a refusal: only the new clause decides
        assert _guard(steps[sid]["guard"], _vars(lane, nobody)) is not True, sid
        for row in (TICKET_MONITOR, TICKET_MONITOR_NO_EMAIL, CHOSEN):
            got = _guard(steps[sid]["guard"], _vars(lane, _actor(actor, **row)))
            assert got is True, (sid, row)  # a Monitor exists ⇒ unchanged (even without email)


@pytest.mark.parametrize("lane", sorted(LANES))
def test_every_write_of_the_lane_waits_for_its_actor_row(lane):
    _card, actor, writes, _inputs, _rejecter = LANES[lane]
    for sid in writes:
        assert actor in _steps()[sid]["depends_on"], sid


def test_the_pack_does_not_change_who_acts_or_what_the_card_gate_reads():
    """P1-1 of the design review: the writer rule stays ONE rule for both gates."""
    steps = _steps()
    for lookup in ("s05ry_monitor_email", "s05hry_monitor_email", "s05kry_monitor_email"):
        assert steps[lookup]["params"] == {"username": "${monitor}"}, lookup
    assert KEY  # the shared fixture key is imported, keep the import honest
