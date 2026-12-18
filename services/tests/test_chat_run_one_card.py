"""A run has ONE card in its conversation (#2985).

``run_follow`` and ``run_result`` are two states of one ``kb_message`` row. Offline: the real
``kb_run_message`` hook and writer over an in-memory ``kb_message`` table.
"""
from __future__ import annotations

import json
from contextlib import nullcontext

import pytest

from services.runtime.ai import kb_answer_store, kb_run_message, kb_run_settle
from services.runtime.ai.chat_run_followup import RunMessage
from services.tests.test_chat_run_chain import (TENANT, USER, _approval, _Conn, _run, _Store,
                                                seams)  # noqa: F401 — fixture

CONVERSATION = "conv_1"


class _Cursor:
    """The statements ``kb_run_message`` sends, answered from ``table``."""

    def __init__(self, table: list) -> None:
        self.table, self.found = table, None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params):
        if sql == kb_run_message._LOCK_SQL:  # noqa: SLF001
            return
        if sql == kb_run_message._LINK_SQL:  # noqa: SLF001
            _tenant, kinds, run_id = params
            self.found = next(({"conversation_id": CONVERSATION} for r in self.table
                               if r["intent"] in kinds and r["next_step"]["run_id"] == run_id), None)
        elif sql == kb_run_message._CARD_SQL:  # noqa: SLF001
            _tenant, _conv, kinds, run_id, first = params
            rows = [r for r in self.table
                    if r["intent"] in kinds and r["next_step"]["run_id"] == run_id]
            self.found = min(rows, key=lambda r: (r["intent"] != first, r["at"]), default=None)
        elif sql == kb_run_message._TAKE_OVER_SQL:  # noqa: SLF001
            content, verdict, intent, next_step, row_id, _tenant = params
            row = next(r for r in self.table if r["id"] == row_id)
            row.update(content=content, verdict=verdict, intent=intent,
                       next_step=json.loads(next_step), at=_tick(self.table))
        else:
            raise AssertionError(f"unexpected statement: {sql}")

    def fetchone(self):
        return self.found


def _tick(table: list) -> int:
    return max((r["at"] for r in table), default=0) + 1


class _Db(_Conn):
    def __init__(self, table: list) -> None:
        self.table = table

    def cursor(self):
        return _Cursor(self.table)


class _RunStore(_Store):
    def __init__(self, table: list, *runs: dict, approvals: tuple = ()) -> None:
        super().__init__(*runs, approvals=approvals)
        self.table = table

    def _conn(self):
        return _Db(self.table)


@pytest.fixture()
def table(monkeypatch, seams):  # noqa: F811
    rows: list = []

    def _insert(conn, tenant_id, conversation_id, *, content, verdict, intent, next_step, **_):
        rows.append({"id": f"kbm_{len(rows) + 1}", "content": content, "verdict": verdict,
                     "intent": intent, "next_step": json.loads(json.dumps(next_step)),
                     "at": _tick(rows)})
        return rows[-1]["id"]

    monkeypatch.setattr(kb_answer_store, "insert_message", _insert)
    monkeypatch.setattr(kb_answer_store, "touch_conversation", lambda *a, **kw: None)
    # the conversation's title is not this module's subject (test_chat_chain_golden covers it)
    monkeypatch.setattr(kb_run_settle, "name_conversation", lambda *a, **kw: None)
    return rows


def _link(table: list, run_id: str) -> None:
    """The relay's row of the chat's root run."""
    table.append({"id": "kbm_root", "content": "gốc", "verdict": "answered",
                  "intent": "run_follow", "next_step": {"run_id": run_id, "cards": []},
                  "at": 1})


def _of(table: list, run_id: str) -> list:
    return [r for r in table if r["next_step"]["run_id"] == run_id and r["id"] != "kbm_root"]


def _chain(table: list):
    """root → p → c, c parked on an approval (the CI chain: W1-02 hands to W1-04)."""
    _link(table, "root")
    parent = _run("p", to={"h": "c"}, parent="root")
    child = _run("c", "awaiting_approval", parent="p")
    store = _RunStore(table, _run("root", initiator=USER), parent, child,
                      approvals=(_approval("c"),))
    return store, parent, child


