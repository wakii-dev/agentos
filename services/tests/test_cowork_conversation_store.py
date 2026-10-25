"""Spec cowork-chat-sessions H1 §2–§3 on real Postgres: the transcript write path, owner
isolation of every read/edit, and ONE ``kb_conversation`` per Cowork thread.
"""
from __future__ import annotations

import pytest

from services.runtime import cowork_conversation_store as store
from services.runtime.ai import chat_cards as cards
from services.runtime.ai import kb_answer_store
from services.runtime.ai import surface_cowork

TENANT = "fptshop"
OWNER = "finance.lead"
OTHER = "someone.else"
CID = "conv_0123456789ab"


def _run_status(run_id: str = "run_abc123") -> dict:
    return cards.run_status(run_id=run_id, workflow_id="wf_1", phase="running",
                            step_index=0, steps_total=2)


def _record(conn, *, cid=CID, owner=OWNER, user="Cập nhật 5 link TikTok", text="Dạ, em làm.",
            cards_=(), notice=""):
    return store.record_exchange(conn, tenant_id=TENANT, owner_id=owner, conversation_id=cid,
                                 user_text=user, assistant_text=text, cards=cards_,
                                 notice=notice)


def _turns(conn, cid=CID) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT seq, role, text, cards FROM cowork_turns WHERE conversation_id = %s "
                    "ORDER BY seq", (cid,))
        return [dict(r) for r in cur.fetchall()]


# ── pure helpers ─────────────────────────────────────────────────────────────

def test_answers_turn_id_is_the_of_turn_of_a_confirm_or_form_only():
    from types import SimpleNamespace as M

    from services.api._cowork_transcript import answers_turn_id

    assert answers_turn_id(M(kind="confirm", of_turn="plan_1", decision="cancel")) == "plan_1"
    assert answers_turn_id(M(kind="form", of_turn=" turn_f ")) == "turn_f"
    # A chip answers "the newest turn", not a card of a block; text has no of_turn.
    assert answers_turn_id(M(kind="chip", of_turn="turn_c")) is None
    assert answers_turn_id(M(kind="text", text="Đồng ý")) is None


def test_the_answer_link_is_stored_on_the_user_turn_only(pg_conn):
    store.record_exchange(pg_conn, tenant_id=TENANT, owner_id=OWNER, conversation_id=CID,
                          user_text="Đồng ý", assistant_text="Dạ.", cards=(),
                          answers_turn_id="plan_9")
    _record(pg_conn, user="Đồng ý")   # typed "Đồng ý": same words, NO link
    turns = store.turns_page(pg_conn, tenant_id=TENANT, conversation_id=CID)["turns"]
    assert [(t["role"], t["answers_turn_id"]) for t in turns] == [
        ("user", "plan_9"), ("assistant", None), ("user", None), ("assistant", None)]


@pytest.mark.parametrize("text,title", [
    ("  Cập nhật   link\nTikTok ", "Cập nhật link TikTok"),
    ("x" * 60, "x" * 60),
    ("a " * 40, ("a " * 30).strip()[:59].rstrip() + "…"),
])
def test_auto_title_collapses_whitespace_and_cuts_at_60(text, title):
    assert store.auto_title(text) == title
    assert len(store.auto_title(text)) <= 60


def test_ids_are_validated_by_shape():
    assert store.is_conversation_id(CID)
    for bad in ("conv_8f21ac9b", "conv_0123456789AB", "x" + CID, "", None):
        assert not store.is_conversation_id(bad)


def test_thinking_is_never_stored_and_links_come_from_cards():
    kept = store.storable_cards([cards.thinking("…"), _run_status(), {"card": "bogus"}])
    assert [c["card"] for c in kept] == ["run_status"]
    teach = cards.next_steps([{"id": "/workflows/new/ts_42", "kind": "link",
                               "label": "Mở phiên Dạy việc"}])
    confirm = {"card": "confirm", "turn_id": "turn_a91c3f"}
    assert store.links_from_cards([_run_status(), _run_status(), teach, confirm]) == [
        ("run", "run_abc123"), ("teach", "ts_42"), ("confirm", "turn_a91c3f")]


# ── write path ───────────────────────────────────────────────────────────────

