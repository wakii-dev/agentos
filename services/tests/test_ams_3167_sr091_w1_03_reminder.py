"""#3167 A - sheet AMS v02 r234 (SR-09.1 5.1): «Không có cmt của dự án quá 24 tiếng từ cmt cuối của AMS → Repeat lại cmt của AMS».

``wf_ams_sr_09_1_remind`` was removed in #2954 (RW-5): the reminder of a ticket waiting for the project at «1. Confirm» belongs to
the shared WF-W1-03. This test pins that W1-03 really covers such a ticket, with the shipped skill version and its own params:

* the W1-03 scan (``s01_jira_search``) reads Support Request tickets at «1. Confirm» (what W1-02 leaves after the 5.1 hand-off);
* ``comment_staleness`` (the version W1-03 pins, the params of the library entry) picks the ticket 25 hours after the 5.1 note of
  AMS when the project has not commented, and does not pick it once the project has commented.

Not pinned here (open question of the spec, not built): W1-03 posts ITS reminder template tagging the people of the ticket, not a
word-for-word copy of the 5.1 note.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
from pathlib import Path

import pandas as pd

from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
NOW = dt.datetime.fromisoformat("2026-12-15T10:00:00+07:00")
NOTE = ("Dear anh/chị [~nv.du.an],\n\nPhân quyền IAM: đã có confirm, chuyển dự án cập nhật tài liệu phân quyền.\n"
        "Người dùng: mã Inside 90001, chức danh 01096.\nHệ thống: Mock Billing.\nNgười confirm: pic.mau.")


def _load(name: str) -> dict:
    return json.loads((PACKS / name).read_text(encoding="utf8"))


def _w103() -> dict:
    return next(w for w in _load("ams-w1-ticket-coordination.json")["workflows"] if w["id"] == "wf_ams_w1_03")


def _step(sid: str) -> dict:
    return next(s for s in _w103()["definition"]["steps"] if s["id"] == sid)


def _stale(comments: list[dict]) -> list[str]:
    ref = _step("s03_stale")["skill_ref"]
    lib = _load("library-table.json")
    entry = next(e for e in lib["skills"] if e["skill_id"] == ref["skill_id"] and e["version"] == ref["version"])
    params = dict(entry["spec"]["operations"][0]["params"], bot_username="ams.bot.owner", now=NOW.isoformat())
    ticket = {"key": "TADS-91001", "assignee": "monitor.mau09", "monitor": "monitor.mau09", "reporter": "nv.mau09",
              "comments": comments, "summary": "Phân quyền app Mock Billing"}
    from services.runtime.operations.comment_staleness import execute
    out = asyncio.run(execute(params, pd.DataFrame([ticket]), OpContext(expr=ExprEngine())))
    return list(out["key"])


def _at(hours_ago: float) -> str:
    return (NOW - dt.timedelta(hours=hours_ago)).isoformat()


def test_the_w1_03_scan_reads_support_requests_waiting_at_1_confirm():
    jql = _step("s01_jira_search")["params"]["jql"]
    assert '"1. Confirm"' in jql and '"Support Request"' in jql


def test_25_hours_after_the_5_1_note_without_a_project_comment_the_ticket_is_reminded():
    assert _stale([{"author": "monitor.mau09", "created": _at(25), "body": NOTE}]) == ["TADS-91001"]


def test_a_project_comment_after_the_note_stops_the_reminder():
    comments = [{"author": "monitor.mau09", "created": _at(25), "body": NOTE},
                {"author": "nv.du.an", "created": _at(2), "body": "Bên em đang cập nhật tài liệu, chiều nay xong ạ."}]
    assert _stale(comments) == []


def test_before_24_hours_nothing_is_reminded():
    assert _stale([{"author": "monitor.mau09", "created": _at(23), "body": NOTE}]) == []
