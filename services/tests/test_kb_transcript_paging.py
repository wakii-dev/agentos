"""Keyset paging of ``GET /kb/conversations/{id}`` — the transcript window (TD-0343).

Reopening a conversation used to read ``LIMIT 50`` **oldest-first**, so a thread
past ~25 turns opened on its OPENING turns: the latest answer was not on screen
and no parameter could reach it. The read now starts at the NEWEST message and
walks backwards one page at a time (``?before=<older_cursor>``), so what can
actually break in such a pager is covered here:

* page 1 is the newest window, and still chronological INSIDE the page (the FE
  renders a page as-is);
* walking ``older_cursor`` to the end reaches the very first message, each row
  exactly once — including rows that share ``created_at`` to the microsecond,
  where a timestamp-only cursor skips or repeats (the ``(created_at, id)``
  tie-break is what prevents it);
* the last page says ``has_older: false`` and mints no cursor;
* a cursor the server did not mint is 400, not a silent jump back to the newest
  page — a client bug must not look like missing history;
* ownership (R-09) is unchanged on every page: another employee gets 404, and a
  cursor minted inside the owner's thread does not open it for them;
* ``?offset=``/``?page=`` fail loudly here too (api-contract §3).

Runs against the per-test PostgreSQL clone (autouse isolation fixture), seeding
through the same pooled connection the routes use.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai.kb_conversation_page import encode_cursor

#: Two kb.read identities in the SAME tenant — ownership must separate them.
READER = "finance.approver"
OTHER_READER = "finance.auditor"
TENANT = "fptshop"

#: A thread longer than two pages, so the walk has a middle page to get wrong.
TOTAL = 120
#: The route's default page size (``limit``), asserted rather than assumed.
PAGE = 50


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _seed_thread(
    user_sub: str, count: int = TOTAL, *, tie: tuple[int, int] | None = None,
) -> str:
    """One conversation with ``count`` messages, oldest first.

    ``insert_message`` commits per row, so every row gets its own transaction
    timestamp (strictly increasing). ``tie=(start, stop)`` then forces that slice
    to share ONE ``created_at`` — keeping the slice exactly where it already was
    in the order — which is how a tie is made to straddle a page boundary.
    """
    with kb_connection() as conn:
        conversation_id = kbstore.create_conversation(
            conn, TENANT, user_sub, title="Hội thoại dài")
        ids = [
            kbstore.insert_message(
                conn, TENANT, conversation_id,
                role="user" if i % 2 == 0 else "assistant", content=f"msg-{i:03d}")
            for i in range(count)
        ]
        if tie:
            start, stop = tie
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE kb_message SET created_at = "
                    "  (SELECT created_at FROM kb_message WHERE id = %s) "
                    "WHERE id = ANY(%s::text[])",
                    (ids[start], ids[start:stop]),
                )
            conn.commit()
    return conversation_id


def _page(client: TestClient, user: str, conversation_id: str, **params) -> dict:
    res = client.get(f"/kb/conversations/{conversation_id}", params=params,
                     headers=_hdr(user))
    assert res.status_code == 200, res.text
    return res.json()


def _walk_back(
    client: TestClient, user: str, conversation_id: str, limit: int,
) -> tuple[list[str], int]:
    """Follow ``older_cursor`` to the start of the thread, prepending each page the
    way the FE does; returns every message content oldest-first + the page count."""
    contents: list[str] = []
    before: str | None = None
    pages = 0
    while True:
        params: dict[str, object] = {"limit": limit}
        if before:
            params["before"] = before
        body = _page(client, user, conversation_id, **params)
        page = [m["content"] for m in body["messages"]]
        # The page's own order contract is the server's sort key. Asserting on
        # CONTENT instead would be wrong for a tied seed: rows sharing
        # ``created_at`` have no chronological order, only the id tie-break.
        keys = [(m["created_at"], m["id"]) for m in body["messages"]]
        assert keys == sorted(keys), "một TRANG phải theo thứ tự (created_at, id) tăng"
        contents = page + contents
        pages += 1
        before = body["older_cursor"]
        if not before:
            assert body["has_older"] is False, "trang cuối vẫn báo has_older"
            return contents, pages
        assert body["has_older"] is True, "còn older_cursor nhưng has_older=False"
        assert pages < 20, "phân trang không kết thúc (con trỏ không lùi)"


def test_opening_a_long_thread_returns_its_newest_page(client):
    """TD-0343: the first read is the TAIL of the conversation, not its head."""
    conversation_id = _seed_thread(READER)
    body = _page(client, READER, conversation_id)

    contents = [m["content"] for m in body["messages"]]
    assert len(contents) == PAGE
    # The newest 50 of 120, still oldest-first inside the page.
    assert contents == [f"msg-{i:03d}" for i in range(TOTAL - PAGE, TOTAL)]
    assert body["has_older"] is True and body["older_cursor"]
    # The conversation's own fields still ride along: the envelope GREW by two
    # paging keys, nothing was renamed or dropped (FE ``KbConversationDetail``).
    assert set(body) == {"id", "title", "status", "scope", "created_at", "updated_at",
                         "messages", "older_cursor", "has_older"}
    assert body["id"] == conversation_id and body["status"] == "active"
    assert body["scope"] is None
    # One transcript row — the FE type is ``KbMessage``. The pin stays EXACT; it grew
    # by ``next_step`` when that ``done`` field got a column (TD-0426), nothing else.
    assert set(body["messages"][0]) == {
        "id", "role", "content", "citations", "verdict", "tier", "intent",
        "feedback", "feedback_note", "created_at", "scope_id", "scope_label",
        "standalone_question", "clarify_options", "next_step",
    }


def test_older_pages_walk_back_to_the_first_message_without_gap_or_duplicate(client):
    conversation_id = _seed_thread(READER)
    contents, pages = _walk_back(client, READER, conversation_id, limit=PAGE)

    assert pages == 3, "120 tin / 50 mỗi trang phải là 3 trang"
    assert contents == [f"msg-{i:03d}" for i in range(TOTAL)]
    assert len(contents) == len(set(contents)) == TOTAL


def test_a_created_at_tie_across_the_page_boundary_is_neither_repeated_nor_skipped(client):
    # Page 1 of a 120-message thread starts at msg-070, so a tie over 066..073
    # straddles that boundary — the case a timestamp-only cursor gets wrong.
    conversation_id = _seed_thread(READER, tie=(66, 74))
    contents, _ = _walk_back(client, READER, conversation_id, limit=PAGE)

    assert len(contents) == TOTAL, "có tin bị lặp hoặc bị bỏ qua ở chỗ trùng mốc giờ"
    assert set(contents) == {f"msg-{i:03d}" for i in range(TOTAL)}


def test_a_small_page_size_still_covers_the_whole_thread(client):
    conversation_id = _seed_thread(READER, 7)
    contents, pages = _walk_back(client, READER, conversation_id, limit=2)

    assert pages == 4  # 2 + 2 + 2 + 1
    assert contents == [f"msg-{i:03d}" for i in range(7)]


def test_limit_is_clamped_not_rejected(client):
    """Same contract as every other KB list read (``kb_answer_store._clamp``)."""
    conversation_id = _seed_thread(READER, 5)
    body = _page(client, READER, conversation_id, limit=9999)

    assert len(body["messages"]) == 5
    assert body["has_older"] is False and body["older_cursor"] is None


@pytest.mark.parametrize("bad", ["not-base64!!", "e30", "WyJub3QtYS1kYXRlIiwia2JtX3giXQ"])
def test_forged_before_cursor_is_rejected_not_silently_the_newest_page(client, bad):
    conversation_id = _seed_thread(READER, 3)
    res = client.get(f"/kb/conversations/{conversation_id}",
                     params={"limit": 2, "before": bad}, headers=_hdr(READER))

    assert res.status_code == 400, f"cursor rác {bad!r} phải trả 400"
    assert res.json()["detail"]["error"] == "INVALID_CURSOR"


def test_another_employees_transcript_stays_404_on_every_page(client):
    """R-09 unchanged: the cursor only moves a window inside a conversation the
    route has ALREADY proven the caller owns — it is not a way in."""
    conversation_id = _seed_thread(READER, 60)
    owner_page = _page(client, READER, conversation_id, limit=PAGE)
    assert owner_page["older_cursor"]

    for params in ({}, {"before": owner_page["older_cursor"]}):
        res = client.get(f"/kb/conversations/{conversation_id}", params=params,
                         headers=_hdr(OTHER_READER))
        assert res.status_code == 404, "lọt transcript của người khác"
        assert res.json()["detail"]["error"] == "CONVERSATION_NOT_FOUND"

    # A cursor minted from a row of their OWN thread does not open this one either.
    with kb_connection() as conn:
        rows = kbstore.list_messages(conn, TENANT, conversation_id, limit=1)
    stolen = encode_cursor(rows[0]["created_at"], rows[0]["id"])
    assert client.get(f"/kb/conversations/{conversation_id}",
                      params={"before": stolen}, headers=_hdr(OTHER_READER)
                      ).status_code == 404


@pytest.mark.parametrize("param", ["offset", "page", "per_page"])
def test_offset_pagination_is_rejected_on_the_transcript_too(client, param):
    """api-contract §3: those names are reserved to FAIL LOUDLY (TD-0346)."""
    conversation_id = _seed_thread(READER, 3)
    res = client.get(f"/kb/conversations/{conversation_id}", params={param: 50},
                     headers=_hdr(READER))

    assert res.status_code == 400
    assert res.json()["detail"]["error"] == "OFFSET_PAGINATION_UNSUPPORTED"
    assert param in res.json()["detail"]["detail"]