def test_first_exchange_creates_the_thread_with_an_auto_title(pg_conn):
    turn_id = _record(pg_conn, cards_=[cards.thinking("…"), _run_status()])
    assert turn_id and turn_id.startswith("ctu_")
    rows = _turns(pg_conn)
    assert [(r["seq"], r["role"]) for r in rows] == [(1, "user"), (2, "assistant")]
    assert rows[1]["text"] == "Dạ, em làm."
    assert [c["card"] for c in rows[1]["cards"]] == ["run_status"]   # thinking dropped
    with pg_conn.cursor() as cur:
        cur.execute("SELECT owner_id, title, title_source FROM cowork_conversations")
        assert dict(cur.fetchone()) == {"owner_id": OWNER, "title": "Cập nhật 5 link TikTok",
                                        "title_source": "auto"}
        cur.execute("SELECT kind, ref_id, turn_id FROM cowork_conversation_links")
        assert [dict(r) for r in cur.fetchall()] == [
            {"kind": "run", "ref_id": "run_abc123", "turn_id": turn_id}]


def test_seq_keeps_growing_and_title_is_not_overwritten(pg_conn):
    _record(pg_conn)
    _record(pg_conn, user="câu thứ hai", notice="Em gặp lỗi")
    assert [(r["seq"], r["role"]) for r in _turns(pg_conn)] == [
        (1, "user"), (2, "assistant"), (3, "user"), (4, "assistant"), (5, "notice")]
    assert store.get_owned(pg_conn, tenant_id=TENANT, owner_id=OWNER,
                           conversation_id=CID)["title"] == "Cập nhật 5 link TikTok"


def test_someone_elses_thread_is_never_written(pg_conn):
    _record(pg_conn)
    assert _record(pg_conn, owner=OTHER, user="chen ngang") is None
    assert len(_turns(pg_conn)) == 2


def test_a_malformed_id_is_not_stored(pg_conn):
    assert _record(pg_conn, cid="conv_8f21ac9b") is None
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM cowork_conversations")
        assert cur.fetchone()["n"] == 0


# ── reads + edits, owner-only ────────────────────────────────────────────────

def test_list_is_owner_only_newest_first_with_search_and_cursor(pg_conn):
    ids = [f"conv_00000000000{i}" for i in range(3)]
    for i, cid in enumerate(ids):
        _record(pg_conn, cid=cid, user=f"Báo cáo công tác phí {i}" if i else "Đối soát hoá đơn")
    _record(pg_conn, cid="conv_0000000000ff", owner=OTHER, user="Báo cáo của người khác")
    page = store.list_page(pg_conn, tenant_id=TENANT, owner_id=OWNER, limit=2)
    assert [r["conversation_id"] for r in page["conversations"]] == [ids[2], ids[1]]
    assert page["has_more"] and page["next_cursor"]
    rest = store.list_page(pg_conn, tenant_id=TENANT, owner_id=OWNER, limit=2,
                           cursor=page["next_cursor"])
    assert [r["conversation_id"] for r in rest["conversations"]] == [ids[0]]
    assert not rest["has_more"] and rest["next_cursor"] is None
    found = store.list_page(pg_conn, tenant_id=TENANT, owner_id=OWNER, q="cong tac PHI")
    assert {r["conversation_id"] for r in found["conversations"]} == {ids[1], ids[2]}
    by_turn = store.list_page(pg_conn, tenant_id=TENANT, owner_id=OWNER, q="em làm")
    assert len(by_turn["conversations"]) == 3       # assistant text is searched too
    assert store.list_page(pg_conn, tenant_id=TENANT, owner_id=OWNER,
                           q="100%")["conversations"] == []   # no wildcard


def test_get_rename_hide_are_owner_only_and_hide_is_idempotent(pg_conn):
    _record(pg_conn)
    args = dict(tenant_id=TENANT, conversation_id=CID)
    assert store.get_owned(pg_conn, owner_id=OTHER, **args) is None
    assert store.rename(pg_conn, owner_id=OTHER, title="x", **args) is None
    assert store.hide(pg_conn, owner_id=OTHER, **args) is None
    renamed = store.rename(pg_conn, owner_id=OWNER, title="  Việc   TikTok ", **args)
    assert renamed["title"] == "Việc TikTok"
    assert store.get_owned(pg_conn, owner_id=OWNER, **args)["title_source"] == "user"
    assert store.hide(pg_conn, owner_id=OWNER, **args) is True
    assert store.hide(pg_conn, owner_id=OWNER, **args) is False
    assert store.get_owned(pg_conn, owner_id=OWNER, **args) is None
    assert store.list_page(pg_conn, tenant_id=TENANT, owner_id=OWNER)["conversations"] == []


