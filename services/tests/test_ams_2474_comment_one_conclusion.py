"""#2474 (spec ams-use-case-contract R-6; owner 2026-11-25 option (a): «Cmt ngắn gọn đủ thông tin, không
dài dòng lan man») — the W1-02 comment for the PROJECT TEAM says the conclusion ONCE, in the use case's note.

* W1-02 1.46.0: a run that carries a use-case note (``s02e_transform.has_note``) drafts the problem
  only (``s04_narrative``); ``s04k_conclusion_narrative`` runs only for a reply WITHOUT a note; never
  both, neither on a fields-only run (nor with #2488 ``skip_narrative``).
* Every use case that hands W1-02 a reply (``reply_result`` / ``reply_cause``) and a ``ticket_note``
  without ``team_comment`` states in its note the checked data + the result + the reason, on every
  branch that reaches W1-02 — and never a request to the requester, an AMS next step, a pattern of
  ``scripts/_pack_lint_ticket_note.json`` or the same sentence twice: INC-02.3 1.9.0, INC-08.1 1.11.0,
  SR-13.1 2.2.0, SR-05.1 1.4.0 (fixed here); INC-21.1 1.7.0 + INC-14.1 2.2.0 (#2496);
  SR-22.1, SR-04.2 (unchanged, pinned).
* Golden ``reply_with_note_drafts_the_problem_only``: s04_narrative ran, s04k skipped, comment
  = draft + note block.

Offline: the shipped packs, the real ``derive_column`` / ``rule_table_decision`` ops,
``specs.guard``, the shared golden engine. Red when reverted: the W1-02 guard tests and the golden
(old guards: s04k runs on a note run), the INC-02.3 / INC-08.1 / SR-13.1 / SR-05.1 note tests and the
clean-note tests (the first #2474 notes copied «AMS sẽ …», «nhờ shop …» and repeated a cause per order).
"""
from __future__ import annotations

import asyncio
import copy
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.tests.test_ams_2171_inc141_aegis import inc141_notes
from services.tests._ams_lead import strip_ams_lead
from services.tests.test_ams_2498_inc211_sku_tokens import notes as inc211_notes
from services.tests.test_ams_w1_02_conclusion_approval import _guard, _steps, _wf

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_02.jsonl"
LINT = ROOT / "scripts/_pack_lint_ticket_note.json"
DRAFTS = ("s04_narrative", "s04k_conclusion_narrative")
GOLDEN_CASE = "reply_with_note_drafts_the_problem_only"
W2 = "ams-w2-order-payment-investigation"
W4 = "ams-w4-channel-integration-check"
W5 = "ams-w5-customer-vaccination-data"
W6 = "ams-w6-access-config-admin"
#: Every hand-off into W1-02 with a reply + a ticket_note and no team_comment (all packs).
REPLY_NOTE_HANDOFFS = {
    (W2, "wf_ams_inc_11_1", "s03c_handoff"),
    (W2, "wf_ams_inc_08_1", "s03h_handoff"), (W2, "wf_ams_inc_21_1", "s05h_handoff"),
    (W2, "wf_ams_sr_22_1", "s03e_handoff"), (W2, "wf_ams_sr_13_1", "s06_handoff"), (W2, "wf_ams_inc_26_1", "s06_handoff"),
    (W2, "wf_ams_sr_02_1_vac", "s03e_handoff"),  # #2086 SR-02.1 VAC
    (W2, "wf_ams_sr_02_2_vac", "s03e_handoff"),  # #2087 SR-02.2 VAC
    (W2, "wf_ams_sr_23_1", "s03e_handoff"), (W2, "wf_ams_sr_23_3", "s03e_handoff"),  # #2554
    (W2, "wf_ams_inc_14_1", "s03e_handoff"),  # INC-14.1 2.1.0 (#2171, merged 2026-11-26)
    (W2, "wf_ams_inc_06_1", "s03d_handoff"),  # INC-06.1 2.3.0 carrier_match ⇒ phản hồi người báo (#2499)
    (W2, "wf_ams_sr_24_1", "s03d_handoff"),  # SR-24.01 1.4.0 Phương án 1: no_book / book_has_transactions (match) ⇒ reply_only
    (W2, "wf_ams_inc_24_1", "s03e_handoff"),  # INC-24.1 1.0.0 phân công sau giờ đẩy đơn (#2536)
    (W4, "wf_ams_inc_02_2", "s03f_handoff"), (W4, "wf_ams_inc_02_3", "s03e_handoff"), (W5, "wf_ams_sr_04_2", "s07a_handoff_w102"),
    (W5, "wf_ams_sr_15_1", "s06_handoff"), (W5, "wf_ams_sr_18_1", "s02e_handoff"),
    (W5, "wf_ams_sr_01_1", "s02e_handoff"),  # #2724 SR-01.1 2.2.0 read-only check (one W1-02 card; was s09_handoff of the 2.0.0 TCQG move)
    (W6, "wf_ams_sr_05_1", "s08b_handoff"),
}
#: Words a project-team note must not carry: a request to the requester / shop.
#: The step each note fix edits (finished pack == its authoring overlay / fragment copy).
EDITED_STEPS = {"s03c_ticket_text", "s03d_order_lines", "s03e_ticket_text", "s06e_result",
                "s07d_ticket_text"}
