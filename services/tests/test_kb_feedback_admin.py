"""T-2 (spec kb-feedback-wave) R-9: feedback reasons + the KB-admin review surface.

Runs against the per-test PostgreSQL clone (the autouse PG isolation fixture rebinds
``app._store``), so the ``kb_message.feedback_reason`` CHECK added by T-0 is the one
under test.

Covered:

* ``POST /kb/messages/{id}/feedback`` — ``reason`` is MANDATORY on 👎 (422 with
  ``message_vi``), optional on 👍, bounded to the DB's vocabulary, and persisted;
* ``GET /kb/feedback`` — ``kb.admin`` only; each row carries the employee's
  question, the answer, citations, verdict/tier, ``conversation_id`` + ``user_sub``;
  filters by value / reason / date range; cursor-paged (offset params rejected);
* ``GET /kb/feedback/summary`` — counts over the SAME window as the list;
* **tenant isolation** — one chain's admin never sees another chain's feedback.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.ai import kb_feedback_store as feedback_store

#: finance.lead → authoring group ⇒ kb.admin (reads the review screen).
ADMIN = "finance.lead"
#: finance.approver → kb.read only ⇒ may vote, must NOT read the review screen.
ASKER = "finance.approver"
#: builder.longchau → kb.admin, but in the OTHER chain (isolation probe).
OTHER_ADMIN = "builder.longchau"
TENANT = "fptshop"
OTHER_TENANT = "long_chau"

CITATIONS = [{"document_id": 1, "doc_code": "QĐ-2026-311",
              "section_path": "Điều 5", "title": "Nghỉ phép"}]


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _seed_turn(tenant: str, user: str, question: str, answer: str, *,
               verdict: str = "answered", tier: str = "T2_rag",
               citations: list | None = None) -> tuple[str, str]:
    """One real question/answer pair through the store doors → ``(conv_id, msg_id)``."""
    from services.runtime.ai import kb_answer_store as store

    with kb_connection() as conn:
        conversation_id = store.create_conversation(conn, tenant, user, title=question)
        store.insert_message(conn, tenant, conversation_id, role="user",
                             content=question)
        message_id = store.insert_message(
            conn, tenant, conversation_id, role="assistant", content=answer,
            citations=(citations if citations is not None else CITATIONS),
            verdict=verdict, tier=tier, intent="policy_question")
    return conversation_id, message_id


def _vote(message_id: str, *, value: int, reason: str | None = None,
          note: str = "", tenant: str = TENANT) -> None:
    with kb_connection() as conn:
        assert feedback_store.set_feedback(conn, tenant, message_id, value=value,
                                           reason=reason, note=note)


def _row(message_id: str) -> dict:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT feedback, feedback_reason, feedback_note FROM kb_message "
                    "WHERE id = %s", (message_id,))
        return dict(cur.fetchone())


def _age(message_id: str, days: int) -> None:
    """Backdate a rated turn so the date filters have something to exclude."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_message SET created_at = NOW() - make_interval(days => %s) "
                    "WHERE id = %s", (int(days), message_id))
        conn.commit()


# ── POST feedback: reason is mandatory on 👎 ────────────────────────────────


def test_thumbs_down_without_a_reason_is_refused_readably(client):
    _conv, message_id = _seed_turn(TENANT, ASKER, "Phép năm mấy ngày?", "12 ngày.")
    res = client.post(f"/kb/messages/{message_id}/feedback", headers=_hdr(ASKER),
                      json={"value": -1})
    assert res.status_code == 422, res.text
    payload = res.json()["detail"]
    assert payload["error"] == "VALIDATION_ERROR"
    assert payload["fields"]["reason"]
    assert "lý do" in payload["message_vi"].lower()
    assert _row(message_id)["feedback"] is None, "a refused vote must not be stored"


@pytest.mark.parametrize("reason", ["wrong_info", "missing_info", "irrelevant",
                                    "hard_to_understand", "other"])
def test_every_reason_in_the_vocabulary_is_accepted_and_stored(client, reason):
    _conv, message_id = _seed_turn(TENANT, ASKER, "Phép năm mấy ngày?", "12 ngày.")
    res = client.post(f"/kb/messages/{message_id}/feedback", headers=_hdr(ASKER),
                      json={"value": -1, "reason": reason, "note": "thiếu mốc 3 ngày"})
    assert res.status_code == 200, res.text
    assert res.json()["reason"] == reason
    row = _row(message_id)
    assert (row["feedback"], row["feedback_reason"]) == (-1, reason)
    assert row["feedback_note"] == "thiếu mốc 3 ngày"


