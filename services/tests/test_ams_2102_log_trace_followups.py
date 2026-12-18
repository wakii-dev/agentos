"""#2102 — SR-23.1 log trace follow-ups of the Kiro cross-review of !509 (review-509 H-2..H-14).

Offline: the pack's own params on the real ops, and the golden on the fake engine (real
interpreter, real mock contracts). Each test is red when its fix is reverted:
  * H-2  OMS read but the log has no main action ⇒ the evidence image, its header and the
         Jira comment tail are still built from the order (sheet bước 3: ảnh thông tin bước 2);
  * H-3  OQ-2083a (owner 15/11): the order is read in every scope that has a valid anchor and an
         enabled chain — search, use_saved, log_expired, no_source, no_log_coverage — not only
         search; a stop on bad input / unknown env / disabled chain still reads nothing;
  * H-4  order status, creation time and commit time come from the same snapshot call (commitTime
         is NOT the completion time — spec ams-sr-02-1-aegis Gap (b));
  * H-5  the chat examples do not overlap SR-02.1: every positive names the log, the SR-02.1
         who/when phrasings without it are negatives;
  * H-8  a soft-read (on_tool_error degrade) library definition is referenced only by log-trace;
  * H-9  hub reason → sentence lives in ONE table; the SSO sentence says how to sign in again;
  * H-10 data_classes name the sales data the stored snapshot holds;
  * H-11 an employee at a step the table has no label for is listed, never dropped;
  * H-12 the image draws at most max_image_rows rows (remainder line included) and names no
         internal server key;
  * H-14 a spilled main-actions table in the s07d cell gives the same header as an inline one.
"""
from __future__ import annotations

import asyncio
import json

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.tests.test_ams_log_trace_oms_steps import (  # noqa: F401 - shared module fixture
    _head, _live, _long_main, _oms_row, _records, runs,
)
from services.tests.test_ams_log_trace_pack import (
    CTX, PACKS, WF, _bound_steps, _pack, _run, _tables,
)

READ_BACK = "00000TEST00000003"  # OMS answers the order (steps 1, 2 and an unlabelled 9); no log hits


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)


def _step(run: dict, step_id: str) -> str:
    return {s["step_id"]: s["status"] for s in run["steps"]}[step_id]


def _case_runs(runs: dict, case_scope: str) -> list[dict]:  # noqa: F811
    return [r for r in runs["*"]
            if _records(r["outputs"]["s01b_scope"]["decisions"])[0]["check_id"] == case_scope]


# ── H-3: which scopes read the order (one list, s01o) ───────────────────────────────────


def _lookup(anchor: str, stop: str, chain: str = "fptshop") -> tuple[list, str]:
    params = _bound_steps()["s01o_oms_lookup"]["params"]
    frame = pd.DataFrame([{"anchor": anchor, "chain": chain, "stop": stop,
                           "steps": _tables()["order_employee_steps"],
                           "reasons": _tables()["order_read_reasons"]}])
    got = _run(derive_column.execute(params, frame, CTX)).iloc[0]
    return got["lookup"], got["skip_reason"]


def test_the_order_is_read_whenever_the_anchor_and_chain_are_valid():
    """The read decides from the gate alone (``stop`` empty): every verdict of the scope that
    follows — search, use_saved, log_expired, no_source, no_log_coverage, even a window the
    order's own hour makes invalid — has the order read first, its hour feeds that verdict."""
    assert _lookup("ORD1", "") == (["ORD1"], "")


@pytest.mark.parametrize("stop", ["missing_anchor", "env_unknown", "chain_off"])
def test_a_stop_on_bad_input_or_config_reads_no_order_and_says_why(stop):
    assert _lookup("ORD1", stop) == ([], f"lượt dừng trước khi đọc dữ liệu ({stop})")


def test_a_log_expired_run_reads_the_order_and_only_the_order(runs):  # noqa: F811
    (run,) = [r for r in _case_runs(runs, "log_expired")]
    assert run["status"] == "succeeded"
    assert run["outputs"]["s01p_order_snapshot"]["count"] == 1
    oms = _records(run["outputs"]["s01t_oms_table"]["rows_templated"])
    assert (oms[0]["employee_code"], oms[1]["employee_code"]) == ("NV000123", "NV000124")
    head = _records(run["outputs"]["s07d_evidence_head"]["rows_derived"])[0]
    assert "Bước 1 – Nhân viên tạo đơn hàng: NV000123" in head["comment_tail"]
    assert _step(run, "s07e_evidence") == "succeeded"  # the image of the order, log expired


