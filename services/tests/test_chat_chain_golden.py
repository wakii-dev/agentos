"""The golden test of the WHOLE chat chain of one AMS ticket (#2996), after the CI conversation
``kbc_ec04a0920c3c``: W1-01 → W1-02 (attach the Monitor) → W1-01 → INC-18.1 → W1-02 (conclusion)
→ W1-04.

It pins what the person reads after a reload, however the tab behaved. The world
(``_chat_chain_world``) drives the real write and read paths; a scenario below is a SCRIPT of
what the runs and the browser did, and :class:`Expect` is the card list that must come out.

To add a chain: write one script, one ``Expect``, one line in :data:`SCENARIOS`.

Two backends: ``mem`` (offline: ``pytest --noconftest -k mem``) and ``pg`` (the same scripts on
PostgreSQL, ``bash scripts/test-eks.sh services/tests -k chat_chain_golden``).
"""
from __future__ import annotations

import json
import re
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Callable

import pytest

from services.runtime.ai.chat_run_followup import blackboard
from services.runtime.specs.guard import eval_guard_tristate
from services.runtime.specs.run_terminal import degrade_causes, join_reasons
from services.tests._chat_chain_world import (LINK, NOT_ESCALATED, NO_MONITOR, ORDER, REMINDED,
                                              TENANT, TICKET, USER, World, derived, table,
                                              workflows)
from services.tests._chat_mem_db import MemDb

W1_01, W1_02, W1_04 = "wf_ams_w1_01", "wf_ams_w1_02", "wf_ams_w1_04"
INC, REMIND = "wf_ams_inc_18_1", "wf_ams_sr_09_1_remind"

#: How the chat names each workflow (no code, no «(bước …)»).
INTAKE = "Tiếp nhận & phân loại ticket"
ATTACH = "Gắn trường monitor & chuyển team dự án"
ORDER_CHECK = "Lỗi lệch trạng thái đơn hàng RSA và POS"
REPLY = "Phản hồi kết quả cho requester"

INTAKE_TABLE = "Kiểm ticket đã đủ thông tin bắt buộc của use case"
ORDER_TABLE = "Kết quả so trạng thái đơn RSA ↔ POS"

NOT_DONE = "Phần chưa làm được: "
FROM = re.compile(r"Việc này được chuyển tiếp từ «([^»]+)»\.")


# ── rows of the runs ─────────────────────────────────────────────────────────

def intake_rows() -> tuple:
    """What W1-01 knows when it stops to ask about the Monitor: no Monitor on the ticket."""
    return (derived("s07d_fields", applies=1, monitor="", monitor_reassign=False),
            derived("s01t_tracking", skip=0),
            derived("s07a_project_key", use_case="INC-18.1", project_key="FADS"),
            ("s07b_route", {"rows_mapped": [{"workflow_id": INC, "target_cause": ""}]}),
            ("s03_evaluator", {"verdict": {"blocked": 0}}),
            ("s01a_jira_get_issue", {"attachments": [], "summary": "[AI TEST] đơn lệch"}),
            table("s03r_required", {"agent_comment_note": "Đã đủ thông tin"}))


def attach_rows() -> tuple:
    """W1-02 after it attached the Monitor: it runs the intake again."""
    return (derived("s00_run_inputs", fields_only_run=True, transition_only_run=False,
                    assign_only_run=False),
            derived("s02h_ticket_state", status_open=True, conclusion_lane=False),
            ("s02a_jira_get_issue", {"monitor_name": "", "status": "Open"}),
            derived("s02e_transform", monitor_ok=True),
            ("s05_approval", {"status": "approved"}), ("s05h_chat_approval", {"status": "approved"}),
            ("s06c_jira_update_issue", {"succeeded": True}))


def second_intake_rows() -> tuple:
    """W1-01 again, now with a Monitor: it hands the ticket to its use case."""
    return (derived("s07d_fields", applies=1, monitor="ams.monitor", monitor_reassign=False),
            derived("s01t_tracking", skip=0),
            ("s07b_route", {"rows_mapped": [{"workflow_id": INC, "target_cause": ""}]}),
            ("s03_evaluator", {"verdict": {"blocked": 0}}))


