"""Pack ``ams-log-trace`` 2.4.0 — SR-23.1 «Check log thao tác của user trên đơn hàng» (#2083,
spec ams-log-trace-worker). Offline (fake engine + the pack's own params on the real ops).

Reproduced on CI (run_0c7fe464513940ec, 2.1.0, order 312811048811794648221253): the four main
actions came from rsa_ecom / payment_gateway, whose logs carry no employee code, so every row read
«chưa có mã NV» although OMS records who did each order step. Pinned here (red when reverted):
  * the step labels live in ONE table (order_employee_steps = enum StepEmployeeInfor); the
    action → step map stays the catalog's process_step and every step it names has a label;
  * a main action whose catalog step is on the OMS order takes that employee, and «Nguồn mã NV»
    says so (log / OMS bước N / chưa có + reason) — never blank; a log code always wins; an OMS
    time far from the log line is said, because OMS keeps only the last occurrence of a step;
  * the OMS read fails (password login on CI, run_4143b3d7709e4302) or returns no order ⇒ the
    run succeeds and every row names the reason; a chain without a step table, a run that stops before the journal and a
    payment-code-only run never call OMS and say why;
  * an evidence PNG of the main actions is built in the run; in live mode it is attached to the
    ticket AFTER the approval and BEFORE the comment, which names the file; a failed attachment
    is a system fault (#2352): the comment is held, kept as a held write with its full text.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests.test_ams_log_trace_completeness import _distinct_main
from services.tests.test_ams_log_trace_pack import (
    CTX, SOURCE_REF, TENANT, WF, _bound_steps, _pack, _run, _tables,
)
from services.tests.test_ams_log_trace_support_view import _row

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{WF}.jsonl"
#: ict-osr OSRAPIUtilities.cs:263 enum StepEmployeeInfor ([Description] of each value)
ENUM = {1: "Nhân viên tạo đơn hàng", 2: "Nhân viên xác nhận thu tiền", 3: "Nhân viên đảm trách",
        4: "Nhân viên hủy đơn hàng", 5: "Thanh toán online thành công", 6: "Nhân viên soạn hàng",
        7: "Người hưởng doanh thu", 8: "Nhân viên xem chi tiết đơn hàng"}
ONLINE_ORDER = "00000TEST00000009"  # rsa-ecom log without employee code (the CI run's shape)
OMS_DOWN = "00000TEST00000021"      # OMS answers the CI password-login refusal
NO_ORDER = "00000TEST00000002"      # OMS answers {} (no order with this code)
REFUSAL = "chỉ nhận yêu cầu từ tài khoản công ty"


def _oms_row(step: int, code: str = "", sec: int = 0, read_ok: int = 1,
             note: str = "đã đọc đơn X trên OMS") -> dict:
    return {"step": step, "step_label": f"Bước {step} – {ENUM[step]}", "description": f"nghĩa {step}",
            "employee_code": code, "created_vn": "03/11/2026 09:00:00" if code else "",
            "created_sec": sec, "read_ok": read_ok, "oms_note": f"raw: {note}",
            "oms_note_public": note}  # s07a reads only the public reason (it reaches the PNG)


def _main(rows: list[dict], oms: list[dict] | None) -> list[dict]:
    limit = _tables()["log_trace_limits"][0]
    frame = pd.DataFrame([{"actions": rows, "limits": [limit], "started_at": None,
                           "oms_steps": oms}])
    params = _bound_steps()["s07a_derive"]["params"]
    return _run(derive_column.execute(params, frame, CTX)).iloc[0]["main_table"]


def _actions() -> list[dict]:
    """log code · ecom create-order step 1 without code · gateway deposit (no step) · finish (2)."""
    return [_row(1),
            _row(2, listed_action="Đặt đơn online", employee_code="", log_source="rsa_ecom",
                 process_step=1.0, screen_vi="RSA Ecom › Giỏ hàng › Đặt hàng", ts_sec=1120),
            _row(3, listed_action="Nạp tiền", employee_code="", log_source="payment_gateway",
                 process_step=None, screen_vi=""),
            _row(4, listed_action="Hoàn tất", employee_code="", process_step=2, ts_sec=99999)]


# ── data: one place per fact ─────────────────────────────────────────────────────────────


def test_step_labels_are_the_enum_in_one_table_and_cover_every_catalog_step():
    table = next(t for t in _pack()["tables"] if t["name"] == "order_employee_steps")
    assert table["version"] == "1.1.0"  # #2123: + finish_substitute (the step standing in for «hoàn tất»)
    rows = table["rows"]
    assert {(r["chain"], r["step"]): r["step_label"] for r in rows} == {
        ("fptshop", n): label for n, label in ENUM.items()}
    assert all(r["description_vi"] and SOURCE_REF.match(r["source_ref"]) for r in rows)
    named = {r["process_step"] for r in _tables()["log_action_catalog"] if r["process_step"]}
    assert named and named <= {r["step"] for r in rows}
    # the catalog legend points at the table, it does not repeat the labels (one source)
    legend = next(t for t in _pack()["tables"] if t["name"] == "log_action_catalog")["description"]
    assert "order_employee_steps" in legend and "5 cọc" not in legend


# ── s07a: employee + source + description on the pack's own params ──────────────────────


def test_a_main_action_takes_the_oms_employee_of_its_step_and_says_where_it_came_from():
    table = _main(_actions(), [_oms_row(1, "NV9", 1150), _oms_row(2, "NV8", 1000)])
    who = [(r["employee"], r["employee_source"]) for r in table]
    assert who[0] == ("mã chưa rõ loại NV1", "log")  # a code in the log always wins
    assert who[1] == ("mã NV trên đơn NV9", "OMS Bước 1 – Nhân viên tạo đơn hàng")
    assert who[2][0] == "chưa có mã NV" and who[2][1].startswith(
        "chưa có: log payment_gateway không ghi mã NV")
    # OMS keeps only the LAST time of a step: a far time is said, not hidden
    assert who[3][0] == "mã NV trên đơn NV8"
    assert re.search(r"giờ OMS .* lệch log \d+ phút, có thể không phải lần này", who[3][1])
    assert table[1]["description"] == ("RSA Ecom › Giỏ hàng › Đặt hàng · OMS Bước 1 – "
                                       "Nhân viên tạo đơn hàng: nghĩa 1")
    assert all(r["employee_source"] and r["description"] for r in table)


def test_an_unread_oms_or_a_step_missing_on_the_order_is_named_never_blank():
    unread = [_oms_row(n, read_ok=0, note="chưa đọc được OMS (lý do X)") for n in (1, 2)]
    table = _main(_actions(), unread)
    assert [r["employee_source"] for r in table][1::2] == ["chưa có: chưa đọc được OMS (lý do X)"] * 2
    table = _main(_actions(), [_oms_row(1), _oms_row(2)])
    assert table[1]["employee_source"] == (
        "chưa có: đơn OMS không ghi nhân viên Bước 1 – Nhân viên tạo đơn hàng")
    assert _main(_actions(), None)[1]["employee_source"] == "chưa có: chưa đọc OMS"


def test_the_whole_row_budget_with_every_oms_step_fits_the_engine():
    """4 sources × page_size distinct main actions, each on an OMS step: one pass per row (a
    per-row scan of the OMS rows would cross the 5000-element ceiling and fail the run)."""
    budget = 4 * _tables()["log_trace_limits"][0]["page_size"]
    rows = [dict(r, employee_code="", process_step=1 + i % 8)
            for i, r in enumerate(_distinct_main(budget))]
    table = _main(rows, [_oms_row(n, f"NV{n}", 1000) for n in ENUM])
    assert len(table) == budget
    assert {r["employee"] for r in table} == {f"mã NV trên đơn NV{n}" for n in ENUM}


def test_the_oms_read_is_skipped_with_a_reason_when_it_has_no_job():
    params = _bound_steps()["s01o_oms_lookup"]["params"]
    steps = _tables()["order_employee_steps"]

    def lookup(anchor, chain, stop):
        frame = pd.DataFrame([{"anchor": anchor, "chain": chain, "stop": stop, "steps": steps,
                               "reasons": _tables()["order_read_reasons"]}])
        got = _run(derive_column.execute(params, frame, CTX)).iloc[0]
        return got["lookup"], got["skip_reason"]

    assert lookup("ORD1", "fptshop", "") == (["ORD1"], "")
    assert lookup("ORD1", "long_chau", "") == (
        [], "chuỗi long_chau chưa có nguồn nhân viên theo bước của đơn")
    assert lookup("", "fptshop", "")[0] == []  # payment-code-only run
    # a stop before any data is read (bad input / unknown env / chain off, the gate's ``stop``)
    # reads nothing; every run that has an anchor and an enabled chain reads the order (#2102)
    assert lookup("ORD1", "fptshop", "missing_anchor") == (
        [], "lượt dừng trước khi đọc dữ liệu (missing_anchor)")


# ── the golden runs (real interpreter, real mock contracts) ─────────────────────────────


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> dict[str, dict]:
    workflows = compile_workflows(_pack(), TENANT, deploy_env="ci")
    code, _, engine = run_golden(GOLDEN, tmp_path_factory.mktemp("g"), workflows, tenant=TENANT)
    assert code == 0
    out: dict[str, dict] = {}
    for run in engine.runs.values():  # first run of each anchor (the order of the golden file)
        out.setdefault(_lookup(run)["anchor"], run)
    out["*"] = list(engine.runs.values())
    return out


def _records(value):
    return value.get("records") if isinstance(value, dict) and "records" in value else value


def _lookup(run: dict) -> dict:
    return _records(run["outputs"]["s01o_oms_lookup"]["rows_derived"])[0]


def test_the_ci_shape_online_order_gets_its_creator_from_oms(runs):
    run = runs[ONLINE_ORDER]
    main = _records(run["outputs"]["s07c_main_actions"]["rows_templated"])
    assert [(r["action"], r["employee"], r["employee_source"]) for r in main] == [
        ("Đặt đơn hàng online", "mã NV trên đơn NV000990", "OMS Bước 1 – Nhân viên tạo đơn hàng")]
    oms = _records(run["outputs"]["s01t_oms_table"]["rows_templated"])
    assert set(oms[0]) == {"step_label", "employee_code", "created_vn", "note"}
    assert (oms[0]["employee_code"], oms[0]["created_vn"]) == ("NV000990", "03/11/2026 10:00:30")
    assert oms[4]["employee_code"] == "NV000992"
    status = {s["step_id"]: s["status"] for s in run["steps"]}
    assert status["s07e_evidence"] == "succeeded"
    # shipped shadow mode: the attachment's guard is per item (for_each) ⇒ its one item is
    # skipped, nothing is written; the attach note and the comment do not run
    attach = run["outputs"]["s08c_jira_add_attachment"]
    assert (attach["count"], attach["skipped"], attach["succeeded"]) == (1, 1, 0)
    assert status["s08d_attach_note"] == status["s08b_jira_add_comment"] == "skipped"


def test_an_oms_refusal_keeps_the_run_and_names_the_reason(runs):
    """The read degrades (definition 1.1.0): the item SUCCEEDS carrying tool_error, the
    workflow names the bounded reason — never the raw tool text, never a blank."""
    run = runs[OMS_DOWN]
    assert run["status"] == "succeeded"
    snap = run["outputs"]["s01p_order_snapshot"]
    # degraded, not failed: the item keeps {tool_error} (an item status of its own after !504,
    # "succeeded" before it) — the workflow reads items.0.tool_error either way
    assert snap["failed"] == 0 and snap["items"][0]["tool_error"]
    oms = _records(run["outputs"]["s01t_oms_table"]["rows_templated"])
    sentence = next(r["sentence"] for r in _tables()["order_read_reasons"]
                    if (r["chain"], r["code"]) == ("fptshop", snap["items"][0]["tool_error"]))
    assert oms[0]["note"] == f"chưa đọc được OMS ({sentence})"  # #2102: the one reason table
    assert REFUSAL not in oms[0]["note"]
    assert {r["note"] for r in oms[1:]} == {"như dòng đầu"}


def test_the_order_read_is_a_soft_read_and_w2_keeps_the_mandatory_one():
    from services.tests.test_ams_log_trace_pack import _library

    ref = _bound_steps()["s01p_order_snapshot"]["skill_ref"]
    assert ref == {"skill_id": "mcp_ict_order_read_get_order_check_snapshot", "version": "1.1.0"}
    lib = _library()
    soft = lib[(ref["skill_id"], "1.1.0")]["spec"]["operations"][0]["params"]
    hard = lib[(ref["skill_id"], "1.0.0")]["spec"]["operations"][0]["params"]
    assert soft == {**hard, "on_tool_error": "degrade"} and "on_tool_error" not in hard
    w2 = json.loads((Path(__file__).parents[1] / "runtime" / "workforce_seed" / "packs" /
                     "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    versions = {s["skill_ref"]["version"] for w in w2["workflows"] for s in w["definition"]["steps"]
                if (s.get("skill_ref") or {}).get("skill_id") == ref["skill_id"]}
    assert versions == {"1.0.0"}


def _reason_sentence(code: str) -> str:
    """The ONE sentence of a hub reason for the FPTShop chain (table ``order_read_reasons``).
    The hub's ``auth`` covers a hand-off / scheduled run (no person token) AND a gateway 401/403,
    a missing PAT or licence — the workflow cannot tell them apart, so its sentence does not
    guess; the SSO sentences say how to sign in again (#2102 H-9)."""
    return next(r["sentence"] for r in _tables()["order_read_reasons"]
                if (r["chain"], r["code"]) == ("fptshop", code))


@pytest.mark.parametrize("reason", ["sso_required", "sso_relogin", "auth"])
def test_a_refused_person_token_reads_no_oms_and_says_why(tmp_path, monkeypatch, reason):
    """CI run_4143b3d7709e4302: the hub refuses a password login (sso_required); a company
    login the gateway cannot use (sso_relogin); a hand-off / scheduled run carries no person
    token (auth). Each: the run goes on, the reason is named — never a blank employee."""
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.tests import _golden_fake_engine as fe

    lines = GOLDEN.read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:])
                if c["trigger"]["inputs"].get("order_code") == ONLINE_ORDER)
    golden = tmp_path / "sso.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    real = fe.GoldenMocks.run

    def refuse(self, server, tool, arguments, **kw):
        if tool == "getOrderCheckSnapshot":
            raise McpCallError("bị từ chối (mẫu)", reason=reason)
        return real(self, server, tool, arguments, **kw)

    monkeypatch.setattr(fe.GoldenMocks, "run", refuse)
    code, _, engine = run_golden(golden, tmp_path / "out",
                                 compile_workflows(_pack(), TENANT, deploy_env="ci"), tenant=TENANT)
    assert code == 0
    text = _reason_sentence(reason)
    run = next(iter(engine.runs.values()))
    oms = _records(run["outputs"]["s01t_oms_table"]["rows_templated"])
    assert run["status"] == "succeeded"
    snap = run["outputs"]["s01p_order_snapshot"]  # degraded (!504): kept in items, not failed
    assert snap["failed"] == 0 and snap["items"][0]["tool_error"] == reason
    assert oms[0]["note"] == f"chưa đọc được OMS ({text})"
    main = _records(run["outputs"]["s07c_main_actions"]["rows_templated"])
    assert main[0]["employee"] == "chưa có mã NV"
    assert main[0]["employee_source"] == f"chưa có: chưa đọc được OMS ({text})"
    head = _records(run["outputs"]["s07d_evidence_head"]["rows_derived"])[0]
    assert text in head["comment_tail"] and "bị từ chối (mẫu)" not in head["comment_tail"]


