"""``done.next_step`` survives the turn — column, writer, read, route (TD-0426).

BUG-W2-NEXTSTEP (stage-5 handoff §3.1): the backend produced ``done.next_step``
correctly and the user never saw it. The leave-balance turn's "đi đâu tiếp"
sentence disappeared **a second after the turn ended** — not merely on reload —
because the hook drops the live frame as soon as the refetched transcript carries
the turn's ``message_id``, and the persisted row had nowhere to keep the block:
``next_step`` was the ONE ``done`` field with no ``kb_message`` column.

The fix is at the store tier, not in the hook: ONE producer (``emit_done``), ONE
writer door (``kb_answer_store.insert_message``), ONE read shape
(``kb_conversation_page._MESSAGE_COLUMNS``) — so the live frame and the reopened
transcript are the same data by construction, and the FE needs no second rule.
Keeping the live frame alive instead would have been a patch on the symptom.

What each test is red for:

* the column leaving ``kb_quality_wave2._NEW_COLUMNS`` (the probe stops noticing);
* ``insert_message`` dropping the parameter (the row stores NULL);
* ``_MESSAGE_COLUMNS`` dropping it (the transcript read loses it again);
* ``GET /kb/conversations/{id}`` not carrying it to the FE;
* ``emit_done`` emitting a block it does not persist (producer↔store drift).

Lane: real PostgreSQL (per-test clone, autouse isolation), no LLM.

kb-v2-port T-11 (v3 delta): v2's producer was ``hr_leave_tools.answer_next_step``.
v3 does not port it — a leave request is routed by the Intent Gateway (ADR-0064)
before the ``kb:*`` branch — so on the KB side ``next_step`` is always ``None`` and
is NOT on the v3 wire (``_kb_chat_contract.DONE_FIELDS``). The column, writer and
read shape stay (v2 data migrates into them); the producer tests assert NULL.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api._kb_chat_contract import DONE_FIELDS
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.ai import kb_answer_frames as frames
from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai import kb_persona
from services.runtime.migrations import kb_quality_wave2 as migration

TENANT = "fptshop"
#: A ``kb.read`` identity in :data:`TENANT` (same pair the transcript pager uses).
READER = "finance.approver"

#: The shape the leave tool emits (``hr_gateway.NEXT_STEP_KIND_NOT_CONNECTED``);
#: asserted against the tool itself in the producer test, literal here so a
#: silent change of shape shows up as a diff rather than as a tautology.
STEP = {
    "kind": "not_connected",
    "message_vi": "Hệ thống nhân sự chưa kết nối với trợ lý nên trợ lý không xem "
                  "được số ngày phép còn lại. Vui lòng liên hệ Phòng Nhân sự để "
                  "được xác nhận.",
    "url": None,
}

#: An own-record question ⇒ ``kb_intent_guards`` reclassifies the refusal to the
#: action tier, which is the ONLY tier that carries a next step.
LEAVE_QUESTION = "em còn bao nhiêu ngày phép"


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _conversation(conn, *, user_sub: str = READER) -> str:
    return kbstore.create_conversation(conn, TENANT, user_sub, title="Nghỉ phép")


def _assistant_row(rows: list[dict]) -> dict:
    assistant = [r for r in rows if r["role"] == "assistant"]
    assert assistant, "không có dòng assistant nào trong transcript"
    return assistant[-1]


def _turn(conn, conversation_id: str):
    """The smallest turn ``refuse`` reads, pointed at a REAL conversation row."""
    return SimpleNamespace(
        conn=conn, tenant_id=TENANT, user_sub=READER, turn_id="t-nextstep",
        conversation_id=conversation_id, intent="policy_question",
        standalone_question="", search_question=LEAVE_QUESTION,
        clean_question=LEAVE_QUESTION, redacted_question=LEAVE_QUESTION,
        redacted_search_question=LEAVE_QUESTION,
        elapsed=lambda: 0.01,
    )


# ── the contract ─────────────────────────────────────────────────────────────


def test_next_step_is_not_on_the_v3_wire():
    """The KB never produces one in v3, so the FE contract does not carry it."""
    assert "next_step" not in DONE_FIELDS


def test_the_schema_probe_sees_the_column(pg_conn):
    """Idempotent column + a probe that cannot drift (it is derived from the DDL).

    Red when ``("kb_message", "next_step JSONB")`` leaves ``_NEW_COLUMNS``: the
    first assert fails, and the dropped column stops being noticed — a cluster
    would then boot "schema up to date" with no place to store the block.
    """
    assert ("kb_message", "next_step") in migration._EXPECTED_COLUMNS
    assert migration.schema_complete(pg_conn) is True

    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE kb_message DROP COLUMN next_step")
    pg_conn.commit()
    assert migration.schema_complete(pg_conn) is False, \
        "probe must notice the missing column"

    migration.apply_postgres(pg_conn)
    assert migration.schema_complete(pg_conn) is True
    # Second pass changes nothing (rules §5.3 — idempotent on every boot).
    migration.apply_postgres(pg_conn)
    assert migration.schema_complete(pg_conn) is True


# ── writer door + read shape ─────────────────────────────────────────────────


def test_the_assistant_row_keeps_the_next_step_block(pg_conn):
    """``insert_message`` → ``list_messages``: the JSONB round-trips unchanged.

    Red when the writer drops the parameter (NULL) or when the SELECT stops
    listing the column (KeyError).
    """
    conversation_id = _conversation(pg_conn)
    kbstore.insert_message(pg_conn, TENANT, conversation_id, role="user",
                           content=LEAVE_QUESTION)
    kbstore.insert_message(
        pg_conn, TENANT, conversation_id, role="assistant",
        content=kb_persona.ACTION_NOT_SUPPORTED_REPLY, verdict="abstained",
        tier=frames.TIER_ACTION, intent="policy_question", next_step=STEP)

    rows = kbstore.list_messages(pg_conn, TENANT, conversation_id)
    assert _assistant_row(rows)["next_step"] == STEP


def test_a_turn_without_a_next_step_stores_null(pg_conn):
    """The zero value stays NULL, not ``{}`` — a plain answer must not grow an
    empty block the FE would have to special-case."""
    conversation_id = _conversation(pg_conn)
    kbstore.insert_message(pg_conn, TENANT, conversation_id, role="assistant",
                           content="Nhân viên được nghỉ 12 ngày phép mỗi năm.",
                           verdict="answered", tier="T2_composer")

    assert _assistant_row(
        kbstore.list_messages(pg_conn, TENANT, conversation_id))["next_step"] is None


def test_the_transcript_page_returns_it(pg_conn):
    """The keyset pager is the route's door (``list_message_page``) — the window
    changed with TD-0343, the shape must still carry every persisted ``done``
    field."""
    conversation_id = _conversation(pg_conn)
    kbstore.insert_message(pg_conn, TENANT, conversation_id, role="assistant",
                           content=kb_persona.ACTION_NOT_SUPPORTED_REPLY,
                           verdict="abstained", tier=frames.TIER_ACTION,
                           next_step=STEP)

    page = kbstore.list_message_page(pg_conn, TENANT, conversation_id, limit=10)
    assert _assistant_row(page["messages"])["next_step"] == STEP


# ── the API boundary the FE reads ────────────────────────────────────────────


def test_the_route_carries_it_to_the_fe(client):
    """``GET /kb/conversations/{id}`` — the other side of the FE's ``KbMessage``.

    Red when the envelope or the read drops the key: the persisted branch of
    ``KbChat.tsx`` then renders ``undefined`` and the block is invisible again,
    which is exactly the bug this file is about.
    """
    with kb_connection() as conn:
        conversation_id = _conversation(conn)
        kbstore.insert_message(conn, TENANT, conversation_id, role="user",
                               content=LEAVE_QUESTION)
        kbstore.insert_message(
            conn, TENANT, conversation_id, role="assistant",
            content=kb_persona.ACTION_NOT_SUPPORTED_REPLY, verdict="abstained",
            tier=frames.TIER_ACTION, next_step=STEP)

    res = client.get(f"/kb/conversations/{conversation_id}", headers=_hdr(READER))
    assert res.status_code == 200, res.text
    row = _assistant_row(res.json()["messages"])
    assert row["next_step"] == STEP
    assert row["next_step"]["message_vi"] == STEP["message_vi"]


# ── producer ↔ store: one value traced across the swap ───────────────────────


def test_the_producer_persists_exactly_what_it_emitted(pg_conn):
    """Producer ↔ store traced on the real T0_action path: the frame carries no next
    step (the Intent Gateway owns leave requests) and the stored row holds NULL — the
    live bubble and the reopened bubble are still the same data."""
    conversation_id = _conversation(pg_conn)
    frame = frames.refuse(
        _turn(pg_conn, conversation_id), tier="T2_gate",
        verdict=frames.VERDICT_ABSTAINED, body=kb_persona.REFUSAL_NO_EVIDENCE,
        reason="kb_no_evidence")

    assert frame["data"]["tier"] == frames.TIER_ACTION
    assert frame["data"]["next_step"] is None

    stored = _assistant_row(kbstore.list_messages(pg_conn, TENANT, conversation_id))
    assert stored["id"] == frame["data"]["message_id"], "the row the FE will swap in"
    assert stored["next_step"] is None