def detect_rows() -> tuple:
    return (order_row(), ("s03a_detect", {"decisions": [{"check_id": "matched"}]}),
            ("s03b_conclusion", {"rows_mapped": [{"pl": "ICT1"}]}))


def conclusion_rows(*, reply_ready: bool = True) -> tuple:
    """W1-02 writing a conclusion that stays with AMS (``reply_ready``: it can pass the answer
    on to W1-04)."""
    return (derived("s02h_ticket_state", status_open=True, conclusion_lane=True),
            derived("s00_run_inputs", uc_unassigned=True, reply_ready=reply_ready),
            derived("s02e_transform", assignee_from_uc_fallback=True),
            derived("s05cz_actor", drop_assignee=False))


def order_row() -> tuple:
    return table("s03c_result", {"code": ORDER, "shop": "80000", "check_id": "matched",
                                 "rsa_status_text": "Hoàn tất", "pos_status_text": "Hoàn tất",
                                 "rsa_created": "", "rsa_completed": "", "pos_docs_text": "",
                                 "sync_completed": "",
                                 "reason": "Khớp mRSA ↔ POS", "detail": ""})


def skipped(w: World, run_id: str, *steps: str) -> None:
    w.rows(run_id, *[(s, {"skipped": True}) for s in steps], status="skipped")


def degrade(w: World, run_id: str, reason: str, *steps: str) -> None:
    skipped(w, run_id, *steps)
    w.end(run_id, "degraded", skipped=steps, error=reason)


# ── scripts ──────────────────────────────────────────────────────────────────

def _start_intake(w: World) -> None:
    w.ask()
    w.start("r1", W1_01, inputs={"ticket": {"key": TICKET}})


def _park_intake(w: World) -> None:
    w.rows("r1", *intake_rows())
    skipped(w, "r1", "s07c_action")
    w.park("r1", "s06m_chat_confirm_monitor")


def _to_the_order_check(w: World) -> None:
    """The person approves; W1-01 → W1-02 → W1-01 → INC-18.1, each written by its hook."""
    w.approve("r1")
    w.hand_off("r1", "s07e_fields_handoff", "r2", W1_02)
    degrade(w, "r1", NO_MONITOR, "s07c_action")
    w.hook("r1")
    w.rows("r2", *attach_rows())
    w.hand_off("r2", "s09_continue_w1_01", "r3", W1_01)
    w.end("r2")
    w.hook("r2")
    w.rows("r3", *second_intake_rows())
    w.hand_off("r3", "s07c_action", "r4", INC)
    w.end("r3")
    w.hook("r3")


def _conclude(w: World, *, reply_ready: bool = True) -> None:
    """INC-18.1 hands to W1-02, which concludes the ticket stays with AMS."""
    w.rows("r4", *detect_rows())
    w.hand_off("r4", "s03g_handoff", "r5", W1_02)
    w.end("r4")
    w.rows("r5", *conclusion_rows(reply_ready=reply_ready))
    if reply_ready:
        w.hand_off("r5", "s08k_reply_handoff", "r6", W1_04)
    degrade(w, "r5", NOT_ESCALATED, "s07kc_jira_transition")


def _reply(w: World) -> None:
    w.end("r6")
    w.hook("r6")


def _after_approval(w: World) -> None:
    """Every later run is written by the run-end hooks, parents first."""
    _to_the_order_check(w)
    w.rows("r4", *detect_rows())
    w.hand_off("r4", "s03g_handoff", "r5", W1_02)
    w.end("r4")
    w.hook("r4")
    w.rows("r5", *conclusion_rows())
    w.hand_off("r5", "s08k_reply_handoff", "r6", W1_04)
    degrade(w, "r5", NOT_ESCALATED, "s07kc_jira_transition")
    w.hook("r5")
    _reply(w)


