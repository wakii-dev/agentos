"""#2375 T-1 — the content version of a ticket (spec ams-ticket-content-version R-1 / R-2 / R-3).

``requester_version`` in ``mode: content``: ``sha256:`` of summary + description + attachment
ids + (id, body) of comments, WITHOUT what AgentOS wrote — read from AgentOS's own MCP call
ledger (``tool_invocations``), never from the author's name (a bot comment stands in the
Monitor's name, TADS-67352). Re-Open keeps the fingerprint and adds ``@<updated>`` (AD-11).

Red when reverted: the ledger exclusion (bot comment ⇒ the version moves), the evidence pattern
(an evidence file ⇒ moves), a field such as status / assignee in the fingerprint.
"""
from __future__ import annotations

import asyncio
import json

import pandas as pd
import pytest

from services.runtime.activities.handoff_version import (FINGERPRINT_PREFIX, REOPEN_SEPARATOR,
                                                         split_fingerprint)
from services.runtime.operations import requester_version as rv
from services.runtime.operations._platform_writes import PlatformWrites, read_platform_writes
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

TENANT = "fptshop"
OTHER_TENANT = "longchau"
KEY = "TADS-67352"
MONITOR = "105548"
EVIDENCE = r"^agentos-evidence-"
REOPEN_CFG = [{"status": "8. Re-Open"}]
UPDATED = "2026-11-20T10:00:00.000+0700"


def _ticket(**kw) -> dict:
    base = {"key": KEY, "summary": "Không thanh toán được đơn",
            "description": "Đơn 123 lỗi\r\nnhờ kiểm tra   \r\n",
            "status": "0. OPEN", "updated": UPDATED, "reopen_cfg": REOPEN_CFG,
            "assignee_name": "nv.ams", "pl": ["PL1"], "monitor_name": MONITOR,
            "priority": "Medium",
            "comments": [{"id": "300001", "author_name": "req", "body": "ảnh đây",
                          "created": "2026-11-20T09:00:00.000+0700"},
                         {"id": "300002", "author_name": MONITOR, "body": "Em đã kiểm tra",
                          "created": "2026-11-20T09:10:00.000+0700"}],
            "attachments": [{"id": "500001", "filename": "anh.png", "author_name": "req",
                             "created": "2026-11-20T09:00:00.000+0700"}]}
    return {**base, **kw}


BOT = PlatformWrites(comment_ids=frozenset({"300002"}))


def _v(ticket: dict, writes: PlatformWrites = BOT, pattern: str | None = EVIDENCE) -> str:
    version, reason = rv.content_version(ticket, writes=writes, evidence_pattern=pattern)
    assert reason == "content" and version.startswith("sha256:")
    return version


BASE = _v(_ticket())


# ── R-1: what moves the version ──────────────────────────────────────────────────────────

def test_editing_the_description_or_the_summary_moves_it():
    assert _v(_ticket(description="Đơn 456 lỗi")) != BASE
    assert _v(_ticket(summary="Tiêu đề khác")) != BASE


def test_whitespace_and_line_endings_alone_do_not_move_it():
    assert _v(_ticket(description="Đơn 123 lỗi\nnhờ kiểm tra")) == BASE
    assert _v(_ticket(description="  Đơn 123 lỗi  \nnhờ kiểm tra\n\n")) == BASE


def test_a_comment_by_anyone_moves_it():
    added = _ticket()["comments"] + [{"id": "300003", "author_name": "dong.nghiep",
                                      "body": "bổ sung", "created": UPDATED}]
    assert _v(_ticket(comments=added)) != BASE


def test_editing_a_comment_moves_it():
    edited = [dict(c) for c in _ticket()["comments"]]
    edited[0]["body"] = "ảnh mới đây"
    assert _v(_ticket(comments=edited)) != BASE


def test_a_new_image_moves_it():
    added = _ticket()["attachments"] + [{"id": "500002", "filename": "anh2.png",
                                         "author_name": "dong.nghiep", "created": UPDATED}]
    assert _v(_ticket(attachments=added)) != BASE


@pytest.mark.parametrize("patch", [
    {"pl": ["PL2"]}, {"assignee_name": "nv.khac"}, {"monitor_name": "999999"},
    {"priority": "High"}, {"status": "2. IN PROGRESS"}, {"updated": "2026-11-21T08:00:00+0700"},
])
def test_an_ams_field_edit_does_not_move_it(patch):
    assert _v(_ticket(**patch)) == BASE


def test_order_of_comments_and_attachments_does_not_matter():
    t = _ticket()
    assert _v(_ticket(comments=list(reversed(t["comments"])))) == BASE


# ── R-2: what AgentOS wrote is not content ───────────────────────────────────────────────

def test_a_comment_whose_id_is_in_the_ledger_does_not_move_it_even_in_the_monitors_name():
    bot = {"id": "300009", "author_name": MONITOR, "body": "AgentOS: đã chuyển xử lý",
           "created": UPDATED}
    t = _ticket(comments=_ticket()["comments"] + [bot])
    writes = PlatformWrites(comment_ids=frozenset({"300002", "300009"}))
    assert _v(t, writes) == BASE
    # red when reverted: without the ledger the bot comment is content
    assert _v(t) != BASE


