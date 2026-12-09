"""``comment_staleness`` operation (spec ams-w1-03-stale-comment-remind, issue #1751).

Deterministic Validation/Context step of WF-W1-03: from AMS tickets (each carrying
its ``comments[]`` + assignee/monitor/reporter usernames) keep only the tickets whose
LAST VALID comment is older than ``stale_hours`` and attach the people to @mention and
which branch (1–4) decided them. No wall-clock (``now`` is a param, frozen run clock),
no LLM. Red when the op is reverted.

Branches (R-5, OQ-3/3c/4):
  1. last valid comment tags the Assignee            → mention {assignee}
  2. last valid comment tags Monitor or Reporter     → mention those tagged
  3. last valid comment tags someone NOT in the set  → mention those tagged
  4. last valid comment tags nobody                  → mention {monitor, assignee};
     no monitor ⇒ reporter replaces it; no assignee ⇒ only the other; tag everyone tagged
Ack filter (R-3, OQ-5=A): a comment is SKIPPED iff len(body) <= max_len AND it matches
the ack keyword set (accent-folded, case-insensitive, OQ-6). >max_len is always counted.
``ack_stops_reminder=True`` (comment_staleness@1.3.0, OQ-10) instead keeps the ack as a
candidate and STOPS the reminder when it is the newest human comment.
Bot comment (OQ-7b): a comment authored by ``bot_username`` never counts as the newest.
"""

from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

NOW = "2026-10-31T17:00:00+07:00"
ACK = ["cảm ơn", "cám ơn", "thanks", "tks", "đã rõ", "noted", "ok", "oke", "okie",
       "okay", "đã nhận", "received", "đã hiểu", "đã xác nhận", "ack", "vâng"]


def _run(rows, **params):
    df = pd.DataFrame(rows)
    p = {"now": NOW, "stale_hours": 24, "max_len": 100, "ack_keywords": ACK,
         "bot_username": "ams.bot", **params}
    return asyncio.run(_execute(p, df))


async def _execute(params, df):
    from services.runtime.operations.comment_staleness import execute
    return await execute(params, df, OpContext(expr=ExprEngine()))


def _c(author, hours_ago, body):
    """A comment created ``hours_ago`` before NOW."""
    import datetime as dt
    base = dt.datetime.fromisoformat(NOW)
    created = (base - dt.timedelta(hours=hours_ago)).isoformat()
    return {"author": author, "created": created, "body": body}


def _ticket(key="TADS-1", assignee="an", monitor="mon", reporter="rep", comments=None):
    return {"key": key, "assignee": assignee, "monitor": monitor,
            "reporter": reporter, "comments": comments or []}


# ── R-2: must have a valid comment ────────────────────────────────────────────────

def test_ticket_with_no_comment_is_dropped():
    out = _run([_ticket(comments=[])])
    assert list(out["key"]) == []


def test_ticket_with_only_ack_comments_is_dropped():
    # Only acks ⇒ no reminder, whichever way the flag is set.
    comments = [_c("an", 48, "ok"), _c("rep", 30, "cảm ơn nhé")]
    assert list(_run([_ticket(comments=comments)])["key"]) == []
    assert list(_run([_ticket(comments=comments)], ack_stops_reminder=True)["key"]) == []


# ── R-3: ack filter (OQ-5=A, OQ-6) ────────────────────────────────────────────────

# OQ-10 (``ack_stops_reminder=True``, comment_staleness@1.3.0): the newest human comment being
# an ack STOPS the reminder (it used to be skipped and the clock measured from the comment
# before — TADS-66740 re-reminded every cycle). Without the flag (<=1.2.0, published, immutable)
# the ack is still skipped: GitLab #1995 — #1980 changed the code under the published versions.

def test_newest_ack_stops_reminder_even_with_older_stale_comment():
    out = _run([_ticket(comments=[_c("an", 48, "lỗi vẫn còn, nhờ kiểm tra"),
                                   _c("rep", 30, "Em đã rõ thông tin, cảm ơn anh")])],
               ack_stops_reminder=True)
    assert list(out["key"]) == []


def test_newest_ack_with_a_tag_still_stops_reminder():
    out = _run([_ticket(comments=[_c("an", 48, "lỗi vẫn còn"), _c("rep", 30, "ok [~an]")])],
               ack_stops_reminder=True)
    assert list(out["key"]) == []


def test_ack_then_bot_reminder_still_stops():
    out = _run([_ticket(comments=[_c("an", 48, "lỗi vẫn còn"), _c("rep", 30, "đã rõ"),
                                   _c("ams.bot", 2, "[~an] Nhắc hạn xử lý ...")])],
               ack_stops_reminder=True)
    assert list(out["key"]) == []