def tab_stays_open(w: World) -> None:
    _start_intake(w)
    _park_intake(w)
    w.relay("r1")  # ends where the run parks
    _after_approval(w)


def tab_leaves_before_the_question(w: World) -> None:
    """The new-conversation navigation (or a closed tab) drops the stream at once."""
    _start_intake(w)
    w.relay("r1", on_card=lambda n, card: False)
    _park_intake(w)
    _after_approval(w)


def child_hooks_run_first(w: World) -> None:
    """The conclusion's hook runs before the order check's: the run has no card yet when its
    reason is first written."""
    _start_intake(w)
    _park_intake(w)
    w.relay("r1")
    _to_the_order_check(w)
    _conclude(w)
    w.hook("r5")
    w.hook("r4")
    _reply(w)


def the_conclusion_is_the_last_run(w: World) -> None:
    _start_intake(w)
    _park_intake(w)
    w.relay("r1")
    _to_the_order_check(w)
    _conclude(w, reply_ready=False)
    w.hook("r4")
    w.hook("r5")


def tab_follows_into_the_children(w: World) -> None:
    """No question to stop at: the relay walks down the chain and writes for the third run."""
    _start_intake(w)
    w.rows("r1", *intake_rows())

    def move(n: int, card: dict) -> bool:
        run = w.store.runs[card["run_id"]]
        if card["run_id"] == "r1" and run["status"] == "running":
            w.hand_off("r1", "s07e_fields_handoff", "r2", W1_02)
            degrade(w, "r1", NO_MONITOR, "s07c_action")
        elif card["run_id"] == "r2" and run["status"] == "running":
            w.rows("r2", *attach_rows())
            w.hand_off("r2", "s09_continue_w1_01", "r3", W1_01)
            w.end("r2")
        elif card["run_id"] == "r3":
            return False
        return True

    w.relay("r1", on_card=move)
    w.hook("r1")  # late: both ran after the relay had written
    w.hook("r2")


def tab_leaves_then_the_last_run_ends(w: World) -> None:
    """The card that carries the earlier reason has one of its own, then becomes the result."""
    _start_intake(w)
    w.rows("r1", *intake_rows())

    def move(n: int, card: dict) -> bool:
        if card["run_id"] == "r1" and w.store.runs["r1"]["status"] == "running":
            w.hand_off("r1", "s07e_fields_handoff", "r2", W1_02, rows=conclusion_rows())
            skipped(w, "r2", "s07kc_jira_transition")
            degrade(w, "r1", NO_MONITOR, "s07c_action")
        return card["run_id"] != "r2"

    w.relay("r1", on_card=move)
    w.hook("r1")
    degrade(w, "r2", NOT_ESCALATED, "s07kc_jira_transition")
    w.hook("r2")
    w.hook("r2")  # the activity retries


def run_ends_while_the_relay_writes(w: World) -> None:
    """The run ends (and its hook finds no conversation row) between compose and write."""
    w.ask()
    w.start("s1", REMIND)

    def finish() -> None:
        w.rows("s1", derived("s04_facts", stopped_count=1, stop_reason=REMINDED))
        degrade(w, "s1", REMINDED, "s04b_stop_check")
        w.hook("s1")

    w.during_compose = finish
    w.relay("s1", on_card=lambda n, card: False)


def one_run_without_a_ticket(w: World) -> None:
    w.ask()
    w.start("s1", REMIND)
    w.relay("s1", on_card=lambda n, card: False)
    w.rows("s1", derived("s04_facts", stopped_count=1, stop_reason=REMINDED))
    degrade(w, "s1", REMINDED, "s04b_stop_check")
    w.hook("s1")


# ── what must come out ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class Expect:
    #: One status card per run, oldest first: run id → the step it says it came from.
    cards: dict[str, str | None]
    #: ``(sentence, run whose card says it, words just before it)`` — once in the transcript.
    reasons: tuple[tuple[str, str, str], ...]
    title: str
    tables: tuple[str, ...] = field(default=())