def test_the_child_s_result_takes_over_the_card_its_parent_s_end_wrote(table):
    """#2985: parent's end wrote the child's ``run_follow``, the child's end added a second card.
    RED when the writer keys on (run, kind) again, or the result drops «chuyển tiếp từ»."""
    store, _parent, child = _chain(table)
    followed = kb_run_message.post_result("p", store=store)
    (row,) = _of(table, "c")
    assert row["intent"] == "run_follow"
    assert "chuyển tiếp từ «Quy trình p»" in row["content"]

    child["status"] = "succeeded"
    store.approvals[0]["status"] = "approved"
    assert kb_run_message.post_result("c", store=store) == followed
    assert kb_run_message.post_result("c", store=store) == followed  # signalled twice
    (row,) = _of(table, "c")
    assert row["intent"] == "run_result" and row["next_step"]["phase"] == "succeeded"
    assert row["content"].startswith("«Tên wf_c»: Xong việc.")
    assert "chuyển tiếp từ «Quy trình p»" in row["content"]
    cards = row["next_step"]["cards"]
    assert [c["card"] for c in cards] == ["run_status", "approval"]  # the decision stays visible
    assert cards[0]["phase"] == "succeeded"


def _message(run_id: str, kind: str, *cards: dict, chain: tuple = (), held: bool = False):
    return RunMessage(kind=kind, run_id=run_id, phase="running", text=f"{run_id} {kind}",
                      cards=({"card": "run_status", "run_id": run_id}, *cards),
                      chain_run_ids=chain, held=held)


def _write(table: list, message: RunMessage):
    return kb_run_message.write(_Db(table), tenant_id=TENANT, conversation_id=CONVERSATION,
                                message=message)


def test_a_follow_that_loses_the_race_to_its_result_writes_nothing(table):
    first, created = _write(table, _message("c", "run_result"))
    assert created is True
    assert _write(table, _message("c", "run_follow")) == (first, False)
    assert [r["content"] for r in table] == ["c run_result"]


def test_taking_over_keeps_the_tables_and_runs_only_the_follow_row_held(table):
    """RED when the result simply overwrites ``next_step``."""
    tables = {"card": "run_result", "run_id": "p", "results": []}
    approval = {"card": "approval", "approval_id": "appr_1", "run_id": "c"}
    _write(table, _message("c", "run_follow", tables, approval, chain=("p", "c")))
    mine = {"card": "run_result", "run_id": "c", "results": []}
    assert _write(table, _message("c", "run_result", mine))[1] is True  # this caller owns the recap
    (row,) = table
    assert row["next_step"]["cards"][1:] == [tables, approval, mine]
    assert row["next_step"]["chain_run_ids"] == ["p", "c"]


def test_a_held_result_keeps_the_earlier_runs_tables_and_drops_its_own(table):
    """The guard refused THIS run's message, not the tables already shown of the run before.
    RED when a held result drops every card."""
    earlier = {"card": "run_result", "run_id": "p", "results": []}
    approval = {"card": "approval", "approval_id": "appr_1", "run_id": "c"}
    own = {"card": "run_result", "run_id": "c", "results": []}
    _write(table, _message("c", "run_follow", earlier, approval, own))
    _write(table, _message("c", "run_result", held=True))
    assert table[0]["next_step"]["cards"][1:] == [earlier, approval]
    assert table[0]["verdict"] == "abstained"


def test_different_runs_of_one_workflow_keep_their_own_cards(table):
    """Two «Tiếp nhận & phân loại ticket» runs are two cards; a recap is its own message."""
    for run_id in ("r1", "r2"):
        _write(table, _message(run_id, "run_follow"))
        _write(table, _message(run_id, "run_result"))
    _write(table, _message("r1", "run_recap"))
    _write(table, _message("r1", "run_recap"))
    assert [r["content"] for r in table] == ["r1 run_result", "r2 run_result", "r1 run_recap"]


def test_on_postgres_a_handoff_chain_ends_with_one_row_per_run(pg_conn, seams):  # noqa: F811
    """The real statements (advisory lock, ``ANY``, JSONB, the take-over UPDATE): the parent's
    end then the child's end leave one row for the child, moved to the end."""
    conversation = kb_answer_store.create_conversation(pg_conn, TENANT, USER, title="t")
    kb_run_message.write(pg_conn, tenant_id=TENANT, conversation_id=conversation,
                         message=_message("root", "run_follow"))
    parent = _run("p", to={"h": "c"}, parent="root")
    child = _run("c", "awaiting_approval", parent="p")
    store = _Store(_run("root", initiator=USER), parent, child, approvals=(_approval("c"),))
    store._conn = lambda: nullcontext(pg_conn)  # noqa: SLF001
    first = kb_run_message.post_result("p", store=store)
    child["status"] = "succeeded"
    assert kb_run_message.post_result("c", store=store) == first
    with pg_conn.cursor() as cur:
        cur.execute("SELECT id, intent, next_step FROM kb_message WHERE conversation_id = %s "
                    "ORDER BY created_at", (conversation,))
        rows = cur.fetchall()
    assert [(r["intent"], r["next_step"]["run_id"]) for r in rows] == [
        ("run_follow", "root"), ("run_result", "c")]
    assert rows[-1]["id"] == first and rows[-1]["next_step"]["chain_run_ids"] == ["p", "c"]
