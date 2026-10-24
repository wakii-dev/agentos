"""teach-compose-v2 T-22 — the lesson doors + phase-aware chat of a v3 session (D-29, D-30,
D-36; R-20…R-23, R-27…R-33).

Everything goes through the real API (``TestClient`` on ``services.api.app``): the lesson doors
``/teach/{id}/lesson…``, the teach chat ``POST /teach/{id}/chat`` (SSE) and the activation door.
A PG teams session holds a hand-built Process IR (two sources, two clean steps, two outputs);
the model is a deterministic double at the provider seam (``invoke_openai_compat``) that
records EVERY request — so the R-29/R-30 promises are checked on what really reaches it.

Red when reverted (each checked by hand, see the stage-8 a8 handoff):
* ``lesson_exam_required`` gate removed ⇒ the activation tests go green-to-red;
* ``lesson_turn`` hook removed ⇒ every chat test goes through the agentic loop (red);
* the router's booking replaced by "send the turn to the cursor" ⇒ the 150-turn contract red.
"""
from __future__ import annotations

import copy
import json
import re
from contextlib import nullcontext
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from services.notifications.channels import CHANNEL_PHRASES
from services.runtime.ai import llm_openai_compat
from services.runtime.ai import llm_service as gateway
from services.runtime.ai._text_provenance import instruction_text
from services.runtime.ai.process_ir.assemble import prepare_ir
from services.runtime.ai.process_ir.extract import redact_parts
from services.runtime.ai.process_ir.validate import SCHEMA_DIR
from services.runtime.ai.trial_runner import trial_clock
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    auth_headers,
    client,
)

TENANT, USER = "fptshop", "finance.lead"
TURN0 = ("Mỗi tháng em tải file ban_hang.xlsx. Bỏ các dòng có Trạng thái là Đã hủy. "
         "Chỉ giữ đơn có Thành tiền lớn hơn 100. Xuất file Excel Kết quả. "
         "Em cũng tải file ton_kho.xlsx rồi xuất file Excel Báo cáo kho. "
         "Xuất thêm file Excel Bản sao.")
SALES = ["Mã đơn", "Trạng thái", "Thành tiền"]
SALES_ROWS = [["D1", "Đã hủy", 100], ["D2", "Hoàn tất", 200], ["D3", "Hoàn tất", 50],
              ["D4", "Hoàn tất", 300]]
STOCK = ["Mã kho", "Số tồn"]
STOCK_ROWS = [["K1", 5], ["K2", 7]]
SAMPLE_COLUMNS = {
    "intake:ban_hang": {"filename": "ban_hang.xlsx", "columns": SALES,
                        "row_sample": [dict(zip(SALES, r)) for r in SALES_ROWS]},
    "intake:ton_kho": {"filename": "ton_kho.xlsx", "columns": STOCK,
                       "row_sample": [dict(zip(STOCK, r)) for r in STOCK_ROWS]}}
SAMPLES = [{"file": "ban_hang.xlsx", "columns": SALES, "rows": SALES_ROWS},
           {"file": "ton_kho.xlsx", "columns": STOCK, "rows": STOCK_ROWS}]