CHAIN = {"r1": None, "r2": INTAKE, "r3": ATTACH, "r4": INTAKE, "r5": ORDER_CHECK, "r6": ATTACH}
FULL_TITLE = f"{TICKET} · {INTAKE}"
REMIND_TITLE = "Nhắc requester lấy confirm phân quyền IAM"

SCENARIOS: dict[str, tuple[Callable[[World], None], Expect]] = {
    "tab_stays_open": (tab_stays_open, Expect(
        CHAIN, ((NO_MONITOR, "r1", NOT_DONE), (NOT_ESCALATED, "r5", NOT_DONE)),
        FULL_TITLE, (INTAKE_TABLE, ORDER_TABLE))),
    "tab_leaves_before_the_question": (tab_leaves_before_the_question, Expect(
        CHAIN, ((NO_MONITOR, "r1", NOT_DONE), (NOT_ESCALATED, "r5", NOT_DONE)),
        FULL_TITLE, (INTAKE_TABLE, ORDER_TABLE))),
    "child_hooks_run_first": (child_hooks_run_first, Expect(
        CHAIN,
        ((NO_MONITOR, "r1", NOT_DONE), (NOT_ESCALATED, "r5", NOT_DONE)),
        FULL_TITLE, (INTAKE_TABLE, ORDER_TABLE))),
    "the_conclusion_is_the_last_run": (the_conclusion_is_the_last_run, Expect(
        {"r1": None, "r2": INTAKE, "r3": ATTACH, "r4": INTAKE, "r5": ORDER_CHECK},
        ((NO_MONITOR, "r1", NOT_DONE), (NOT_ESCALATED, "r5", NOT_DONE)),
        FULL_TITLE, (INTAKE_TABLE, ORDER_TABLE))),
    "tab_follows_into_the_children": (tab_follows_into_the_children, Expect(
        {"r3": ATTACH}, ((NO_MONITOR, "r3", f"«{INTAKE}»: {NOT_DONE}"),), FULL_TITLE)),
    "tab_leaves_then_the_last_run_ends": (tab_leaves_then_the_last_run_ends, Expect(
        {"r2": INTAKE}, ((NO_MONITOR, "r2", f"«{INTAKE}»: {NOT_DONE}"), (NOT_ESCALATED, "r2", NOT_DONE)),
        FULL_TITLE)),
    "run_ends_while_the_relay_writes": (run_ends_while_the_relay_writes, Expect(
        {"s1": None}, ((REMINDED, "s1", NOT_DONE),), REMIND_TITLE)),
    "one_run_without_a_ticket": (one_run_without_a_ticket, Expect(
        {"s1": None}, ((REMINDED, "s1", NOT_DONE),), REMIND_TITLE)),
}


def _cards_of(message: dict) -> list[dict]:
    return (message.get("next_step") or {}).get("cards") or []


@dataclass
class Seen:
    world: World
    expect: Expect
    title: str
    messages: list[dict]

    def cards(self) -> list[tuple[str, str]]:
        """``(run id, text)`` of every status-card message, oldest first."""
        found = []
        for message in self.messages:
            for card in _cards_of(message):
                if card.get("card") == "run_status":
                    found.append((card["run_id"], message["content"]))
                    break
        return found

    def ended(self, run_id: str) -> bool:
        return self.world.store.runs[run_id]["status"] in ("succeeded", "degraded", "failed")


# ── backends ─────────────────────────────────────────────────────────────────

def _mem_connect():
    db = MemDb()
    for workflow_id, item in workflows().items():
        db.insert("workflows", {"id": workflow_id, "tenant_id": TENANT, "name": item["name"],
                                "domain": item["domain"], "worker_id": None,
                                "definition_json": item["definition"]})
    return db.connect