def test_a_saved_journal_run_reads_the_order_too(runs):  # noqa: F811
    assert all(r["outputs"]["s01p_order_snapshot"]["count"] == 1
               for r in _case_runs(runs, "use_saved"))


# ── H-2: the image / attachment / comment tail without a main action ────────────────────


def test_an_order_read_with_an_empty_log_still_gets_its_image_and_tail(runs):  # noqa: F811
    run = runs[READ_BACK]
    assert _records(run["outputs"]["s06_conclusion"]["decisions"])[0]["check_id"] == (
        "no_action_in_log")
    assert _step(run, "s07c_main_actions") == "skipped"
    assert _step(run, "s07e_evidence") == "succeeded"
    head = _records(run["outputs"]["s07d_evidence_head"]["rows_derived"])[0]
    assert "NV000123" in head["comment_tail"] and "NV000124" in head["comment_tail"]
    rows = head["image_rows"]
    assert len(rows) == 1 and rows[0]["action"].startswith(
        "Log Center không có thao tác chính của mốc tra")


def test_an_unread_order_and_an_empty_log_build_no_image_but_say_why(runs):  # noqa: F811
    """Nothing to draw: no main action and no order data ⇒ no image, the tail still says why."""
    run = next(r for r in runs["*"] if _records(r["outputs"]["s01b_scope"]["decisions"])[0][
        "check_id"] == "missing_anchor")
    assert _step(run, "s07e_evidence") == "skipped"
    head = _records(run["outputs"]["s07d_evidence_head"]["rows_derived"])[0]
    assert "chưa đọc OMS: lượt dừng trước khi đọc dữ liệu (missing_anchor)" in head["comment_tail"]


def test_live_mode_attaches_the_order_image_when_the_log_is_empty(tmp_path, monkeypatch):
    sent, _engine = _live(tmp_path, monkeypatch, order=READ_BACK)
    assert [t for t, _ in sent] == ["jira_add_attachment", "jira_add_comment"]
    body = sent[1][1]["comment_body"]
    assert "Bước 2 – Nhân viên xác nhận thu tiền: NV000124" in body
    assert "(đã đính kèm trên ticket)" in body


def test_the_image_steps_share_one_guard():
    """ONE source for "is there an image": s07d's ``has_image`` (a main action row or an order
    that was read); the image and its attachment both read it."""
    steps = {s["id"]: s for s in _wf()["definition"]["steps"]}
    image = "s07d_evidence_head.rows_derived.0.has_image == 1"
    assert steps["s07e_evidence"]["guard"] == image
    assert steps["s08c_jira_add_attachment"]["guard"].endswith(" and " + image)
    assert "guard" not in steps["s07d_evidence_head"]  # the tail exists in every run
    assert _head(_long_main(1), [])["has_image"] == 1  # a main action
    assert _head([], [_oms_row(1, "NV9", 1)])["has_image"] == 1  # no action, order read
    assert _head([], [_oms_row(1, read_ok=0)])["has_image"] == 0  # nothing to draw
    assert _head([], [_oms_row(1, read_ok=0)])["attach_names"] == []


# ── H-4: order status / creation / commit times from the same call ──────────────────────


def test_the_order_header_comes_from_the_snapshot_and_never_calls_commit_completion(runs):  # noqa: F811
    run = runs["00000TEST00000001"]
    head = _records(run["outputs"]["s07d_evidence_head"]["rows_derived"])[0]
    # #2123 (D-9): the header is the rows of the order table (one source, s01q.order_rows); no
    # orderStatus enum decides «hoàn tất» — the OMS has no completion time, the time of the step
    # the table names (finish_substitute) stands in and says so
    assert head["order_head"] == (
        "Trạng thái đơn: Completed · Giờ tạo: 03/11/2026 09:15:04 · "
        "Giờ xác nhận thu tiền (Bước 2): 03/11/2026 09:19:02 · "
        "Giờ hoàn tất (thay thế: giờ xác nhận thu tiền — OMS không lưu giờ hoàn tất): "
        "03/11/2026 09:19:02 · Giờ chốt đơn (không phải giờ hoàn tất): 03/11/2026 09:15:04 · "
        "Người tạo: NV000123 · Người sửa cuối: chưa có")
    assert "Đơn (đọc lúc chạy): " + head["order_head"] in head["comment_tail"]
    info = {i["from"]: i["label"] for i in _bound_steps()["s07e_evidence"]["params"]["info"]}
    assert info["order_head"] == "Đơn (đọc lúc chạy)"