def test_an_order_oms_does_not_return_is_said_not_assumed(runs):
    """aegis: {} = the order could not be read with this code (typo / other chain / env) —
    stated as not read, never as "the order does not exist"."""
    oms = _records(runs[NO_ORDER]["outputs"]["s01t_oms_table"]["rows_templated"])
    assert oms[0]["note"] == f"chưa đọc được OMS (OMS không trả đơn {NO_ORDER})"
    main = _records(runs[NO_ORDER]["outputs"]["s07c_main_actions"]["rows_templated"])
    assert all(r["employee_source"] for r in main)


def test_a_run_without_an_order_or_journal_never_calls_oms(runs):
    """payment-code-only / a stop before any data is read (missing anchor): no OMS call. A
    log-expired / saved-journal run DOES read the order (#2102, OQ-2083a), and so does a reversed
    window: whether a window is bad can depend on the order's own hour, so the read goes first."""
    idle = [r for r in runs["*"] if not _lookup(r)["lookup"]]
    assert {_lookup(r)["skip_reason"] for r in idle} == {
        "lượt tra không có mã đơn hàng (chỉ có mã giao dịch)",
        "lượt dừng trước khi đọc dữ liệu (missing_anchor)"}
    for run in idle:
        assert run["outputs"]["s01p_order_snapshot"]["count"] == 0
        assert _lookup(run)["skip_reason"]