def _pg_connect(conn):
    with conn.cursor() as cur:
        for workflow_id, item in workflows().items():
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, description, owner_sub, visibility, "
                "status, domain, definition_json) VALUES (%s,%s,%s,'',%s,'tenant','published',"
                "%s,%s::jsonb) ON CONFLICT (id) DO UPDATE SET tenant_id = EXCLUDED.tenant_id, "
                "name = EXCLUDED.name, domain = EXCLUDED.domain",
                (workflow_id, TENANT, item["name"], USER, item["domain"],
                 json.dumps(item["definition"], ensure_ascii=False)))
    conn.commit()
    return lambda: nullcontext(conn)


@pytest.fixture(params=["mem", "pg"])
def connect(request):
    if request.param == "mem":
        return _mem_connect()
    return _pg_connect(request.getfixturevalue("pg_conn"))


@pytest.fixture(params=list(SCENARIOS))
def seen(request, connect, monkeypatch) -> Seen:
    script, expect = SCENARIOS[request.param]
    world = World(monkeypatch, connect)
    script(world)
    title, messages = world.transcript()
    return Seen(world, expect, title, messages)


# ── the golden assertions ────────────────────────────────────────────────────

def test_the_fixture_runs_are_what_the_engine_would_record(seen):
    """A degraded run's ``error`` is the engine's own rule over the rows the script wrote."""
    store = seen.world.store
    for run_id, run in store.runs.items():
        if run["status"] != "degraded":
            continue
        steps = workflows()[run["workflow_id"]]["definition"]["steps"]
        vars_ = {r["step_id"]: r["outputs_json"] for r in store.steps[run_id]}
        assert join_reasons(degrade_causes(steps, vars_, vars_=vars_)) == run["error"], run_id


def test_every_hand_off_of_the_script_is_one_the_engine_would_make(seen):
    """The hand-off step's own guard is true on the rows the script wrote for its run."""
    store = seen.world.store
    for run_id, step_id in seen.world.handed:
        run = store.runs[run_id]
        definition = workflows()[run["workflow_id"]]["definition"]
        guard = next(s for s in definition["steps"] if s["id"] == step_id).get("guard")
        vars_, _finished = blackboard(definition, run, store.list_steps(run_id))
        assert eval_guard_tristate(guard, dict(vars_)) is True, (run_id, step_id)


def test_one_card_per_run_and_none_missing(seen):
    assert [run_id for run_id, _text in seen.cards()] == list(seen.expect.cards)


def test_result_tables_are_still_there(seen):
    titles = {t.get("title") for m in seen.messages for c in _cards_of(m)
              for t in c.get("results") or ()}
    assert set(seen.expect.tables) <= titles


def test_each_card_names_the_step_just_before_it(seen):
    said = {run_id: (FROM.search(text) or [None, None])[1] for run_id, text in seen.cards()}
    assert said == seen.expect.cards


def test_a_skipped_part_is_said_once_on_its_own_card(seen):
    for sentence, run_id, before in seen.expect.reasons:
        found = [(rid, text) for rid, text in seen.cards() if sentence in text]
        assert [rid for rid, _ in found] == [run_id], sentence
        text = found[0][1]
        assert text.count(sentence) == 1, text
        assert before + sentence in text, text


def test_no_card_reads_stale_or_machine_made(seen):
    assert seen.cards()
    for run_id, text in seen.cards():
        if seen.ended(run_id):
            for stale in ("Đang chạy", "Có kết quả em sẽ báo", "Đã dừng giữa chừng"):
                assert stale not in text, (run_id, text)
        headline = text.split("\n", 1)[0]
        assert not re.search(r"\b(WF|INC|SR)-", headline), headline
        assert not re.search(r"Bước \d|/runs/|\b[a-z]+_[a-z0-9_]+\b", text), (run_id, text)


def test_the_conversation_is_named_after_the_work_not_the_pasted_link(seen):
    assert not LINK.startswith(seen.title), seen.title
    assert seen.title == seen.expect.title


# ── what an amend must never do ──────────────────────────────────────────────