REQUESTS = re.compile(r"\bnhờ\b", re.IGNORECASE)


def _pack(stem: str) -> dict:
    return json.loads((PACKS / f"{stem}.json").read_text("utf-8"))


def _uc(stem: str, wid: str, pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack(stem))["workflows"] if w["id"] == wid)


def _uc_step(stem: str, wid: str, sid: str, pack: dict | None = None) -> dict:
    return next(s for s in _uc(stem, wid, pack)["definition"]["steps"] if s["id"] == sid)


def _table(stem: str, name: str) -> list[dict]:
    return next(t for t in _pack(stem)["tables"] if t["name"] == name)["rows"]


def _derive(step: dict, rows: list[dict]) -> list[dict]:
    """``column_derive`` (the library op) of ``step`` over ``rows``."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame(rows),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")


def _reason(cause: str) -> str:
    """The table convention «lý do; việc tiếp theo»: the reason clause, '' without a «;»."""
    return cause.split(";", 1)[0] if ";" in cause else ""


def _repeats(note: str) -> list[str]:
    """A line said twice, or a sentence said twice inside one line (each order / SKU line keeps
    its own data, so «Kết luận: …» may recur across lines)."""
    lines = [ln.strip() for ln in note.split("\n") if ln.strip()]
    out = [ln for i, ln in enumerate(lines) if ln in lines[:i]]
    for ln in lines:
        parts = [s.strip() for s in re.split(r"(?<=[.;])\s+", ln) if len(s.strip()) > 12]
        out += [s for i, s in enumerate(parts) if s in parts[:i]]
    return out


# ── the hand-offs this rule covers ─────────────────────────────────────────────

def test_every_reply_and_note_handoff_into_w1_02_is_covered_here():
    """A new use case that hands W1-02 a reply + a note (no team_comment) must be added here."""
    found = set()
    for path in sorted(PACKS.glob("*.json")):
        pack = json.loads(path.read_text("utf-8"))
        for wf in pack.get("workflows") or []:
            for step in (wf.get("definition") or {}).get("steps") or []:
                p = step.get("params") or {}
                keys = set(p.get("handoff_inputs") or {})
                if (p.get("target_workflow") == "wf_ams_w1_02" and "ticket_note" in keys
                        and keys & {"reply_result", "reply_cause"} and "team_comment" not in keys):
                    found.add((path.stem, wf["id"], step["id"]))
    assert found == REPLY_NOTE_HANDOFFS


# ── W1-02: one draft, chosen by the note ──────────────────────────────────────

def _note_cols(note: str) -> dict:
    """``note_text`` / ``ticket_note_block`` / ``has_note`` as s02e_transform derives them."""
    from services.runtime.specs.expr_engine import evaluate

    exprs = {d["as"]: d["expr"] for d in _steps()["s02e_transform"]["params"]["derivations"]}
    col = {"ticket_note": note}
    for name in ("note_text", "ticket_note_block", "has_note"):
        col[name] = evaluate(exprs[name], {"col": col})
    return col


def _run_vars(*, ready: bool, note: str, fields_only: bool = False, skip: bool = False) -> dict:
    return {"s00_run_inputs": {"rows_derived": [{"reply_ready": ready,
                                                  "fields_only_run": fields_only}]},
            "s02e_transform": {"rows_derived": [_note_cols(note)]}, "skip_narrative": skip}


@pytest.mark.parametrize("skip", [False, True])
@pytest.mark.parametrize("fields_only", [False, True])
@pytest.mark.parametrize("ready", [True, False])
@pytest.mark.parametrize("note", ["", "   ", "Đơn 1 — tổng hoá đơn 184.000 đ. Kết luận: đã thu đủ.",
                                  "Đơn 1 — " + "x" * 9500])  # a note over the guard's 4000 chars
def test_with_a_note_the_draft_is_the_problem_only_and_s04k_only_without_one(note, ready,
                                                                             fields_only, skip):
    got = {sid: _guard(_steps()[sid]["guard"], _run_vars(ready=ready, note=note,
                                                         fields_only=fields_only, skip=skip))
           for sid in DRAFTS}
    if fields_only or skip:
        assert got == {"s04_narrative": False, "s04k_conclusion_narrative": False}
        return
    want_k = ready and not note.strip()
    assert got == {"s04_narrative": not want_k, "s04k_conclusion_narrative": want_k}


def test_the_drafts_read_the_note_flag_not_the_note_text():
    """A guard substitutes the values it reads into the expression (max 4000 chars): reading
    the note itself would make a long note unevaluable (fail-closed ⇒ no draft, run failed)."""
    for sid in DRAFTS:
        guard = _steps()[sid]["guard"]
        assert "s02e_transform.rows_derived.0.has_note" in guard
        assert "ticket_note_block" not in guard and "note_text" not in guard
    assert _note_cols("  \n ")["has_note"] is False
    assert _note_cols("Đơn 1")["has_note"] is True


def test_the_note_is_derived_before_either_draft_runs():
    steps = _steps()

    def ancestors(sid: str, seen: set) -> set:
        for dep in steps[sid].get("depends_on") or []:
            if dep not in seen:
                seen.add(dep)
                ancestors(dep, seen)
        return seen

    for sid in DRAFTS:
        assert "s02e_transform" in ancestors(sid, set()), sid
    assert "lượt chưa có kết luận" not in steps["s04_narrative"]["title"]  # P3: it runs on one now


def test_w1_02_and_its_overlay_carry_1_46_0():
    overlay = json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json").read_text("utf-8"))
    assert _wf()["version"] == overlay["workflows"]["wf_ams_w1_02"]["version"] == "1.65.0"  # #2934: W1-02 1.65.0; #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0)


def _golden_run(tmp_path, monkeypatch) -> tuple[dict, dict]:
    """The golden case run alone: ``({draft step id: ran}, {issue key: comment body})``."""
    from services.tests import _golden_fake_engine as fe
    from services.tests import test_s1_w1_pack as base

    ran: dict[str, bool] = {}
    real_model = base._model

    def model(vars_, step, spec):
        if step["id"] in DRAFTS:
            ran[step["id"]] = True
        return real_model(vars_, step, spec)

    seen: dict[str, str] = {}
    real_run = fe.GoldenMocks.run

    def run(self, server, tool, arguments, **kw):
        if tool == "jira_add_comment":
            seen[arguments["issue_key"]] = arguments["comment_body"]
        return real_run(self, server, tool, arguments, **kw)

    monkeypatch.setattr(base, "_model", model)
    monkeypatch.setattr(fe.GoldenMocks, "run", run)
    lines = GOLDEN.read_text("utf-8").splitlines()
    case = next(c for c in lines[1:] if json.loads(c)["id"] == GOLDEN_CASE)
    golden = tmp_path / "one.jsonl"
    golden.write_text("\n".join([lines[0], case]) + "\n", "utf-8")
    rc, scores = base._score(fe.compile_workflows(base._pack(), base.TENANT), golden,
                             tmp_path / "o")
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    return ran, seen


def test_golden_reply_with_a_note_comments_the_problem_draft_and_the_note(tmp_path, monkeypatch):
    case = next(json.loads(c) for c in GOLDEN.read_text("utf-8").splitlines()[1:]
                if json.loads(c)["id"] == GOLDEN_CASE)
    inputs = case["trigger"]["inputs"]
    assert inputs["reply_result"] and inputs["reply_cause"] and inputs["ticket_note"]
    ran, comments = _golden_run(tmp_path, monkeypatch)
    assert ran == {"s04_narrative": True}
    body = comments[inputs["issue_key"]]
    draft = case["expect"]["decisions"]["outputs.s04_narrative.text"]
    assert strip_ams_lead(body) == draft + "\n\n" + inputs["ticket_note"]


# ── the notes, rendered on every branch that hands W1-02 a reply ──────────────

def _inc023_notes() -> list[tuple[str, dict, dict]]:
    step = _uc_step(W4, "wf_ams_inc_02_3", "s03c_ticket_text")
    out = []
    for row in _table(W4, "ams_w4_inc_02_3_conclusions"):
        c = row["conclusion"]
        got = _derive(step, [{"cms": "yes" if c == "data_ok" else "no",
                              "found": "no" if c == "product_unresolved" else "yes",
                              "ref": "https://fptshop.com.vn/dien-thoai/mau-x",
                              "reply_cause": row["requester_reply_cause"],
                              "reply_result": row["requester_reply_result"],
                              "web": "no" if c == "web_image_missing" else "yes",
                              # #2812 step inputs; empty keeps «Dear anh/chị,» and no tag
                              "reporter_user": "", "monitor_user": "",
                              "assignee_monitor": ""}])[0]
        out.append((c, got, row))
    return out


#: The three «lý do, việc tiếp theo.» texts of an order INC-08.1 could not read (s01b_order_list).
UNRESOLVED = ("hệ thống chưa trả lời khi tra đơn, đội hỗ trợ sẽ tra lại.",
              "không tìm thấy đơn trên hệ thống, nhờ anh/chị kiểm tra lại mã đơn trên ticket.",
              "đơn chưa có giao dịch thanh toán nào trên hệ thống, nhờ shop kiểm tra lại giao dịch của khách.")


def _inc081_orders() -> list[dict]:
    rows = [r for r in _table(W2, "ams_w2_conclusions")
            if (r["use_case"], r["project"]) == ("INC-08.1", "FADS")]
    orders = [{**r, "orderCode": f"8020266596179488687500{n}", "resolved": 1,
               "money_text": f"tổng hoá đơn {n + 1}84.000 đ, đã thu {n + 1}84.000 đ",
               "reason": "Đủ tiền — mọi khoản đã ghi nhận", "paid_display": "184.000 đ",
               "bill_digits": "184.000", "total_bill": 184000, "unresolved_reply": ""}
              for n, r in enumerate(rows + rows[:2])]  # two conclusions twice: 3+ orders
    orders += [{"orderCode": f"8020266596179488687509{n}", "resolved": 0, "money_text": "",
                "reason": "", "paid_display": "", "bill_digits": "", "total_bill": None,
                "requester_reply_result": "", "requester_reply_cause": "", "unresolved_reply": u}
               for n, u in enumerate(UNRESOLVED)]
    return orders


def _inc081_note(orders: list[dict]) -> tuple[list[dict], dict]:
    lines = _derive(_uc_step(W2, "wf_ams_inc_08_1", "s03d_order_lines"), orders)
    out = _derive(_uc_step(W2, "wf_ams_inc_08_1", "s03e_ticket_text"), [{k: [ln.get(c, "") for ln in lines] for k, c in (
        ("note_lines", "note_line"), ("reply_causes", "reply_cause_line"),
        ("reply_results", "reply_result_line"), ("title_parts", "title_part"),
        ("title_parts_order", "title_part_order"), ("note_reasons", "note_reason"))}])[0]
    return lines, out


def _sr13(check_id: str) -> dict:
    count = _derive(_uc_step(W2, "wf_ams_sr_13_1", "s02b_count"), [{
        "messages": [{"at": "2026-11-20T10:01:00+07:00", "channel": "sms", "from_sys": "PTT",
                      "status": "delivered"},
                     {"at": "2026-11-20T10:03:00+07:00", "channel": "zns", "from_sys": "PTT",
                      "status": "failed"},
                     {"at": "2026-11-20T10:05:00+07:00", "channel": "sms", "from_sys": "PTT",
                      "status": "delivered"}] if check_id == "system_sent" else [],
        "window_from": "2026-11-20T09:30:00", "window_to": "2026-11-20T10:30:00"}])[0]
    row = next(r for r in _table(W2, "ams_w2_conclusions")
               if (r["use_case"], r["project"], r["conclusion"]) == ("SR-13.1", "TADS", check_id))
    return _derive(_uc_step(W2, "wf_ams_sr_13_1", "s05_text"), [{
        "assignee_row": row.get("assignee", ""), "check_id": check_id, "lines": count["lines"],
        "ticket_assignee": "", "monitor_name": "", "reporter_user": "nv.mau13",  # 2.2.1: need_info goes back to the reporter
        "msg_count": count["msg_count"], "need_text": "Ticket chưa có SĐT khách",
        "pl_row": row["pl"], "reply_cause_row": row["requester_reply_cause"],
        "reply_result_row": row["requester_reply_result"], "sources": count["sources"],
        "channels": count["channels_text"], "failed_count": count["failed_count"],  # #2762 2.4.0: plain wording
        # #2627 2.3.0: epic of the row + messages dropped outside the window / epic + số tin bị loại
        "epic_row": row.get("epic", ""), "excluded_count": count.get("excluded_count", 0),
        "unchecked_count": count.get("unchecked_count", 0),
        # #2762 2.4.0: the window in words + the «several messages in a short time» remark
        "window_text": count["window_text"], "burst_note": count["burst_note"],
        "window_label": count["window_label"]}])[0] | {"_count": count}


SR05_STATES = {  # shop_state → (wh_state, read back ok)
    "updated": ("exists", True), "created": ("created", True), "updated_rb": ("exists", False),
    "unclear": ("waiting", False), "no_shop_type": ("waiting", False),
    "not_written": ("waiting", False), "no_monitor": ("waiting", False),
    "value_mismatch": ("waiting", False)}  # 1.8.0 (#2651): no reference shop ⇒ no ``notfound``


def _sr05_one_shop(state: str, pack: dict) -> dict:
    """The one-shop shape of ``origin/ci`` (1.5.x: s06c_result, one row per run), kept to prove the
    reply of a one-shop run did not change in 1.7.0 (#2610)."""
    shop_state = state.replace("_rb", "")
    wh_state, rb_ok = SR05_STATES[state]
    res = _uc_step(W6, "wf_ams_sr_05_1", "s06c_result", pack)
    params = {"derivations": [d for d in res["params"]["derivations"]
                              if d["as"] not in ("found_exact", "absent", "shop_state", "wh_state")]}
    facts = _derive({"params": params}, [{
        "shop_state": shop_state, "wh_state": wh_state, "shop_code": "12345",
        "connector_code": "C-1", "value_code": "12346", "ref_code": "11111",
        "missing_text": "loại cửa hàng"}])[0]
    txt = _uc_step(W6, "wf_ams_sr_05_1", "s07d_ticket_text", pack)
    written = shop_state in ("updated", "created")
    return facts | _derive(txt, [{
        "evidence_filename_raw": "sr-05-1-shop-12345-run_x.png",
        "evidence_ref_raw": "ev-1" if written and rb_ok else "",
        "readback_code": "12345" if rb_ok else "", "shop_code": "12345", "shop_state": shop_state,
        "shop_text": facts["shop_text"], "wh_text": facts["wh_text"],
        "shop_reason": facts.get("shop_reason", ""), "wh_reason": facts.get("wh_reason", "")}])[0]


def _sr05(state: str, pack: dict | None = None) -> dict:
    # the pack compared against may still be the one-shop shape (s06c_result, SR-05.1 < 1.7.0)
    if pack is not None and any(s["id"] == "s06c_result" for s in _uc(W6, "wf_ams_sr_05_1", pack)["definition"]["steps"]):
        return _sr05_one_shop(state, pack)
    shop_state = state.replace("_rb", "")
    wh_state, rb_ok = SR05_STATES[state]
    res = _uc_step(W6, "wf_ams_sr_05_1", "s06e_result", pack)
    params = {"derivations": [d for d in res["params"]["derivations"]
                              if d["as"] not in ("found_exact", "absent", "shop_state", "wh_state")]}
    facts = _derive({"params": params}, [{
        # bản 7 (#2610): s06e reads the columns of one shop's row from s06d
        "find_id": "", "new_id": "", "upd_id": "", "find_code": "", "find_total": None, "wh_total": None,
        "wh_code": "", "wh_name": "", "wh_new_id": "", "wh_new_code": "", "wh_new_name": "", "shop_name": "",
        "value_source": None, "value_missing": None, "has_monitor": 1, "ksnh_rows": 1, "skipped": 0,
        "forced": "", "monitor_email": "m@example.com",
        "shop_state": shop_state, "wh_state": wh_state, "shop_code": "12345",
        "connector_code": "C-1", "value_code": "12346", "ref_code": "11111",
        "missing_text": "loại cửa hàng"}])[0]
    txt = _uc_step(W6, "wf_ams_sr_05_1", "s07d_ticket_text", pack)
    written = shop_state in ("updated", "created")
    # bản 7 (#2610): s07d reads the conclusion of every shop (s06e records) and the read-backs (s07a items)
    rec = {"shop_code": "12345", "shop_state": shop_state, "shop_text": facts["shop_text"],
           "wh_text": facts["wh_text"], "shop_reason": facts.get("shop_reason", ""),
           "wh_reason": facts.get("wh_reason", ""), "wh_state": wh_state, "connector_code": "C-1"}
    return facts | _derive(txt, [{
        "evidence_filename_raw": "sr-05-1-shop-12345-run_x.png",
        "evidence_ref_raw": "ev-1" if written and rb_ok else "", "reporter_name": "nv.mau05",  # 1.9.6 (#2834)
        "recs": [rec], "rbs": [{"code": "12345"}] if rb_ok else [{}]}])[0]


def _sr04_notes() -> list[tuple[str, dict]]:
    step = _uc_step(W5, "wf_ams_sr_04_2", "s06_ticket_text")
    family = "Tài khoản gia đình FAM-1 (chủ hộ 0901234567): trạng thái Inactive."
    return [(o, _derive(step, [{"evidence_filename": "f.png", "evidence_ref": "",
                                "family_line": family, "has_monitor": 1, "issue_key": "TADS-1",
                                "monitor_name": "70480",
                                "note_text": "khách yêu cầu", "outcome": o, "phone_ok": 1,
                                "ticket_unread": 0, "who": "Lan"}])[0])
            for o in ("done", "already_inactive", "no_customer", "no_family")]


def _all_notes() -> list[tuple[str, str]]:
    """``[(use case · branch, rendered note)]`` of the four use cases fixed here + SR-04.2."""
    notes = [(f"INC-02.3 {c}", got["ticket_note"]) for c, got, _row in _inc023_notes()]
    notes.append(("INC-08.1 all", _inc081_note(_inc081_orders())[1]["ticket_note"]))
    notes += [(f"SR-13.1 {c}", _sr13(c)["ticket_note"]) for c in ("system_sent", "need_info")]
    notes += [(f"SR-05.1 {s}", _sr05(s)["ticket_note"]) for s in SR05_STATES]
    notes += [(f"SR-04.2 {o}", got["ticket_note"]) for o, got in _sr04_notes()]
    notes += inc211_notes() + inc141_notes()  # #2496: INC-21.1 1.7.0, INC-14.1 2.2.0
    return notes


# ── each use case's note: data + result + reason ──────────────────────────────

@pytest.mark.parametrize("branch", [r["conclusion"] for r in _table(W4, "ams_w4_inc_02_3_conclusions")])
def test_inc_02_3_note_states_result_and_reason_not_the_next_step(branch):
    c, got, row = next(x for x in _inc023_notes() if x[0] == branch)
    cause, reason = row["requester_reply_cause"], _reason(row["requester_reply_cause"])
    want = "Sản phẩm https://fptshop.com.vn/dien-thoai/mau-x: " + row["requester_reply_result"]
    assert got["ticket_note"] == want + (f". {reason}." if reason else "")
    if ";" in cause:
        assert cause.split(";", 1)[1].strip() not in got["ticket_note"]  # the next step stays out
    assert (got["reply_result_text"], got["reply_cause_text"]) == (
        row["requester_reply_result"], row["requester_reply_cause"])  # the reply is unchanged


def test_the_tables_follow_the_reason_then_next_step_convention():
    """Every cause the two notes read is «lý do; việc tiếp theo» (one «;»), or carries no reason
    because its result already says why (INC-02.3 cms_not_published / web_image_missing)."""
    w4 = _table(W4, "ams_w4_inc_02_3_conclusions")
    inc08 = [r for r in _table(W2, "ams_w2_conclusions") if r["use_case"] == "INC-08.1"]
    for r in w4 + inc08:
        assert r["requester_reply_cause"].count(";") <= 1, r
    assert all(";" in r["requester_reply_cause"] for r in inc08)
    assert {r["conclusion"] for r in w4 if ";" not in r["requester_reply_cause"]} == {
        "cms_not_published", "web_image_missing"}
    for stem in (W4, "drafts/" + W4):
        t = next(t for t in _pack(stem)["tables"] if t["name"] == "ams_w4_inc_02_3_conclusions")
        assert t["version"] == "1.2.1" and "«lý do; việc tiếp theo»" in t["description"]


def test_inc_08_1_note_keeps_each_orders_line_and_states_each_reason_once():
    orders = _inc081_orders()
    lines, out = _inc081_note(orders)
    note_lines = out["ticket_note"].split("\n")
    assert note_lines[:len(orders)] == [ln["note_line"] for ln in lines]
    reasons = list(dict.fromkeys(_reason(o["requester_reply_cause"]) for o in orders if o["resolved"]))
    assert note_lines[len(orders):] == [r + "." for r in reasons]  # once each, after the orders
    for o in orders:
        assert sum(o["orderCode"] in ln for ln in note_lines) == 1
        if o["resolved"]:
            assert o["requester_reply_result"] in out["ticket_note"]
            assert o["requester_reply_cause"].split(";", 1)[1].strip() not in out["ticket_note"]
        else:  # the reason only, never «nhờ …» / «đội hỗ trợ sẽ …»
            assert f"— chưa tra được: {o['unresolved_reply'].split(',', 1)[0]}." in out["ticket_note"]
    assert out["reply_result"] and out["reply_cause"]


def test_inc_08_1_one_order_stays_one_line_with_its_reason():
    order = _inc081_orders()[3]  # not_paid
    _lines, out = _inc081_note([order])
    reason = _reason(order["requester_reply_cause"])
    assert "\n" not in out["ticket_note"] and out["ticket_note"].endswith(
        "Kết luận: " + order["requester_reply_result"] + " " + reason + ".")


def test_inc_08_1_unresolved_texts_are_the_ones_the_pack_writes():
    expr = next(d["expr"] for d in _uc_step(W2, "wf_ams_inc_08_1", "s01b_order_list")["params"]
                ["derivations"] if d["as"] == "orders")
    for text in UNRESOLVED:
        assert f"'{text}'" in expr and text.count(",") == 1


def test_inc_08_1_three_orders_of_one_conclusion_state_the_cause_once():
    row = next(r for r in _table(W2, "ams_w2_conclusions")
               if (r["use_case"], r["project"], r["conclusion"]) == ("INC-08.1", "FADS", "not_paid"))
    orders = [o | {k: row[k] for k in ("requester_reply_result", "requester_reply_cause")}
              for o in _inc081_orders()[:3]]
    _lines, out = _inc081_note(orders)
    assert out["ticket_note"].count(_reason(row["requester_reply_cause"])) == 1


def test_sr_13_1_system_sent_note_names_the_real_channels_and_only_the_failed_ones():
    out = _sr13("system_sent")
    assert "2026-11-20 10:01 SMS từ PTT (đã tới máy khách)" in out["reply_result"]  # unchanged
    assert out["ticket_note"] == (  # #2762 2.4.0: natural wording; 1 of 3 failed ⇒ only 2 received, no remark
        "Em đã kiểm tra log gửi tin từ 09:30 đến 10:30 ngày 20/11/2026: hệ thống đã gửi 3 tin SMS / ZNS "
        "tới số của khách, từ PTT (1 tin gửi lỗi). Chi tiết từng tin ở ảnh đính kèm.")


#: The SR-13.1 / SR-05.1 steps of ``ci`` these tests compare against (#2911: a checked-in
#: snapshot because the EKS test image has no ``origin/ci`` ref).
CI_BASELINE = Path(__file__).parent / "fixtures" / "ams_2474" / "ci_baseline.json"


def _ci_baseline(stem: str) -> dict:
    return json.loads(CI_BASELINE.read_text("utf-8"))[stem]


def test_sr_13_1_lines_keep_their_text_with_the_shared_status_labels():
    ci = _ci_baseline(W2)
    count = _sr13("system_sent")["_count"]
    old = _derive(_uc_step(W2, "wf_ams_sr_13_1", "s02b_count", ci), [{
        "messages": count["messages"], "window_from": "2026-11-20T09:30:00",
        "window_to": "2026-11-20T10:30:00"}])[0]
    assert (count["lines"], count["sources"], count["msg_count"]) == (
        old["lines"], old["sources"], old["msg_count"])


def test_sr_13_1_need_info_note_says_why_nothing_was_checked():
    out = _sr13("need_info")
    assert out["reply_result"] and out["reply_cause"]
    assert out["ticket_note"] == "Em chưa kiểm tra được log gửi tin: Ticket chưa có SĐT khách."  # #2762 2.4.0
    assert _sr13("not_sent")["reply_result"] == ""  # not_sent hands no reply


@pytest.mark.parametrize("state", list(SR05_STATES))
def test_sr_05_1_note_states_result_and_reason_and_the_reply_is_unchanged(state):
    ci = _ci_baseline(W6)
    new, old = _sr05(state), _sr05(state, ci)
    # #2792 (AMS anh Khải, TADS-68418): a shop DSMS already has is answered «đã tồn tại trên hệ thống»
    was, now = "Đã cập nhật shop 12345", ("Shop 12345 đã tồn tại trên hệ thống nên không tạo mới, "
                                          "đã cập nhật thông tin theo yêu cầu")
    old = {k: (v.replace(was, now) if isinstance(v, str) else v) for k, v in old.items()}
    assert (new["shop_text"], new["wh_text"], new["reply_result"], new["reply_cause"]) == (
        old["shop_text"], old["wh_text"], old["reply_result"], old["reply_cause"])
    note = new["ticket_note"]
    assert new["shop_reason"] in note and "AMS" not in note
    if state.replace("_rb", "") in ("updated", "created"):
        assert note.endswith("Ticket yêu cầu tạo / cập nhật shop 12345 và kho cửa hàng trên DSMS "
                             "Long Châu.")
        assert ("Đọc lại shop" in note) == state.endswith("_rb")
    else:
        assert note == "Chưa tạo / cập nhật shop 12345 trên DSMS. " + new["shop_reason"] + "."


def test_sr_04_2_note_carries_result_and_cause_on_every_reply_branch():
    for outcome, out in _sr04_notes():
        assert out["to_w102"] == 1 and out["reply_result"] in out["ticket_note"], outcome
        if out["reply_cause"]:  # a reply W1-02 accepts (reply_ready) ⇒ its cause is noted too
            assert out["reply_cause"] in out["ticket_note"], outcome


@pytest.mark.parametrize(("branch", "note"), _all_notes(), ids=lambda x: x if len(x) < 40 else "")
def test_a_note_for_the_project_team_is_short_and_clean(branch, note):
    """No pattern of the ticket_note lint (its own data file), no request to the requester / shop,
    no AMS next step, no sentence twice."""
    patterns = json.loads(LINT.read_text("utf-8"))["forbidden"]
    hits = [p["label"] for p in patterns if re.search(p["pattern"], note, re.IGNORECASE)]
    assert hits == [], (branch, note)
    assert not REQUESTS.search(note), (branch, note)
    assert _repeats(note) == [], (branch, note)


def test_sr_22_1_note_carries_the_data_and_the_conclusion_on_every_branch():
    step = _uc_step(W2, "wf_ams_sr_22_1", "s03d_ticket_text")
    rules = {r["id"]: r["reason"] for r in _uc_step(W2, "wf_ams_sr_22_1", "s03a_detect")
             ["params"]["rules"]}
    table = {r["conclusion"]: r for r in _table(W2, "ams_w2_conclusions")
             if r["use_case"] == "SR-22.1"}
    for check_id, reason in rules.items():
        row = table[check_id]
        found = 0 if check_id in ("missing_info", "order_not_found") else 1
        out = _derive(step, [{
            "asked_text": "", "assignee_row": "", "check_id": check_id,
            "code_valid": 0 if check_id == "missing_info" else 1,
            "evidence_filename": "x.png", "evidence_ref": "", "issue_key": "TADS-2",
            "issue_type": "Support Request", "log_note": "",
            "missing": ["user thao tác"] if check_id == "info_incomplete" else [],
            "modified_sentence": "", "order_code": "" if check_id == "missing_info" else "1" * 23,
            "order_found": found,
            "order_sentence": "Đơn tạo lúc 2026-11-20 10:00, hoàn tất 10:05." if found else "",
            "people_text": "tạo: 10001, thu tiền: 10002" if found else "",
            "pl_row": row["pl"], "reason": reason,
            "reply_cause_row": row["requester_reply_cause"],
            "reply_result_row": row["requester_reply_result"], "team_row": row["team"],  # #2485 input
            "ticket_unread": 0, "ticket_unread_text": "",
            # FB-0055 + #2543 inputs of the order_read template
            "monitor": "90005", "assignee_username": "TrungTM7" if row["pl"] else "",
            "goal_text": "xác nhận user thu tiền", "time_text": "10/11/2026",
            "asked_raw": "NV-Mock-2103"}])[0]
        note = out["ticket_note"]
        assert out["reply_result"] == "" and out["reply_cause"] == "", check_id
        # #2485: the PL branch hands the team (W1-02 picks the person from ams_team_pic), no PL ⇒ none
        assert out["handoff_team"] == ("rsa_offline" if row["pl"] else None), check_id
        if check_id == "order_read":  # FB-0055 + #2543: the AMS template tags Assignee, not Monitor
            assert note == ("Dear [~TrungTM7], Reporter cần kiểm tra thông tin như sau:\nUser cần kiểm tra: NV-Mock-2103\n"
                            "Mã đơn hàng: " + "1" * 23 + "\nThời gian: 10/11/2026\nMong muốn: xác nhận user thu tiền")
            assert out["handoff_skip_narrative"] is True
            continue
        assert out["handoff_skip_narrative"] is None, check_id
        assert "Kết luận: " + reason in note, check_id  # result + why (the rule's reason)
        if found:
            # the data checked; #2502 R-13: the table is the last person per step, said so
            assert "User thao tác theo bước (chỉ lần cuối mỗi bước, không phải lịch sử): tạo: 10001" in note
        if check_id == "info_incomplete":
            assert "Ticket chưa nêu: user thao tác" in note
        if check_id == "missing_info":
            assert "Ticket chưa có mã đơn Long Châu 23 chữ số" in note


def test_inc_14_1_note_carries_the_data_and_the_conclusion_on_every_branch():
    """#2496 (INC-14.1 2.2.0): each branch's note states the checked order / payment data and the
    team conclusion — never the rule reason «… nhờ Requester …» (the reply keeps the request)."""
    from services.tests.test_ams_2171_inc141_aegis import INC141_CASES, inc141_note

    for case in INC141_CASES:
        out = inc141_note(_pack(W2), case)
        note = out["ticket_note"]
        assert "8662400" in note and note.split("\n")[-1].startswith("Kết luận: "), (case, note)
        if case in ("paid", "not_paid"):
            assert "Thanh toán: " in note and "Đơn 8662400: shop 80006" in note, note
        if case != "paid":  # a reply branch: the request stays in the reply only
            assert out["reply_result"] and out["reply_action"].startswith("Nhờ"), case


def test_inc_21_1_note_carries_each_skus_result_and_cause():
    """#2496 (INC-21.1 1.7.0): the note line of each SKU is its team line (result + reason), the
    reply columns keep the requester request; one note holding every branch states each once."""
    from services.tests.test_ams_2498_inc211_sku_tokens import branch_rows, pack, render

    p = pack()
    rows = branch_rows(p)
    many = sorted((r for c, r in rows.items() if c != "need_info_ticket"),
                  key=lambda r: (r.get("priority") is None, r.get("priority") or 0))
    lines, out = render(p, many)
    note = out["ticket_note"]
    #: per branch: a phrase of the result + a phrase of the reason in its note line
    want = {"need_info": ("chưa đủ thông tin để kiểm tra", "không có trên PIM"),
            "boom_shown": ("đang có boom", "đã đủ mẫu boom cần in"),
            "no_stock": ("không có tồn ở kho", "đúng thiết kế"),
            "no_masterdata": ("chưa có mẫu", "trong định nghĩa in boom"),
            "no_hotsale_promotion": ("chưa có chương trình khuyến mãi hotsale", "đúng thiết kế"),
            "not_in_boom_data": ("dữ liệu boom của shop", "nghi pipeline"),
            "price_not_positive": ("Giá bán của SKU", "nên không có boom giá"),
            "print_config_suspect": ("có đủ mẫu boom", "nghi cấu hình in")}
    for ln in lines:
        if ln["check_id"] in want:
            assert ln["ticket_line"] in note, ln["check_id"]
            for phrase in want[ln["check_id"]]:
                assert phrase in ln["ticket_line"], (ln["check_id"], phrase, ln["ticket_line"])
    assert {ln["check_id"] for ln in lines} >= set(want)
    assert out["reply_result"] and out["reply_cause"]


# ── versions + changelog of the use cases fixed here ──────────────────────────

@pytest.mark.parametrize(("stem", "wid", "version"), [
    (W4, "wf_ams_inc_02_3", "1.9.0"), (W2, "wf_ams_inc_08_1", "1.11.1"),
    (W2, "wf_ams_sr_13_1", "2.5.2"), (W6, "wf_ams_sr_05_1", "1.10.1")])  # SR-05.1: #2504 … #2585, 1.7.0: #2610, 1.7.1: #2644, 1.7.2: #2648, 1.8.0: #2651, 1.8.1: #2654, 1.9.0: #2672
def test_the_fixed_use_cases_are_republished_with_a_changelog(stem, wid, version):
    pack = _pack(stem)
    assert _uc(stem, wid, pack)["version"] == version
    assert any(c.startswith("#2474") and wid in c for c in pack["_comment"])
    if wid == "wf_ams_sr_13_1":
        frag = json.loads((PACKS / "authoring/fragments/wf_ams_sr_13_1.json").read_text("utf-8"))
        assert frag["workflow"]["version"] == version
        for sid in ("s02b_count", "s05_text"):
            assert next(s for s in frag["workflow"]["definition"]["steps"]
                        if s["id"] == sid) == _uc_step(stem, wid, sid)
    else:
        overlay = json.loads((PACKS / f"authoring/{stem}.json").read_text("utf-8"))
        assert overlay["workflows"][wid]["version"] == version
        for sid, authored in overlay["workflows"][wid]["steps"].items():  # the copies agree
            if sid in EDITED_STEPS:
                finished = _uc_step(stem, wid, sid, pack)
                assert {k: finished.get(k) for k in authored} == authored, sid