CLOCK = trial_clock(datetime(2026, 10, 1, 9, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")))
EXPECTED_CSV = "Mã đơn,Trạng thái,Thành tiền\nD2,Hoàn tất,200\nD4,Hoàn tất,300\n"


def _ev(quote: str) -> list[dict[str, Any]]:
    return [{"turn": 0, "quote": quote}]


def _cmp(op: str, col: str, lit: Any) -> dict[str, Any]:
    return {"cmp": op, "left": {"col": col}, "right": {"lit": lit}}


CLEAN_RULE = {"steps": [{"drop_rows": _cmp("eq", "Trạng thái", "Đã hủy")}]}
BIG_RULE = {"steps": [{"keep_rows": _cmp("gt", "Thành tiền", 100)}]}


def _ir(*, stock: bool = True, extra: bool = False) -> dict[str, Any]:
    ir = {
        "ir_version": "2.0",
        "sources": [
            {"id": "src_sales", "acquire": "upload", "sample_file": "ban_hang.xlsx",
             "name": "Bán hàng", "evidence": _ev("tải file ban_hang.xlsx")},
            {"id": "src_stock", "acquire": "upload", "sample_file": "ton_kho.xlsx",
             "name": "Kho hàng", "evidence": _ev("tải file ton_kho.xlsx")}],
        "steps": [
            {"id": "stp_clean", "kind": "clean", "inputs": ["src_sales"], "name": "Bỏ đơn huỷ",
             "evidence": _ev("Bỏ các dòng có Trạng thái là Đã hủy"), "rule": CLEAN_RULE},
            {"id": "stp_big", "kind": "clean", "inputs": ["stp_clean"], "name": "Đơn lớn",
             "evidence": _ev("Chỉ giữ đơn có Thành tiền lớn hơn 100"), "rule": BIG_RULE}],
        "outputs": [
            {"id": "out_result", "name": "Kết quả", "format": "xlsx", "input": "stp_big",
             "evidence": _ev("Xuất file Excel Kết quả")},
            {"id": "out_stock", "name": "Báo cáo kho", "format": "xlsx", "input": "src_stock",
             "evidence": _ev("xuất file Excel Báo cáo kho")}],
        "notifications": [], "approvals": [], "params": [], "questions": []}
    if extra:  # a second reader of C: removable without orphaning anything
        ir["outputs"].append({"id": "out_copy", "name": "Bản sao", "format": "xlsx",
                              "input": "stp_big", "evidence": _ev("Xuất thêm file Excel Bản sao")})
    if not stock:  # one output: the exam grades it without being told which (D-29 body)
        ir["sources"] = ir["sources"][:1]
        ir["outputs"] = ir["outputs"][:1]
    return ir


# ── the model double (provider seam) ────────────────────────────────────────────────

_TAUGHT = "Skill being taught (current value, JSON):"


def _taught_id(prompt: str) -> str | None:
    """The element a correction prompt is about (its "Skill being taught" block)."""
    if _TAUGHT not in prompt:
        return None
    block = prompt.split(_TAUGHT, 1)[1].strip().split("\n\n", 1)[0]
    return json.loads(block).get("id")


class _Double:
    """Answers per tool (a rule correction answers the rule of the skill being taught) and
    records every request — prompt, history, tools."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.route_answer: str | None = None
        self.rules: dict[str, dict[str, Any]] = {"stp_clean": CLEAN_RULE, "stp_big": BIG_RULE}

    def __call__(self, **kw: Any):
        tool = kw["tools"][0]["name"]
        self.calls.append({"tool": tool, **kw})
        if tool == "submit_route":
            answer: dict[str, Any] = {"skill": self.route_answer or "general"}
        elif tool == "submit_rule":
            answer = {"rule": copy.deepcopy(self.rules[_taught_id(kw["user_prompt"])])}
        else:
            raise AssertionError(f"unexpected model call {tool}")
        return "", {"input_tokens": 3, "output_tokens": 2}, {"raw": {}, "tool_input": answer}


@pytest.fixture
def llm(monkeypatch) -> _Double:
    monkeypatch.setenv("LLM_MOCK", "0")  # the chat route must run the real turn
    monkeypatch.setattr(gateway, "_resolve_tier_config", lambda *a, **k: (
        "standard", {"model": "double", "provider": gateway._LLM_PROVIDER_OPENAI_COMPAT,
                     "base_url": "http://llm.test/v1"}))
    for name in ("_check_breaker", "_record_success", "_record_failure"):
        monkeypatch.setattr(gateway, name, lambda *_: None)
    monkeypatch.setattr(gateway, "llm_slot", lambda *_: nullcontext())
    # No chat-quota bypass: a v3 lesson is not under the 30-turns/hour chat quota
    # (OQ-RF1-1) — the 150-turn test below goes red if it ever is again.
    double = _Double()
    monkeypatch.setattr(llm_openai_compat, "invoke_openai_compat", double)
    return double


# ── helpers ─────────────────────────────────────────────────────────────────────────

def _store():
    from services.api.teams_session_store import get_teams_session_store

    return get_teams_session_store()


def _seed(version: str = "v3", *, with_ir: bool = True, stock: bool = True,
          extra: bool = False) -> str:
    store = _store()
    sid = store.create_session(TENANT, owner=USER, name="Bài dạy")
    turns = redact_parts([instruction_text(TURN0)], {}, TENANT)[0]
    prepared = prepare_ir({k: v for k, v in _ir(stock=stock, extra=extra).items() if k != "ir_version"},
                          turns=turns,
                          channels=CHANNEL_PHRASES, samples=SAMPLES)
    assert prepared.ir["questions"] == []
    patch: dict[str, Any] = {"compose_version": version, "typed_description": TURN0,
                             "team_proposal": {"skills": []}, "sample_columns": SAMPLE_COLUMNS}
    if with_ir:
        patch["process_ir"] = {"ir": prepared.ir, "turns": turns, "patches": [],
                               "dry_run_clock": CLOCK}
    store.update(sid, **patch)
    return sid


def _validator() -> Draft202012Validator:
    docs = {n: json.loads((SCHEMA_DIR / n).read_text(encoding="utf-8")) for n in (
        "teach-skill-loop.schema.json", "process-ir.schema.json", "rule-ir.schema.json",
        "recording-param-schema.schema.json")}
    registry = Registry().with_resources(
        (d["$id"], Resource.from_contents(d)) for d in docs.values())
    return Draft202012Validator(docs["teach-skill-loop.schema.json"], registry=registry)


VALIDATOR = _validator()


def _ok(resp) -> dict[str, Any]:
    assert resp.status_code == 200, resp.text
    view = resp.json()["data"]
    VALIDATOR.validate(view)  # every door returns the full LoopView
    return view


def _code(resp) -> str:
    detail = resp.json()["detail"]
    assert detail["code"] == detail["error"] == detail["errors"][0]["code"]
    return detail["code"]


def _get(client, h, sid) -> dict[str, Any]:
    return _ok(client.get(f"/teach/{sid}/lesson", headers=h))


def _post(client, h, sid, path: str, body: dict[str, Any] | None = None):
    return client.post(f"/teach/{sid}/lesson/{path}", headers=h, json=body or {})


def _card(view: dict[str, Any], eid: str) -> dict[str, Any]:
    return next(c for c in view["skills"] if c["element_id"] == eid)


def _start(client, h, sid) -> dict[str, Any]:
    view = _get(client, h, sid)
    assert view["phase"] == "plan"
    return _ok(_post(client, h, sid, "next", {"expect_version": view["draft_version"]}))


def _lock(client, h, sid, eid: str) -> dict[str, Any]:
    view = _ok(_post(client, h, sid, f"skills/{eid}/test"))
    card = _card(view, eid)
    assert card["test"]["result"] == "pass", card["test"]
    return _ok(_post(client, h, sid, f"skills/{eid}/lock", {
        "test_digest": card["test"]["test_digest"], "expect_version": view["draft_version"]}))


def _chat(client, h, sid, message: str) -> dict[str, Any]:
    """One chat turn → ``{events, done, error}`` from the SSE stream."""
    resp = client.post(f"/teach/{sid}/chat", headers=h, json={"message": message})
    assert resp.status_code == 200, resp.text
    events = []
    for frame in resp.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in frame.splitlines() if ": " in line)
        events.append((lines.get("event"), json.loads(lines.get("data") or "{}")))
    out = {"events": events}
    for name, data in events:
        if name in ("done", "error"):
            out[name] = data
    return out


def _loop(sid: str) -> dict[str, Any]:
    return _store().get(sid)["process_ir"]["loop"]


def _booking(sid: str, turn: int) -> dict[str, Any]:
    return next(e for e in _loop(sid)["turn_index"] if e["turn"] == turn)


def _letter(view: dict[str, Any], eid: str) -> str:
    return _card(view, eid)["letter"]


# ── version + 404 ───────────────────────────────────────────────────────────────────

def test_a_session_that_is_not_a_v3_lesson_has_no_lesson_door(client, auth_headers):
    v2 = _seed("v2")
    resp = client.get(f"/teach/{v2}/lesson", headers=auth_headers)
    assert resp.status_code == 404 and _code(resp) == "LESSON_NOT_FOUND"
    bare = _seed("v3", with_ir=False)
    resp = client.post(f"/teach/{bare}/lesson/next", headers=auth_headers,
                       json={"expect_version": 0})
    assert resp.status_code == 404 and _code(resp) == "LESSON_NOT_STARTED"
    other = client.post("/auth/login", json={"username": "builder.longchau", "password": "demo"})
    foreign = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert client.get(f"/teach/{_seed()}/lesson", headers=foreign).status_code in (403, 404)


# ── the doors ───────────────────────────────────────────────────────────────────────

def test_every_door_returns_the_loop_view_and_refusals_carry_named_codes(
        client, auth_headers, llm):
    h, sid = auth_headers, _seed()
    view = _get(client, h, sid)
    stale = _post(client, h, sid, "next", {"expect_version": view["draft_version"] + 7})
    assert stale.status_code == 409 and _code(stale) == "DRAFT_VERSION_STALE"
    view = _start(client, h, sid)
    assert view["phase"] == "skills" and view["cursor"] == "src_sales"
    view = _ok(_post(client, h, sid, "skills/src_sales/test"))
    assert _card(view, "src_sales")["state"] == "testing"
    refused = _post(client, h, sid, "skills/src_sales/lock",
                    {"test_digest": "0" * 64, "expect_version": view["draft_version"]})
    assert refused.status_code == 409 and _code(refused) == "SKILL_TEST_STALE"
    view = _lock(client, h, sid, "src_sales")
    assert _card(view, "src_sales")["state"] == "locked" and view["cursor"] != "src_sales"
    gone = _post(client, h, sid, "skills/stp_nope/test")
    assert gone.status_code == 404 and _code(gone) == "SKILL_NOT_FOUND"
    view = _ok(_post(client, h, sid, "skills/src_sales/unlock",
                     {"expect_version": view["draft_version"]}))
    card = _card(view, "src_sales")  # unlocked; "testing" again: its last test still holds
    assert card["state"] == "testing" and card["stale_reason"] == "unlocked"
    assert _get(client, h, sid) == view  # resume = the same view from the server state
    assert llm.calls == []  # no door above reaches a model


def _all_locked(client, h, sid) -> dict[str, Any]:
    view = _start(client, h, sid)
    for card in view["skills"]:
        view = _lock(client, h, sid, card["element_id"])
    assert view["phase"] == "wiring" and view["cursor"] is None
    return view


def _activate(client, h, sid):
    from services.tests._workflow_owner_support import activate_owner

    return client.post(f"/teach/{sid}/activate", headers=h, json={
        "schedule_mode": "manual", "workflow_name": "WF bài dạy",
        "worker_id": activate_owner()})


def _upload(client, h, text: str) -> str:
    resp = client.post("/uploads", headers=h,
                       files={"file": ("ket_qua.csv", text.encode("utf-8"), "text/csv")})
    assert resp.status_code == 200, resp.text
    return resp.json()["upload_id"]


def test_wiring_confirm_and_exam_persist_and_activation_needs_the_exam_on_the_current_digest(
        client, auth_headers, llm):
    h, sid = auth_headers, _seed(stock=False)
    view = _all_locked(client, h, sid)
    view = _ok(_post(client, h, sid, "wiring", {"text": None}))
    proposal = view["wiring"]
    assert proposal["source"] == "tim" and all(c["ok"] for c in proposal["checks"])
    view = _ok(_post(client, h, sid, "wiring/confirm", {
        "proposal_digest": proposal["proposal_digest"], "expect_version": view["draft_version"]}))
    assert view["phase"] == "exam"
    assert _loop(sid)["wiring"]["confirmed_digest"] == proposal["proposal_digest"]

    held = _activate(client, h, sid)
    assert held.status_code == 422, held.text
    assert [e["code"] for e in held.json()["errors"]] == ["EXAM_REQUIRED"]

    wrong = _upload(client, h, EXPECTED_CSV.replace("300", "301"))
    view = _ok(_post(client, h, sid, "exam", {"expected_upload_id": wrong, "keys": ["Mã đơn"]}))
    assert view["exam"]["result"] == "fail" and view["phase"] == "exam"
    assert view["exam"]["suspects"]
    good = _upload(client, h, EXPECTED_CSV)
    view = _ok(_post(client, h, sid, "exam", {"expected_upload_id": good, "keys": ["Mã đơn"]}))
    assert view["exam"]["result"] == "pass" and view["phase"] == "ready"
    assert _loop(sid)["exam"] == {"result": "pass", "ir_digest": view["ir_digest"],
                                  "at": _loop(sid)["exam"]["at"]}
    assert _get(client, h, sid)["exam"] == view["exam"]  # a reload / the student re-reads it
    assert _activate(client, h, sid).status_code == 200

    # any edit after the exam moves the digest ⇒ the exam is required again (R-23)
    sid2 = _seed(stock=False)
    view = _all_locked(client, h, sid2)
    view = _ok(_post(client, h, sid2, "wiring", {"text": None}))
    view = _ok(_post(client, h, sid2, "wiring/confirm", {
        "proposal_digest": view["wiring"]["proposal_digest"],
        "expect_version": view["draft_version"]}))
    _ok(_post(client, h, sid2, "exam", {"expected_upload_id": good, "keys": ["Mã đơn"]}))
    view = _get(client, h, sid2)
    view = _ok(_post(client, h, sid2, "skills/stp_big/unlock",
                     {"expect_version": view["draft_version"]}))
    llm.rules["stp_big"] = {"steps": [{"keep_rows": _cmp("gt", "Thành tiền", 250)}]}
    out = _chat(client, h, sid2, "Chỉ giữ đơn có Thành tiền lớn hơn 250 thôi")
    assert "done" in out, out
    after = _get(client, h, sid2)
    assert after["ir_digest"] != view["ir_digest"] and after["phase"] == "skills"
    assert "exam" not in after  # an exam of another IR is never shown as current
    held = _activate(client, h, sid2)
    assert held.status_code == 422 and [e["code"] for e in held.json()["errors"]] == [
        "EXAM_REQUIRED"]


def test_exam_reads_only_the_callers_own_upload(client, auth_headers, llm):
    h, sid = auth_headers, _seed()
    _all_locked(client, h, sid)
    resp = _post(client, h, sid, "exam", {"expected_upload_id": "up_" + "0" * 16, "keys": []})
    assert resp.status_code == 404 and _code(resp) == "EXAM_UPLOAD_NOT_FOUND"
    resp = _post(client, h, sid, "exam", {"expected_upload_id": "../../etc", "keys": []})
    assert resp.status_code == 422  # the body pattern refuses a path


# ── chat: phase-aware routing ───────────────────────────────────────────────────────

def test_a_chat_correction_goes_to_the_cursor_skill_through_its_bounded_context(
        client, auth_headers, llm):
    h, sid = auth_headers, _seed()
    _start(client, h, sid)
    for eid in ("src_sales", "src_stock"):
        view = _lock(client, h, sid, eid)
    assert view["cursor"] == "stp_clean"
    llm.rules["stp_clean"] = {"steps": [{"drop_rows": {"or": [
        _cmp("eq", "Trạng thái", "Đã hủy"), _cmp("eq", "Mã đơn", "D3")]}}]}
    out = _chat(client, h, sid, "Bỏ cả đơn D3 nữa nhé")
    assert [c["tool"] for c in llm.calls] == ["submit_rule"]
    assert out["done"]["reply"].startswith("Em đã sửa bước")
    entry = _booking(sid, 1)
    assert entry["route"] == "cursor" and entry["skill_ids"] == ["stp_clean"]
    assert re.fullmatch(r"tcm_[0-9a-z]+", entry["message_id"])
    card = _card(_get(client, h, sid), "stp_clean")
    assert card["corrections"] == 1 and card["state"] == "testing"
    prompt = llm.calls[0]["user_prompt"]
    assert "[turn 1]" in prompt and "D3" in prompt
    assert not llm.calls[0].get("history")  # never the chat transcript

    out = _chat(client, h, sid, "Bước này làm gì vậy?")  # a question: answered from the IR
    assert len(llm.calls) == 1 and out["done"]["reply"].startswith("Bước ")


def test_remove_lock_unlock_and_route_confirmation_in_chat(client, auth_headers, llm):
    h, sid = auth_headers, _seed(extra=True)
    view = _start(client, h, sid)
    for eid in ("src_sales", "src_stock"):
        view = _lock(client, h, sid, eid)
    assert view["cursor"] == "stp_clean"
    out = _chat(client, h, sid, "Bước này không cần.")  # C reads it: refused by name, said
    assert "nối lại trước" in out["done"]["reply"]
    for eid in ("stp_clean", "stp_big", "out_result", "out_stock"):
        view = _lock(client, h, sid, eid)
    assert view["cursor"] == "out_copy"
    out = _chat(client, h, sid, "Bước này không cần.")
    assert out["done"]["reply"].startswith("Dạ, em đã bỏ bước")
    view = _get(client, h, sid)
    assert "out_copy" not in {c["element_id"] for c in view["skills"]}
    assert llm.calls == []  # "không cần" is never re-extracted as a replace (s7)

    # a correction aimed at a LOCKED skill: nothing extracted, Tím asks to unlock (D-35)
    big = _letter(view, "stp_big")
    out = _chat(client, h, sid, f"Bước {big}: chỉ giữ đơn có Thành tiền lớn hơn 250")
    assert llm.calls == [] and "mở khoá" in out["done"]["reply"]
    assert _loop(sid)["pending_unlock"]["element_id"] == "stp_big"
    llm.rules["stp_big"] = {"steps": [{"keep_rows": _cmp("gt", "Thành tiền", 250)}]}
    out = _chat(client, h, sid, "Có")  # the teacher's explicit yes ⇒ unlock + that correction
    assert [c["tool"] for c in llm.calls] == ["submit_rule"]
    view = _get(client, h, sid)
    assert _card(view, "stp_big")["state"] == "testing" and view["pending_unlock"] is None
    assert _card(view, "out_result")["stale_reason"] == "upstream_changed"

    # a turn naming another skill's column ⇒ classifier proposal ⇒ "Bước X" confirms it
    view = _lock(client, h, sid, "stp_big")
    sales = _letter(view, "src_sales")
    llm.route_answer = sales
    turn = len(_store().get(sid)["process_ir"]["turns"])
    out = _chat(client, h, sid, "Cột Số tồn phải là số nguyên")
    assert [c["tool"] for c in llm.calls][-1] == "submit_route"
    assert _loop(sid)["pending_route"]["proposed"] == "src_sales"
    assert _booking(sid, turn)["route"] == "ambiguous"  # booked BEFORE the classifier ran
    assert f"Bước {sales}" in out["done"]["suggested_replies"]
    out = _chat(client, h, sid, f"Bước {sales}")
    assert _booking(sid, turn) | {"at": None} == {
        **_booking(sid, turn), "at": None, "route": "classifier_confirmed",
        "skill_ids": ["src_sales"]}
    assert _booking(sid, turn + 1)["route"] == "general"
    assert _loop(sid)["pending_unlock"]["element_id"] == "src_sales"  # locked: asks first
    assert "mở khoá" in out["done"]["reply"]


def test_a_declined_unlock_is_cleared_and_never_answers_a_later_question(
        client, auth_headers, llm):
    """i8 R2 / D-35: while Tím's unlock question is open the Portal doors still work; any turn
    other than an explicit yes declines it (cleared, the skill stays locked), so a later
    "Đúng rồi" answers the question it was said to — never the stale unlock."""
    h, sid = auth_headers, _seed()
    view = _start(client, h, sid)
    for eid in ("src_sales", "src_stock"):
        view = _lock(client, h, sid, eid)
    sales, stock = _letter(view, "src_sales"), _letter(view, "src_stock")
    locked_sales = _loop(sid)["skills"]["src_sales"]["element_digest"]
    out = _chat(client, h, sid, f"Bước {sales}: cột Thành tiền phải là số nguyên")
    assert "mở khoá" in out["done"]["reply"]
    assert _loop(sid)["pending_unlock"]["element_id"] == "src_sales"
    view = _lock(client, h, sid, "stp_clean")  # a Portal act while the question is open
    assert _card(view, "stp_clean")["state"] == "locked"
    llm.route_answer = stock
    _chat(client, h, sid, "Cột Số tồn phải là số nguyên")  # moves on ⇒ declined
    loop = _loop(sid)
    assert (loop["pending_route"] or {}).get("proposed") == "src_stock"
    assert (loop["pending_unlock"] or {}).get("element_id") != "src_sales"
    out = _chat(client, h, sid, "Đúng rồi")  # answers the route, not the declined unlock
    view = _get(client, h, sid)
    assert _card(view, "src_sales")["state"] == "locked"
    assert _loop(sid)["skills"]["src_sales"]["element_digest"] == locked_sales
    assert _loop(sid)["pending_unlock"]["element_id"] == "src_stock"
    assert [c["tool"] for c in llm.calls] == ["submit_route"]
    out = _chat(client, h, sid, "Không")
    assert out["done"]["reply"].startswith("Dạ, em giữ nguyên bước")
    assert _loop(sid)["pending_unlock"] is None
    assert _card(_get(client, h, sid), "src_stock")["state"] == "locked"


def test_v1_v2_sessions_and_the_plan_phase_never_take_the_lesson_door(client, llm):
    from services.runtime.ai.chat_worker_v2 import lesson_turn

    for sid in (_seed("v2"), _seed("v1"), _seed("v3")):  # the v3 one is still in plan
        assert lesson_turn(sid, TENANT, "Bỏ đơn D3", actor=USER, turn_id="trn_x") is None


def test_the_lesson_reply_passes_the_output_guard(client, auth_headers, llm, monkeypatch):
    from types import SimpleNamespace

    from services.runtime.ai import chat_worker_guard
    from services.runtime.ai.guard import surface_copy

    h, sid = auth_headers, _seed()
    _start(client, h, sid)
    monkeypatch.setattr(chat_worker_guard, "check_output", lambda *a, **k: SimpleNamespace(
        action="block", category="pii", source="model"))
    out = _chat(client, h, sid, "Bước này làm gì vậy?")
    assert out["done"]["reply"] == surface_copy.builder_output_blocked()


# ── R-29 / R-30: a 150-turn lesson, every prompt recorded ─────────────────────────────

_TURN_MARK = re.compile(r"\[turn (\d+)\]")


def test_a_150_turn_lesson_keeps_every_prompt_bounded_and_on_its_own_skill(
        client, auth_headers, llm):
    """R-29/R-30 contract: over 150 chat turns (cursor corrections, topic switches, trap
    numbers, questions, another skill's column), every model request carries only the turns
    booked to the skill it is about (+ the current turn + that skill's plan evidence), never a
    chat-transcript history and never Tím's own words; its size does not grow with the lesson."""
    h, sid = auth_headers, _seed()
    view = _start(client, h, sid)
    for eid in ("src_sales", "src_stock"):
        view = _lock(client, h, sid, eid)
    clean, big = _letter(view, "stp_clean"), _letter(view, "stp_big")
    script = [
        "Bỏ các dòng có Trạng thái là Đã hủy",                    # cursor correction
        f"À bước {big}: chỉ giữ đơn có Thành tiền lớn hơn 100",    # topic switch + correction
        f"Bước {clean} làm gì vậy?",                               # question, no model
        "Hôm nay em làm 3 kho, chờ 5 phút nhé",                    # trap numbers at the cursor
        "Cột Số tồn thì để nguyên",                                # another skill's column
        "quay lại",                                                # navigation only
    ]
    replies: list[str] = []
    per_turn: list[tuple[int, int, int]] = []  # (turn, first call, end call)
    for i in range(150):
        turn = len(_store().get(sid)["process_ir"]["turns"])
        start = len(llm.calls)
        llm.route_answer = clean if (i // len(script)) % 2 else "general"
        out = _chat(client, h, sid, script[i % len(script)])
        assert "done" in out, (i, out)
        replies.append(out["done"]["reply"])
        per_turn.append((turn, start, len(llm.calls)))
    state = _store().get(sid)["process_ir"]
    booked = {e["turn"]: e for e in state["loop"]["turn_index"]}
    assert len(booked) == 150 and len(state["turns"]) == 151

    # the teacher's intent per line, independent of the system's own booking
    about_big = {t for i, (t, _, _) in enumerate(per_turn) if i % len(script) == 1}
    foreign = {t for i, (t, _, _) in enumerate(per_turn) if i % len(script) == 4}
    assert all(booked[t]["skill_ids"] == ["stp_big"] for t in about_big)
    assert all(booked[t]["skill_ids"] == [] for t in foreign)  # never confirmed: no skill's
    sizes = []
    for turn, first, end in per_turn:
        for call in llm.calls[first:end]:
            prompt = call["user_prompt"]
            assert not call.get("history"), "a chat transcript reached the model"
            assert "bị loại vì" not in prompt and "được giữ vì" not in prompt  # R-27 reasons
            for reply in set(replies):
                assert len(reply) < 25 or reply not in prompt, "Tím's own words reached the model"
            marks = {int(m) for m in _TURN_MARK.findall(prompt)}
            if call["tool"] == "submit_route":
                assert marks <= {turn}, (turn, marks)  # route_classify: the current turn only
                continue
            target = _taught_id(prompt)
            allowed = {turn, 0} | {t for t, e in booked.items() if target in e["skill_ids"]}
            assert marks <= allowed, (turn, target, sorted(marks - allowed))
            assert not marks & foreign and (target == "stp_big" or not marks & about_big)
            assert len(marks) <= 8  # current + evidence + at most 6 older turns (D-33)
            sizes.append(len(prompt))
    assert sizes and max(sizes[-20:]) <= max(sizes[:20]) * 1.5  # bounded, not growing
    routes = {e["route"] for e in booked.values()}
    assert {"cursor", "explicit", "ambiguous", "general"} <= routes
    tools = [c["tool"] for c in llm.calls]
    assert tools.count("submit_route") >= 20 and tools.count("submit_rule") >= 50


def test_the_lesson_doors_and_the_openapi_contract_cover_each_other():
    """ADR-0067: every ``/teach/{id}/lesson…`` route is in ``agentos-core.yaml`` and back."""
    from pathlib import Path

    import yaml
    from fastapi.routing import APIRoute

    from services.api import routes_teach

    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "contracts" / "openapi"
                           / "agentos-core.yaml").read_text(encoding="utf-8"))
    contract = {(p, m.upper()) for p, item in spec["paths"].items() if "/lesson" in p
                for m in item if m in {"get", "post", "put", "patch", "delete"}}
    served = {(r.path, m) for r in routes_teach.router.routes if isinstance(r, APIRoute)
              and "/lesson" in r.path for m in r.methods}
    assert served and served == contract


# ── G1 (rf1, AD-ORCH-4): the lesson tests the whole uploaded sample ─────────────────

LONG_ROWS = [*SALES_ROWS, ["D5", "Hoàn tất", 400], ["D6", "Hoàn tất", 500],
             ["D7", "Đã hủy", 600]]


def _seed_uploaded_sales(client, h, rows: list[list] = LONG_ROWS) -> str:
    """The Portal's two calls: the 5-row picker preview in ``sample_columns`` and the real
    7-row file bound to the session through ``POST /uploads`` (session_id + slot)."""
    sid = _seed(stock=False)
    preview = {"intake:ban_hang": {**SAMPLE_COLUMNS["intake:ban_hang"],
                                   "row_sample": [dict(zip(SALES, r)) for r in rows[:5]]}}
    _store().update(sid, sample_columns=preview)
    body = "\n".join([",".join(SALES)] + [",".join(map(str, r)) for r in rows]) + "\n"
    resp = client.post("/uploads", headers=h, data={
        "session_id": sid, "input_name": "intake:ban_hang", "content_kind": "table"},
        files={"file": ("ban_hang.csv", body.encode("utf-8"), "text/csv")})
    assert resp.status_code == 200, resp.text
    return sid


def test_a_skill_test_runs_on_every_row_of_the_uploaded_sample(client, auth_headers, llm):
    """k9 G1: the source test showed the 5-row preview with ``truncated:false`` while the
    file had 7 rows — no correction could add rows 6–7. Red when ``session_samples`` reads
    ``row_sample`` again."""
    h = auth_headers
    sid = _seed_uploaded_sales(client, h)
    _start(client, h, sid)
    test = _card(_ok(_post(client, h, sid, "skills/src_sales/test")), "src_sales")["test"]
    assert (test["rows_before"], test["rows_after"], test["truncated"]) == (7, 7, False)
    assert [r["row"] for r in test["table"]["rows"]] == [1, 2, 3, 4, 5, 6, 7]
    big = _card(_ok(_post(client, h, sid, "skills/stp_big/test")), "stp_big")["test"]
    assert big["rows_after"] == 4 and not big["truncated"]  # D2, D4, D5, D6


def test_a_sample_longer_than_the_max_runs_on_its_first_rows_and_says_so(
        client, auth_headers, llm, monkeypatch):
    from services.runtime.ai.process_ir import sample_rows

    monkeypatch.setattr(sample_rows, "SAMPLE_MAX_ROWS", 6)
    sample_rows._read.cache_clear()
    h = auth_headers
    sid = _seed_uploaded_sales(client, h)
    _start(client, h, sid)
    view = _ok(_post(client, h, sid, "skills/src_sales/test"))
    test = _card(view, "src_sales")["test"]
    assert (test["rows_before"], test["rows_after"], test["truncated"]) == (7, 6, True)
    big = _card(_ok(_post(client, h, sid, "skills/stp_big/test")), "stp_big")["test"]
    assert big["truncated"] is True  # a downstream test of a cut sample is cut too
    sample_rows._read.cache_clear()


def test_a_preview_without_its_file_is_never_called_whole():
    from services.runtime.ai.process_ir import sample_rows

    assert sample_rows.preview_rows([[1]] * 4).truncated is False
    cut = sample_rows.preview_rows([[1]] * sample_rows.PREVIEW_ROW_LIMIT)
    assert cut.truncated is True and cut.total is None


def test_the_preview_cap_mirrors_the_upload_sampler():
    from services.api._intake_sampling import SAMPLE_ROW_LIMIT
    from services.runtime.ai.process_ir.sample_rows import PREVIEW_ROW_LIMIT

    assert PREVIEW_ROW_LIMIT == SAMPLE_ROW_LIMIT


def test_the_lesson_reads_the_file_as_text_and_casts_only_where_a_rule_needs_a_number(
        client, auth_headers, llm):
    """k9b K2 (AD-ORCH-5): the run reader's native inference turned ``"0007"`` into ``7`` and
    ``"200.50"`` into ``200.5`` — a value the teacher never wrote. The lesson reads TEXT;
    ``Thành tiền > 100`` still compares numbers (the rule casts that column). Red when the
    sample read loses the text mode."""
    from services.runtime.ai.process_ir import sample_rows

    sample_rows._read.cache_clear()
    rows = [["0007", "Hoàn tất", "200.50"], *LONG_ROWS[1:]]
    h = auth_headers
    sid = _seed_uploaded_sales(client, h, rows)
    _start(client, h, sid)
    test = _card(_ok(_post(client, h, sid, "skills/src_sales/test")), "src_sales")["test"]
    assert "0007" in str(test["table"]["rows"][0]) and "200.50" in str(test["table"]["rows"][0])
    big = _card(_ok(_post(client, h, sid, "skills/stp_big/test")), "stp_big")["test"]
    assert big["result"] == "pass" and big["rows_after"] == 5  # 0007, D2, D4, D5, D6
    sample_rows._read.cache_clear()


# ── rf2 (k9b K11): a turn that asks for no change never changes the IR ───────────────

def test_chatter_or_a_bare_yes_never_rewrites_the_cursor_skill(client, auth_headers, llm):
    """k9b K11 (hv3-22): chatter routed to the cursor re-extracted the rule and the model
    inverted it. A bare yes never reaches the model; any other turn whose words ground no
    part of the change keeps the element. Red when either gate is removed."""
    h, sid = auth_headers, _seed()
    _start(client, h, sid)
    for eid in ("src_sales", "src_stock"):
        _lock(client, h, sid, eid)
    before = ir_edit_element(sid, "stp_clean")
    llm.rules["stp_clean"] = {"steps": [{"keep_rows": _cmp("eq", "Trạng thái", "Đã hủy")}]}
    out = _chat(client, h, sid, "Đúng rồi!")
    assert llm.calls == [] and ir_edit_element(sid, "stp_clean") == before
    out = _chat(client, h, sid, "Cảm ơn Tím nhé, em đang xem bảng.")
    assert [c["tool"] for c in llm.calls] == ["submit_rule"]  # routed, re-extracted …
    assert ir_edit_element(sid, "stp_clean") == before  # … and nothing stored
    assert "giữ nguyên" in out["done"]["reply"]
    assert _card(_get(client, h, sid), "stp_clean")["corrections"] == 0


def ir_edit_element(sid: str, eid: str) -> dict[str, Any]:
    from services.runtime.ai.process_ir import ir_edit

    return ir_edit.element(_store().get(sid)["process_ir"]["ir"], eid)