def test_a_card_the_guard_refuses_to_amend_stays_as_it_was(connect, monkeypatch):
    from services.runtime.ai import surface_cowork

    world = World(monkeypatch, connect)
    monkeypatch.setattr(surface_cowork, "guard_answer", lambda conn, **kw:
                        "Em chưa nói được." if f"»: {NOT_DONE}" in kw["answer"] else None)
    tab_follows_into_the_children(world)
    _title, messages = world.transcript()
    assert not [m for m in messages if NO_MONITOR in m["content"]]
    assert [m for m in messages if m["content"].startswith(f"«{INTAKE}»")]


def test_a_borrowed_run_is_never_read_for_its_reason(connect, monkeypatch):
    """#2372: a reused child of another person's chain stays theirs, ended or not."""
    from services.runtime.ai import kb_run_settle
    from services.runtime.ai.chat_run_followup import KIND_FOLLOW, RunMessage

    world = World(monkeypatch, connect)
    _start_intake(world)
    world.start("x1", REMIND, parent="somebody_elses_run")
    world.store.runs["x1"].update(status="degraded", error=REMINDED)
    message = RunMessage(kind=KIND_FOLLOW, run_id="r1", phase="running", text="",
                         chain_run_ids=("r1", "x1"))
    assert kb_run_settle._chain_of(world.store, message, TENANT) == []  # noqa: SLF001


def test_the_result_taking_a_card_over_keeps_what_it_said_about_other_runs(connect,
                                                                           monkeypatch):
    """The take-over ITSELF keeps the line: no later amend is relied on."""
    from services.runtime.ai import kb_run_message

    world = World(monkeypatch, connect)
    tab_follows_into_the_children(world)
    r3 = world.store.runs["r3"]
    with world.connect() as conn:
        message = kb_run_message.message_for(conn, world.store, {**r3, "status": "succeeded"},
                                             turn_id=None)
        kb_run_message.write(conn, tenant_id=TENANT, conversation_id=world.conversation,
                             message=message)
    _title, messages = world.transcript()
    cards = [m["content"] for m in messages if m["role"] == "assistant"]
    assert len(cards) == 1 and f"«{INTAKE}»: {NOT_DONE}{NO_MONITOR}" in cards[0], cards


@pytest.mark.parametrize("moment", ["while_the_guard_reads", "before_the_late_card_takes_back"])
def test_a_late_own_card_never_makes_the_reason_said_twice(connect, monkeypatch, moment):
    """The two overlaps of a late hook with an amend of another card: the run's own card is
    written while that amend is being guarded, or the taking back loses its first write."""
    from services.runtime.ai import kb_run_settle, surface_cowork

    world = World(monkeypatch, connect)
    fired: list[str] = []

    def guard_answer(conn, **kw):
        if f"»: {NOT_DONE}{NOT_ESCALATED}" in kw["answer"] and not fired:
            fired.append(moment)
            world.hook("r4")

    real_amend = kb_run_settle._amend  # noqa: SLF001

    def amend(conn, row, step, content, settled, **kw):
        if settled.get(kw["run_id"]) == "" and not fired:
            fired.append(moment)
            return False  # somebody else wrote the card in between
        return real_amend(conn, row, step, content, settled, **kw)

    if moment == "while_the_guard_reads":
        monkeypatch.setattr(surface_cowork, "guard_answer", guard_answer)
        _start_intake(world)
        _park_intake(world)
        world.relay("r1")
        _to_the_order_check(world)
        _conclude(world)
        world.hook("r5")
        _reply(world)
    else:
        monkeypatch.setattr(kb_run_settle, "_amend", amend)
        child_hooks_run_first(world)
    assert fired == [moment]
    _title, messages = world.transcript()
    assert sum(m["content"].count(NOT_ESCALATED) for m in messages) == 1


def test_another_runs_sentence_goes_after_the_cards_own(connect, monkeypatch):
    world = World(monkeypatch, connect)
    tab_leaves_then_the_last_run_ends(world)
    _title, messages = world.transcript()
    card = next(m["content"] for m in messages if NOT_ESCALATED in m["content"])
    assert card.index(NOT_ESCALATED) < card.index(NO_MONITOR), card
