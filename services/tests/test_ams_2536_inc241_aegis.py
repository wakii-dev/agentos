"""#2536 (spec ams-inc-24-1-aegis) — wf_ams_inc_24_1 1.0.0 «đơn ecom đã thanh toán / đẩy COD / hoàn tất mà vẫn phân
công về sale ecom», LC / TADS.

AMS v02: ticket (order code 23 digits — Bước 2.1) → RSA Ecom order (lc-rsa-order-read.getOrderHistory: status,
channel, push time) → the assignment screen (lc-rsa-ecom-assignment-read.getOrderTickets, pages 1…5), both as the
Monitor AMS picked on W1-01's first card (1.6.0: input ``monitor`` → its Jira email, block ams_monitor_chosen) → ONE rule
table → ONE hand-off to WF-W1-02 for every conclusion. Pinned:

* R-1 / R-12 — read-only, both aegis reads as the chosen Monitor; every key the workflow reads is in the select;
* R-3 — the order code is the W1 ams_required_fields row (1.5.0, shipped with this use case — owner 2026-11-30);
* R-5 — only tickets whose refCode equals the order code and whose type is in the step's set; up to 5 pages;
* R-6 / R-7 / AD-13 — the rule rows are mutually exclusive (every golden case fires exactly one row) and each row is
  reached by a case (red when removed); the push time is Vietnam time, +07:00 bound before comparing (c_tz_trap);
* R-8 / R-9 — the hand-off payload of each conclusion against W1-02's declared inputs; not_an_error and
  assignment_not_found (1.3.0) turn the ticket into a Support Request (OQ-7); the stops do not hand off.

Offline: the shipped pack, the real ``derive_column`` op, the fake golden engine, no DB.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
FIXTURES = ROOT / "tools/mcp_mock/fixtures"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, UC = "wf_ams_inc_24_1", "INC-24.1"
DECISION = "outputs.s03a_detect.decisions.0.check_id"
HANDOFF = "s03e_handoff"
SERVERS = ("lc-rsa-order-read", "lc-rsa-ecom-assignment-read")

# §Design «Dòng W1 đề xuất»: ams_required_fields 1.5.0 ships them with this use case (owner 2026-11-30)
W1_ROWS = [
    {"use_case": UC, "field": "image", "label": "ảnh lỗi đính kèm (đơn hàng, màn Quản lý phân công)", "pattern": "",
     "source": "image_attachment", "ask": "thiếu ảnh lỗi đính kèm (đơn hàng, màn Quản lý phân công)",
     "ask_alt": "", "ask_alt_when": "", "image_row": "", "model_find": "", "max_values": "", "ask_over": "", "tier": ""},  # #3018: + max_values / ask_over  # #2922: ams_required_fields + ask_alt / ask_alt_when
    {"use_case": UC, "field": "order_code", "label": "mã đơn hàng ecom (23 chữ số)",
     "pattern": "(?<![0-9])[0-9]{23}(?![0-9])", "source": "text", "ask": "thiếu mã đơn hàng ecom (23 chữ số)",
     "ask_alt": "", "ask_alt_when": "", "image_row": "", "model_find": "", "max_values": "", "ask_over": "", "tier": ""},
]


def _json(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def compiled() -> dict:
    """The shipped W2 pack compiled for long_chau (``${table.ams_required_fields}`` bound from W1 by name)."""
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(_json(W2), "long_chau")


def test_w1_ships_the_image_and_the_23_digit_order_code_rows():
    table = next(t for t in _json(W1)["tables"] if t["name"] == "ams_required_fields")
    assert table["version"] == "1.31.0"  # #2977 resync: 1.28.0 after f81e50761 (#2025 INC-06.1 two images); #2922 ask_alt columns
    assert [r for r in table["rows"] if r["use_case"] == UC] == W1_ROWS


def _wf() -> dict:
    return next(w for w in _json(W2)["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _cases(name: str = WF) -> dict[str, dict]:
    rows = (GOLDEN / f"{name}.jsonl").read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def _derive(step: str, row: dict) -> dict:
    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_steps()[step]["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")[0]


def _fires(rules: list[dict], fact: dict) -> list[int]:
    """Indexes of the rule rows whose conditions all hold on ``fact`` (the op appends every match, AD-13)."""
    import pandas as pd

    from services.runtime.operations._conditions_vectorised import conditions_mask

    frame = pd.DataFrame([fact])
    return [i for i, r in enumerate(rules)
            if bool(conditions_mask(frame, r["conditions"], r.get("match") or "all").iloc[0])]


def _run(tmp: Path, workflows: dict | None = None, name: str = WF) -> tuple[int, dict, dict]:
    """``(scorer exit, scores, {case id: resolved inputs of s03a / s03e when they ran})`` on the fake engine."""
    from services.runtime.executor import _resolve_value
    from services.tests._golden_fake_engine import run_golden

    code, scores, engine = run_golden(GOLDEN / f"{name}.jsonl", tmp, workflows or compiled(), tenant="long_chau")
    out = {}
    for cid, (run_id, state) in zip(_cases(name), engine._state.items(), strict=True):
        steps = {s["id"]: s for s in state["compiled"].definition["steps"]}
        done = {s["step_id"] for s in engine.runs[run_id]["steps"] if s["status"] == "succeeded"}
        out[cid] = {sid: _resolve_value(steps[sid]["inputs"], state["vars"], fail_loud=True)
                    for sid in ("s03a_detect", HANDOFF) if sid in done}
    return code, scores, out


@pytest.fixture(scope="module")
def golden(tmp_path_factory):
    return _run(tmp_path_factory.mktemp("g241"))


# ── golden: green, the broken twin red, every case one conclusion ─────────────────────────────────────────


def test_golden_is_green_and_the_broken_twin_is_red(golden, tmp_path):
    code, scores, _ = golden
    assert code == 0, scores
    assert _run(tmp_path, name=f"{WF}_broken")[0] == 1


def test_the_golden_covers_every_verification_case():
    assert set(_cases()) == {
        "a_assigned_after_push", "b_assigned_before_push", "c_tz_trap", "d_not_pushed", "e_other_channel",
        "f_no_ticket", "g_many_tickets_no_match", "g2_many_tickets_match_before_push",
        "g3_many_tickets_match_after_push", "g4_many_tickets_push_time_1900", "h_refcode_filter", "i_rsa_403",
        "j_assignment_tool_error", "k_no_monitor", "l_push_time_missing", "m_reassigned_after_push",
        "n_typed_ticket_key_stops", "o_unassigned_ticket", "p_order_fields_missing", "q_push_date_only",
        "q2_push_time_1900",
        "r_missing_order_and_image", "s_outside_monitor_no_error", "t_confirmed_ticket_routes_conclusion",
        # 1.2.0: real aegis shape (push +00:00, isCOD «N», 0 ticket), UTC push + COD / dữ liệu aegis thật
        "u_real_aegis_shape_no_ticket", "v_push_utc_cod_unpaid_after_push"}
    for cid, c in _cases().items():  # one conclusion at most, never a second check_id (AD-13), never a write
        assert c["expect"]["decisions"]["outputs.s03a_detect.decisions.1"] == {"$present": False}, cid
        assert c["expect"]["decisions"]["writes"] == 0, cid
        assert c["expect"]["decisions"]["human_approvals"] == 0, cid


def test_each_case_fires_exactly_one_rule_row_and_every_row_is_needed(golden):
    """AD-13: the op appends EVERY matching row, so the rows are mutually exclusive; every row is reached by a case,
    so removing any row leaves that case without its conclusion (red when reverted)."""
    rules = _steps()["s03a_detect"]["params"]["rules"]
    hit: set[int] = set()
    for cid, got in golden[2].items():
        if "s03a_detect" not in got:
            continue
        fact, = got["s03a_detect"]["facts"]
        fired = _fires(rules, fact)
        assert len(fired) == 1, (cid, fired)
        assert rules[fired[0]]["id"] == _cases()[cid]["expect"]["decisions"][DECISION], cid
        hit |= set(fired)
    assert hit == set(range(len(rules)))


def test_out_of_scope_and_unreadable_orders_never_read_the_assignment_screen():
    calls = "calls.lc-rsa-ecom-assignment-read.getOrderTickets"
    for cid in ("d_not_pushed", "e_other_channel", "i_rsa_403", "k_no_monitor", "n_typed_ticket_key_stops",
                "p_order_fields_missing"):
        assert _cases()[cid]["expect"]["decisions"][calls] == 0, cid
    for cid in ("g_many_tickets_no_match", "g2_many_tickets_match_before_push", "g3_many_tickets_match_after_push",
                "g4_many_tickets_push_time_1900"):  # total 60 ⇒ pages 1…5, never a 6th (AD-7)
        assert _cases()[cid]["expect"]["decisions"][calls] == 5, cid


def test_the_push_time_is_vietnam_time_and_the_ticket_time_utc(tmp_path):
    """c_tz_trap: ticket 02:30Z = 09:30 VN is AFTER a 09:00 push (VN, no offset); without binding +07:00 the case
    goes red."""
    d = _cases()["c_tz_trap"]["expect"]["decisions"]
    assert d[DECISION] == "assigned_after_push"
    assert d["outputs.s01b_order_facts.rows_derived.0.push_at_iso"] == "2026-11-20T09:00:00+07:00"
    assert d["outputs.s02c_compare.rows_derived.0.assigned_text"] == "20/11/2026 09:30"
    workflows = compiled()
    step = next(s for s in workflows[f"{WF}.long_chau"].definition["steps"] if s["id"] == "s01b_order_facts")
    op, = step["config"]["skill_spec"]["operations"]  # the published column_derive spec
    deriv = next(x for x in op["params"]["derivations"] if x["as"] == "push_at_iso")
    assert "+ '+07:00'" in deriv["expr"]
    deriv["expr"] = deriv["expr"].replace("+ '+07:00'", "")
    code, scores, _ = _run(tmp_path, workflows)
    assert code == 1
    assert "c_tz_trap" in {c["id"] for c in scores["cases"] if not c["strict"]}


# ── hand-off: one W1-02 card per conclusion, both sides of the seam ──────────────────────────────────────


def test_every_conclusion_goes_through_one_w1_02_hand_off():
    steps = _steps()
    hand = [s for s in steps.values() if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert [s["id"] for s in hand] == [HANDOFF]
    assert not [s for s in steps.values() if s["type"] == "approval"]
    p = steps[HANDOFF]["params"]
    assert (p["target_workflow"], p["item_key"], p["single_card"]) == ("wf_ams_w1_02", "${issue_key}:conclusion", True)
    assert p["handoff_inputs"]["reply_to_testing"] == "${s03d_ticket_text.rows_derived.0.reply_to_testing}"
    assert {"reply_text", "reply_to_testing"} <= set(p["business_keys"])
    table = next(t for t in _json(W2)["tables"] if t["name"] == "ams_w2_conclusions")
    assert [(r["conclusion"], r["pl"], r["team"]) for r in table["rows"] if r["use_case"] == UC] == [
        ("assigned_after_push", "PL1.2", "rsa_ecom_be")]
    pic = next(t for t in _json(W1)["tables"] if t["name"] == "ams_team_pic")["rows"]
    assert {r["assignee"] for r in pic if (r["project"], r["team"]) == ("TADS", "rsa_ecom_be")} == {"TrungTM7"}


def test_the_real_hand_off_matches_w1_02(golden):
    from services.runtime.triggers.targets import check_declared_inputs

    w1_02 = next(w for w in _json(W1)["workflows"] if w["id"] == "wf_ams_w1_02")["definition"]
    sent = {cid: got[HANDOFF]["inputs"] for cid, got in golden[2].items() if HANDOFF in got}
    assert set(golden[2]) - set(sent) == {"j_assignment_tool_error", "k_no_monitor"}
    cases = _cases()
    for cid, hand in sent.items():
        check_declared_inputs(w1_02, hand)
        # 1.6.0: the Monitor AMS picked on W1-01's first card, never the ticket's Monitor field
        assert hand["monitor"] == cases[cid]["trigger"]["inputs"]["monitor"] == "90005", cid
        conclusion = cases[cid]["expect"]["decisions"][DECISION]
        testing = conclusion in ("not_an_error", "assignment_not_found")
        assert hand["reply_to_testing"] is hand["assignee_from_monitor"] is testing, cid
        assert hand["confirmed"] is (conclusion == "assigned_after_push"), cid
        if conclusion == "assigned_after_push":
            assert (hand["pl"], hand["assignee_team"], hand["issue_type_to"]) == ("PL1.2", "rsa_ecom_be", ""), cid
            assert [f["filename"].split("-run_")[0] for f in hand["evidence_files"]] == [
                "ecom-order", "ecom-assignment"], cid
            assert hand["reply_result"] == hand["reply_cause"] == "", cid
        elif testing:
            assert (hand["pl"], hand["assignee_team"], hand["assignee"]) == (None, None, None), cid
            assert hand["issue_type_to"] == "Support Request", cid
            if conclusion == "assignment_not_found":
                assert hand["reply_text"].startswith("Yêu cầu đã được hỗ trợ hoàn tất. Nhờ "), cid
                assert hand["reply_text"].endswith(" kiểm tra lại giúp em nhé."), cid
                assert (hand["reply_result"], hand["reply_cause"], hand["reply_action"]) == ("", "", ""), cid
                assert "không thấy phiếu phân công nào của đơn" in hand["ticket_note"], cid
                assert [f["filename"].split("-run_")[0] for f in hand["evidence_files"]] == [
                    "ecom-order", "ecom-assignment"], cid
            else:
                assert hand["reply_result"] and hand["reply_cause"] and hand["reply_action"], cid
                assert "ảnh màn Phân công" not in hand["reply_action"], cid
        elif conclusion == "order_not_found":
            assert (hand["pl"], hand["assignee"], hand["issue_type_to"]) == (None, "nv.mau24", ""), cid
        else:
            assert hand["reply_only"] is True and "bổ sung giúp em" in hand["reply_text"], cid
            assert not hand["evidence_files"] and not hand["assignee_team"], cid
    assert sent["o_unassigned_ticket"]["reply_cause"] == "Màn Phân công chưa ghi giờ phân công cho đơn này."


def test_the_assignment_image_shows_dashes_for_a_ticket_without_a_time():
    d = _cases()["o_unassigned_ticket"]["expect"]["decisions"]
    assert d["outputs.s02d_ticket_rows.rows_derived.0.assigned_text"] == "---"  # AD-5
    assert d["outputs.s02b_assignment_facts.rows_derived.0.unassigned_count"] == 1


def test_only_the_order_s_own_type_2_tickets_count():
    d = _cases()["h_refcode_filter"]["expect"]["decisions"]  # another order at 05:00Z, a request at 06:00Z
    assert d["outputs.s02b_assignment_facts.rows_derived.0.ticket_count"] == 1
    assert d["outputs.s02b_assignment_facts.rows_derived.0.assignee"] == "EMP-MOCK-20"
    assert d[DECISION] == "not_an_error"


# ── order facts: the sets are step data, the payment sentence ────────────────────────────────────────────


def test_the_sets_are_step_data_and_not_empty():
    row, = _steps()["s01b_order_facts"]["inputs"]["rows"]
    assert (row["s_status"], row["s_pushed_status"], row["c_channels"]) == (["4", "6"], ["1"], ["6", "1"])
    assert _steps()["s02b_assignment_facts"]["inputs"]["rows"][0]["ticket_types"] == ["2"]


def _s01b(**kw) -> dict:
    base, = _steps()["s01b_order_facts"]["inputs"]["rows"]
    row = {**{k: v for k, v in base.items() if not str(v).startswith("${")},
           "item_status": "succeeded", "item_code": None, "item_reason": None, "found_code": "9" * 23,
           "monitor_email": "m@mock.example", "order_code": "9" * 23, "status": 4, "status_name": "Completed",
           "channel": "6", "ecom_display": 1, "push_at": "2026-11-20T08:00:00", "created": "2026-11-20T07:00:00",
           "payment": None, "is_cod": None, "amount_cod": None, **kw}
    return _derive("s01b_order_facts", row)


@pytest.mark.parametrize(("payment", "is_cod", "amount", "phrase"), [
    ({"isPayment": True, "remainingAmount": 0}, False, 0, "đã thanh toán đủ"),
    ({"isPayment": False, "remainingAmount": 50000}, False, 0, "chưa thanh toán đủ, còn thiếu 50000đ"),
    ({"isPayment": False, "remainingAmount": 180000}, True, 180000, "thu tiền khi giao (COD) 180000đ, chưa thu"),
    (None, None, None, "AMS chưa kiểm được tình trạng thanh toán"),
    # 1.2.0 (TADS-68666): aegis returns isCOD as «Y» / «N» / aegis trả isCOD dạng chuỗi «Y» / «N»
    ({"isPayment": True}, "N", None, "đã thanh toán đủ"),
    ({"isPayment": False, "remainingAmount": 210000}, "Y", 210000, "thu tiền khi giao (COD) 210000đ, chưa thu"),
    ({"isPayment": True}, "true", None, "đã thanh toán đủ"),
    ({"isPayment": True}, "có", None, "AMS chưa kiểm được tình trạng thanh toán"),  # an unknown word is not a flag
])
def test_s_payment_phrases(payment, is_cod, amount, phrase):
    assert _s01b(payment=payment, is_cod=is_cod, amount_cod=amount)["pay_phrase"] == phrase


@pytest.mark.parametrize(("push", "created", "push_iso", "created_iso"), [
    # aegis on CI: push UTC «+00:00», created Vietnam time without offset / CI thật: đẩy đơn UTC, tạo đơn giờ VN
    ("2026-12-08T03:28:53.204+00:00", "2026-12-08T10:28:30.281", "2026-12-08T03:28:53.204+00:00",
     "2026-12-08T10:28:30.281+07:00"),
    ("2026-11-20T01:00:00Z", "2026-11-20T07:40:00", "2026-11-20T01:00:00Z", "2026-11-20T07:40:00+07:00"),
    ("2026-11-20T08:00:00", "2026-11-20T07:40:00", "2026-11-20T08:00:00+07:00", "2026-11-20T07:40:00+07:00"),
    ("2026-11-20", "2026-11-20T07:40:00", "", "2026-11-20T07:40:00+07:00"),  # a date only is not a moment
    # review F1: a sentinel the date parser rejects stays '' (push_time_missing), never crashes s01c
    ("0001-01-01T00:00:00", "2026-11-20T07:40:00", "", "2026-11-20T07:40:00+07:00"),
    ("9999-12-31T23:59:59+00:00", "2026-13-01T07:40:00", "", ""),
])
def test_the_order_times_keep_the_system_offset(push, created, push_iso, created_iso):
    """1.2.0 (TADS-68666): before, a value with an offset failed the regex ⇒ push_at_iso '' ⇒ push_time_missing on
    every real run. / Trước đây chuỗi có offset không khớp ⇒ mọi lượt thật dừng push_time_missing."""
    got = _s01b(push_at=push, created=created)
    assert (got["push_at_iso"], got["created_at_iso"]) == (push_iso, created_iso)


@pytest.mark.parametrize(("kw", "in_s", "in_c"), [
    ({"status": 4}, 1, 1), ({"status": 6, "channel": "1"}, 1, 1), ({"status": 1, "ecom_display": 1}, 1, 1),
    ({"status": 1, "ecom_display": 0}, 0, 1), ({"status": 2}, 0, 1), ({"channel": "5"}, 1, 0),
])
def test_s_and_c(kw, in_s, in_c):
    got = _s01b(**kw)
    assert (got["in_s"], got["in_c"], got["in_scope"]) == (in_s, in_c, in_s * in_c)


# ── W1 gate ⇔ s00b (R-3), read-only as the Monitor (R-1 / R-12), fixture keys = select ─────────────────────


@pytest.mark.parametrize(("desc", "code"), [
    ("||*Mã đơn hàng*|99001000000000000002411|", "99001000000000000002411"),
    ("Đơn 99001000000000000002411 đã đẩy về nhà thuốc", "99001000000000000002411"),
    ("Mã đơn 8662400 (SO ngắn)", ""),            # an ecom order is 23 digits, never a short SO
    ("Mã đơn 990010000000000000024110", ""),     # 24 digits is not an order code
    ("Chưa ghi mã đơn", ""),
])
def test_the_w1_gate_and_s00b_agree_on_the_order_code(desc, code):
    from services.tests._ams_required_check import required_check

    gate, = required_check([{"use_case": UC, "required": W1_ROWS, "summary": "", "description": desc,
                             "comments": [], "attachments": [{"filename": "a.png", "mime_type": "image/png"}],
                             "provided": {}, "agent_comment_times": []}])
    assert (not any("mã đơn" in m for m in gate["missing_list"])) is bool(code), gate["missing_list"]
    row = {"key": gate["key"], "req_rules": gate["rules"], "text": gate["text"], "monitor_email": "m@mock.example",
           "ticket_error": None, "typed": None, "issue_key": "TADS-9640",
           "missing_list": gate["missing_list"]}
    assert _derive("s00b_ticket_facts", row)["code"] == code


def test_read_only_as_the_monitor():
    steps = _steps()
    aegis = {sid: s for sid, s in steps.items() if s["skill_ref"]["skill_id"].startswith("mcp_lc_")}
    assert set(aegis) == {"s01a_get_order_history", "s02a_get_order_tickets", "s02a_more_tickets"}
    for sid, s in aegis.items():
        assert s["for_each"]["actor_from"] in ("${lookup.monitor_email}", "${t.monitor_email}"), sid
    assert not [s for s in steps.values() if "approval" in s["skill_ref"]["skill_id"]]
    for server in SERVERS:
        assert {t["effects"] for t in _json(FIXTURES / f"{server}.json")["tools"]} == {"read"}, server


def test_the_monitor_is_picked_once_on_w1_01_and_its_email_is_the_aegis_actor(golden):
    """1.6.0 (owner 17/12): AMS picks the Monitor on W1-01's first card (``monitor_ams_required``) and approves once;
    the run reads that Monitor's Jira email (block ams_monitor_chosen) — never the ticket's Monitor field, no second
    picker card, no Open-status gate."""
    wf = _wf()
    assert wf["version"] == "1.6.1"
    monitor, = [i for i in wf["definition"]["inputs"] if i["name"] == "monitor"]
    assert monitor["required"] is True and not monitor.get("handoff_only") and not monitor.get("advanced")
    assert monitor["x-agentos-options-from"] == {"label": "label", "table": "ams_monitors", "value": "username"}
    steps = _steps()
    assert steps["ib_monitor_email"]["params"] == {"username": "${monitor}"}
    assert "ib_monitor_email" in steps["s00b_ticket_facts"]["depends_on"]
    row, = steps["s00b_ticket_facts"]["inputs"]["rows"]
    assert row["monitor_email"] == "${ib_monitor_email.email?}"
    assert not {"monitor_name", "status", "ams_monitors", "open_statuses"} & set(row)
    assert "ams_open_statuses" not in json.dumps(wf, ensure_ascii=False)
    assert not [s for s in steps.values() if s["type"] == "approval" or s["skill_ref"]["skill_id"] == "human_input"]
    assert steps[HANDOFF]["params"]["handoff_inputs"]["monitor"] == "${monitor}"
    assert golden[2]["a_assigned_after_push"][HANDOFF]["inputs"]["monitor"] == "90005"
    k = _cases()["k_no_monitor"]["expect"]["decisions"]
    assert k["outputs.s00b_ticket_facts.rows_derived.0.has_monitor"] == 0
    assert k["calls.lc-rsa-order-read.getOrderHistory"] == 0


def test_every_key_the_workflow_reads_is_in_the_select_and_every_fixture_answer_fits_it():
    text = json.dumps(_wf()["definition"], ensure_ascii=False)
    for server, step in zip(SERVERS, ("s01a_get_order_history", "s02a_get_order_tickets"), strict=True):
        tool, = _json(FIXTURES / f"{server}.json")["tools"]
        props = set(tool["output_schema"]["properties"])
        read = set(re.findall(r"\$\{" + step + r"\.items\.0\.(\w+)", text))
        assert read and read <= props, (server, read - props)
        for key, answer in tool["fixture_overrides"].items():
            assert "$tool_error" in answer or set(answer) <= props, (server, key)
    tickets, = _json(FIXTURES / "lc-rsa-ecom-assignment-read.json")["tools"]
    item = set(tickets["output_schema"]["properties"]["tickets"]["items"]["properties"])
    assert {"refCode", "type", "status", "employeeCode", "assignedByCode", "assignedAt", "processedAt",
            "finishedAt"} <= item