def test_an_unread_order_header_names_the_reason():
    head = _head(_long_main(1), [_oms_row(1, read_ok=0, note="chưa đọc được OMS (lý do X)")])
    assert head["order_head"] == "chưa đọc được OMS (lý do X)"


# ── H-9: one code → sentence table ──────────────────────────────────────────────────────


def test_every_hub_reason_has_one_sentence_in_one_table():
    from services.runtime.tools.mcp_client_hub import CALL_REASONS

    rows = _tables()["order_read_reasons"]
    for chain in {r["chain"] for r in _tables()["order_employee_steps"]}:
        mine = [r for r in rows if r["chain"] == chain]
        assert sorted(r["code"] for r in mine) == sorted(CALL_REASONS), chain
    relogin = {r["code"]: r["sentence"] for r in rows if r["chain"] == "fptshop"}
    for code in ("sso_required", "sso_relogin"):
        assert "đăng xuất rồi đăng nhập lại" in relogin[code] and "«FPTShop»" in relogin[code]
    s01q = json.dumps(_bound_steps()["s01q_oms_facts"]["params"], ensure_ascii=False)
    assert "đăng nhập" not in s01q and "không nhận tài khoản" not in s01q  # no second copy


def _facts(tool_error=None, error=None, found=None) -> pd.Series:
    params = _bound_steps()["s01q_oms_facts"]["params"]
    frame = pd.DataFrame([{"anchor": "X1", "lookup": ["X1"], "skip_reason": "", "found": found,
                           "employees": None, "error": error, "tool_error": tool_error,
                           "reasons": [r for r in _tables()["order_read_reasons"]
                                       if r["chain"] == "fptshop"],
                           "steps": _tables()["order_employee_steps"]}])
    return _run(derive_column.execute(params, frame, CTX)).iloc[0]


@pytest.mark.parametrize("code", ["sso_required", "sso_relogin", "auth", "timeout", "http"])
def test_the_public_and_run_notes_are_the_same_sentence_for_a_degraded_read(code):
    facts = _facts(tool_error=code)
    sentence = next(r["sentence"] for r in _tables()["order_read_reasons"]
                    if (r["chain"], r["code"]) == ("fptshop", code))
    assert facts["oms_note_public"] == f"chưa đọc được OMS ({sentence})"
    assert facts["oms_note"] == facts["oms_note_public"]


def test_a_raw_error_only_adds_its_text_to_the_run_note():
    facts = _facts(error="McpTargetNotAllowed: host 10.0.0.1 refused")
    assert facts["oms_note_public"] == (
        "chưa đọc được OMS (công cụ đọc đơn báo lỗi — chi tiết ở lượt chạy)")
    assert facts["oms_note"] == facts["oms_note_public"] + " · host 10.0.0.1 refused"


# ── H-10 / H-11 / H-12 ──────────────────────────────────────────────────────────────────


def test_the_data_classes_name_what_the_stored_snapshot_holds():
    """s01p keeps the whole snapshot (lines, prices, promotions) in the step result: the same
    classes SR-02.1 declares for the same call (W2 wf_ams_sr_02_1)."""
    assert {"order", "payment", "sales_data", "employee_identifier"} <= set(_wf()["data_classes"])


def test_an_employee_at_an_unlabelled_step_is_listed_never_dropped(runs):  # noqa: F811
    oms = _records(runs[READ_BACK]["outputs"]["s01t_oms_table"]["rows_templated"])
    other = [r for r in oms if r["employee_code"] == "NV000125"]
    assert other and other[0]["step_label"] == "Bước 9 – chưa có nhãn trong bảng bước của chuỗi"
    assert "không đoán nghĩa" in other[0]["note"]
    head = _records(runs[READ_BACK]["outputs"]["s07d_evidence_head"]["rows_derived"])[0]
    assert "Bước 9 – chưa có nhãn trong bảng bước của chuỗi: NV000125" in head["oms_people"]