def test_ack_then_newer_ordinary_comment_reminds_from_that_comment():
    out = _run([_ticket(comments=[_c("rep", 48, "cảm ơn"), _c("an", 30, "lỗi vẫn còn")])],
               ack_stops_reminder=True)
    assert list(out["key"]) == ["TADS-1"]
    assert round(float(out.iloc[0]["last_comment_hours"]), 1) == 30.0


def test_ack_newest_is_skipped_when_the_flag_is_absent_old_behaviour():
    # Pre-#1980 (comment_staleness@1.1.0 / 1.2.0): the newest ack is skipped and staleness is
    # measured from the newest NON-ack human comment (48h), so the ticket is still reminded.
    comments = [_c("an", 48, "lỗi vẫn còn, nhờ kiểm tra"), _c("rep", 30, "Em đã rõ, cảm ơn anh")]
    for kwargs in ({}, {"ack_stops_reminder": False}):
        out = _run([_ticket(comments=comments)], **kwargs)
        assert list(out["key"]) == ["TADS-1"]
        assert round(float(out.iloc[0]["last_comment_hours"]), 1) == 48.0
        assert out.iloc[0]["last_comment_author"] == "an"


def test_ack_stops_reminder_must_be_a_boolean():
    with pytest.raises(OperationError, match="ack_stops_reminder"):
        _run([_ticket(comments=[_c("an", 48, "lỗi vẫn còn")])], ack_stops_reminder="true")


def test_101_char_comment_with_ack_word_is_ordinary_and_reminds():
    body = ("cảm ơn " + "x" * 101)[:101]
    assert len(body) == 101
    out = _run([_ticket(comments=[_c("rep", 30, body)])])
    assert list(out["key"]) == ["TADS-1"]


def test_long_comment_with_ack_word_is_still_counted():
    body = "Cảm ơn anh, " + "chi tiết lỗi như sau: " * 6  # >100 chars
    assert len(body) > 100
    out = _run([_ticket(comments=[_c("an", 48, body)])])
    assert list(out["key"]) == ["TADS-1"]  # counted ⇒ 48h stale ⇒ in list


def test_short_ack_is_accent_and_case_insensitive():
    out = _run([_ticket(comments=[_c("an", 48, "OK nhé"), _c("rep", 40, "Cam On")])])
    assert list(out["key"]) == []  # both skipped ⇒ no valid comment


def test_short_comment_not_matching_ack_is_counted():
    # OQ-5=A: short but not an ack phrase ⇒ still a valid comment.
    out = _run([_ticket(comments=[_c("an", 48, "lỗi vẫn còn")])])
    assert list(out["key"]) == ["TADS-1"]


# ── R-4: 24h threshold + bot comment (OQ-7b) ──────────────────────────────────────

def test_valid_comment_newer_than_threshold_is_dropped():
    out = _run([_ticket(comments=[_c("an", 20, "lỗi vẫn còn")])])
    assert list(out["key"]) == []


def test_valid_comment_older_than_threshold_is_kept():
    out = _run([_ticket(comments=[_c("an", 25, "lỗi vẫn còn")])])
    assert list(out["key"]) == ["TADS-1"]
    assert round(float(out.iloc[0]["last_comment_hours"]), 1) == 25.0


def test_bot_comment_does_not_reset_the_clock():
    # Newest raw comment is the bot's (2h ago); the newest HUMAN valid comment is 30h.
    out = _run([_ticket(comments=[_c("an", 30, "lỗi vẫn còn"),
                                   _c("ams.bot", 2, "[~an] Nhắc hạn xử lý ...")])])
    assert list(out["key"]) == ["TADS-1"]
    assert round(float(out.iloc[0]["last_comment_hours"]), 1) == 30.0


# ── R-5: branch routing (OQ-3/3c/4) ───────────────────────────────────────────────

def test_branch1_last_comment_tags_assignee():
    out = _run([_ticket(comments=[_c("rep", 25, "[~an] nhờ anh cập nhật tiến độ xử lý")])])
    assert int(out.iloc[0]["branch"]) == 1
    assert list(out.iloc[0]["mention_usernames"]) == ["an"]
    # R-6 / #2934: deterministic body = AMS sheet row 7, tagging the right person.
    body = out.iloc[0]["comment_body"]
    assert body == _SHEET_ROW7.format(m="[~an]")
    assert out.iloc[0]["mention_text"] == "[~an]"


