"""Keyset paging of ``GET /kb/conversations`` (chat sidebar history).

The sidebar used to render the caller's whole conversation list in one response;
it is now paged per ``docs/conventions/api-contract.md`` §3 (cursor only). What
can actually break in a keyset pager is covered here:

* walking every page returns each conversation EXACTLY once — including rows
  that share ``updated_at`` to the microsecond (a timestamp-only cursor skips or
  repeats those, which is the bug the ``(updated_at, id)`` tie-breaker prevents);
* ``has_more`` is false on the last page, and its ``next_cursor`` is null;
* a cursor the server did not mint is 400, not a silent page 1;
* ``?offset=``/``?page=``/``?per_page=`` fail loudly instead of being ignored
  (api-contract §3 reserves the names — TD-0346);
* ``limit`` is clamped to ``MAX_PAGE_LIMIT``;
* owner scoping (R-09) still holds on every page, cursors included — another
  employee's conversations never appear, and their cursor cannot reach them.

R-28 (triage #18 "tìm lại hội thoại cũ") adds ``?q=`` to the SAME endpoint, so
the search cases live here too: diacritic/case-insensitive matching on the title
AND on the employee's own question text, the assistant's wording deliberately not
searched, LIKE metacharacters treated as literals, owner scoping under search,
and the cursor contract holding unchanged while a filter is applied.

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
from services.runtime.ai.kb_conversation_page import MAX_PAGE_LIMIT, encode_cursor

#: Two kb.read identities in the SAME tenant — ownership must separate them.
READER = "finance.approver"
OTHER_READER = "finance.auditor"
TENANT = "fptshop"


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _seed(user_sub: str, count: int, *, tied: int = 0) -> list[str]:
    """``count`` conversations for ``user_sub``, newest last.

    ``updated_at`` is set explicitly so the order is deterministic (``NOW()`` is
    the same value for every row inside one transaction). The LAST ``tied`` rows
    share one timestamp, which is what puts a tie across a page boundary.
    """
    ids: list[str] = []
    with kb_connection() as conn:
        for i in range(count):
            ids.append(kbstore.create_conversation(
                conn, TENANT, user_sub, title=f"Hội thoại {i}"))
        with conn.cursor() as cur:
            for i, conversation_id in enumerate(ids):
                day = 1 + min(i, count - tied)
                cur.execute(
                    "UPDATE kb_conversation SET updated_at = %s::timestamptz "
                    "WHERE id = %s",
                    (f"2026-10-{day:02d} 09:00:00.123456+07", conversation_id),
                )
        conn.commit()
    return ids


def _walk(client: TestClient, user: str, limit: int) -> tuple[list[str], int]:
    """Follow ``next_cursor`` to the end; returns every id seen + the page count."""
    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, object] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        body = client.get("/kb/conversations", params=params, headers=_hdr(user)).json()
        pages += 1
        seen.extend(c["id"] for c in body["conversations"])
        cursor = body["next_cursor"]
        if not cursor:
            assert body["has_more"] is False, "trang cuối vẫn báo has_more"
            return seen, pages
        assert body["has_more"] is True, "còn next_cursor nhưng has_more=False"
        assert pages < 20, "phân trang không kết thúc (cursor không tiến)"


def test_pages_cover_every_conversation_once_including_ties(client):
    # 4 of the 7 rows share one updated_at ⇒ the tie straddles the page boundary
    # at limit=3 (rows 4..7 of the DESC order are all equal on updated_at).
    seeded = _seed(READER, 7, tied=4)
    seen, pages = _walk(client, READER, limit=3)

    assert pages == 3, "7 hội thoại / limit 3 phải là 3 trang"
    assert len(seen) == len(set(seen)) == len(seeded), "có id bị lặp hoặc bị bỏ"
    assert set(seen) == set(seeded)


def test_pages_stay_in_updated_at_desc_order_across_the_cursor(client):
    _seed(READER, 5)
    first = client.get("/kb/conversations", params={"limit": 2},
                       headers=_hdr(READER)).json()
    second = client.get("/kb/conversations",
                        params={"limit": 2, "cursor": first["next_cursor"]},
                        headers=_hdr(READER)).json()

    stamps = [c["updated_at"] for c in first["conversations"] + second["conversations"]]
    assert stamps == sorted(stamps, reverse=True), "trang sau không nối tiếp thứ tự DESC"


def test_last_page_reports_no_more(client):
    _seed(READER, 2)
    body = client.get("/kb/conversations", params={"limit": 50},
                      headers=_hdr(READER)).json()

    assert len(body["conversations"]) == 2
    assert body["has_more"] is False and body["next_cursor"] is None


def test_empty_list_has_no_cursor(client):
    body = client.get("/kb/conversations", headers=_hdr(READER)).json()

    assert body == {"conversations": [], "next_cursor": None, "has_more": False}


@pytest.mark.parametrize("bad", ["not-base64!!", "", "e30", "WyJub3QtYS1kYXRlIiwia2JjX3giXQ"])
def test_forged_cursor_is_rejected_not_silently_page_one(client, bad):
    _seed(READER, 3)
    res = client.get("/kb/conversations", params={"limit": 2, "cursor": bad},
                     headers=_hdr(READER))

    if bad == "":
        # An empty cursor is "no cursor" (``qs`` drops empties) ⇒ page 1, not 400.
        assert res.status_code == 200 and len(res.json()["conversations"]) == 2
        return
    assert res.status_code == 400, f"cursor rác {bad!r} phải trả 400"
    assert res.json()["detail"]["error"] == "INVALID_CURSOR"


def test_limit_is_clamped_to_the_page_ceiling(client):
    _seed(READER, 3)
    body = client.get("/kb/conversations", params={"limit": MAX_PAGE_LIMIT + 9000},
                      headers=_hdr(READER)).json()

    # Clamped, not rejected (same contract as every other KB list read).
    assert len(body["conversations"]) == 3
    assert body["has_more"] is False


@pytest.mark.parametrize("param", ["offset", "page", "per_page"])
def test_offset_pagination_fails_loudly_instead_of_being_ignored(client, param):
    """api-contract §3 reserves these names so they "fail loudly" (TD-0346).

    FastAPI drops query params a handler does not declare, so ``?offset=50`` used
    to return page 1 with a 200: a client paging that way saw the same 50 rows
    forever and silently lost the rest of its history. The only honest answer is
    400 + the cursor to use instead.
    """
    _seed(READER, 3)
    res = client.get("/kb/conversations", params={"limit": 2, param: 2},
                     headers=_hdr(READER))

    assert res.status_code == 400, f"?{param}= phải bị từ chối, không bị bỏ qua"
    detail = res.json()["detail"]
    assert detail["error"] == "OFFSET_PAGINATION_UNSUPPORTED"
    assert param in detail["detail"] and "cursor" in detail["detail"]


def test_the_cursor_envelope_keeps_its_key_name(client):
    """The page envelope is ``conversations`` (not api-contract §3's ``items``) —
    a deliberate additive choice so the FE/tests already reading that key keep
    working, same as ``/guard/events`` → ``events``. Renaming it is a breaking
    change and needs its own ADR + deprecation window (§10 → TD-0346)."""
    _seed(READER, 1)
    body = client.get("/kb/conversations", headers=_hdr(READER)).json()

    assert set(body) == {"conversations", "next_cursor", "has_more"}


def test_another_users_conversations_never_appear_on_any_page(client):
    mine = _seed(READER, 3)
    theirs = _seed(OTHER_READER, 3)

    seen, _ = _walk(client, READER, limit=1)
    assert set(seen) == set(mine)
    assert not set(seen) & set(theirs), "lọt hội thoại của người khác"

    # A cursor minted from THEIR newest row cannot pull their rows either: the
    # owner filter is in the WHERE clause, the cursor only moves the window.
    with kb_connection() as conn:
        rows = kbstore.list_conversations(conn, TENANT, OTHER_READER, limit=1)
    newest = rows["conversations"][0]
    assert newest["id"] in theirs
    stolen = encode_cursor(newest["updated_at"], newest["id"])
    body = client.get("/kb/conversations", params={"limit": 50, "cursor": stolen},
                      headers=_hdr(READER)).json()
    assert all(c["id"] in mine for c in body["conversations"])


# ── R-28 · ?q= — finding an old thread again (triage #18) ────────────────────


def _seed_titled(user_sub: str, title: str, *, asked: str = "", answered: str = "") -> str:
    """One conversation with an explicit title and (optionally) one real turn."""
    with kb_connection() as conn:
        conversation_id = kbstore.create_conversation(conn, TENANT, user_sub, title=title)
        if asked:
            kbstore.insert_message(conn, TENANT, conversation_id, role="user",
                                   content=asked)
        if answered:
            kbstore.insert_message(conn, TENANT, conversation_id, role="assistant",
                                   content=answered, verdict="answered", tier="T2")
        conn.commit()
    return conversation_id


def _search(client: TestClient, user: str, needle: str, **extra) -> list[str]:
    body = client.get("/kb/conversations", params={"q": needle, "limit": 50, **extra},
                      headers=_hdr(user)).json()
    return [c["id"] for c in body["conversations"]]


@pytest.mark.parametrize("needle", ["cong tac phi", "Công tác phí", "CÔNG TÁC",
                                    "công tác phí"])
def test_the_title_matches_without_diacritics_or_case(client, needle):
    """The acceptance criterion: typing "cong tac phi" finds "công tác phí".

    Folded through ``kb_unaccent`` on BOTH sides — the same IMMUTABLE function the
    retrieval lexical leg uses, so the sidebar and chat agree on what "matches".
    """
    wanted = _seed_titled(READER, "Hoàn ứng công tác phí")
    _seed_titled(READER, "Nghỉ phép hằng năm")

    assert _search(client, READER, needle) == [wanted]


def test_the_question_text_matches_even_when_the_title_does_not(client):
    """The title is only the FIRST question (truncated), so a thread's later
    questions are unreachable by title alone — which is exactly the "tìm lại hội
    thoại cũ" case."""
    wanted = _seed_titled(READER, "Xin chào", asked="cho em hỏi về công tác phí với")
    _seed_titled(READER, "Xin chào bạn", asked="nghỉ phép bao nhiêu ngày")

    assert _search(client, READER, "cong tac phi") == [wanted]


def test_the_assistants_own_wording_is_not_searched(client):
    """Deliberate: matching the answer text would return every thread where Tím
    merely mentioned the topic, burying the ones where somebody ASKED about it."""
    _seed_titled(READER, "Xin chào", asked="cho em hỏi chính sách",
                 answered="Theo quy định về công tác phí, anh chị được...")

    assert _search(client, READER, "cong tac phi") == []


def test_a_blank_q_is_no_filter(client):
    seeded = _seed(READER, 3)

    for needle in ("", "   "):
        assert set(_search(client, READER, needle)) == set(seeded)


def test_like_metacharacters_in_the_needle_are_literal(client):
    """A needle is RAW USER INPUT. Under ``LIKE '%' || needle || '%'`` a typed
    ``%`` or ``_`` is a WILDCARD, so searching "tăng lương 100%" would quietly
    return every conversation. ``strpos`` has no metacharacters — RED if the
    predicate goes back to ``LIKE``."""
    literal = _seed_titled(READER, "Tăng lương 100% từ tháng 7")
    _seed_titled(READER, "Nghỉ phép hằng năm")

    assert _search(client, READER, "100%") == [literal]
    assert _search(client, READER, "%") == [literal], "'%' phải là ký tự, không phải wildcard"
    assert _search(client, READER, "_") == []


def test_search_never_reaches_another_employees_thread(client):
    """R-09 holds under search too: the owner filter is in the WHERE clause, so a
    needle that matches someone else's thread returns nothing — and their cursor
    cannot re-position into it either."""
    theirs = _seed_titled(OTHER_READER, "Hoàn ứng công tác phí")
    mine = _seed_titled(READER, "Nghỉ phép hằng năm")

    assert _search(client, READER, "cong tac phi") == []
    assert _search(client, OTHER_READER, "cong tac phi") == [theirs]
    assert _search(client, READER, "nghi phep") == [mine]


def test_the_cursor_contract_is_unchanged_under_a_filter(client):
    """``q`` is part of the WHERE clause, so it applies identically on every page:
    walking the pages of a filtered list still yields each match exactly once,
    the last page reports ``has_more=False``, and the envelope keeps its keys."""
    matches = {_seed_titled(READER, f"Hoàn ứng công tác phí lần {i}") for i in range(5)}
    for i in range(3):
        _seed_titled(READER, f"Nghỉ phép {i}")

    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, object] = {"q": "cong tac phi", "limit": 2}
        if cursor:
            params["cursor"] = cursor
        body = client.get("/kb/conversations", params=params, headers=_hdr(READER)).json()
        assert set(body) == {"conversations", "next_cursor", "has_more"}
        pages += 1
        seen.extend(c["id"] for c in body["conversations"])
        cursor = body["next_cursor"]
        if not cursor:
            assert body["has_more"] is False
            break
        assert body["has_more"] is True
        assert pages < 10, "phân trang có lọc không kết thúc"

    assert pages == 3, "5 kết quả / limit 2 phải là 3 trang"
    assert len(seen) == len(set(seen)) == len(matches)
    assert set(seen) == matches, "trang có lọc bỏ sót hoặc lặp kết quả"


def test_a_forged_cursor_is_still_400_when_searching(client):
    _seed_titled(READER, "Hoàn ứng công tác phí")

    res = client.get("/kb/conversations",
                     params={"q": "cong tac phi", "cursor": "not-base64!!"},
                     headers=_hdr(READER))

    assert res.status_code == 400
    assert res.json()["detail"]["error"] == "INVALID_CURSOR"
