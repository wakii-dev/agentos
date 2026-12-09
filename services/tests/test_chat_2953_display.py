"""#2953 — what the chat SHOWS of a run: no «dừng giữa chừng» for a business stop, no machine
columns / titles, no business code in the workflow name, no raw run path in the text.

Offline, no DB. The declarations are the SHIPPED packs' (a mini definition holds the real step),
so a pack that starts to flag a business stop ``recheck`` — or a title with a machine name —
shows up here. Red when reverted: ``run_status(recheck=)`` / ``relay_run_status(read_recheck=)``,
``run_result_chat._declared_view`` / ``_chat_title`` / ``_unique_titles``,
``chat_cards.display_title``, the dropped «Chi tiết lượt chạy» line.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from services.runtime import run_result_chat
from services.runtime.ai import chat_cards
from services.runtime.ai.chat_run_followup import compose, recheck_offered
from services.runtime.ai.chat_stream import relay_run_status
from services.runtime.specs.run_terminal import degrade_causes, join_reasons

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
BUSINESS = chat_cards.DEGRADED_HANDOFF_TEXT
PLAIN = chat_cards._PHASE_TEXT["degraded"]


def _wf(pack: str, wid: str) -> dict:
    data = json.loads((PACKS / f"{pack}.json").read_text("utf-8"))
    return next(w for w in data["workflows"] if w["id"] == wid)


def _step(wf: dict, sid: str) -> dict:
    return next(s for s in wf["definition"]["steps"] if s["id"] == sid)


# ── (a) a business stop is not «dừng giữa chừng» ─────────────────────────────

def _w1_01_no_monitor() -> tuple[dict, dict, list]:
    """The real ``s07c_action`` of W1-01, skipped for a ticket with no Monitor (run
    ``run_e0e9cde3ccca4130`` of the 09/12 E2E): mini definition, rows as the engine stores them."""
    step = _step(_wf("ams-w1-ticket-coordination", "wf_ams_w1_01"), "s07c_action")
    steps = [{"step_id": "s07d_fields", "status": "succeeded",
              "outputs_json": {"rows_derived": [{"applies": 1, "monitor": "",
                                                 "monitor_reassign": False}]}},
             {"step_id": "s01t_tracking", "status": "succeeded",
              "outputs_json": {"rows_derived": [{"skip": 0}]}},
             {"step_id": "s07b_route", "status": "succeeded",
              "outputs_json": {"rows_mapped": [{"workflow_id": "wf_ams_inc_18_1",
                                                "target_cause": ""}]}},
             {"step_id": "s07c_action", "status": "skipped", "outputs_json": {}}]
    definition = {"steps": [{"id": "s07d_fields"}, {"id": "s01t_tracking"}, {"id": "s07b_route"},
                            step]}
    board = {"s07d_fields": steps[0]["outputs_json"], "s01t_tracking": steps[1]["outputs_json"],
             "s07b_route": steps[2]["outputs_json"], "s07c_action": {"skipped": True}}
    error = join_reasons(degrade_causes(definition["steps"], board, vars_=board))
    run = {"run_id": "run_a", "workflow_id": "wf_ams_w1_01", "status": "degraded",
           "error": error, "inputs_json": {}}
    return definition, run, steps


def test_the_shipped_no_monitor_stop_is_a_business_stop():
    definition, run, steps = _w1_01_no_monitor()
    assert run["error"] == "Ticket chưa có Monitor — đã chuyển AMS gắn Monitor."
    assert recheck_offered(definition, run, steps) is False


def test_the_live_card_of_a_business_stop_says_so_and_a_fixable_stop_keeps_the_old_text():
    assert chat_cards.run_status(run_id="r", workflow_id="w", phase="degraded",
                                 recheck=False)["status_text"] == BUSINESS
    for recheck in (True, None):
        assert chat_cards.run_status(run_id="r", workflow_id="w", phase="degraded",
                                     recheck=recheck)["status_text"] == PLAIN
    # only ``degraded`` reads the flag
    assert chat_cards.run_status(run_id="r", workflow_id="w", phase="failed",
                                 recheck=False)["status_text"] == chat_cards._PHASE_TEXT["failed"]


def _relay(run: dict, read_recheck) -> list[dict]:
    async def go() -> list[dict]:
        return [c async for c in relay_run_status(
            run_id="run_a", workflow_id="wf", steps_total=3, read_run=lambda: run,
            read_recheck=read_recheck, poll_seconds=0.01)]
    return asyncio.run(go())


def test_the_relay_card_of_the_shipped_stop_is_not_midway():
    definition, run, steps = _w1_01_no_monitor()
    cards = _relay(run, lambda r: recheck_offered(definition, r, steps))
    assert [c["status_text"] for c in cards] == [BUSINESS]
    assert "dừng giữa chừng" not in json.dumps(cards, ensure_ascii=False)
    # without the reader (a caller that does not know) the card is the plain one
    assert _relay(run, None)[0]["status_text"] == PLAIN


def test_the_composed_message_of_the_shipped_stop_has_no_midway_and_no_run_path():
    definition, run, steps = _w1_01_no_monitor()
    message = compose(run=run, steps=steps, definition=definition, name="Tiếp nhận",
                      guard=lambda text: None)
    assert "dừng giữa chừng" not in message.text.lower()
    assert "Ticket chưa có Monitor — đã chuyển AMS gắn Monitor." in message.text
    assert "/runs/" not in message.text and "Chi tiết lượt chạy" not in message.text
    assert message.cards[0]["status_text"] == BUSINESS


# ── (b) machine columns and titles stay on the run page ──────────────────────

def _table(step_id: str, columns: list[str], title: str = "T", **extra) -> dict:
    return {"step_id": step_id, "title": title, "status": "succeeded", "columns": columns,
            "rows": [[f"{c}-1" for c in columns]], "row_count": 1, "truncated": False, **extra}


def test_chat_shows_only_the_declared_columns_aligned_with_labels():
    table = _table("s1", ["agent_comment_note", "agent_comment_times", "_ticket_row"],
                   column_labels=["Ghi chú", None, None], column_sources=[None, "page", None])
    got = run_result_chat.chat_results([table], {"s1": ["agent_comment_note"]})[0]
    assert got["columns"] == ["agent_comment_note"]
    assert got["rows"] == [["agent_comment_note-1"]]
    assert got["column_labels"] == ["Ghi chú"] and got["column_sources"] == [None]
    assert table["columns"][1] == "agent_comment_times"  # the input is not mutated


def test_a_table_that_declares_no_columns_is_left_as_it_is():
    table = _table("s1", ["a", "b"])
    assert run_result_chat.chat_results([table], {})[0]["columns"] == ["a", "b"]
    assert run_result_chat.chat_results([table])[0]["columns"] == ["a", "b"]


def test_the_shipped_w1_01_result_step_loses_only_machine_columns():
    wf = _wf("ams-w1-ticket-coordination", "wf_ams_w1_01")
    entry = wf["definition"]["result_steps"][0]
    assert entry["columns"] == ["agent_comment_note"] and not entry.get("columns_only")
    table = _table(entry["step_id"] if "step_id" in entry else entry["step"],
                   ["agent_comment_note", "agent_comment_times", "_ticket_row", "summary"])
    got = run_result_chat.chat_results([table], {entry["step"]: entry["columns"]})[0]
    assert got["columns"] == ["agent_comment_note"]


def test_inc_08_1_keeps_all_seven_declared_columns_of_its_totals_table():
    """P1-3 of the design review: the four Vietnamese-named totals columns have no label and
    must stay — the rule is «declared», not «labelled»."""
    wf = _wf("ams-w2-order-payment-investigation", "wf_ams_inc_08_1")
    entry = next(e for e in wf["definition"]["result_steps"]
                 if isinstance(e, dict) and e["step"] == "s01g_payment_totals")
    declared = list(entry["columns"])
    assert len(declared) == 7
    labelled = [c for c in declared if c in (entry.get("labels") or {})]
    assert len(labelled) < len(declared)  # the premise: some declared columns carry no label
    table = _table("s01g_payment_totals", [*declared, "_row", "raw_input"])
    got = run_result_chat.chat_results([table], {"s01g_payment_totals": declared})[0]
    assert got["columns"] == declared


@pytest.mark.parametrize(("title", "shown"), [
    ("Kiểm ticket đã đủ thông tin bắt buộc (bảng ams_required_fields — một nguồn chung)",
     "Kiểm ticket đã đủ thông tin bắt buộc"),
    ("Bước 4.1: SĐT khách hàng có trên ticket chưa — cùng kỹ năng, cùng bảng ams_required_fields",
     "SĐT khách hàng có trên ticket chưa"),  # #2960: no step number either
    ("User thao tác theo từng bước OMS (nhãn từ bảng ams_oms_employee_steps, mã NV, giờ VN)",
     "User thao tác theo từng bước OMS"),
    ("Kết quả đối chiếu", "Kết quả đối chiếu"),          # no machine name: untouched
    ("(bảng ams_required_fields)", "Kết quả"),           # nothing Vietnamese left
])
def test_a_machine_name_is_cut_out_of_a_table_title_for_chat(title, shown):
    assert run_result_chat._chat_title(title) == shown


def test_every_shipped_result_title_is_free_of_machine_names_for_chat():
    bad = []
    for pack in sorted(PACKS.glob("*.json")):
        try:
            data = json.loads(pack.read_text("utf-8"))
        except ValueError:
            continue
        for wf in data.get("workflows", []) if isinstance(data, dict) else []:
            df = wf.get("definition") or {}
            titles = {s["id"]: str(s.get("title") or "") for s in df.get("steps", [])}
            for item in df.get("result_steps") or []:
                sid = item if isinstance(item, str) else item["step"]
                if run_result_chat._MACHINE_NAME.search(
                        run_result_chat._chat_title(titles.get(sid, ""))):
                    bad.append((wf["id"], sid))
    assert not bad, bad


def test_two_tables_of_a_card_never_share_a_title():
    tables = [_table("a", ["x"], "Kết quả"), _table("b", ["x"], "Kết quả"),
              _table("c", ["x"], "Khác")]
    assert [t["title"] for t in run_result_chat.chat_results(tables)] == [
        "Kết quả", "Kết quả (2)", "Khác"]


# ── (c) the workflow name without its business code (AMS only) ───────────────

@pytest.mark.parametrize(("name", "domain", "shown"), [
    ("WF-W1-01 - Tiếp nhận & phân loại ticket (bước 1–3)", "ams",
     "Tiếp nhận & phân loại ticket"),
    ("INC-18.1 - Lỗi lệch trạng thái đơn hàng RSA và POS", "ams",
     "Lỗi lệch trạng thái đơn hàng RSA và POS"),
    ("SR-18.1 - Hỗ trợ cập nhật thông tin khách hàng", "AMS", "Hỗ trợ cập nhật thông tin khách hàng"),
    ("Truy vết thao tác theo mã đơn / mã giao dịch (Log Center)", "ams",
     "Truy vết thao tác theo mã đơn / mã giao dịch (Log Center)"),
    ("Cấp quyền một hệ thống (Jira / Confluence)", "ams",
     "Cấp quyền một hệ thống (Jira / Confluence)"),
    ("HR-07a - Hợp đồng lao động", "hr", "HR-07a - Hợp đồng lao động"),   # other domains: as is
    ("INC-1.1 - ", "ams", "INC-1.1 - "),                                   # nothing left: as is
    ("INC-09.1 - Đơn mua bảo hành boltech, báo lỗi \"Hủy hợp đồng\"", None,
     "INC-09.1 - Đơn mua bảo hành boltech, báo lỗi \"Hủy hợp đồng\""),
])
def test_display_title(name, domain, shown):
    assert chat_cards.display_title(name, domain) == shown


def test_every_shipped_ams_workflow_name_is_cut_without_losing_its_words():
    for pack in sorted(PACKS.glob("*.json")):
        try:
            data = json.loads(pack.read_text("utf-8"))
        except ValueError:
            continue
        for wf in data.get("workflows", []) if isinstance(data, dict) else []:
            if wf.get("domain") != "ams":
                continue
            shown = chat_cards.display_title(wf["name"], "ams")
            assert shown and shown in wf["name"], wf["id"]
            assert not chat_cards._CODE_PREFIX.match(shown), wf["id"]
