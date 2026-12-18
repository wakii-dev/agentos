"""#2613 (spec ams-sr-data-export T-4, Phase 1) — W7 «Xuất dữ liệu» as a coordination flow.

The three workflows share ONE block (``authoring/blocks/ams_data_export.json``); every chain
difference is a block param or a table row. Pinned here, red when the property breaks:

* R-23 / R-17 — no Jira write server, no data-warehouse / export / mail; every reporter comment is
  a hand-off to wf_ams_w1_04 with its existing inputs (keep_status, item_key ``:reply`` + the
  ticket's ``updated`` as item_version, single_card).
* R-16 — no Monitor ⇒ nothing is read, «Cần xử lý» monitor_missing, 0 card, 0 hand-off.
* R-4 — a template is read only through ref_table_header (csv_io) and document_text_extract
  (self-hosted vision); nothing readable ⇒ template_unreadable.
* R-5 / R-7 / R-8 — PII aliases, title policies and confirm words are TABLE data, decided by
  derive_column (no model); one case per leaf of the «ai phải confirm» diagram.
* R-6 — ICT ∥ LC title reads (same parent, either wins, AD-11 order per chain).
* R-21 / R-22 — the card shows the prepared mail, approver = the Monitor (ams.approver); approved ⇒
  review mail_deferred, the hand-off to W1-04 ⇒ no review.

Pure: the finished pack, derive_column on its steps and the run_terminal rule over a scripted
blackboard (the MCP answers are the mock fixtures' shapes). The goldens run in
test_ams_2613_golden.py (T-6).
"""
from __future__ import annotations

import asyncio
import copy
import json
import re
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
PACK_FILE = "ams-w7-data-export.json"
BLOCK = PACKS / "authoring" / "blocks" / "ams_data_export.json"
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
WFS = ("wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1")
PROJECT = {"wf_ams_sr_06_1": "FADS", "wf_ams_sr_07_1": "VADS", "wf_ams_sr_08_1": "TADS"}
DERIVE_ORDER = ("ib_start", "ib_facts", "ib_template", "ib_titles", "ib_decide", "ib_mail")
#: #2830: the classifier (library skill ams_reply_opinion) and the lookup list run right after
#: ib_facts, before any tool step reads them
AFTER_FACTS = ("ib_opinion", "ib_people")
SEND_STEPS = ("ib_body_ref", "ib_files_ref", "ib_mail_pack", "ib_mail_send")
MONITOR = "giamsatmau"
MOCK_TO, MOCK_CC = ["nv.duyet.mau"], ["nv.cc.mau"]  # synthetic, never real accounts
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _w1() -> dict:
    return json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text(encoding="utf-8"))


def _wf(wf_id: str) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(wf_id)["definition"]["steps"]}


def _table(name: str) -> list[dict]:
    return next(t for t in _pack()["tables"] if t["name"] == name)["rows"]


def _library_params(skill_id: str, version: str) -> dict:
    """The pinned derivations of a library column_derive skill (``ams_reply_opinion``)."""
    lib = json.loads((PACKS / "library-ams-intake.json").read_text(encoding="utf-8"))
    skill = next(s for s in lib["skills"] if (s["skill_id"], s["version"]) == (skill_id, version))
    return skill["spec"]["operations"][0]["params"]