def test_reason_vocabulary_is_closed(client):
    """An unbounded reason would fragment the very count the screen groups by."""
    _conv, message_id = _seed_turn(TENANT, ASKER, "Phép năm?", "12 ngày.")
    assert client.post(f"/kb/messages/{message_id}/feedback", headers=_hdr(ASKER),
                       json={"value": -1, "reason": "sai_thong_tin"}).status_code == 422
    with kb_connection() as conn:
        with pytest.raises(ValueError, match="feedback_reason"):
            feedback_store.set_feedback(conn, TENANT, message_id, value=-1,
                                        reason="sai_thong_tin")
    assert feedback_store.FEEDBACK_REASONS == (
        "wrong_info", "missing_info", "irrelevant", "hard_to_understand", "other")


def test_thumbs_up_needs_no_reason(client):
    _conv, message_id = _seed_turn(TENANT, ASKER, "Phép năm?", "12 ngày.")
    res = client.post(f"/kb/messages/{message_id}/feedback", headers=_hdr(ASKER),
                      json={"value": 1})
    assert res.status_code == 200, res.text
    row = _row(message_id)
    assert (row["feedback"], row["feedback_reason"]) == (1, None)


# ── GET /kb/feedback: permissions ───────────────────────────────────────────


@pytest.mark.parametrize("path", ["/kb/feedback", "/kb/feedback/summary"])
def test_review_surface_requires_a_token(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", ["/kb/feedback", "/kb/feedback/summary"])
def test_asking_the_chatbot_does_not_open_the_review_surface(client, path):
    """A rated turn carries ANOTHER employee's question ⇒ kb.admin, not kb.read."""
    assert client.get(path, headers=_hdr(ASKER)).status_code == 403


# ── GET /kb/feedback: shape + filters ───────────────────────────────────────


def test_row_carries_question_answer_citations_verdict_and_owner(client):
    conversation_id, message_id = _seed_turn(
        TENANT, ASKER, "Nghỉ phép năm được bao nhiêu ngày?",
        "Nhân viên được nghỉ 12 ngày phép mỗi năm.", verdict="answered", tier="T1_faq")
    _vote(message_id, value=-1, reason="missing_info", note="thiếu thủ tục")

    res = client.get("/kb/feedback", headers=_hdr(ADMIN))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["reasons"] == list(feedback_store.FEEDBACK_REASONS)
    row = next(r for r in body["feedback"] if r["id"] == message_id)
    assert row["question"] == "Nghỉ phép năm được bao nhiêu ngày?"
    assert row["answer"] == "Nhân viên được nghỉ 12 ngày phép mỗi năm."
    assert row["citations"] == CITATIONS
    assert (row["verdict"], row["tier"]) == ("answered", "T1_faq")
    assert row["conversation_id"] == conversation_id
    assert row["user_sub"] == ASKER
    assert (row["feedback"], row["feedback_reason"]) == (-1, "missing_info")
    assert row["feedback_note"] == "thiếu thủ tục"


def test_only_rated_turns_are_listed(client):
    _conv, rated = _seed_turn(TENANT, ASKER, "Có rated?", "có.")
    _conv2, unrated = _seed_turn(TENANT, ASKER, "Chưa rated?", "chưa.")
    _vote(rated, value=1)
    ids = [r["id"] for r in client.get("/kb/feedback",
                                       headers=_hdr(ADMIN)).json()["feedback"]]
    assert rated in ids and unrated not in ids


def test_filters_by_value_and_reason(client):
    _c1, up = _seed_turn(TENANT, ASKER, "Hỏi 1?", "Đáp 1.")
    _c2, wrong = _seed_turn(TENANT, ASKER, "Hỏi 2?", "Đáp 2.")
    _c3, missing = _seed_turn(TENANT, ASKER, "Hỏi 3?", "Đáp 3.")
    _vote(up, value=1)
    _vote(wrong, value=-1, reason="wrong_info")
    _vote(missing, value=-1, reason="missing_info")
    hdr = _hdr(ADMIN)

    def ids(query: str) -> list[str]:
        res = client.get(f"/kb/feedback{query}", headers=hdr)
        assert res.status_code == 200, res.text
        return [r["id"] for r in res.json()["feedback"]]

    assert ids("?value=1") == [up]
    assert set(ids("?value=-1")) == {wrong, missing}
    assert ids("?reason=wrong_info") == [wrong]
    assert ids("?value=-1&reason=missing_info") == [missing]
    assert ids("?reason=irrelevant") == []


def test_filters_by_date_range_inclusive_of_the_to_day(client):
    _c1, old = _seed_turn(TENANT, ASKER, "Cũ?", "Cũ.")
    _c2, fresh = _seed_turn(TENANT, ASKER, "Mới?", "Mới.")
    _vote(old, value=-1, reason="other")
    _vote(fresh, value=-1, reason="other")
    _age(old, 10)
    hdr = _hdr(ADMIN)
    # "Today" on the SAME calendar the store buckets by (tenant reporting zone, see
    # kb_feedback_store._reporting_tz) — not the process clock: a UTC runner (CI
    # python:3.12-slim, no TZ) is a day behind Asia/Ho_Chi_Minh from 17:00 UTC.
    today = datetime.now(ZoneInfo(feedback_store._reporting_tz(TENANT))).date()
    old_day = today - timedelta(days=10)

    def ids(query: str) -> list[str]:
        return [r["id"] for r in client.get(f"/kb/feedback{query}",
                                            headers=hdr).json()["feedback"]]

    assert fresh in ids(f"?from={today.isoformat()}")
    assert old not in ids(f"?from={today.isoformat()}")
    assert old in ids(f"?from={old_day.isoformat()}&to={old_day.isoformat()}"), (
        "`to` must include the whole day named, not stop at its midnight")
    assert fresh not in ids(f"?to={old_day.isoformat()}")


def test_unknown_filters_fail_loud(client):
    hdr = _hdr(ADMIN)
    for query, code in (("?value=2", 422), ("?reason=nonsense", 422),
                        ("?from=15-10-2026", 422), ("?offset=1", 400),
                        ("?page=2", 400), ("?cursor=not-a-cursor", 400)):
        res = client.get(f"/kb/feedback{query}", headers=hdr)
        assert res.status_code == code, f"{query} → {res.status_code} {res.text}"
        assert res.json()["detail"]["error"] in {
            "VALIDATION_ERROR", "OFFSET_PAGINATION_UNSUPPORTED", "INVALID_CURSOR"}


def test_cursor_pages_without_skipping_or_repeating(client):
    rated = []
    for i in range(3):
        _conv, message_id = _seed_turn(TENANT, ASKER, f"Hỏi {i}?", f"Đáp {i}.")
        _vote(message_id, value=-1, reason="other")
        rated.append(message_id)
    hdr = _hdr(ADMIN)

    first = client.get("/kb/feedback?limit=2", headers=hdr).json()
    assert len(first["feedback"]) == 2 and first["has_more"] is True
    assert first["next_cursor"]
    second = client.get(f"/kb/feedback?limit=2&cursor={first['next_cursor']}",
                        headers=hdr).json()
    seen = [r["id"] for r in first["feedback"]] + [r["id"] for r in second["feedback"]]
    assert len(seen) == len(set(seen)) == 3
    assert set(seen) == set(rated)
    assert second["has_more"] is False and second["next_cursor"] is None


def test_newest_first(client):
    _c1, older = _seed_turn(TENANT, ASKER, "Cũ hơn?", "Cũ.")
    _c2, newer = _seed_turn(TENANT, ASKER, "Mới hơn?", "Mới.")
    _vote(older, value=1)
    _vote(newer, value=1)
    _age(older, 3)
    ids = [r["id"] for r in client.get("/kb/feedback",
                                       headers=_hdr(ADMIN)).json()["feedback"]]
    assert ids.index(newer) < ids.index(older)


# ── GET /kb/feedback/summary ────────────────────────────────────────────────


def test_summary_counts_the_same_window_the_list_pages(client):
    _c1, up = _seed_turn(TENANT, ASKER, "Hỏi A?", "Đáp A.")
    _c2, wrong = _seed_turn(TENANT, ASKER, "Hỏi B?", "Đáp B.")
    _c3, other = _seed_turn(TENANT, ASKER, "Hỏi C?", "Đáp C.")
    _vote(up, value=1)
    _vote(wrong, value=-1, reason="wrong_info")
    _vote(other, value=-1, reason="other")
    hdr = _hdr(ADMIN)

    res = client.get("/kb/feedback/summary", headers=hdr)
    assert res.status_code == 200, res.text
    summary = res.json()
    assert (summary["total"], summary["up"], summary["down"]) == (3, 1, 2)
    assert summary["by_reason"] == {"wrong_info": 1, "missing_info": 0,
                                    "irrelevant": 0, "hard_to_understand": 0,
                                    "other": 1}
    assert summary["no_reason"] == 1, "the 👍 carried none"
    assert summary["reasons"] == list(feedback_store.FEEDBACK_REASONS)

    filtered = client.get("/kb/feedback/summary?value=-1", headers=hdr).json()
    listed = client.get("/kb/feedback?value=-1", headers=hdr).json()["feedback"]
    assert filtered["total"] == len(listed) == 2, (
        "a count that disagrees with the rows under it is silent-wrong")
    assert filtered["up"] == 0


def test_summary_of_an_empty_window_is_zeroes_not_an_error(client):
    summary = client.get("/kb/feedback/summary?from=2000-01-01&to=2000-01-02",
                         headers=_hdr(ADMIN)).json()
    assert (summary["total"], summary["up"], summary["down"]) == (0, 0, 0)
    assert set(summary["by_reason"]) == set(feedback_store.FEEDBACK_REASONS)


# ── tenant isolation ────────────────────────────────────────────────────────


def test_one_chains_admin_never_sees_another_chains_feedback(client):
    _own_conv, own = _seed_turn(TENANT, ASKER, "Hỏi FPTShop?", "Đáp FPTShop.")
    _vote(own, value=-1, reason="wrong_info")
    _other_conv, other = _seed_turn(OTHER_TENANT, OTHER_ADMIN, "Hỏi Long Châu?",
                                     "Đáp Long Châu.")
    _vote(other, value=-1, reason="irrelevant", tenant=OTHER_TENANT)

    mine = client.get("/kb/feedback", headers=_hdr(ADMIN)).json()["feedback"]
    assert own in [r["id"] for r in mine]
    assert other not in [r["id"] for r in mine]
    assert all("Long Châu" not in (r["answer"] or "") for r in mine)

    theirs = client.get("/kb/feedback", headers=_hdr(OTHER_ADMIN)).json()["feedback"]
    assert [r["id"] for r in theirs] == [other]
    assert client.get("/kb/feedback/summary",
                      headers=_hdr(OTHER_ADMIN)).json()["total"] == 1


def test_a_cursor_from_another_tenant_cannot_cross_the_boundary(client):
    """The cursor positions INSIDE a tenant-filtered window — it is not a key to it."""
    _other_conv, other = _seed_turn(OTHER_TENANT, OTHER_ADMIN, "Hỏi LC?", "Đáp LC.")
    _vote(other, value=1, tenant=OTHER_TENANT)
    _own_conv, own = _seed_turn(TENANT, ASKER, "Hỏi FS?", "Đáp FS.")
    _vote(own, value=1)

    page = client.get("/kb/feedback?limit=1", headers=_hdr(OTHER_ADMIN)).json()
    from services.runtime.ai.kb_conversation_page import encode_cursor

    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT created_at FROM kb_message WHERE id = %s", (other,))
        cursor = encode_cursor(cur.fetchone()["created_at"], other)
    crossed = client.get(f"/kb/feedback?cursor={cursor}", headers=_hdr(ADMIN)).json()
    assert other not in [r["id"] for r in crossed["feedback"]]
    assert page["feedback"][0]["id"] == other


# ── the write door stays single ─────────────────────────────────────────────


def test_feedback_has_exactly_one_writer():
    """``kb_answer_store`` handed ``set_feedback`` to this module when it hit its
    LOC budget; re-adding it there would make two dialects of one column."""
    from services.runtime.ai import kb_answer_store

    assert not hasattr(kb_answer_store, "set_feedback")
    assert "set_feedback" not in kb_answer_store.__all__
    assert callable(feedback_store.set_feedback)


def test_set_feedback_rejects_a_value_outside_the_vote_vocabulary():
    _conv, message_id = _seed_turn(TENANT, ASKER, "Hỏi?", "Đáp.")
    with kb_connection() as conn:
        with pytest.raises(ValueError, match="1 hoặc -1"):
            feedback_store.set_feedback(conn, TENANT, message_id, value=0)