def test_the_image_draws_at_most_the_limit_remainder_line_included():
    cap = _tables()["log_trace_limits"][0]["max_image_rows"]
    rows = _head(_long_main(cap + 60), [_oms_row(1, "NV9", 1)])["image_rows"]
    assert len(rows) == cap
    assert rows[-1]["action"] == "… và 61 thao tác chính khác, xem lượt chạy run_x"
    assert len(_head(_long_main(cap), [])["image_rows"]) == cap  # exactly the cap: no remainder


def test_the_image_source_line_names_services_not_internal_servers():
    head = _head(_long_main(1), [_oms_row(1, "NV9", 1)])
    servers = {m["server_key"] for m in _pack()["mcp_servers"]}
    assert not any(s in head["source"] for s in servers), head["source"]
    assert "rsa_order" in head["source"] and "dữ liệu đơn OMS" in head["source"]


# ── H-5: the chat examples do not overlap SR-02.1 ───────────────────────────────────────

#: the words that make a request a LOG question (the boundary with SR-02.1's OMS snapshot)
LOG_CUES = ("log", "truy vết", "lịch sử thao tác")


def _other_intents() -> dict[str, dict]:
    out = {}
    for path in sorted(PACKS.glob("*.json")):
        for wf in json.loads(path.read_text("utf-8")).get("workflows") or []:
            if wf.get("id") != WF and wf.get("intent"):
                out[wf["id"]] = wf["intent"]
    return out


def test_the_chat_examples_do_not_overlap_sr_02_1():
    from services.runtime.capabilities.cards import MAX_NOT_THIS

    mine = _wf()["intent"]
    norm = str.casefold
    for wf_id, theirs in _other_intents().items():
        assert not {norm(t) for t in mine["examples"]} & {norm(t) for t in theirs["examples"]}, wf_id
    # #2126: SR-23.1 (the TICKET side of «check log thao tác») has examples of its own; the pure log questions stay here
    sr231 = _other_intents()["wf_ams_sr_23_1"]
    assert sr231["examples"] and all("ticket" in norm(t) for t in sr231["examples"])
    assert not {norm(t) for t in sr231["examples"]} & {norm(t) for t in mine["negative_examples"]}
    from services.runtime.capabilities.cards import MAX_NOT_THIS as _N

    assert set(sr231["negative_examples"][:_N]) <= set(mine["examples"])  # its card points a log-only question back here
    assert all(any(c in norm(t) for c in LOG_CUES) for t in mine["examples"]), mine["examples"]
    sr021 = _other_intents()["wf_ams_sr_02_1"]["examples"]
    plain = [t for t in sr021 if not any(c in norm(t) for c in LOG_CUES)]
    snapshot_qs = [t for t in plain if any(w in norm(t) for w in ("ai tạo", "hoàn tất"))]
    assert snapshot_qs and set(snapshot_qs) <= set(mine["negative_examples"])
    # the card shows only the first MAX_NOT_THIS negatives: the SR-02.1 boundary comes first
    assert set(mine["negative_examples"][:MAX_NOT_THIS]) <= set(sr021)


# ── H-8: a soft read is log-trace's only ────────────────────────────────────────────────


def _soft_definitions() -> set[tuple[str, str]]:
    soft = set()
    for path in PACKS.rglob("*.json"):
        for skill in json.loads(path.read_text("utf-8")).get("skills") or []:
            ops = (skill.get("spec") or {}).get("operations") or []
            if any((op.get("params") or {}).get("on_tool_error") for op in ops):
                soft.add((skill["skill_id"], skill["version"]))
    return soft


def _refs(node, found: list[tuple[str, str | None, str]], where: str) -> None:
    if isinstance(node, dict):
        ref = node.get("skill_ref")
        if isinstance(ref, dict) and ref.get("skill_id"):
            found.append((ref["skill_id"], ref.get("version"), where))
        for value in node.values():
            _refs(value, found, where)
    elif isinstance(node, list):
        for value in node:
            _refs(value, found, where)