def test_branch2_last_comment_tags_monitor_or_reporter():
    out = _run([_ticket(comments=[_c("an", 25, "[~rep] nhờ anh phản hồi thêm thông tin")])])
    assert int(out.iloc[0]["branch"]) == 2
    assert list(out.iloc[0]["mention_usernames"]) == ["rep"]


def test_branch3_last_comment_tags_someone_outside_the_set():
    out = _run([_ticket(comments=[_c("an", 25, "[~ngoai] nhờ anh kiểm tra giúp")])])
    assert int(out.iloc[0]["branch"]) == 3
    assert list(out.iloc[0]["mention_usernames"]) == ["ngoai"]


def test_branch3c_tags_many_people_mentions_all():
    out = _run([_ticket(comments=[_c("an", 25, "[~rep] [~ngoai] nhờ hai anh phản hồi")])])
    assert int(out.iloc[0]["branch"]) in (2, 3)  # mixed set ⇒ still "tag everyone tagged"
    assert set(out.iloc[0]["mention_usernames"]) == {"rep", "ngoai"}


def test_branch4_no_tag_mentions_monitor_and_assignee():
    out = _run([_ticket(comments=[_c("an", 25, "em vẫn đang chờ thông tin từ user")])])
    assert int(out.iloc[0]["branch"]) == 4
    assert set(out.iloc[0]["mention_usernames"]) == {"mon", "an"}
    # branch-4 body tags both people (same AMS sheet row 7 sentence for every branch, #2934).
    body = out.iloc[0]["comment_body"]
    assert body == _SHEET_ROW7.format(m="[~mon] [~an]")


def test_branch4_without_monitor_falls_back_to_reporter():
    out = _run([_ticket(monitor=None,
                        comments=[_c("an", 25, "vẫn đang chờ thông tin từ user")])])
    assert int(out.iloc[0]["branch"]) == 4
    assert set(out.iloc[0]["mention_usernames"]) == {"rep", "an"}


def test_branch4_without_assignee_tags_only_the_other():
    out = _run([_ticket(assignee=None,
                        comments=[_c("an", 25, "vẫn đang chờ thông tin từ user")])])
    assert int(out.iloc[0]["branch"]) == 4
    assert set(out.iloc[0]["mention_usernames"]) == {"mon"}


# ── fail-closed ───────────────────────────────────────────────────────────────────

def test_missing_now_param_without_clock_fails_loud():
    # No now param AND no frozen run clock in ctx ⇒ fail loud (never reads the wall clock).
    df = pd.DataFrame([_ticket(comments=[_c("an", 25, "lỗi")])])
    try:
        asyncio.run(_execute({"stale_hours": 24, "max_len": 100, "ack_keywords": ACK}, df))
    except OperationError:
        return
    raise AssertionError("missing now and no clock must raise OperationError")


def test_non_dataframe_fails_loud():
    try:
        asyncio.run(_execute({"now": NOW, "ack_keywords": ACK}, [{"key": "x"}]))
    except OperationError:
        return
    raise AssertionError("non-DataFrame must raise OperationError")


# ── summary-prefix filter (GitLab #1752): test/UAT safety, PROD unchanged ─────────

def _ticket_sum(key, summary, comments=None):
    return {"key": key, "summary": summary, "assignee": "an", "monitor": "mon",
            "reporter": "rep", "comments": comments or [_c("an", 25, "lỗi vẫn còn")]}


def test_summary_prefix_keeps_only_test_tickets_when_configured():
    # With a prefix configured, only [AI TEST] tickets pass (the rest are dropped before
    # staleness logic) — the W1-01 behaviour (#1752) applied to W1-03.
    out = _run([_ticket_sum("TADS-1", "[AI TEST] loi dong bo"),
                _ticket_sum("TADS-2", "Loi that cua khach")],
               summary_prefixes=["AI TEST"])
    assert list(out["key"]) == ["TADS-1"]


def test_summary_prefix_lenient_match():
    out = _run([_ticket_sum("TADS-1", "AITEST: loi"),
                _ticket_sum("TADS-2", "(ai-test) loi"),
                _ticket_sum("TADS-3", "loi binh thuong")],
               summary_prefixes=["AI TEST"])
    assert set(out["key"]) == {"TADS-1", "TADS-2"}


def test_no_summary_prefix_keeps_every_ticket_prod_default():
    # No prefix (PROD default) ⇒ no filter; both tickets pass staleness as usual.
    out = _run([_ticket_sum("TADS-1", "[AI TEST] loi"),
                _ticket_sum("TADS-2", "Loi that")],
               summary_prefixes=[])
    assert set(out["key"]) == {"TADS-1", "TADS-2"}