def test_a_comment_by_the_same_monitor_with_an_unknown_id_moves_it():
    own = {"id": "300010", "author_name": MONITOR, "body": "Monitor tự ghi",
           "created": UPDATED}
    assert _v(_ticket(comments=_ticket()["comments"] + [own])) != BASE


def test_the_row_lists_add_to_the_ledger():
    bot = {"id": "300011", "author_name": MONITOR, "body": "x", "created": UPDATED}
    img = {"id": "500011", "filename": "kq.png", "created": UPDATED}
    t = _ticket(comments=_ticket()["comments"] + [bot],
                attachments=_ticket()["attachments"] + [img],
                agentos_comment_ids=["300011"], agentos_attachment_ids=["500011"])
    assert _v(t) == BASE


def test_a_comment_without_id_is_matched_by_the_moment_the_tool_returned():
    no_id = [{k: v for k, v in c.items() if k != "id"} for c in _ticket()["comments"]]
    moment = rv._moment("2026-11-20T09:10:00.000+0700")
    with_bot = _v(_ticket(comments=no_id), PlatformWrites(comment_moments=frozenset({moment})))
    only_human = _v(_ticket(comments=no_id[:1]), PlatformWrites())
    assert with_bot == only_human
    assert _v(_ticket(comments=no_id), PlatformWrites()) != only_human


def test_an_evidence_file_does_not_move_it():
    ev = {"id": "500020", "filename": "agentos-evidence-TADS-67352.png", "created": UPDATED}
    t = _ticket(attachments=_ticket()["attachments"] + [ev])
    assert _v(t) == BASE
    assert _v(t, pattern=None) != _v(_ticket(), pattern=None)   # red without the pattern


def test_an_attachment_id_in_the_ledger_does_not_move_it():
    img = {"id": "500030", "filename": "ket-qua.png", "created": UPDATED}
    t = _ticket(attachments=_ticket()["attachments"] + [img])
    writes = PlatformWrites(comment_ids=BOT.comment_ids, attachment_ids=frozenset({"500030"}))
    assert _v(t, writes) == BASE


# ── R-3: Re-Open ─────────────────────────────────────────────────────────────────────────

def test_a_reopen_keeps_the_fingerprint_and_adds_updated():
    """AD-11: ``<fingerprint>@<updated>`` — the Re-Open re-runs on the moment, and once the
    status moves on the content part still equals the last hand (no extra run)."""
    version, reason = rv.content_version(_ticket(status="8. Re-Open"), writes=BOT)
    assert (version, reason) == (f"{BASE}{rv.REOPEN_SEPARATOR}{UPDATED}", "reopen")
    assert split_fingerprint(version) == (BASE, UPDATED)
    # red when reverted to the bare ``updated``: the handoff could not see the content
    assert version.startswith(FINGERPRINT_PREFIX)


def test_the_prefix_is_the_one_the_handoff_reads():
    assert rv.HASH_PREFIX == FINGERPRINT_PREFIX
    assert rv.REOPEN_SEPARATOR == REOPEN_SEPARATOR


# ── the op ───────────────────────────────────────────────────────────────────────────────

def _ctx(store=None, tenant=TENANT) -> OpContext:
    extra = {} if store is None else {"store": store, "tenant_id": tenant}
    return OpContext(expr=ExprEngine(), extra=extra)


def test_the_default_mode_is_unchanged():
    out = asyncio.run(rv.execute({}, pd.DataFrame([_ticket(reporter_name="req")]), _ctx()))
    assert list(out["version_reason"]) == ["requester_activity"]


@pytest.mark.parametrize("params", [{"mode": "x"},
                                    {"mode": "content", "evidence_file_pattern": "("}])
def test_a_bad_param_fails_loud(params, pg_store):
    with pytest.raises(OperationError):
        asyncio.run(rv.execute(params, pd.DataFrame([_ticket()]), _ctx(pg_store)))


def test_content_mode_without_the_store_fails_closed():
    with pytest.raises(OperationError, match="store"):
        asyncio.run(rv.execute({"mode": "content"}, pd.DataFrame([_ticket()]), _ctx()))


# ── the ledger (PG) ──────────────────────────────────────────────────────────────────────

def _ledger(store, n: int, tool: str, issue_key: str, response: dict, *,
            tenant: str = TENANT, status: str = "succeeded", days_ago: int = 0) -> None:
    with store._conn() as conn:
        store._exec(
            conn, "INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
                  "server_key, tool_name, status, request_redacted, response_redacted, "
                  "started_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb, "
                  "NOW() - make_interval(days => %s))",
            (f"sha256:k{n}", tenant, f"run_{n}", f"s{n}", "jira-write", tool, status,
             json.dumps({"issue_key": issue_key, "comment_body": "«REDACTED»"}),
             json.dumps(response), days_ago))