def test_result_tables_fit_the_chat_card():
    from services.runtime.ai.chat_card_run_result import CHAT_RESULT_MAX_COLUMNS

    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    declared = wf["definition"]["result_steps"]
    assert len(declared) <= 8
    assert [r["step"] for r in declared[:4]] == ["s06b_result", "s07c_main_actions",
                                                 "s01u_order_table", "s01t_oms_table"]
    assert all(len(r["columns"]) <= CHAT_RESULT_MAX_COLUMNS for r in declared)
    assert _bound_steps()["s01u_order_table"]["params"]["columns"] == declared[2]["columns"]
    assert _bound_steps()["s01t_oms_table"]["params"]["columns"] == declared[3]["columns"]


# ── live mode: approval → attachment → comment ──────────────────────────────────────────


def _live(tmp_path, monkeypatch, *, fail_attach: bool = False,
          order: str = ONLINE_ORDER) -> tuple[list[tuple[str, dict]], object]:
    """The Jira writes of the CI-shape order in LIVE mode, approved, and the engine; ``fail_attach``
    = the attachment tool answers an error (SR-23.1 bước 4.2 "sai" ⇒ Bước 8). A failed attachment
    is a SYSTEM fault of the run (#2352, OQ-4 = A): the comment is held, the run ends ``failed``."""
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.tests import _golden_fake_engine as fe

    pack = copy.deepcopy(_pack())
    pack["deployment"]["tenant_params"][TENANT]["log_trace_mode"] = "live"
    lines = GOLDEN.read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:])
                if c["trigger"]["inputs"].get("order_code") == order)
    case["approvals"] = [{"as_user": "approver", "decision": "approved",
                          "step_id": "s08a_comment_approval"}]
    status = case["expect"]["decisions"].get("run.status", "succeeded")  # 0003: degraded log
    case["expect"]["decisions"] = {"run.status": "failed" if fail_attach else status,
                                   "writes_before_approval": 0,
                                   "calls.jira-write.jira_add_comment": 0 if fail_attach else 1}
    config = json.loads(lines[0])  # the attachment server is counted like the other writes
    config["golden_config"]["mock_servers"]["jira-files-write"] = (
        "http://mcp-mock-jira-files-write.agentos.svc.cluster.local:8000")
    golden = tmp_path / "live.jsonl"
    golden.write_text("\n".join([json.dumps(config, ensure_ascii=False),
                                 json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    sent: list[tuple[str, dict]] = []
    real = fe.GoldenMocks.run

    def spy(self, server, tool, arguments, **kw):
        if tool in ("jira_add_attachment", "jira_add_comment"):
            sent.append((tool, arguments))
            if fail_attach and tool == "jira_add_attachment":
                raise McpCallError(f"{server}.{tool} báo lỗi (mẫu)")
        return real(self, server, tool, arguments, **kw)

    monkeypatch.setattr(fe.GoldenMocks, "run", spy)
    code, scores, engine = run_golden(golden, tmp_path / "out",
                                      compile_workflows(pack, TENANT, deploy_env="ci"),
                                      tenant=TENANT)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    return sent, engine


def test_live_mode_attaches_the_evidence_after_approval_then_comments(tmp_path, monkeypatch):
    sent, engine = _live(tmp_path, monkeypatch)
    assert [t for t, _ in sent] == ["jira_add_attachment", "jira_add_comment"]
    assert engine.faults.held == []                      # nothing held on a clean run
    attach, comment = sent[0][1], sent[1][1]
    assert attach["issue_key"] == "FADS-9001" and attach["mime"] == "image/png"
    assert re.fullmatch(r"log-trace-.+\.png", attach["filename"])
    assert f"{attach['filename']} (đã đính kèm trên ticket)" in comment["comment_body"]
    assert "Nhân viên theo bước của đơn (OMS): Bước 1 – Nhân viên tạo đơn hàng: NV000990" in (
        comment["comment_body"])


def test_a_failed_attachment_holds_the_comment_and_keeps_its_text_for_ams(tmp_path, monkeypatch):
    """#2352 (OQ-4 = A): the attachment write failing is a system fault, so the comment that
    would follow is NOT sent and the run ends ``failed`` (``calls.jira-write.jira_add_comment`` =
    0, asserted by the golden in ``_live``). The comment is kept, word for word (redacted), as a
    held write: the "Chạy lỗi" detail shows it so AMS can paste it on the ticket by hand —
    including the line saying the image is not attached."""
    sent, engine = _live(tmp_path, monkeypatch, fail_attach=True)
    assert [t for t, _ in sent] == ["jira_add_attachment"]
    (run,) = engine.runs.values()
    assert run["status"] == "failed" and "SystemFaultHeld" in run["error"], run["error"]
    (held,) = engine.faults.held
    assert (held["kind"], held["step_id"], held["server_key"], held["tool_name"]) == (
        "mcp_write", "s08b_jira_add_comment", "jira-write", "jira_add_comment")
    assert held["run_id"] == run["run_id"] and held["payload_truncated"] is False
    body = held["payload_redacted"]["comment_body"]
    assert held["payload_redacted"]["issue_key"] == "FADS-9001"
    assert "Chưa xác nhận được việc đính kèm ảnh bằng chứng log-trace-" in body
    assert "(đã đính kèm trên ticket)" not in body


def test_the_attachment_waits_for_the_approval_and_the_comment_waits_for_it():
    steps = {s["id"]: s for s in next(w for w in _pack()["workflows"]
                                      if w["id"] == WF)["definition"]["steps"]}
    attach, comment = steps["s08c_jira_add_attachment"], steps["s08b_jira_add_comment"]
    assert attach["depends_on"][0] == "s08a_comment_approval"
    assert attach["guard"].startswith(steps["s08a_comment_approval"]["guard"] + " and ")
    assert comment["depends_on"] == ["s08a_comment_approval", "s08d_attach_note"]
    assert steps["s08d_attach_note"]["depends_on"] == ["s08c_jira_add_attachment"]
    assert attach["params"]["file_ref"] == "${s07e_evidence.report.ref}"
    assert attach["for_each"]["on_item_error"] == "continue"  # the note step still says why
    # the approver sees what will be written: the image exists before the approval asks
    approval = steps["s08a_comment_approval"]
    assert {"s07d_evidence_head", "s07e_evidence"} <= set(approval["depends_on"])
    assert approval["payload"]["notice"]["attachment"] == (
        "${s07d_evidence_head.rows_derived.0.attachment || ''}")  # '' when no image is built
    note = json.dumps(steps["s08d_attach_note"]["inputs"])  # "not attached" = an item FAILED
    assert "s08c_jira_add_attachment.failed?" in note and ".count" not in note
    tail = "${s07d_evidence_head.rows_derived.0.comment_tail || ''}"
    assert tail in approval["payload"]["notice"]["comment_body"]
    assert tail in comment["params"]["comment_body"]


# ── review fixes (#2083 pass 1) ─────────────────────────────────────────────────────────


def test_a_failed_request_never_borrows_the_oms_employee():
    """OMS records the step of the SUCCESSFUL action: a failed «Hoàn tất» before a successful
    one by someone else must not be credited to that person."""
    rows = [_row(5, listed_action="Hoàn tất lỗi", employee_code="", process_step=2, status=500,
                 ts_sec=1000)]
    table = _main(rows, [_oms_row(2, "NV8", 1100)])
    assert table[0]["employee"] == "chưa có mã NV"
    assert table[0]["employee_source"].startswith("chưa có: thao tác lỗi")


def test_an_unreadable_log_time_is_not_reported_as_a_lag():
    rows = [_row(2, listed_action="Đặt đơn", employee_code="", process_step=1, ts_sec=0)]
    table = _main(rows, [_oms_row(1, "NV9", 1750559307304)])
    assert table[0]["employee_source"] == "OMS Bước 1 – Nhân viên tạo đơn hàng"


def test_seconds_cross_a_month_boundary_as_seconds():
    """ts_sec / created_sec were yyyyMMdd × 86400: 30/11 23:59:59 → 01/12 00:00:01 read as
    71 days. Same formula on the log side (s04c) and the OMS side (s01s)."""
    frame = pd.DataFrame([{"created": "2026-11-30T23:59:59Z"}, {"created": "2026-12-01T00:00:01Z"}])
    frame["employee_code"], frame["read_ok"], frame["oms_note"], frame["first"] = "NV1", 1, "", 1
    got = _run(derive_column.execute(_bound_steps()["s01s_oms_steps"]["params"], frame, CTX))
    assert got["created_sec"].diff().iloc[1] == 2
    s04c = json.dumps(_bound_steps()["s04c_timeline"]["params"])
    assert "yyyyMMdd') or 0) * 86400" not in s04c and "dt_days_between(dt_of('1970-01-01'" in s04c


def _head(main: list[dict], oms: list[dict], chain_rows: list[dict] | None = None,
          order_table: list[dict] | None = None) -> dict:
    """s07d on the pack's own params; ``order_table`` = the rows of s01u2_order_vn (#2123: the
    order header is built from them, the only source of the order's facts)."""
    frame = pd.DataFrame([{
        "ticket": "FADS-9001", "anchor": "X1", "win_from": "2026-11-03", "win_to": "2026-11-03",
        "reason": "Tìm thấy thao tác", "run_id": "run_x", "oms": oms, "main": main,
        "limits": [_tables()["log_trace_limits"][0]], "chain": "fptshop", "order_table": order_table,
        "chain_rows": chain_rows if chain_rows is not None else [
            r for r in _tables()["log_index_registry"] if r["tenant_chain"] == "fptshop"]}])
    params = _bound_steps()["s07d_evidence_head"]["params"]
    return _run(derive_column.execute(params, frame, CTX)).iloc[0].to_dict()


def _long_main(n: int) -> list[dict]:
    return [{"ts_vn": f"03/11/2026 09:{i % 60:02d}:00", "action": "Đặt đơn hàng online " + "x" * 200,
             "description": "RSA Ecom › Giỏ hàng › Đặt hàng · " + "mô tả dài " * 40,
             "employee": f"mã NV trên đơn NV{i:06d}", "employee_source": "chưa có: " + "lý do " * 60,
             "status": 200, "log_id": f"mock-log-{i:05d}-" + "a" * 60} for i in range(n)]


def test_the_image_draws_at_most_the_limit_and_says_how_many_are_left():
    cap = _tables()["log_trace_limits"][0]["max_image_rows"]
    head = _head(_long_main(cap + 60), [_oms_row(1, "NV9", 1)])
    rows = head["image_rows"]
    assert len(rows) == cap  # #2102 H-12: the remainder line counts in the cap (≤ 20 rows)
    assert rows[-1]["action"] == "… và 61 thao tác chính khác, xem lượt chạy run_x"
    cut = _tables()["log_trace_limits"][0]["max_image_cell_chars"]
    assert all(len(str(v)) <= cut for r in rows for v in r.values() if v is not None)
    assert len(_head(_long_main(3), [])["image_rows"]) == 3  # under the cap: no extra line


def test_the_capped_image_renders_within_the_page_and_byte_limits():
    """The real renderer (reportlab + pymupdf) on the worst case the cap allows: max rows,
    every cell at the cut length, a full OMS line — never over PNG_MAX_PAGES / PNG_MAX_BYTES
    (above them table_evidence_image fails the step and the run)."""
    import asyncio

    from services.runtime.operations import report
    from services.runtime.operations.base import OpContext
    from services.runtime.report_delivery import renderers
    from services.runtime.specs.expr_engine import ExprEngine

    oms = [_oms_row(n, f"NV{n:06d}", 1) for n in ENUM]
    head = _head(_long_main(500), oms)
    step = _bound_steps()["s07e_evidence"]
    params = {k: v for k, v in step["params"].items() if k != "info"}
    params["header_table"] = "header"
    params["deliverables"] = [{"channel": "download", "format": "png", "filename": "e.png",
                               "title": "Nhật ký thao tác chính — FADS-9001",
                               "source_note": head["source"], "info": step["params"]["info"]}]
    ctx = OpContext(expr=ExprEngine(), extra={"_blackboard": {"header": [head]}})
    artifact = asyncio.run(report.execute(params, pd.DataFrame(head["image_rows"]), ctx))
    content = artifact.deliveries[0].content
    assert content.startswith(b"\x89PNG") and len(content) <= renderers.PNG_MAX_BYTES


def test_the_source_line_names_the_chains_own_services_and_jira_never_gets_raw_errors(runs):
    raw = "ict-order-read.getOrderCheckSnapshot báo lỗi: FPTShop — chỉ nhận tài khoản công ty"
    unread = [dict(_oms_row(1), read_ok=0, oms_note=f"chưa đọc được OMS ({raw})",
                   oms_note_public="chưa đọc được OMS (công cụ đọc đơn báo lỗi — chi tiết ở lượt chạy)")]
    lc = [r for r in _tables()["log_index_registry"] if r["tenant_chain"] == "long_chau"]
    head = _head(_long_main(1), unread, chain_rows=lc)
    assert "lc_oms" in head["source"] and "rsa_ecom" not in head["source"]  # the chain's services
    assert "lc-log-read" not in head["source"] and "ict-" not in head["source"]  # #2102 H-12d
    assert "OMS" not in head["source"]  # OMS was not read ⇒ not named as a source
    assert raw not in head["comment_tail"] and "tài khoản công ty" not in head["oms_people"]
    run = runs[OMS_DOWN]  # the golden run with the CI refusal text
    tail = _records(run["outputs"]["s07d_evidence_head"]["rows_derived"])[0]["comment_tail"]
    assert "chi tiết ở lượt chạy" in tail and "tài khoản công ty" not in tail


def test_a_raw_item_error_never_reaches_the_image_or_jira():
    """A failure that does not degrade (e.g. McpTargetNotAllowed) still sets report.0.error:
    the raw text stays in the run's own OMS table, never in «Nguồn mã NV» (→ PNG → Jira)."""
    params = _bound_steps()["s01q_oms_facts"]["params"]
    raw = "McpTargetNotAllowed: ict-order-read refused host 10.0.0.1 for NV Nguyễn Văn A"
    frame = pd.DataFrame([{"anchor": "X1", "lookup": ["X1"], "skip_reason": "", "found": None,
                           "employees": None, "error": raw, "tool_error": None,
                           "reasons": _tables()["order_read_reasons"],
                           "steps": _tables()["order_employee_steps"]}])
    facts = _run(derive_column.execute(params, frame, CTX)).iloc[0]
    assert "Nguyễn" not in facts["oms_note_public"]
    table = _main(_actions(), [dict(r, created_vn="", created_sec=0) for r in facts["emp_rows"]])
    head = _head(table, facts["emp_rows"])
    for text in [r["employee_source"] for r in table] + [
            str(v) for r in head["image_rows"] for v in r.values()] + [head["comment_tail"]]:
        assert "Nguyễn" not in text and "10.0.0.1" not in text, text


# ── option C on the real platform shapes (#2094, MR !504) ───────────────────────────────


def _compiled(pack: dict) -> dict:
    return next(iter(compile_workflows(pack, TENANT, deploy_env="ci").values())).definition


@pytest.mark.parametrize("version", ["1.1.0", "1.0.0"])
def test_a_password_requester_starts_the_run_only_with_the_soft_read(monkeypatch, version):
    """The run door (``assert_requester_identity``) on the compiled pack: with the soft read
    (1.1.0, on_tool_error degrade) a password login starts the run; with the mandatory 1.0.0
    it is refused ``sso_required`` before any log is read (the regression of review P1-1)."""
    import contextlib

    from services.runtime.tools import mcp_credential_gate as gate
    from services.runtime.tools import mcp_requester_identity as door

    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"]
                if s["id"] == "s01p_order_snapshot")
    step["skill_ref"]["version"] = version
    # the DB lookups of the door: ict-order-read is the one company (user-token) server here
    monkeypatch.setattr(gate, "_conn_of", lambda _t: contextlib.nullcontext(object()))
    monkeypatch.setattr(door, "_company_servers",
                        lambda *_a, **_k: {"ict-order-read": "FPTShop — đọc đơn hàng"})
    monkeypatch.setattr(door, "sso_required_message", lambda *_a, **_k: "cần SSO")

    def start():
        door.assert_requester_identity(object(), tenant_id=TENANT, workflow_id=f"{WF}.{TENANT}",
                                       definition=_compiled(pack), identity_provider=None)

    if version == "1.1.0":
        start()
    else:
        with pytest.raises(gate.CredentialNotReady) as refused:
            start()
        assert refused.value.missing[0]["reason"] == "sso_required"


def test_the_pack_reads_the_degraded_item_of_the_real_for_each_shape():
    """``step_for_each.collect`` (!504): a degraded child has status ``degraded``, stays in
    ``items`` with ``tool_error``; s01q's own bindings read it into the SSO sentence."""
    from services.runtime import step_for_each as fe
    from services.runtime.tools.mcp_soft_read import degraded_output
    from services.runtime.workflow_resolve import _resolve

    out = degraded_output("sso_required")
    snap = fe.collect([("succeeded", {**out, "ok": True, "output": out}, None)])
    assert (snap["degraded"], snap["succeeded"], snap["report"][0]["status"]) == (1, 0, "degraded")
    step = _bound_steps()["s01q_oms_facts"]
    lookup = {"rows_derived": [{"lookup": ["X1"], "skip_reason": "",
                                "chain_steps": _tables()["order_employee_steps"],
                                "chain_reasons": _tables()["order_read_reasons"]}]}
    row = _resolve(step["inputs"]["rows"][0], {"order_code": "X1", "s01p_order_snapshot": snap,
                                                "s01o_oms_lookup": lookup})
    facts = _run(derive_column.execute(step["params"], pd.DataFrame([row]), CTX)).iloc[0]
    assert facts["read_ok"] == 0
    assert facts["oms_note"] == f"chưa đọc được OMS ({_reason_sentence('sso_required')})"
    assert facts["oms_note_public"] == facts["oms_note"]