# ── usernames, not display names (GitLab #1822) ──────────────────────────────────

def test_mentions_and_bot_check_use_the_username_fields():
    # aegis jira_get_issue: assignee/monitor/reporter/author = display name, *_name =
    # username. A [~display name] tags no one, so routing + mention read *_name.
    row = {"key": "TADS-9", "assignee": "Nhân Viên Mẫu", "assignee_name": "nv.mau",
           "monitor": "Giám Sát Mẫu", "monitor_name": "gs.mau",
           "reporter": "Người Tạo Mẫu", "reporter_name": "nt.mau",
           "comments": [{**_c("Nhân Viên Mẫu", 30, "đang kiểm tra"), "author_name": "nv.mau"},
                        {**_c("Bot Mẫu", 2, "nhắc"), "author_name": "ams.bot"}]}
    out = _run([row])
    assert out.iloc[0]["mention_usernames"] == ["gs.mau", "nv.mau"]
    assert _SHEET_ROW7.format(m="[~gs.mau] [~nv.mau]") == out.iloc[0]["comment_body"]
    assert out.iloc[0]["last_comment_author"] == "nv.mau"


# ── test-only cadence (spec ams-w1-03-monitor-pat-auto R-9) ──────────────────────

def test_test_stale_hours_applies_only_in_a_test_environment(monkeypatch):
    # A comment 10 minutes old: stale under the 5-minute test threshold, not under 24h.
    fresh = [_ticket(comments=[_c("an", 10 / 60, "lỗi vẫn còn")])]
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST")
    monkeypatch.setenv("AGENTOS_TICKET_TEST_CADENCE", "fast")
    out = _run(fresh, test_stale_hours=5 / 60, summary_prefixes=[])
    assert list(out["key"]) == ["TADS-1"]
    assert out.iloc[0]["comment_body"] == _SHEET_ROW7.format(m="[~mon] [~an]")
    monkeypatch.delenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES")  # prod/dev: ignored
    assert _run(fresh, test_stale_hours=5 / 60, summary_prefixes=[]).empty


def test_prod_cadence_in_a_test_environment_keeps_24_hours(monkeypatch):
    # #2028: test tickets only (prefixes set) but AGENTOS_TICKET_TEST_CADENCE=prod ⇒ 24h.
    fresh = [_ticket(comments=[_c("an", 10 / 60, "lỗi vẫn còn")])]
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST")
    monkeypatch.setenv("AGENTOS_TICKET_TEST_CADENCE", "prod")
    assert _run(fresh, test_stale_hours=5 / 60, summary_prefixes=[]).empty
    out = _run([_ticket(comments=[_c("an", 25, "lỗi vẫn còn")])],
               test_stale_hours=5 / 60, summary_prefixes=[])
    assert list(out["key"]) == ["TADS-1"]


# AMS sheet row 7 (Theo dõi ticket), #2934 / Câu mẫu AMS dòng 7.
_SHEET_ROW7 = ("Đến hiện tại vẫn chưa có thông tin phản hồi mới nhất trên ticket này, "
               "nhờ {m} check và phản hồi kết quả giúp AMS ạ.")


def test_reminder_is_the_ams_sheet_row_7_sentence_without_internal_details():
    out = _run([_ticket(comments=[_c("an", 25, "lỗi vẫn còn")])])
    body = out.iloc[0]["comment_body"]
    assert body == _SHEET_ROW7.format(m="[~mon] [~an]")
    assert "TADS-1" not in body and "giờ" not in body and "Em cảm ơn" not in body


def test_new_sheet_reminder_is_recognised_as_own_and_not_re_reminded_same_day():
    # A ticket already reminded with the new text must not count it as a human reply
    # and must not be reminded again the same day (R-9) / không nhắc trùng.
    from services.runtime.operations._comment_staleness_text import _is_own_reminder
    reminder = _SHEET_ROW7.format(m="[~an]")
    out = _run([_ticket(comments=[_c("an", 30, "lỗi vẫn còn, cần log"),
                                  _c("mon", 1, reminder)])])
    assert out.empty or out.iloc[0]["last_comment_author"] == "an"
    assert _is_own_reminder(reminder)
    assert _is_own_reminder(
        "[~an] Ticket TADS-1 đã hơn 24 giờ chưa có trao đổi mới. Nhờ anh/chị kiểm tra.")
    assert not _is_own_reminder("Đã cập nhật hướng xử lý, nhờ anh check")