def test_only_log_trace_references_a_soft_read_definition():
    """The platform does not force a pack to read ``tool_error`` (D-3 of !504): a workflow on a
    soft read that does not say why it read nothing is silent-wrong. Every published, draft and
    fragment pack is scanned; a soft read outside log-trace — or a reference to a soft-read
    skill without a pinned version — is red until it is reviewed here."""
    soft = _soft_definitions()
    assert ("mcp_ict_order_read_get_order_check_snapshot", "1.1.0") in soft
    soft_ids = {sid for sid, _ in soft}
    found: list[tuple[str, str | None, str]] = []
    for path in PACKS.rglob("*.json"):
        doc = json.loads(path.read_text("utf-8"))
        for wf in doc.get("workflows") or []:
            if not isinstance(wf, dict):
                continue
            _refs(wf, found, f"{path.relative_to(PACKS)}:{wf.get('id')}")
        if "definition" in doc or "steps" in doc:  # authoring fragments
            _refs(doc, found, str(path.relative_to(PACKS)))
    users = {where for sid, ver, where in found if (sid, ver) in soft}
    # reviewed (MR !514, review-514-delta F-2; SR-23.1 #2126; SR-22.2 #2090): the five workflows that read a Jira ticket read
    # ``tool_error`` into ``ticket_unread`` and say so (s00b), the run never fails on a ticket read
    reviewed = {f"ams-w2-order-payment-investigation.json:{w}"
                for w in ("wf_ams_sr_22_1", "wf_ams_sr_22_2", "wf_ams_sr_22_3", "wf_ams_sr_23_1", "wf_ams_sr_23_2",
                          "wf_ams_sr_23_3")}  # + SR-22.1 (#2132)
    reviewed |= {"drafts/ams-w2-order-payment-investigation.json:wf_ams_sr_22_3"}  # SR-22.3 draft step s00a
    # #2458 (review): each reads the soft read's ``tool_error`` and says so instead of going on
    # with empty data. INC-14.1: s00a → s00b ticket_unread → s01b_order_facts guard + reason;
    # SR-24.1: s00a → s00b ticket_unread → s02b_check guard + reason; INC-12.1 (W3): s00a →
    # s00b ticket_read / ticket_error_text → s04e_facts state + asks, s04c → s04d_log_rows notes
    # «chưa đọc được log …» → s04e log_note; the ams_ticket_fields block's ib_get_issue only
    # skips its W1-02 card (no hand-off) while the host's s00a reads the SAME ticket with the
    # same skill and reports it; INC-02.1 (W4): s00a → s00b_media_check ticket_error_text →
    # s08e_handoff reason, s04b → s07c_facts fails / error_lines → s08d_ticket_note; INC-02.2:
    # s00a → s03f_handoff reason, s01b → s01c_fe_target variant_error + s02e_spec_compare
    # error_lines → s03d_ticket_note; INC-02.3: s01b → s02b_facts lookup_blocked →
    # s03a_detect guard + reason. Drafts: the generator skeleton of the same workflows.
    reviewed |= {f"ams-w2-order-payment-investigation.json:{w}"
                 for w in ("wf_ams_inc_14_1", "wf_ams_sr_24_1")}
    reviewed |= {"ams-w3-finance-reconciliation.json:wf_ams_inc_12_1",
                 "authoring/blocks/ams_ticket_fields.json"}
    # #2465 SR-04.2: s00a → s00b ticket_unread → s01c state missing_info → W1-04 says why
    reviewed |= {"ams-w5-customer-vaccination-data.json:wf_ams_sr_04_2"}
    reviewed |= {f"ams-w4-channel-integration-check.json:{w}"
                 for w in ("wf_ams_inc_02_1", "wf_ams_inc_02_2", "wf_ams_inc_02_3")}
    reviewed |= {"drafts/ams-w2-order-payment-investigation.json:wf_ams_inc_14_1",
                 "drafts/ams-w3-finance-reconciliation.json:wf_ams_inc_12_1"}
    reviewed |= {f"drafts/ams-w4-channel-integration-check.json:{w}"
                 for w in ("wf_ams_inc_02_1", "wf_ams_inc_02_2", "wf_ams_inc_02_3")}
    reviewed |= {"ams-w2-order-payment-investigation.json:" + w for w in ("wf_ams_inc_24_1", "wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac", "wf_ams_sr_02_3_vac")}
    reviewed |= {"ams-w3-finance-reconciliation.json:wf_ams_inc_12_2", "ams-w5-customer-vaccination-data.json:wf_ams_sr_01_1", "ams-w5-customer-vaccination-data.json:wf_ams_sr_01_2", "ams-w5-customer-vaccination-data.json:wf_ams_sr_18_1", "ams-w6-access-config-admin.json:wf_ams_sr_05_1", "ams-w6-access-config-admin.json:wf_ams_sr_17_1"}
    reviewed |= {f"ams-w7-data-export.json:{w}" for w in ("wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1")}
    reviewed |= {"authoring/blocks/ams_data_export.json", "drafts/ams-w3-finance-reconciliation.json:wf_ams_inc_12_2", "drafts/ams-w6-access-config-admin.json:wf_ams_sr_05_1", "drafts/ams-w6-access-config-admin.json:wf_ams_sr_17_1"}
    # later ports: s00a → s00b_ticket_facts reads ``tool_error`` (SR-03.1, SR-20.1, INC-18.1,
    # SR-14.1, SR-09.1); INC-09.1: s05a → s05b_package_rows r_failed / r_err; data-export mail
    # result: r01_ticket → r04_decide. Drafts: the generator skeleton of the same workflows.
    reviewed |= {f"ams-w2-order-payment-investigation.json:{w}" for w in ("wf_ams_sr_03_1", "wf_ams_sr_20_1")}
    reviewed |= {f"{d}ams-w4-channel-integration-check.json:{w}"
                 for d in ("", "drafts/") for w in ("wf_ams_inc_09_1", "wf_ams_inc_18_1")}
    reviewed |= {"ams-w5-customer-vaccination-data.json:wf_ams_sr_14_1", "ams-w6-access-config-admin.json:wf_ams_sr_09_1",
                 "ams-w7-data-export.json:wf_ams_sr_data_export_mail_result"}
    # #2954: SR-09.1 reads its ticket in the shared block ams_confirm_evidence (ib_ticket, as SR-06.1's block); the host's
    # s00b_ticket_facts reads ib_ticket.tool_error into ticket_unread and the run stops with that reason
    reviewed |= {"authoring/blocks/ams_confirm_evidence.json"}
    assert users == {f"ams-log-trace.json:{WF}"} | reviewed, users
    assert not [w for sid, ver, w in found if sid in soft_ids and not ver]


