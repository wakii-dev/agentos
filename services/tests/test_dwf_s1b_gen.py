"""digital-worker-factory S1b — generator: notify rows + multi-capability rows (T-2, R-21).

Pins:

* a template ``notify`` row (``notify:fpt-chat``) is the platform's ``notify_send``
  ACTIVITY step — the same shape the composer emits (``ai/_mcp_compose.NOTIFY_CONFIG``),
  never a ``todo_new_skill`` placeholder; an unknown channel in the config fails loud;
* a row needing several definitions (one MCP op per skill, ``ai/mcp_step``) becomes
  consecutive parts in the row's key order: ids ``s<TT>a…``, ``source_ref …#<TT>.<n>``,
  a ``depends_on`` chain, and the row's place in the chain (so every approval ancestor)
  unchanged; deterministic (byte-identical);
* the pilot workflows of the checked-in drafts need no new definition and have no
  partial step (no exception list).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_build as build  # noqa: E402
import _pack_from_template_steps as steps_mod  # noqa: E402
import pack_from_template as cli  # noqa: E402
from _pack_from_template_source import CONFIG  # noqa: E402

from services.runtime.ai._mcp_compose import NOTIFY_CONFIG  # noqa: E402
from services.tests._dwf_bindings_support import (  # noqa: E402,F401 — fixture
    frozen_bindings, skill as frozen_skill,
)

PILOT = {"ams-w1-ticket-coordination": None,
         # #2293: INC-13.1 left the W3 draft (hand-written W2 fragment)
         "ams-w3-finance-reconciliation": ("INC-01.1", "INC-05.1", "INC-16.1", "INC-16.2"),
         "ams-w6-access-config-admin": ("SR-09.1",),
         "ams-w7-data-export": ("SR-06.1", "SR-07.1")}
_CFG = json.loads(CONFIG.read_text(encoding="utf-8"))
JIRA = "jira-confluence"


def _bound(key: str) -> str:
    """Row text of a FROZEN reviewed binding (``_dwf_bindings_support``, #1605): the split
    rules are pinned on fixed data, never on the live ``dwf-tool-bindings.json``."""
    return frozen_skill(key)


def _row(wf: str, tt: str, skill: str, rtype: str, who: str = "Agent", system: str = "—") -> dict:  # naming-ignore: template "Ai làm" value (external data)
    return {"worker": "W9", "wf_name": "Quy trình thử", "rw": "Đọc", "team": "ams", "wf": wf,
            "tt": tt, "skill": skill, "type": rtype, "system": system, "who": who}


def _lib() -> list[build.LibDef]:
    def mcp(sid: str, tool: str, params=()) -> build.LibDef:
        return build.LibDef(sid, "1.0.0", frozenset({build.mcp_key(JIRA, tool)}), "required",
                            tuple(params), "library-x", JIRA, (tool,))
    return [mcp("sk_get_issue", "jira_get_issue", ("issue_key",)),
            mcp("sk_get_attachment", "jira_get_attachment"),
            mcp("sk_search", "jira_search", ("jql",)),
            mcp("sk_add_comment", "jira_add_comment")]


def _pack(rows: list[dict], channels: dict | None = None) -> tuple[dict, list[dict]]:
    worker = {"code": "W9", "name": "Điều phối thử", "tenant": "fptshop", "level": "L2 – ghi",
              "team": "ams", "scope": ""}
    tenants = {r["wf"]: ["fptshop"] for r in rows}
    _, pack, recs = build.build_pack(
        worker, rows, tenants, {}, _lib(), "sample", "Book-v1", _CFG["approver_hints"],
        notify_channels=_CFG["notify_channels"] if channels is None else channels)
    return pack, recs


def _wf_steps(pack: dict, i: int = 0) -> list[dict]:
    return pack["workflows"][i]["definition"]["steps"]


# ── notify row → the platform notify_send step ───────────────────────────────


def test_a_notify_row_compiles_to_the_platform_notify_send_step():
    rows = [_row("INC-99.1", "1", "Kết luận: lệch dữ liệu", "detect"),
            _row("INC-99.1", "2", "Thông báo kết quả đối chiếu", "notify")]
    pack, recs = _pack(rows)
    notify = _wf_steps(pack)[-1]
    assert notify == {
        "id": "s02_notify", "type": "activity", "activity": "notify_send", "inputs": {},
        "config": {"channel": "fptchat", "recipients": ["owner"]},
        "title": "Thông báo kết quả đối chiếu", "depends_on": ["s01_detect"],
        "source_ref": "Book-v1!Worker-Workflow-Skill:INC-99.1#2"}
    assert notify["config"] == NOTIFY_CONFIG  # the composer's ONE notify spec
    assert recs[-1]["status"] == steps_mod.NOTIFY and recs[-1]["keys"] == ["notify:fpt-chat"]
    assert "skill_ref" not in notify and "TODO_NEW_SKILL" not in json.dumps(notify)


def test_a_notify_key_without_a_configured_channel_stays_a_new_definition():
    pack, recs = _pack([_row("INC-99.1", "1", "Thông báo", "notify")], channels={})
    step = _wf_steps(pack)[0]
    assert step["skill_ref"] == build.PLACEHOLDER_REF and recs[0]["status"] == build.NEW


def test_a_channel_the_notify_step_cannot_send_on_fails_loud():
    with pytest.raises(build.BuildError, match="sends on 'fptchat' only"):
        _pack([_row("INC-99.1", "1", "Thông báo", "notify")],
              channels={"notify:fpt-chat": "email"})


# ── a row needing several definitions → consecutive parts ────────────────────


def test_a_multi_tool_row_splits_into_ordered_chained_parts(frozen_bindings):
    rows = [_row("WF-W1-01", "1", _bound("WF-W1-01#1"), "fetch", system="Jira"),
            _row("WF-W1-01", "4", _bound("WF-W1-01#4"), "approval", who="AMS xác nhận",
                 system="AgentOS Portal"),
            _row("WF-W1-01", "5", _bound("WF-W1-01#5"), "action", who="Agent sau duyệt",  # naming-ignore: template "Ai làm" value (external data)
                 system="Jira")]
    pack, recs = _pack(rows)
    steps = _wf_steps(pack)
    assert [(s["id"], s["depends_on"], s["source_ref"].rsplit("#", 1)[1]) for s in steps] == [
        ("s01a_jira_get_issue", [], "1.1"),
        ("s01b_jira_get_attachment", ["s01a_jira_get_issue"], "1.2"),
        ("s01c_jira_search", ["s01b_jira_get_attachment"], "1.3"),
        ("s04_approval", ["s01c_jira_search"], "4"),
        ("s05_jira_add_comment", ["s04_approval"], "5")]
    assert [s["skill_ref"]["skill_id"] for s in steps if "skill_ref" in s] == [
        "sk_get_issue", "sk_get_attachment", "sk_search", "sk_add_comment"]
    assert steps[0]["params"] == {"issue_key": build.TODO_AUTHOR}
    assert steps[2]["params"] == {"jql": build.TODO_AUTHOR}
    assert not any("bước còn dùng" in json.dumps(s, ensure_ascii=False) for s in steps)
    assert [r["status"] for r in recs] == [build.MAPPED] * 3 + [build.APPROVAL, build.MAPPED]
    assert [r["part"] for r in recs] == ["1.1", "1.2", "1.3", None, None]


def test_a_part_no_definition_answers_is_its_own_new_step_with_its_own_tools(frozen_bindings):
    lib = [d for d in _lib() if d.skill_id != "sk_search"]
    worker = {"code": "W9", "name": "Điều phối thử", "tenant": "fptshop", "level": "L2",
              "team": "ams", "scope": ""}
    row = _row("WF-W1-01", "1", _bound("WF-W1-01#1"), "fetch", system="Jira")
    _, pack, recs = build.build_pack(worker, [row], {"WF-W1-01": ["fptshop"]}, {}, lib, "s",
                                     "Book-v1", _CFG["approver_hints"])
    new = _wf_steps(pack)[2]
    assert new["id"] == "s01c_jira_search" and new["skill_ref"] == build.PLACEHOLDER_REF
    assert new["params"][build.TODO_NEW_SKILL]["definition_keys"] == [
        build.mcp_key(JIRA, "jira_search")]
    assert new["params"][build.TODO_NEW_SKILL]["mcp"] == {JIRA: ["jira_search"]}
    assert [r["status"] for r in recs] == [build.MAPPED, build.MAPPED, build.NEW]
    assert pack["mcp_servers"][0]["allow_tools"] == [
        "jira_get_attachment", "jira_get_issue", "jira_search"]


def test_an_exact_single_definition_keeps_the_row_one_step():
    composite = build.LibDef("sk_read_all", "1.0.0", frozenset(
        build.mcp_key(JIRA, t) for t in ("jira_get_issue", "jira_get_attachment",
                                         "jira_search")), "required", (), "x", JIRA,
        ("jira_get_attachment", "jira_get_issue", "jira_search"))
    parts = steps_mod.cover([build.mcp_key(JIRA, t) for t in
                             ("jira_get_issue", "jira_get_attachment", "jira_search")],
                            [composite, *_lib()], build.match,
                            (build.MAPPED, build.PARTIAL, build.NEW), {}, build.BuildError)
    assert [(s, d.skill_id) for s, d, _ in parts] == [(build.MAPPED, "sk_read_all")]


def test_the_split_is_deterministic(frozen_bindings):
    rows = [_row("WF-W1-01", "1", _bound("WF-W1-01#1"), "fetch", system="Jira"),
            _row("INC-99.1", "2", "Thông báo", "notify")]
    first = build.dump(_pack(rows)[0])
    assert first == build.dump(_pack([dict(r) for r in rows])[0])
    # steps follow TT whatever the row order inside a workflow (parts their key order)
    shuffled = [rows[0], _row("WF-W1-01", "5", _bound("WF-W1-01#5"), "action", system="Jira")]
    a = _wf_steps(_pack(shuffled)[0])
    b = _wf_steps(_pack(list(reversed(shuffled)))[0])
    assert a == b


# ── the checked-in pilot drafts ──────────────────────────────────────────────


def _pilot():
    for pack_id, wfs in PILOT.items():
        doc = json.loads((cli.DRAFT_DIR / f"{pack_id}.json").read_text(encoding="utf-8"))
        for wf in doc["workflows"]:
            code = wf["source_ref"].rsplit(":", 1)[1]
            if wfs is None or code in wfs:
                yield code, wf["definition"]["steps"]


def test_pilot_workflows_need_no_new_definition_and_have_no_partial_step():
    seen, bad = set(), []
    for code, steps in _pilot():
        seen.add(code)
        for s in steps:
            text = json.dumps(s, ensure_ascii=False)
            if build.TODO_NEW_SKILL in text or "bước còn dùng" in text:
                bad.append((code, s["id"]))
    assert len(seen) == 11 and bad == []


def test_pilot_notify_and_split_rows_are_platform_steps_in_order():
    by_code = dict(_pilot())
    # #2293 (1ffc7c86): INC-13.1 left the pilot; WF-W1-03 row 2.2 is its remaining notify row
    notify = [s for s in by_code["WF-W1-03"] if s["type"] == "activity"]
    assert [(s["id"], s["activity"]) for s in notify] == [("s04_notify", "notify_send")]
    # #2480: the W1 draft's s04_notify was edited by hand (6c03f19c: recipients dropped,
    # the SLA reminder names its own) — the composer's ONE notify spec is no longer it
    from services.tests._pack_hand_edits import assert_still_hand_edited

    assert_still_hand_edited("ams-w1-ticket-coordination", NOTIFY_CONFIG, notify[0]["config"])
    for code, steps in by_code.items():
        ids = [s["id"] for s in steps]
        chain = [(code, step["id"]) for prev, step in zip(steps, steps[1:])
                 if step["depends_on"] != [prev["id"]]]
        if code == "WF-W1-01":  # #2480: the W1-01 draft's confirm branch is hand-edited
            assert_still_hand_edited("ams-w1-ticket-coordination", [], chain)
            continue
        assert chain == [], chain
        parts = [re.search(r"#(\d+)(?:\.(\d+))?$", s["source_ref"]).groups() for s in steps]
        assert parts == sorted(parts, key=lambda p: (int(p[0]), int(p[1] or 0))), code
        assert len(ids) == len(set(ids)), code