def test_a_new_turn_un_hides_a_hidden_thread(pg_conn):
    _record(pg_conn)
    args = dict(tenant_id=TENANT, conversation_id=CID)
    assert store.hide(pg_conn, owner_id=OWNER, **args) is True
    assert store.get_owned(pg_conn, owner_id=OWNER, **args) is None
    assert _record(pg_conn, user="Tiếp tục", text="Dạ.") is not None
    assert store.get_owned(pg_conn, owner_id=OWNER, **args)["conversation_id"] == CID
    listed = store.list_page(pg_conn, tenant_id=TENANT, owner_id=OWNER)["conversations"]
    assert [c["conversation_id"] for c in listed] == [CID]
    assert [t["seq"] for t in _turns(pg_conn)] == [1, 2, 3, 4]


def test_turns_page_is_the_newest_page_ascending(pg_conn):
    for i in range(3):
        _record(pg_conn, user=f"q{i}", text=f"a{i}")
    page = store.turns_page(pg_conn, tenant_id=TENANT, conversation_id=CID, limit=4)
    assert [t["seq"] for t in page["turns"]] == [3, 4, 5, 6] and page["has_more"]
    older = store.turns_page(pg_conn, tenant_id=TENANT, conversation_id=CID, limit=4, before=3)
    assert [t["seq"] for t in older["turns"]] == [1, 2] and not older["has_more"]


# ── KB reuse (H1 §3) ─────────────────────────────────────────────────────────

class _P:
    username = OWNER
    groups: list = []
    roles: list = []
    departments: list = []


def _fake_kb(monkeypatch, seen: list):
    def run_kb_turn(conn, **kw):
        seen.append(kw["conversation_id"])
        yield {"event": "done", "data": {"reply": "ok", "verdict": "answered",
                                         "citations": []}}
    monkeypatch.setattr("services.runtime.ai.kb_answer.run_kb_turn", run_kb_turn)


def test_kb_turns_of_one_thread_share_one_kb_conversation(pg_conn, monkeypatch):
    seen: list[str] = []
    _fake_kb(monkeypatch, seen)
    for question in ("Công tác phí là gì?", "Còn ở Hà Nội thì sao?"):
        surface_cowork._kb_answer(pg_conn, principal=_P(), tenant_id=TENANT, question=question,
                                  turn_id="t1", cowork_conversation_id=CID)
    assert len(seen) == 2 and seen[0] == seen[1]
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_conversation WHERE user_sub = %s", (OWNER,))
        assert cur.fetchone()["n"] == 1
        cur.execute("SELECT kb_conversation_id, title FROM cowork_conversations")
        row = cur.fetchone()
    assert row["kb_conversation_id"] == seen[0] and row["title"] == "Công tác phí là gì?"
    # Another thread ⇒ its own KB conversation.
    surface_cowork._kb_answer(pg_conn, principal=_P(), tenant_id=TENANT, question="q",
                              turn_id="t2", cowork_conversation_id="conv_0123456789ac")
    assert seen[2] != seen[0]


def test_an_archived_kb_conversation_is_replaced_not_reused(pg_conn, monkeypatch):
    seen: list[str] = []
    _fake_kb(monkeypatch, seen)
    kw = dict(principal=_P(), tenant_id=TENANT, question="q", turn_id="t",
              cowork_conversation_id=CID)
    surface_cowork._kb_answer(pg_conn, **kw)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_conversation SET status = 'archived' WHERE id = %s", (seen[0],))
    pg_conn.commit()
    surface_cowork._kb_answer(pg_conn, **kw)
    assert seen[1] != seen[0]
    assert store.kb_conversation_for(pg_conn, tenant_id=TENANT, owner_id=OWNER,
                                     conversation_id=CID) == seen[1]


def test_no_thread_or_a_foreign_thread_gets_a_fresh_kb_conversation(pg_conn, monkeypatch):
    seen: list[str] = []
    _fake_kb(monkeypatch, seen)
    _record(pg_conn, owner=OTHER)
    for cid in (None, None, CID):
        surface_cowork._kb_answer(pg_conn, principal=_P(), tenant_id=TENANT, question="q",
                                  turn_id="t", cowork_conversation_id=cid)
    assert len(set(seen)) == 3
    with pg_conn.cursor() as cur:
        cur.execute("SELECT owner_id, kb_conversation_id FROM cowork_conversations")
        assert dict(cur.fetchone()) == {"owner_id": OTHER, "kb_conversation_id": None}
    assert kb_answer_store.get_conversation(pg_conn, TENANT, seen[2])["user_sub"] == OWNER