# ── H-14: a spilled main-actions table in the s07d cell ─────────────────────────────────


def test_s07d_reads_a_spilled_main_actions_table_like_an_inline_one(fake_s3):  # noqa: F811
    from services.runtime.perf import table_transport as tt
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs
    from services.runtime.workflow_resolve import _resolve
    from services.tests._golden_fake_engine import compile_workflows

    step = next(s for s in next(iter(compile_workflows(_pack(), "fptshop").values()))
                .definition["steps"] if s["id"] == "s07d_evidence_head")
    main = pd.DataFrame(_long_main(400))
    spilled = jsonsafe_outputs({"rows": main}, run_id="run-1", step_id="s07c")["rows"]
    assert tt.is_table_ref(spilled), "the table must really spill for this test"

    def head(rows) -> dict:
        board = {"ticket_key": "FADS-9001", "order_code": "X1", "run_id": "run_x",
                 "s07c_main_actions": {"rows_templated": rows},
                 "s06_conclusion": {"decisions": [{"reason": "r"}]},
                 "s01s_oms_steps": {"rows_derived": [_oms_row(1, "NV9", 1)]},
                 "s01a_scope": {"rows_derived": [{"chain_rows": [], "log_chain": "fptshop"}]},
                 "s01b_scope": {"decisions": [{}]}, "table": _tables()}
        data = _resolve(step["inputs"], board, fail_loud=False)
        result = asyncio.run(Interpreter().run_skill_spec(
            step["config"]["skill_spec"], data, extra={"run_id": "r", "step_id": step["id"]}))
        out = jsonsafe_outputs(dict(result.outputs))["rows_derived"]
        return (out["records"] if tt.is_frame_envelope(out) else out)[0]

    inline = jsonsafe_outputs({"rows": main})["rows"]
    got = head(spilled)
    assert got == head(inline)
    assert got["image_rows"][0]["employee"] == "mã NV trên đơn NV000000"  # the rows, not the handle


from services.tests.test_perf_table_transport import fake_s3  # noqa: E402,F401,I001 - shared fixture