def _derive(step: dict, row: dict) -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    params = step.get("params") or _library_params(step["skill_ref"]["skill_id"],
                                                   step["skill_ref"]["version"])
    out = asyncio.run(derive_column.execute(params, pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _titles(fixture: str) -> dict[str, dict]:
    tool = json.loads((FIXTURES / fixture).read_text("utf-8"))["tools"][0]
    return tool["fixture_overrides"]


ICT, LC = _titles("ict-employee-title.json"), _titles("lc-employee-title.json")


def mock_title_policy() -> dict:
    """Synthetic Portal settings for the historical scripted and golden decisions."""
    enabled = {"TP-KT", "PP-TC", "PP-KD", "TP-VH", "PP-KT"}
    return {
        f"ams_title_policy_{company}": [
            {"code": item["jobTitleCode"], "name": item["jobTitleName"], "is_shop": False,
             "no_approval_needed": item["jobTitleCode"] in enabled}
            for response in answers.values() for item in response["items"]
            if item["jobTitleCode"] and item["jobTitleCode"] != "KTT"
        ]
        for company, answers in (("ict", ICT), ("lc", LC))
    }


def _answer(side: dict, code: str) -> dict:
    return copy.deepcopy(side.get(code) or {"items": []})


# ── a scripted run of the block's decisions ─────────────────────────────────
def run(wf_id: str = "wf_ams_sr_06_1", *, monitor: str = MONITOR, reporter: str = "NV-MOCK-2603",
        comments: list | None = None, sheets: dict | None = None, images: dict | None = None,
        project: str | None = None, ict_fail: bool = False, card: str = "approved",
        export_rule: str | None = "Theo cửa hàng, theo tháng", rule_found: str = "",
        description: str = "Mục đích: báo cáo (mẫu).", fetch_fail: tuple = (),
        header_error: dict | None = None, attachments: list | None = None,
        mail_to: list | None = None, body_template: str | None = None,
        title_policy: dict | None = None, title_answers: tuple | None = None) -> dict:
    """The blackboard of one run: tool answers from the mock fixtures' shapes, every
    column_derive step run by derive_column with its guard, the card decided ``card``."""
    from services.runtime.executor import _guard_verdict, _resolve_value

    steps = _steps(wf_id)
    sheets = {"mau-xuat.xlsx": ["Mã cửa hàng", "Tháng", "Doanh thu"]} if sheets is None else sheets
    images = images or {}
    header_error = header_error or {}
    if attachments is None:
        attachments = [{"id": f"9{i}", "filename": n, "mime_type": XLSX if n.endswith("xlsx")
                        else "text/csv", "size": 2048} for i, n in enumerate(sheets)]
        attachments += [{"id": f"8{i}", "filename": n, "mime_type": "image/png", "size": 4096}
                        for i, n in enumerate(images)]
    vars_: dict = {"issue_key": f"{PROJECT[wf_id]}-9001", "project_key": project or PROJECT[wf_id],
                   "issue_type": "Service Request", "monitor": monitor,
                   "export_purpose": "Báo cáo doanh thu (mẫu)", "period": "tháng 10/2026",
                   "export_rule": export_rule,
                   "image_max_bytes": "300000", "image_max_px": "1600",
                   "table": {**{t["name"]: t["rows"] for t in _w1()["tables"]
                                if t["name"] in {"ams_monitors", "ams_data_export_template_words"}},
                             **{t["name"]: t["rows"] for t in _pack()["tables"]}}}
    vars_["table"].update(mock_title_policy() if title_policy is None else title_policy)
    ict, lc = (ICT, LC) if title_answers is None else title_answers
    chains = copy.deepcopy(vars_["table"]["ams_data_export_chains"])
    for row in chains:  # #2830: SYNTHETIC accounts (the seed ships mail_to = [])
        row["mail_to"] = MOCK_TO if mail_to is None else mail_to
        row["mail_cc"] = MOCK_CC
        if body_template is not None:
            row["mail_body_template"] = body_template
    vars_["table"]["ams_data_export_chains"] = chains

    def go(sid: str, result) -> None:
        vars_[sid] = result

    for sid in ("ib_start",):
        go(sid, {"rows_derived": [_derive(steps[sid], _resolve_value(
            steps[sid]["inputs"]["rows"][0], vars_, fail_loud=True))]})
    if _guard_verdict(steps["ib_ticket"]["guard"], vars_, strict=True):
        go("ib_ticket", {"summary": "Xin xuất dữ liệu doanh thu (mẫu)", "reporter": "Người Tạo Mẫu",
                         "reporter_name": reporter, "monitor_email": "giamsatmau@example.com",
                         "monitor_name": monitor, "updated": "2026-12-01T09:00:00.000+0700",
                         "comments": comments or [], "attachments": attachments,
                         "description": description})
    else:
        go("ib_ticket", {"skipped": True})

    def tool_steps() -> None:
        facts = vars_["ib_facts"]["rows_derived"][0]
        sheet_items, image_items = facts["sheet_items"], facts["image_items"]
        def report(names: list, failed) -> list:  # step_for_each.collect's report rows
            return [{"index": n, **({"status": "failed", "error": failed(x)} if failed(x)
                                    else {"status": "succeeded"})} for n, x in enumerate(names)]

        def fetch_error(name: str) -> str:
            return "McpCallError: timeout" if name in fetch_fail else ""

        def header_err(name: str) -> str:
            return "" if name in fetch_fail else header_error.get(name, "")

        snames = [x["filename"] for x in sheet_items]
        go("ib_sheet_fetch", {"items": [None if n in fetch_fail else
                                        {"filename": n, "base64": f"minio://agentos/t/{n}",
                                         "mime_type": XLSX} for n in snames],
                              "report": report(snames, fetch_error)})
        go("ib_sheet_header", {"items": [({"header": {"columns": sheets[n]}}
                                          if sheets.get(n) and not header_err(n)
                                          and n not in fetch_fail else None) for n in snames],
                               "report": [r if n not in fetch_fail else
                                          {"index": r["index"], "status": "skipped"}
                                          for r, n in zip(report(snames, header_err), snames)]})
        inames = [x["filename"] for x in image_items]
        go("ib_image_fetch", {"items": [None if n in fetch_fail else
                                        {"filename": n, "base64": f"minio://agentos/t/{n}",
                                         "mime_type": "image/png"} for n in inames],
                              "report": report(inames, fetch_error)})
        go("ib_image_ocr", {"items": [None if n in fetch_fail else
                                      {"document": {"text": images.get(n, "")}} for n in inames]})
        lookup = vars_["ib_people"]["rows_derived"][0]["lookup"]
        go("ib_title_ict", {"items": [None if ict_fail else _answer(ict, p["code"]) for p in lookup],
                            "report": [{"index": n, "status": "failed" if ict_fail else
                                        "succeeded"} for n in range(len(lookup))]})
        go("ib_title_lc", {"items": [_answer(lc, p["code"]) for p in lookup],
                           "report": [{"index": n, "status": "succeeded"}
                                      for n in range(len(lookup))]})

    for sid in DERIVE_ORDER[1:]:
        step = steps[sid]
        if step.get("guard") and not _guard_verdict(step["guard"], vars_, strict=True):
            go(sid, {"skipped": True})
        else:
            go(sid, {"rows_derived": [_derive(step, _resolve_value(
                step["inputs"]["rows"][0], vars_, fail_loud=True))]})
        if sid == "ib_facts":
            rule = steps["ib_rule_extract"]
            go("ib_rule_extract", {"extraction": {"data": {"export_rule": rule_found}},
                                   "document": _resolve_value(rule["inputs"], vars_)["document"]}
               if _guard_verdict(rule["guard"], vars_, strict=True) else {"skipped": True})
            for after in AFTER_FACTS:
                go(after, {"rows_derived": [_derive(steps[after], _resolve_value(
                    steps[after]["inputs"]["rows"][0], vars_, fail_loud=True))]})
            if vars_["ib_facts"]["rows_derived"][0]["ready"] == 1:
                tool_steps()
            else:
                for t in ("ib_sheet_fetch", "ib_sheet_header", "ib_image_fetch", "ib_image_ocr",
                          "ib_title_ict", "ib_title_lc"):
                    go(t, {"skipped": True})
    on = _guard_verdict(steps["ib_w104"]["guard"], vars_, strict=False)
    go("ib_w104", {"handed": True} if on else {"skipped": True})
    for sid in SEND_STEPS:  # #2830: write_ref / pack / hand-off to wf_mail_send (no W7 card)
        on = _guard_verdict(steps[sid]["guard"], vars_, strict=False)
        go(sid, {"handed": True, "inputs": _resolve_value(steps[sid]["params"]["handoff_inputs"],
                                                          vars_)} if on and sid == "ib_mail_send"
           else {"refs": [{"ref": f"minio://mock/tenants/fptshop/refs/r/{sid}"}],
                 "rows_derived": [{"attachments": []}]} if on else {"skipped": True})
    go("s09_needs_review", {"skipped": True})
    return vars_


def outcome(vars_: dict) -> str:
    return vars_["ib_decide"]["rows_derived"][0]["outcome"]


def reviews(wf_id: str, vars_: dict) -> list[str]:
    from services.runtime.specs.run_terminal import review_codes

    steps = _wf(wf_id)["definition"]["steps"]
    return review_codes(steps, {s["id"]: vars_.get(s["id"]) for s in steps}, vars_=vars_)


def comment(account: str, body: str, name: str = "Người Xác Nhận Mẫu") -> dict:
    return {"author": name, "author_name": account, "body": body, "created": None}


# ── pack shape ──────────────────────────────────────────────────────────────
def test_the_finished_pack_is_the_finish_of_draft_overlay_fragments_and_block():
    from services.tests._dwf_finish_support import finished_text

    assert finished_text("ams-w7-data-export") == (PACKS / PACK_FILE).read_text(encoding="utf-8")


def test_w7_writes_no_jira_and_exports_nothing():
    pack = _pack()
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert set(servers) == {"jira", "jira-files", "jira-requester-read", "ict-employee-title",
                            "lc-employee-title"}
    assert {s["delegation_level"] for s in servers.values()} == {"L0"}
    text = json.dumps({k: v for k, v in pack.items() if k != "_comment"}, ensure_ascii=False)
    for banned in ("jira-write", "jira-files-write", "data-warehouse", "export_by_template",
                   "signed_link", "send_mail", "jira-confluence"):
        assert banned not in text, banned


@pytest.mark.parametrize("wf_id", WFS)
def test_every_ticket_write_is_a_hand_off_to_w1_04_with_its_existing_inputs(wf_id):
    pack = _pack()
    w104 = next(w for p in [json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text(
        "utf-8"))] for w in p["workflows"] if w["id"] == "wf_ams_w1_04")
    declared = {i["name"] for i in w104["definition"]["inputs"]}
    hands = [s for s in _wf(wf_id)["definition"]["steps"]
             if (s.get("skill_ref") or {}).get("skill_id") == "workflow_handoff"]
    assert [s["id"] for s in hands] == ["ib_w104", "ib_mail_send"]  # #2830: + the mail
    params = hands[0]["params"]
    assert params["target_workflow"] == "wf_ams_w1_04" == params["allowed_targets"][0]
    assert set(params["handoff_inputs"]) <= declared
    assert params["handoff_inputs"]["keep_status"] is True
    # review P1-4: a reply hand, re-handed when the ticket changed (like wf_ams_inc_15_1 s04f)
    assert params["item_key"] == "${issue_key}:reply"
    assert params["item_version"] == "${ib_ticket.updated?}" and params["single_card"] is True
    version = "5.8.0" if wf_id == "wf_ams_sr_06_1" else "4.9.0"  # #3342-mail (> CI 5.7.0 / 4.8.0); #3339 (> dev 5.6.0 / 4.7.0); #3316 (> dev 5.3.0 / 4.4.0); #3309; #3259; #3205; #3179/#3180; #3160; #3149; #3133; #3082 (detect@1.2.0); #3046, #3047
    assert pack["pack_version"] == "1.12.0" and _wf(wf_id)["version"] == version  # 1.6.0: #3045, #3047 chains row SR-20.1


def test_tenants_sr_06_1_fptshop_only_the_others_long_chau():
    assert _pack()["deployment"]["workflow_tenants"] == {
        "wf_ams_sr_06_1": ["fptshop"], "wf_ams_sr_07_1": ["long_chau"],
        "wf_ams_sr_08_1": ["long_chau"]}


def test_the_three_workflows_are_the_one_block_with_only_params_differing():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_from_template_blocks import _fill

    block = json.loads(BLOCK.read_text("utf-8"))
    for wf_id in WFS:
        frag = json.loads((PACKS / "authoring" / "fragments" / f"{wf_id}.json").read_text("utf-8"))
        (entry,) = frag["include_blocks"]
        assert set(entry["params"]) == {"use_case", "chain_label", "title_first"}
        steps = _wf(wf_id)["definition"]["steps"]
        assert [s["id"] for s in steps] == [s["id"] for s in block["steps"]] + ["s09_needs_review"]
        assert steps[:-1] == _fill(copy.deepcopy(block["steps"]), entry["params"])


@pytest.mark.parametrize("wf_id", WFS)
def test_only_ocr_and_the_w1_rule_extraction_call_a_model(wf_id):
    # #2613 option b: ams_use_case_detect reads the rule only when W1-01 did not hand it over
    skills = {(s.get("skill_ref") or {}).get("skill_id") for s in _wf(wf_id)["definition"]["steps"]}
    assert skills - {None} == {
        "column_derive", "mcp_jira_jira_get_issue", "mcp_jira_files_jira_get_attachment",
        "ref_table_header", "document_text_extract", "mcp_ict_employee_title_get_employee_title",
        "mcp_lc_employee_title_get_employee_title", "workflow_handoff", "ams_use_case_detect",
        "ams_reply_opinion", "write_ref",
        "ams_mail_title_write"}  # #2830: deterministic, no model; #3318: the mail title proposal (checked by code)


def test_title_reads_run_in_parallel_as_the_monitor():
    steps = _steps("wf_ams_sr_06_1")
    ict, lc = steps["ib_title_ict"], steps["ib_title_lc"]
    assert ict["depends_on"] == lc["depends_on"] == ["ib_facts", "ib_people"]
    assert ict["for_each"]["actor_from"] == lc["for_each"]["actor_from"] == "${person.actor}"
    strategies = _wf("wf_ams_sr_06_1")["definition"]["mcp_server_strategies"]
    assert strategies == {"ict-employee-title": "item_actor_sso",
                          "lc-employee-title": "item_actor_sso"}


def test_one_hand_off_to_wf_mail_send_and_no_approval_in_w7():
    # #2830 R-1 / R-6: the ONE approval is approve_send of wf_mail_send (Monitor)
    steps = _steps("wf_ams_sr_08_1")
    # #3316: the only W7 card is the AMS review of the AI's personal-data verdict, never on the mail
    assert [s["id"] for s in steps.values() if s.get("type") == "approval"] == ["ib_pii_review"]
    hand = steps["ib_mail_send"]["params"]
    assert hand["target_workflow"] == "wf_mail_send" and hand["allowed_targets"] == ["wf_mail_send"]
    assert hand["item_key"] == "${issue_key}"
    mail = hand["handoff_inputs"]["mail"]
    assert "request_id" not in mail  # the mail flow derives it from the hand-off (#2827)
    assert (mail["approver"], mail["correlation_id"], mail["wait_for_reply"],
            mail["reply_timeout_seconds"], mail["result_target"]) == (
        "${monitor}", "${issue_key}", True, 259200, "wf_ams_sr_data_export_mail_result")
    assert mail["body_ref"] == "${ib_body_ref.refs.0.ref}"
    assert steps["ib_body_ref"]["skill_ref"] == {"skill_id": "write_ref", "version": "1.0.0"}
    assert steps["ib_body_ref"]["inputs"]["files"][0]["mime_type"] == "text/html"

# ── tables (R-5, R-7) ───────────────────────────────────────────────────────
def _pii(name: str) -> list[str]:
    from services.runtime.specs.expr_text import _fold_text

    return [r["pii_class"] for r in _table("ams_pii_column_aliases")
            if re.search(r["pattern"], _fold_text(name))]


@pytest.mark.parametrize("column,klass", [
    ("Họ và tên", "họ tên"), ("Tên khách hàng", "họ tên"), ("Số CCCD", "giấy tờ tùy thân"),
    ("Ảnh chân dung", "ảnh chân dung / video"), ("SĐT", "số điện thoại"),
    ("Điện thoại KH", "số điện thoại"), ("Email", "email cá nhân"), ("Vân tay", "vân tay"),
    ("Địa chỉ thường trú", "địa chỉ cư trú"), ("Tài khoản Zalo", "tài khoản mạng xã hội"),
    ("Số tài khoản ngân hàng", "tài khoản ngân hàng")])
def test_every_pii_class_has_an_alias(column, klass):
    assert _pii(column)[:1] == [klass]


@pytest.mark.parametrize("column", ["Mã KH", "Doanh thu", "Mã cửa hàng", "Tháng", "Ngành hàng"])
def test_business_columns_are_not_pii(column):
    assert _pii(column) == []


def test_the_new_tables_are_valid_and_hold_no_person_data():
    from services.runtime.workforce_seed.pack_tables import person_like, table_problems

    assert table_problems(_pack()) == []
    assert not [h for t in _pack()["tables"] for r in t["rows"] for v in r.values()
                if isinstance(v, str) for h in person_like(v)]
    chains = {(r["project"], r["use_case"]): r["extra_labels"]
              for r in _table("ams_data_export_chains")}
    assert chains == {("FADS", "SR-06.1"): [], ("VADS", "SR-07.1"): [],
                      ("TADS", "SR-08.1"): ["GORIC"], ("FADS", "SR-20.1"): []}  # #3045: SR-20.1 mail


# ── the flow (R-16, R-4, R-6, R-8, R-21, R-22) ──────────────────────────────
def test_no_monitor_reads_nothing_and_goes_to_needs_review():
    v = run(monitor="")
    assert v["ib_ticket"] == {"skipped": True} and outcome(v) == "monitor-missing"
    assert v["ib_mail_send"] == v["ib_w104"] == {"skipped": True}
    assert reviews("wf_ams_sr_06_1", v) == ["monitor_missing"]


def test_a_missing_chain_row_stops_before_any_read():
    v = run(project="LADS")
    assert outcome(v) == "chain-config-missing" and v["ib_title_ict"] == {"skipped": True}
    assert reviews("wf_ams_sr_06_1", v) == ["chain_config_missing"]


def test_an_image_without_text_and_no_sheet_is_template_missing():
    # #3312 (spec ams-w7-pii-review-mail-title R-1): an image is never a template ⇒ asked for one
    v = run(sheets={}, images={"mau.png": ""})
    assert outcome(v) == "template-missing" and v["ib_w104"] == {"handed": True}
    assert reviews("wf_ams_sr_06_1", v) == []


def test_a_broken_sheet_is_unreadable_when_it_is_the_only_template():
    v = run(sheets={"hong.xlsx": []})
    assert outcome(v) == "template-unreadable"


def test_no_title_at_either_inside_hands_w1_04_the_inside_sentence():
    v = run(reporter="NV-MOCK-2699")
    assert outcome(v) == "title-missing" and v["ib_w104"] == {"handed": True}
    d = v["ib_decide"]["rows_derived"][0]
    assert d["reply_text"] == ("Nhờ anh/chị [~NV-MOCK-2699] liên hệ đội Inside cập nhật chức danh "
                               "trước khi thực hiện yêu cầu trên hệ thống.")  # #2936: one short sentence
    assert v["ib_mail_send"] == {"skipped": True} and reviews("wf_ams_sr_06_1", v) == []


def test_a_null_title_is_no_title():
    assert outcome(run(reporter="NV-MOCK-2608")) == "title-missing"


def test_a_failed_read_is_never_taken_for_no_title():
    v = run(reporter="NV-MOCK-2699", ict_fail=True)
    assert outcome(v) == "title-read-failed"
    assert reviews("wf_ams_sr_06_1", v) == ["title_read_failed"]


@pytest.mark.parametrize("reporter,side", [("NV-MOCK-2601", "ICT"), ("NV-MOCK-2612", "LC")])
def test_either_inside_wins(reporter, side):
    v = run(reporter=reporter)
    assert outcome(v) == "card"
    assert v["ib_titles"]["rows_derived"][0]["ranked"][0]["source"] == side


@pytest.mark.parametrize("wf_id,source", [("wf_ams_sr_06_1", "ICT"), ("wf_ams_sr_07_1", "LC")])
def test_both_inside_answer_the_chain_order_wins(wf_id, source):
    ranked = run(wf_id, reporter="NV-MOCK-2650")["ib_titles"]["rows_derived"][0]["ranked"][0]
    assert ranked["source"] == source  # ICT Phó phòng / LC Nhân viên (AD-11)


PII_SHEET = {"mau-kh.xlsx": ["Mã KH", "Họ và tên", "SĐT", "Doanh thu"]}
BOD = "NV-MOCK-2691"


def test_reporter_bod_needs_no_confirm_and_no_title():
    v = run(reporter=BOD, sheets=PII_SHEET)
    # #3046: only the Monitor is looked up (the mail's AMS owner line), never the BOD reporter
    assert outcome(v) == "card" and [p["code"] for p in v["ib_people"]["rows_derived"][0]["lookup"]
                                      if p.get("monitor") != 1] == []
    assert v["ib_decide"]["rows_derived"][0]["confirm_line"] == "Không cần confirm: Reporter là BOD."


def test_pii_without_bod_confirm_asks_w1_04_even_for_a_truong_phong():
    v = run(reporter="NV-MOCK-2601", sheets=PII_SHEET,
            comments=[comment("NV-MOCK-2602", "Mình đồng ý")])
    assert outcome(v) == "confirm-missing" and v["ib_w104"] == {"handed": True}
    d = v["ib_decide"]["rows_derived"][0]
    assert d["reply_text"] == ("Nhờ anh/chị [~NV-MOCK-2601] cung cấp thêm confirm của BOD vì yêu cầu "
                               "xuất data này có dữ liệu cá nhân của khách hàng")  # #2936, #3047 R-26


def test_pii_with_a_bod_comment_is_a_card_naming_the_confirmer():
    v = run(reporter="NV-MOCK-2603", sheets=PII_SHEET,
            comments=[comment(BOD, "Đồng ý cho xuất, cf")])
    assert outcome(v) == "card"
    assert v["ib_decide"]["rows_derived"][0]["confirm_line"].startswith(f"Người confirm: {BOD} – ")


def test_a_bod_no_is_not_a_confirm():
    v = run(reporter="NV-MOCK-2603", sheets=PII_SHEET,
            comments=[comment(BOD, "Không đồng ý xuất dữ liệu này")])
    assert outcome(v) == "confirm-missing"


def test_no_pii_reporter_pho_phong_needs_no_confirm():
    v = run(reporter="NV-MOCK-2602")
    assert outcome(v) == "card"
    assert v["ib_decide"]["rows_derived"][0]["confirm_line"] == (
        "Không cần confirm: Reporter có chức danh Phó phòng Tài chính được miễn confirm theo danh sách, "
        "template không có dữ liệu cá nhân.")


def test_no_pii_staff_needs_a_truong_phong_confirm():
    assert outcome(run(reporter="NV-MOCK-2603")) == "confirm-missing"
    v = run(reporter="NV-MOCK-2603", comments=[comment("NV-MOCK-2601", "Ok, xác nhận giúp em")])
    assert outcome(v) == "card"
    assert "Trưởng phòng Kế toán" in v["ib_decide"]["rows_derived"][0]["confirm_line"]
    v = run(reporter="NV-MOCK-2603", comments=[comment("NV-MOCK-2605", "Đồng ý")])  # Trưởng nhóm
    assert outcome(v) == "confirm-missing"
    # #2936: one short sentence from ams_data_export_asks (confirm_tbp), no reason paragraph
    assert v["ib_decide"]["rows_derived"][0]["reply_text"] == (
        "Nhờ anh/chị [~NV-MOCK-2603] cung cấp thêm confirm của Trưởng bộ phận cho yêu cầu này")  # #3047


def test_the_reporter_cannot_confirm_their_own_ticket():
    v = run(reporter="NV-MOCK-2603", comments=[comment("NV-MOCK-2603", "Tôi xác nhận")])
    assert outcome(v) == "confirm-missing"


def test_a_confirm_image_is_valid_without_a_person_check():
    v = run(reporter="NV-MOCK-2603", images={"confirm.png": "Re: xuất data — Đồng ý, A."})
    assert outcome(v) == "card"
    assert v["ib_decide"]["rows_derived"][0]["confirm_line"] == (
        "Confirm bằng ảnh đính kèm trên ticket (confirm.png).")
    # #3046: the Monitor is looked up too (tagged ``monitor``) for the mail's AMS line only
    assert v["ib_people"]["rows_derived"][0]["lookup"] == [
        {"code": "NV-MOCK-2603", "actor": "giamsatmau@example.com"},
        {"code": "giamsatmau", "actor": "giamsatmau@example.com", "monitor": 1}]
    assert [a["filename"] for a in v["ib_mail"]["rows_derived"][0]["mail_attachments"]][-1] == (
        "confirm.png")  # #3046: the confirm image is attached


def test_the_tenant_image_limits_reach_the_download_as_integers():
    facts = run(images={"mau.png": "Mã cửa hàng | Doanh thu"})["ib_facts"]["rows_derived"][0]
    assert (facts["image_max_bytes"], facts["image_max_px"]) == (300000, 1600)


def test_an_image_is_not_a_template_any_more():
    # #3312 R-1: the image's columns are not read for PII; an image-only ticket asks for a template
    v = run(reporter="NV-MOCK-2602", sheets={}, images={"mau.png": "Mã KH | Họ tên | Doanh thu"})
    assert v["ib_template"]["rows_derived"][0]["has_pii"] == 0
    assert outcome(v) == "template-missing"


def test_a_card_outcome_hands_the_mail_built_from_the_chain_template():
    v = run("wf_ams_sr_08_1", reporter="NV-MOCK-2612")
    mail = v["ib_mail"]["rows_derived"][0]
    assert mail["mail_state"] == "ready"
    assert mail["mail_subject"] == ("[Request - Data - THUỐC] Hỗ trợ xuất data "
                                    "Báo cáo doanh thu (mẫu) - tháng 10/2026")  # #3205
    assert mail["attachment_names"] == "mau-xuat.xlsx"
    assert (mail["mail_to"], mail["mail_cc"]) == (["nv.duyet.mau@fpt.com"], ["nv.cc.mau@fpt.com"])
    body = mail["mail_body_html"]
    for part in ("TADS-9001", "Theo cửa hàng, theo tháng"):
        assert part in body
    assert "Không cần confirm" not in body  # #3342-mail: the reason is on the card only
    assert "Không cần confirm" in mail["approval_summary"]
    assert "<th>" in body  # #3046: the template is a table of column names; the file is attached
    assert mail["ref_files"] == ["minio://agentos/t/mau-xuat.xlsx"]  # already a platform ref
    sent = v["ib_mail_send"]["inputs"]["mail"]
    assert sent["to"] == mail["mail_to"] and sent["subject"] == mail["mail_subject"]
    assert sent["approval_summary"].startswith("TADS-9001 · [Request - Data - THUỐC]")
    assert "mau-xuat.xlsx" in sent["approval_summary"]
    assert v["ib_w104"] == {"skipped": True} and reviews("wf_ams_sr_08_1", v) == []

def test_no_recipient_is_mail_config_missing_and_nothing_is_handed():
    v = run(reporter="NV-MOCK-2602", mail_to=[])
    assert outcome(v) == "card"
    assert v["ib_mail"]["rows_derived"][0]["mail_state"] == "mail-config-missing"
    assert v["ib_body_ref"] == v["ib_mail_send"] == {"skipped": True}
    assert reviews("wf_ams_sr_06_1", v) == ["mail_config_missing"]

def test_an_unknown_template_variable_stops_before_any_mail():
    v = run(reporter="NV-MOCK-2602", body_template="<p>{issue_key} {ten_ngan_hang}</p>")
    mail = v["ib_mail"]["rows_derived"][0]
    assert (mail["mail_state"], mail["bad_vars"]) == ("mail-template-invalid", ["{ten_ngan_hang}"])
    assert v["ib_mail_send"] == {"skipped": True}
    assert reviews("wf_ams_sr_06_1", v) == ["mail_template_invalid"]

def _mail_of(**patch) -> dict:
    """ib_mail on the scripted run's resolved row, with ``patch`` applied to the row."""
    from services.runtime.executor import _resolve_value

    step = _steps("wf_ams_sr_06_1")["ib_mail"]
    row = _resolve_value(step["inputs"]["rows"][0], run(reporter="NV-MOCK-2602"), fail_loud=True)
    chains = patch.pop("chains", None)
    row.update(patch)
    for r in row["chains"]:
        r.update(chains or {})
    return _derive(step, row)

def test_the_issue_link_is_built_from_jira_self_after_escaping():
    mail = _mail_of(self="https://jira.mock.test/rest/api/2/issue/10001")
    url = "https://jira.mock.test/browse/FADS-9001"
    assert mail["ticket_href"] == url
    assert f'<a href="{url}">{url}</a>' in mail["mail_body_html"]  # #3205: the URL shows
    assert f"Link ticket: {url}" in mail["approval_summary"]

@pytest.mark.parametrize("self_", [None, "", "ftp://jira.mock.test/x", "javascript:alert(1)"])
def test_a_missing_or_non_http_self_falls_back_to_the_key_without_error(self_):
    mail = _mail_of(self=self_)
    assert mail["ticket_href"] == "" and "<a " not in mail["mail_body_html"]
    assert "Ticket: FADS-9001<br>" in mail["mail_body_html"]
    assert "Link ticket" not in mail["approval_summary"] and mail["mail_state"] == "ready"

def test_a_self_with_markup_never_reaches_the_link():
    mail = _mail_of(self='https://jira.mock.test"><script>alert(1)</script>/rest')
    assert mail["ticket_href"] in ("", "https://jira.mock.test/browse/FADS-9001")
    assert "<script>" not in mail["mail_body_html"]

def test_the_whole_text_is_escaped_markup_in_a_template_or_a_value_is_shown_not_run():
    mail = _mail_of(summary='Doanh thu <script>alert("x")</script>\r\n{reporter}',
                    chains={"mail_subject_template": "[AMS] {summary}",
                            "mail_body_template": "<b>{summary}</b>\nDòng hai {issue_link}"})
    body = mail["mail_body_html"]
    assert "<script>" not in body and "<b>" not in body
    assert "&lt;b&gt;" in body and "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in body
    assert "<br>\n" in body  # line breaks kept
    assert "\r" not in mail["mail_subject"] and "\n" not in mail["mail_subject"]
    assert "{reporter}" in mail["mail_subject"]  # a value is never re-read as a variable

# ── rule lấy data (orchestrator option b): hand-off value, else the canonical W1 extraction ──
def test_the_rule_is_read_with_the_canonical_w1_extraction_step():
    step = _steps("wf_ams_sr_07_1")["ib_rule_extract"]
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    detect = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01"
                  for s in w["definition"]["steps"] if s["id"] == "s02_detect")
    assert step["skill_ref"] == detect["skill_ref"] == {"skill_id": "ams_use_case_detect",
                                                         "version": "1.2.0"}
    assert step["depends_on"] == ["ib_facts"]
    assert "ib_rule_extract" in _steps("wf_ams_sr_07_1")["ib_mail"]["depends_on"]
    rule = next(i for i in _wf("wf_ams_sr_07_1")["definition"]["inputs"]
                if i["name"] == "export_rule")
    assert rule.get("handoff_only") is True and not rule.get("required")