def test_own_reminder_written_as_the_monitor_does_not_reset_the_clock():
    # Since item_actor_pat the reminder is authored by the Monitor, not the bot: it must still
    # be skipped by its text, else every cycle re-reminds (spec ams-w1-03-monitor-pat-auto).
    reminder = "[~an] Ticket TADS-1 đã hơn 24 giờ chưa có trao đổi mới. Nhờ anh/chị kiểm tra."
    out = _run([_ticket(comments=[_c("an", 30, "lỗi vẫn còn, cần log"),
                                  _c("mon", 1, reminder)])])
    assert list(out["key"]) == ["TADS-1"]          # the 30h human comment decides
    assert out.iloc[0]["last_comment_author"] == "an"


def test_own_reminder_is_recognised_at_the_test_threshold_too(monkeypatch):
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST")
    monkeypatch.setenv("AGENTOS_TICKET_TEST_CADENCE", "fast")
    reminder = "[~an] Ticket TADS-1 đã hơn 5 phút chưa có trao đổi mới. Nhờ anh/chị kiểm tra."
    out = _run([_ticket(comments=[_c("an", 1, "đang kiểm tra lỗi này"),
                                  _c("mon", 2 / 60, reminder)])],
               test_stale_hours=5 / 60, summary_prefixes=[])
    assert out.iloc[0]["last_comment_author"] == "an"


def test_a_human_reply_after_the_reminder_still_counts():
    reminder = "[~an] Ticket TADS-1 đã hơn 24 giờ chưa có trao đổi mới."
    out = _run([_ticket(comments=[_c("mon", 30, reminder),
                                  _c("an", 2, "em đã cập nhật hướng xử lý")])])
    assert out.empty                               # 2h-old real reply ⇒ not stale


# ── R-9 / OQ-7b: at most one reminder per ticket per day (comment_staleness@1.5.0, #2106) ──

_REMIND = "[~an] Ticket TADS-1 đã hơn 24 giờ chưa có trao đổi mới. Nhờ anh/chị kiểm tra."


def test_reminded_today_is_dropped_when_once_per_day_is_on(monkeypatch):
    monkeypatch.delenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", raising=False)
    t = _ticket(comments=[_c("an", 30, "lỗi vẫn còn"), _c("mon", 2, _REMIND)])
    assert _run([t], remind_once_per_day=True).empty   # reminded at 15:00 today
    assert list(_run([t])["key"]) == ["TADS-1"]        # off (earlier versions): reminded again


def test_reminder_from_yesterday_does_not_block_today(monkeypatch):
    monkeypatch.delenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", raising=False)
    # NOW 17:00 +07 ⇒ 18h ago = 23:00 yesterday (local day)
    t = _ticket(comments=[_c("an", 50, "lỗi vẫn còn"), _c("mon", 18, _REMIND)])
    assert list(_run([t], remind_once_per_day=True)["key"]) == ["TADS-1"]


def test_day_follows_the_run_clock_zone_not_utc(monkeypatch):
    """Run clock zone Asia/Ho_Chi_Minh: a reminder at 06:30 +07 is TODAY there although it is
    still yesterday in UTC — dropped."""
    monkeypatch.delenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", raising=False)
    t = _ticket(comments=[{"author": "an", "created": "2026-10-29T08:00:00+07:00",
                           "body": "lỗi vẫn còn"},
                          {"author": "mon", "created": "2026-10-30T23:30:00+00:00",
                           "body": _REMIND}])
    p = {"stale_hours": 24, "max_len": 100, "ack_keywords": ACK, "bot_username": "ams.bot",
         "remind_once_per_day": True}
    ctx = OpContext(expr=ExprEngine(), extra={"run_inputs": {"_param_clock": {
        "at": "2026-10-31T10:00:00+07:00", "tz": "Asia/Ho_Chi_Minh"}}})
    from services.runtime.operations.comment_staleness import execute
    assert asyncio.run(execute(p, pd.DataFrame([t]), ctx)).empty


def test_fast_test_cadence_lifts_once_per_day(monkeypatch):
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST")
    monkeypatch.setenv("AGENTOS_TICKET_TEST_CADENCE", "fast")
    t = _ticket(comments=[_c("an", 30, "lỗi vẫn còn"), _c("mon", 2, _REMIND)])
    assert list(_run([t], remind_once_per_day=True, summary_prefixes=[])["key"]) == ["TADS-1"]


def test_once_per_day_must_be_boolean():
    with pytest.raises(OperationError):
        _run([_ticket()], remind_once_per_day="yes")