def test_the_ledger_reads_what_agentos_wrote_on_the_ticket(pg_store):
    _ledger(pg_store, 1, "jira_add_comment", KEY,
            {"id": "300002", "created": "2026-11-20T09:10:00.000+0700"})
    _ledger(pg_store, 2, "jira_add_comment", KEY, {"comment_id": "300007"})
    _ledger(pg_store, 3, "jira_add_attachment", KEY,
            {"attachments": [{"id": "500040", "filename": "x.png"}]})
    _ledger(pg_store, 4, "jira_add_comment", "TADS-1", {"id": "399999"})        # other ticket
    _ledger(pg_store, 5, "jira_add_comment", KEY, {"id": "388888"}, tenant=OTHER_TENANT)
    _ledger(pg_store, 6, "jira_add_comment", KEY, {"id": "377777"}, status="failed")
    _ledger(pg_store, 7, "jira_add_comment", KEY, {"id": "366666"}, days_ago=91)
    _ledger(pg_store, 8, "jira_get_issue", KEY, {"id": "355555"})              # a read
    got = read_platform_writes(pg_store, tenant_id=TENANT, issue_keys=[KEY, "TADS-2"])
    assert got[KEY].comment_ids == {"300002", "300007"}
    assert got[KEY].attachment_ids == {"500040"}
    assert got[KEY].comment_moments == {rv._moment("2026-11-20T09:10:00.000+0700")}
    assert got["TADS-2"] == PlatformWrites()
    assert read_platform_writes(pg_store, tenant_id=TENANT, issue_keys=[]) == {}


def test_the_op_excludes_the_bot_comment_through_the_ledger(pg_store):
    """End to end: the comment AgentOS posted (Monitor's name) leaves the version unchanged;
    a reply of the requester moves it. Red when the op ignores the ledger."""
    params = {"mode": "content", "evidence_file_pattern": EVIDENCE}
    human = [_ticket()["comments"][0]]
    before = asyncio.run(rv.execute(params, pd.DataFrame([_ticket(comments=human)]),
                                    _ctx(pg_store)))
    _ledger(pg_store, 1, "jira_add_comment", KEY, {"id": "300002"})
    after_bot = asyncio.run(rv.execute(params, pd.DataFrame([_ticket()]), _ctx(pg_store)))
    assert list(after_bot["version"]) == list(before["version"])
    assert list(after_bot["version_reason"]) == ["content"]
    reply = _ticket()["comments"] + [{"id": "300003", "author_name": "req", "body": "còn lỗi",
                                      "created": UPDATED}]
    after_reply = asyncio.run(rv.execute(params, pd.DataFrame([_ticket(comments=reply)]),
                                         _ctx(pg_store)))
    assert list(after_reply["version"]) != list(before["version"])
    # the ledger is per tenant: another tenant's run sees the bot comment as content
    other = asyncio.run(rv.execute(params, pd.DataFrame([_ticket()]),
                                   _ctx(pg_store, OTHER_TENANT)))
    assert list(other["version"]) != list(before["version"])


# ── #2560: the ledger row written THROUGH the real redactor ──────────────────────────────

MASKED_KEY = "VADS-34802"   # the NER layer masks this whole-value key as a person name


def _ledger_via_redact(store, n: int, key: str, response: dict) -> None:
    """Insert the ledger row with the request copy produced by ``mcp_call._redact``."""
    from services.runtime.activities import mcp_call as mcp_call_mod
    request = mcp_call_mod._redact({"issue_key": key, "comment_body": "Nguyen Van An"}, TENANT)
    with store._conn() as conn:
        store._exec(
            conn, "INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
                  "server_key, tool_name, status, request_redacted, response_redacted, "
                  "started_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb, NOW())",
            (f"sha256:r{n}", TENANT, f"run_{n}", f"s{n}", "jira-write", "jira_add_comment",
             "succeeded", json.dumps(request), json.dumps(response)))


def test_a_bot_comment_of_a_ticket_whose_key_the_ner_masks_is_excluded(pg_store):
    """The frame carries no comment id (CI), so only the ledger moment excludes the bot
    comment, and the ledger is found by ``issue_key``. Red when the key is stored masked."""
    params = {"mode": "content", "evidence_file_pattern": EVIDENCE}
    req = {"author_name": "req", "body": "ảnh đây", "created": "2026-11-20T09:00:00.000+0700"}
    bot_c = {"author_name": MONITOR, "body": "AgentOS: đã xử lý",
             "created": "2026-11-20T09:10:00.000+0700"}

    def run(comments):
        t = _ticket(key=MASKED_KEY, comments=comments)
        out = asyncio.run(rv.execute(params, pd.DataFrame([t]), _ctx(pg_store)))
        return list(out["version"])

    before = run([req])
    _ledger_via_redact(pg_store, 1, MASKED_KEY,
                       {"id": "300002", "created": "2026-11-20T09:10:00.000+0700"})
    assert run([req, bot_c]) == before          # bot comment excluded (same_version shape)
    reply = {"author_name": "req", "body": "còn lỗi", "created": UPDATED}
    assert run([req, bot_c, reply]) != before   # a requester comment still moves it