def test_a_handed_rule_wins_and_no_model_is_asked():
    v = run(reporter="NV-MOCK-2602", rule_found="Theo kho")
    assert v["ib_rule_extract"] == {"skipped": True}
    assert "+ Theo cửa hàng, theo tháng<br>" in v["ib_mail"]["rows_derived"][0]["mail_body_html"]


def test_without_a_handed_rule_the_ticket_text_is_extracted():
    v = run(reporter="NV-MOCK-2602", export_rule=None, rule_found="Theo kho, theo quý",
            description="Rule lấy data: theo kho, theo quý.")
    assert v["ib_rule_extract"]["document"] == ("Xin xuất dữ liệu doanh thu (mẫu)\n"
                                                "Rule lấy data: theo kho, theo quý.")
    assert "+ Theo kho, theo quý<br>" in v["ib_mail"]["rows_derived"][0]["mail_body_html"]


def test_an_empty_extraction_says_see_the_ticket():
    v = run(reporter="NV-MOCK-2602", export_rule="", rule_found="")
    assert v["ib_rule_extract"] != {"skipped": True}
    assert "+ (xem ticket)<br>" in v["ib_mail"]["rows_derived"][0]["mail_body_html"]


def test_a_run_that_is_not_ready_extracts_nothing():
    assert run(monitor="", export_rule=None)["ib_rule_extract"] == {"skipped": True}


def test_lint_user_text_is_clean():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_user_text import user_text_hits

    assert [user_text_hits(w) for w in _pack()["workflows"]] == [[], [], [], []]
