"""SR-23.3 data and end-to-end offline contracts for the standard AMS flow."""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from services.tests._golden_fake_engine import (
    GoldenEngine,
    GoldenMocks,
    compile_workflows,
    run_golden,
)
from services.tests.test_ams_2126_sr231_pack import _platform_evidence_filenames

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
FRAGMENT = PACKS / "authoring/fragments/wf_ams_sr_23_3.json"
GOLDEN = Path(__file__).parent / "fixtures/workflow_golden/wf_ams_sr_23_3.jsonl"
WF, TENANT = "wf_ams_sr_23_3", "fptshop"
FOUND = "c_issued_number_and_date_match"
ABSENT = "sr233_structured_absence"
REPORT = "s03c_evidence"
CONCLUSION, REPLY = "s03e_handoff", "s03f_reply_handoff"
READ = "s01a_get_order_check_snapshot"
OFFICIAL = "s02a_get_einvoice_by_trans_code"
TEMPORARY = "s02b_get_temp_einvoice_by_trans_code"
DETECT = "outputs.s03a_detect.decisions.0.check_id"
FIELDS = ("order_code", "time", "invoice_info", "user", "goal")
FOUND_VERDICTS = {"order_not_completed", "einvoice_not_read", "mismatch_found",
                  "einvoice_temp_only", "einvoice_issued", "einvoice_not_compared",
                  "einvoice_issued_unchecked"}


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _wf(pack, wf_id=WF):
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(wf_id=WF):
    return {s["id"]: s for s in _wf(_load(W2), wf_id)["definition"]["steps"]}


def _table(name):
    return next(t for p in (W1, W2) for t in _load(p)["tables"] if t["name"] == name)


def _required_rows():
    return [r for r in _table("ams_required_fields")["rows"] if r["use_case"] == "SR-23.3"]


def _cases(path=GOLDEN):
    return {case["id"]: case for case in map(json.loads, path.read_text().splitlines()[1:])}


def _records(run, step, output="rows_derived"):
    table = run["outputs"][step][output]
    return table["records"] if isinstance(table, dict) else table


def _run_case(name, definitions, *, initiator="finance.lead", edit_issue=None, ledger=()):
    case = _cases()[name]
    header = json.loads(GOLDEN.read_text().splitlines()[0])["golden_config"]
    mocks = GoldenMocks(header["mock_servers"])
    for server, records in case["mock"].get("records", {}).items():
        if server == "jira" and edit_issue:
            edit_issue(records[0]["outputs"]["jira_get_issue"])
        mocks.state(server).seed_records(records)
    for server, fixtures in case["mock"].get("fixtures", {}).items():
        for tool, mode in fixtures.items():
            mocks.state(server).set_mode(tool, mode)
    if ledger:
        mocks.state("agentos-tool-invocations").seed_records(list(ledger))
    engine = GoldenEngine(definitions, mocks, tenant=TENANT)
    with _platform_evidence_filenames():
        response = engine._start({"workflow_id": f"{WF}.{TENANT}",
                                  "inputs": case["trigger"]["inputs"]}, initiator)
    assert response.status_code == 200, response.text
    return engine, engine.runs[response.json()["run_id"]]


def test_the_finished_workflow_is_the_fragment():
    pack = _load(W2)
    overlay = _load(PACKS / "authoring/ams-w2-order-payment-investigation.json")["pack"]
    assert _load(FRAGMENT)["workflow"] == _wf(pack)
    assert pack["deployment"]["workflow_tenants"][WF] == ["fptshop"]
    assert f"workflow:{WF}" in pack["intent_labels"]
    assert pack["pack_version"] == overlay["pack_version"] == "0.7.53"  # #2912
    overlay_table = next(t for t in overlay["tables"] if t["name"] == "ams_w2_conclusions")
    assert [r for r in overlay_table["rows"] if r["use_case"] == "SR-23.3"] == [
        r for r in _table("ams_w2_conclusions")["rows"] if r["use_case"] == "SR-23.3"
    ]
    assert overlay_table["version"] == "1.59.0"


def test_the_published_version_is_rebound_when_its_required_field_rows_change():
    # W1 ships the rows. W2 publishes a copy into this workflow version.
    rows = _required_rows()
    assert tuple(r["field"] for r in rows) == FIELDS
    assert {r["source"] for r in rows} == {"text"}
    digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    assert (digest, _wf(_load(W2))["version"]) == ("958e502c89a47a3b", "1.4.0")  # #3342: + empty column model_find (was 91d755952cce2cb2); #3109: sentence user/goal and individual asks (was 95c081615078fba9); #2922: + empty columns ask_alt / ask_alt_when (was 0649738d70e2f354); #2086: every row carries `tier` now (was bbbe00a7be789a0e, 1.2.1)


def test_neighbouring_use_cases_keep_their_required_rows_and_versions():
    rows = _table("ams_required_fields")["rows"]
    pack = _load(W2)
    for use_case, digest, version in (
        ("SR-23.1", "cb4510c078ee9a0f", "1.1.1"),  # #2922: + ask_alt columns (was f7bc783d1ef1e4f2); #2086: + column tier (was 2e706f0993e601f3, 1.1.1)
        ("SR-23.2", "07018aafcd6c8392", "1.5.0"),  # #2922 + #2912: ask_alt columns, 1.5.0 (was bbaa2ac24a7c8a0b, 1.3.11); #2646: 1.3.11 (− user row, AMS FB-0022; − giờ chốt đơn); was adeba0299693928a, 1.3.9; #2630: 1.3.9 (bare KM-dddd-ddd, promo_code row); was 71c7206b21a13310, 1.3.8; #2567: 1.3.8 (comment copy, rows unchanged); was bb3ebfc985b10744, 1.3.7
    ):
        bound = [r for r in rows if r["use_case"] == use_case]
        actual = hashlib.sha256(json.dumps(bound, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
        workflow = _wf(pack, f"wf_ams_{use_case.lower().replace('-', '_').replace('.', '_')}")
        assert (actual, workflow["version"]) == (digest, version)


def test_each_lookup_uses_the_monitor_read_from_jira():
    from services.runtime.step_for_each import child_step

    pack = _load(W2)
    strategies = _wf(pack)["definition"]["mcp_server_strategies"]
    assert strategies == {"ict-order-read": "item_actor_sso", "ict-einvoice-read": "item_actor_sso"}
    assert {s["server_key"]: s["token_strategy"] for s in pack["mcp_servers"]
            if s["server_key"] in strategies} == {key: "user" for key in strategies}
    definitions = compile_workflows(pack, TENANT)
    steps = {s["id"]: s for s in definitions[f"{WF}.{TENANT}"].definition["steps"]}
    sales = {s["id"] for s in steps.values() if s.get("activity") == "mcp_call"
             and s["inputs"]["server"] in strategies}
    assert sales == {READ, OFFICIAL, TEMPORARY}
    _, run = _run_case("e_completed_temp_only", definitions, initiator="other.user@mock.example")
    (order,) = _records(run, "s00b_ticket_facts")[0]["lookup"]
    (invoice,) = _records(run, "s01b_order_facts")[0]["inv_lookup"]
    for sid, record in ((READ, order), (OFFICIAL, invoice), (TEMPORARY, invoice)):
        assert run["outputs"][sid]["succeeded"] == 1
        child = child_step(steps[sid], 0, record)
        assert child["inputs"]["_item_actor_sub"] == "monitor.mau23@mock.example"
        assert set(child["inputs"]["arguments"]) == {"orderCode"}
    engine, run = _run_case("sr233_no_monitor", definitions)
    assert run["status"] == "degraded", run["error"]
    assert run["outputs"][READ]["count"] == 0
    assert all(engine.mocks.state(s).stats()["calls"] == {} for s in strategies)


def test_the_sales_calls_and_table_rows_have_one_source():
    pack = _load(W2)
    calls = {w["id"] for w in pack["workflows"] for s in w["definition"]["steps"]
             if (s.get("skill_ref") or {}).get("skill_id", "").startswith("mcp_ict_einvoice_read_")}
    assert calls == {WF}
    assert all(len(pattern) <= 200 and re.compile(pattern) for r in _required_rows()
               for pattern in [r["pattern"]])
    rows = {r["conclusion"]: r for r in _table("ams_w2_conclusions")["rows"]
            if r["use_case"] == "SR-23.3"}
    assert set(rows) == FOUND_VERDICTS | {"order_not_found"}
    for verdict, row in rows.items():
        assert row["project"] == "FADS" and row["assignee"] == row["epic"] == ""
        assert (row["pl"], row["team"]) == (("ICT1", "ict") if verdict in FOUND_VERDICTS else ("", ""))
        assert row["requester_reply_result"] and row["requester_reply_cause"]


def test_w1_hands_only_the_ticket_envelope_monitor_and_text_order():
    send = next(s for s in _wf(_load(W1), "wf_ams_w1_01")["definition"]["steps"]
                if s["id"] == "s07c_order_action")
    handed = send["params"]["handoff_inputs"]
    assert set(handed) == {"issue_key", "project_key", "issue_type", "order_code", "monitor"}
    assert handed["order_code"] == "${s03r_required_values.rows_derived.0.values.order_code?}"  # #3354: optional, UC reads its own code
    own = {i["name"]: i for i in _wf(_load(W2))["definition"]["inputs"] if not i.get("handoff_only")}
    assert set(own) - set(handed) == {
        "expected_invoice_date", "expected_invoice_number", "requester_goal", "shop_code",
    }
    assert _steps()["s00r_required"]["inputs"]["rows"][0]["provided"] == {
        "order_code": "${s00g_order_guard.rows_derived.0.order_code?}"}
    assert _steps()["s00l_line_values"]["inputs"]["rows"][0]["supplied"] == ""
    assert _steps()["s00r_required"]["skill_ref"] == {"skill_id": "ams_ticket_required_check", "version": "1.2.0"}


def test_sr_02_1_no_longer_reads_or_states_the_einvoice():
    wf = _wf(_load(W2), "wf_ams_sr_02_1")
    assert "ict-einvoice-read" not in json.dumps(wf["definition"])
    assert "hóa đơn điện tử" not in wf["description"].lower()
    reply = next(d for s in wf["definition"]["steps"] for d in (s.get("params") or {}).get("derivations") or []
                 if d.get("as") == "reply")["expr"]
    assert "«Check log cấp phát hoá đơn điện tử»" in reply and "einvoice" not in reply


def test_chat_result_tables_fit_the_card():
    from services.runtime.ai.chat_card_run_result import (
        CHAT_RESULT_MAX_COLUMNS, CHAT_RESULT_MAX_ROWS, CHAT_RESULT_MAX_TABLES)

    result = _wf(_load(W2))["definition"]["result_steps"]
    assert len(result) <= CHAT_RESULT_MAX_TABLES
    assert all(len(r["columns"]) <= CHAT_RESULT_MAX_COLUMNS for r in result)
    _, run = _run_case(FOUND, compile_workflows(_load(W2), TENANT))
    assert len(_records(run, "s02f_check_table", "rows_templated")) <= min(4, CHAT_RESULT_MAX_ROWS)


def test_invoices_are_compared_only_when_the_ticket_names_a_unique_value():
    definitions = compile_workflows(_load(W2), TENANT)
    for name, wanted in (
        (FOUND, ("201", "04/11/2026", 2, 0)),
        ("d_number_mismatch", ("0000999", "04/11/2026", 2, 1)),
        ("c3_chat_number_and_date", ("", "", 0, 0)),
        ("d9_date_only_ticket_unreadable_invoice_date_not_compared", ("", "05/11/2026", 0, 0)),
    ):
        _, run = _run_case(name, definitions)
        row = _records(run, "s02e_einvoice_facts")[0]
        assert tuple(row[k] for k in ("asked_no", "asked_date_text", "compared", "mismatches")) == wanted, name

    def edit(issue):
        issue["description"] += "\nSố hóa đơn: 0000002 ngày 05/11/2026"

    _, run = _run_case(FOUND, definitions, edit_issue=edit)
    assert _records(run, "s00b_ticket_facts")[0]["asked_no"] == ""
    assert _records(run, "s00b_ticket_facts")[0]["asked_date_text"] == ""
    assert _records(run, "s02e_einvoice_facts")[0]["compared"] == 0

    def ticket_invoice(issue):
        lines = issue["description"].splitlines()
        lines[2] = "Thông tin hóa đơn điện tử: HĐĐT 0000201 ngày 31/02/2026"
        issue["description"] = "\n".join(lines)

    _, run = _run_case(FOUND, definitions, edit_issue=ticket_invoice)
    fact = _records(run, "s00b_ticket_facts")[0]
    assert (fact["asked_no"], fact["asked_date_text"]) == ("0000201", "")
    assert _records(run, "s02e_einvoice_facts")[0]["compared"] == 1


def test_confirmed_absence_is_distinct_from_denial_empty_and_wrong_order():
    definitions = compile_workflows(_load(W2), TENANT)
    for name, verdict, hand in (
        (ABSENT, "order_not_found", REPLY),
        ("sr233_monitor_denied", "lookup_denied", None),
        ("b2_order_empty", "lookup_error", None),
        ("sr233_wrong_order_returned", "lookup_error", None),
        (FOUND, "einvoice_issued", CONCLUSION),
    ):
        engine, run = _run_case(name, definitions)
        assert _records(run, "s03a_detect", "decisions")[0]["check_id"] == verdict
        assert {CONCLUSION, REPLY} & set(run["outputs"]) == ({hand} if hand else set()), name
        assert not engine.mocks.state("jira").stats()["writes"]
        if hand == REPLY:
            reply = run["outputs"][REPLY]
            assert reply["target_workflow"] == "wf_ams_w1_04"
            assert reply["inputs"]["keep_status"] is True
            assert reply["inputs"]["greeting"] == "Chào anh/chị [~nv.mau23],"
            assert not {"pl", "assignee", "assignee_team", "epic"} & set(reply["inputs"])
        if verdict == "lookup_denied":
            assert run["error"] == "Tài khoản Monitor chưa được phép tra cứu ở đơn vị này"


def test_conclusion_needs_a_joined_row_and_an_actual_png_receipt():
    definitions = compile_workflows(_load(W2), TENANT)
    engine, run = _run_case(FOUND, definitions)
    report = run["outputs"][REPORT]["report"]
    sent = run["outputs"][CONCLUSION]["inputs"]
    assert sent["evidence_ref"] == report["ref"]
    assert sent["evidence_filename"] == report["deliverables"][0]["filename"]
    assert re.fullmatch(r"FADS-\d+-evidence-run_[0-9a-f]{16}[.]png", sent["evidence_filename"])
    evidence = engine.step_inputs[(run["run_id"], REPORT)]
    assert evidence["source_note"] == "Dữ liệu từ hệ thống bán hàng · giờ Việt Nam"
    assert not re.search(r"aegis|ict-order-read|UTC\+7", str(evidence), re.I)

    execute = GoldenEngine._execute
    for defect in ("report", "ref", "filename", "renderer"):
        def broken(engine, run, state, step):
            if step["id"] == REPORT and defect == "renderer":
                raise RuntimeError("renderer unavailable")
            out = execute(engine, run, state, step)
            if step["id"] == REPORT:
                if defect == "report":
                    out.pop("report")
                elif defect == "ref":
                    out["report"].pop("ref")
                else:
                    out["report"]["deliverables"][0].pop("filename")
            return out

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(GoldenEngine, "_execute", broken)
            _, stopped = _run_case(FOUND, definitions)
        assert stopped["status"] == ("failed" if defect == "renderer" else "degraded"), defect
        assert not {CONCLUSION, REPLY} & set(stopped["outputs"]), defect

    pack = _load(W2)
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    table["rows"] = [r for r in table["rows"] if (r["use_case"], r["conclusion"]) != ("SR-23.3", "einvoice_issued")]
    _, stopped = _run_case(FOUND, compile_workflows(pack, TENANT))
    assert stopped["status"] == "degraded"
    assert not {REPORT, CONCLUSION, REPLY} & set(stopped["outputs"])


def test_compiled_handoffs_version_by_requester_content_and_keep_one_card():
    from services.runtime.executor import _resolve_value
    from services.runtime.triggers.workflows import handoff_payload

    definitions = compile_workflows(_load(W2), TENANT)
    steps = {s["id"]: s for s in definitions[f"{WF}.{TENANT}"].definition["steps"]}
    expected = {
        CONCLUSION: ("conclusion", ["assignee_team", "pl", "monitor", "reply_cause", "reply_result"]),
        REPLY: ("reply", ["result", "cause", "requester_action"]),
    }
    for name, step in ((FOUND, CONCLUSION), (ABSENT, REPLY)):
        engine, run = _run_case(name, definitions)
        vars_ = engine._state[run["run_id"]]["vars"]
        args = _resolve_value(steps[step]["inputs"], vars_, fail_loud=True)
        payload = handoff_payload(steps[step], args, run_id=run["run_id"])
        suffix, keys = expected[step]
        assert payload["item_key"] == f"{vars_['issue_key']}:{suffix}"
        assert payload["item_version"].startswith("sha256:")
        assert payload["single_card"] and payload["business_keys"] == keys

    def version(edit=None, ledger=()):
        _, run = _run_case(FOUND, definitions, edit_issue=edit, ledger=ledger)
        return _records(run, "s00v_requester_version")[0]["version"]

    when = "2026-11-29T12:00:00.000+0700"
    issue = _cases()[FOUND]["trigger"]["inputs"]["issue_key"]
    ledger = {"tenant_id": TENANT, "status": "succeeded", "tool_name": "jira_add_comment",
              "request_redacted": {"issue_key": issue}, "response_redacted": {"created": when, "id": "98501"}}

    def comment(ticket, author):
        ticket.update(updated=when, comments=[{"author": author, "created": when, "body": "Bổ sung thông tin."}])

    def triage(ticket):
        comment(ticket, "agentos")
        ticket.update(assignee="nv.mau99", priority="High", labels=["reviewed"],
                      attachments=[{"filename": f"{issue}-evidence-run_0123456789abcdef.png"}])

    original = version()
    assert version(triage, [ledger]) == original
    assert version(lambda ticket: comment(ticket, ticket["reporter"])) != original
    assert version(lambda ticket: ticket.update(status="8. Re-Open", updated=when)) == f"{original}@{when}"


def test_recorded_order_timeout_blocks_the_parent_fallback_at_start_handoff():
    from services.runtime.activities import handoff
    from services.runtime.triggers.targets import SpawnRefused
    from services.runtime.specs import no_handback
    from services.runtime.triggers.workflows import handoff_payload

    definitions = compile_workflows(_load(W2), TENANT)
    engine, run = _run_case("sr233_order_timeout", definitions)
    assert _records(run, "s03a_detect", "decisions")[0]["check_id"] == "lookup_error"
    assert not {CONCLUSION, REPLY} & set(run["outputs"])
    assert engine.faults.rows[0]["step_id"] == f"{READ}[0]"
    w1 = compile_workflows(_load(W1), TENANT)["wf_ams_w1_01.fptshop"].definition["steps"]
    order_lane = next(s for s in w1 if s["id"] == "s07c_order_action")
    fallback = deepcopy(order_lane["inputs"]["on_no_handback"])
    fallback.update(when=True, item_key="FADS-97003:conclusion")
    fallback["handoff_inputs"] = {"issue_key": "FADS-97003", "project_key": "FADS",
                                  "issue_type": "Support Request", "monitor": "70480", "no_conclusion": True}
    step, hand = no_handback.tail_handoff(no_handback.stamp(fallback), status=run["status"],
                                        error=run["error"], results=run["outputs"])
    payload = handoff_payload(step, hand, run_id=run["run_id"])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(handoff, "_run_row", lambda store, run_id: {"tenant_id": TENANT, "status": "degraded"})
        with pytest.raises(SpawnRefused) as caught:
            handoff.start_handoff(engine.faults, payload)
    assert caught.value.code == "SystemFaultHeld"
    assert engine.faults.held and not engine.mocks.state("jira").stats()["writes"]


def test_the_broken_golden_differs_only_in_the_verdict_and_fails():
    definitions = compile_workflows(_load(W2), TENANT)
    golden = GOLDEN.with_name("wf_ams_sr_23_3_broken.jsonl")
    (case,) = _cases(golden).values()
    valid = _cases()[case["id"]]
    assert case["expect"]["decisions"][DETECT] != valid["expect"]["decisions"][DETECT]
    case["expect"]["decisions"][DETECT] = valid["expect"]["decisions"][DETECT]
    assert case == valid
    with TemporaryDirectory(dir=ROOT) as tmp, _platform_evidence_filenames():
        rc, scores, _ = run_golden(golden, Path(tmp), definitions, tenant=TENANT)
    assert rc == 1
    assert [f["path"] for f in scores["cases"][0]["failed_fields"]] == [DETECT]


ORDER = "314381061191793593393161"
TIME = "Thời gian tạo, hoàn tất đơn hàng:"
INVOICE = "Thông tin hóa đơn điện tử:"
USER = "Mã user thao tác:"
GOAL = "Mong muốn: kiểm tra giúp thời gian xuất hoá đơn điện tử của đơn hàng"
TEMPLATE = (
    f"Số đơn hàng: {ORDER}\n{TIME} 25/11/2026 10:20; 11:30\n"
    f"{INVOICE} chưa thấy hóa đơn điện tử trên hệ thống\n{USER} 106119\n{GOAL}"
)


def test_required_check_accepts_the_ams_template_and_review_vectors():
    from services.tests.test_ams_2554_sr233_order_lookup import ticket_required_check

    sample = TEMPLATE.splitlines()
    # Expected bits follow the table order: order, time, invoice, employee, expected outcome.
    vectors = {
        # An order number counts only beside an ORDER label (coordinator decision, fix round 1).
        "10000": [
            sample[0], f"Số đơn hàng : {ORDER}", f"*Số đơn hàng:* {ORDER}", f"Mã đơn hàng #{ORDER}",
            f"Đơn hàng số {ORDER}.", f"Số đơn hàng - {ORDER}",
            f"Mã đơn hàng = {ORDER}", f"Số đơn hàng:\t{ORDER}", f"Số đơn giao dịch: {ORDER}",
            f"Mã SO {ORDER}", f"Số SO: {ORDER}", f"Em gửi mã đơn ạ: {ORDER}", f"Số đơn hàng (SO): {ORDER}",
            f"• Số đơn hàng: {ORDER}", f"1. Số đơn hàng: {ORDER}", f"- *Mã đơn:* {ORDER}",
            f"Số đơn hàng: {{color:#172b4d}}{ORDER}{{color}}", f"SỐ ĐƠN HÀNG: {ORDER}",
        ],
        "01000": [
            f"{TIME} {value}" for value in (
                "25/11/2026 10:20; 11:30", "25/11/2026 10:20 - 11:30", "10:20 và 25/11/2026 11:30",
                "lúc 10:20, 11:30", "25/11/2026 10h20; 11h30", "25/11/2026 10:20; 11:30.",
                "25/11/26 10:20; 11:30", "10:20 25/11/2026; 11:30",
                # The corrected design treats time as descriptive.
                "25/11/2026 10:20", "25/11/2026 10:20; 29:30", "31/12",
            )
        ] + [
            f"{INVOICE}\n{sample[1]}", "Thời gian tạo đơn: 25/11/2026 10:20 đến 11:30",
            "Thời gian tạo đơn: 25/11/2026 10:20\nThời gian hoàn tất: 25/11/2026 11:30",
            "Thời gian tạo: 10:20, hoàn tất: 11:30",
        ],
        "00100": [
            f"{INVOICE} {value}" for value in (
                "chưa thấy hóa đơn điện tử trên hệ thống", "0000123", "số 0000123 ngày 25/11/2026",
                "0000123 / ký hiệu C26TYY", "số 0000123 ký hiệu C26TYY ngày 25/11/2026",
                "khách báo chưa nhận được hóa đơn", "hóa đơn bị lỗi", "chưa có hóa đơn điện tử, khách yêu cầu xuất",
                "hóa đơn chưa được xuất", "xuất sai tên công ty", "đang chờ xuất", "HĐĐT 0000123", "0000123 lần",
            )
        ] + [
            "Số HĐ 0000123", "Số hóa đơn 0000123 ngày 25/11/2026",
            "HĐĐT chưa xuất", "Hóa đơn đã có", "HĐĐT 0000123",
            f"Mã hóa đơn: {ORDER}", f"Số hóa đơn: {ORDER}", f"Mã hóa đơn:\n{ORDER}", f"*Mã hóa đơn:*\n{ORDER}",
            # The invoice line is invoice content only: it never doubles as the order number.
            f"Thông tin hóa đơn điện tử: Số: {ORDER}", f"Thông tin hóa đơn điện tử: mã HĐĐT {ORDER} / số: {ORDER}",
            f"{INVOICE} Sai tên công ty: phải là Công ty CP ABC", f"{INVOICE} số 0000123 ngày 25/11/2026, ký hiệu C26TYY",
            "• Thông tin hóa đơn điện tử: HĐĐT 0000123", "1. Thông tin hóa đơn điện tử: chưa xuất",
        ],
        "00010": [
            f"{USER} {value}" for value in (
                "106119", "VanLTB8", "106119 (thu ngân)", "106119 và 106120",
                "106119, 106120", "106119 - Nguyễn Văn A",
            )
        ] + ["Mã NV thao tác: 106119", "Mã nhân viên thao tác: 106119", f"- {USER} nv_mock_011",
             "Mã user thao tác tạo / hoàn tất đơn: 106119", "• Mã user thao tác: 106119",
             "2. Mã user thao tác: VanLTB8"],
        "00001": [
            GOAL, "- Mong muốn: check HĐĐT ạ", "Đề nghị: kiểm tra giúp thời gian xuất HĐĐT",
            "Mong muốn: chưa rõ",
        ],
        "11111": [TEMPLATE, TEMPLATE.replace(sample[2], f"{INVOICE} 0000123"),
                  *(("\n".join(prefix + line for line in sample)) for prefix in ("• ", "1. ", "- ", "* ")),
                  TEMPLATE.replace(sample[0], f"Em gửi mã đơn ạ: {ORDER}")],
        "11110": ["\n".join((*sample[:4], "Mong muốn:", "Chào anh/chị")),
                  "\n".join((*sample[:4], "Mong muốn:", "Dear anh chị"))],
        "01111": ["\n".join(("Số đơn hàng:", *sample[1:]))],
        "10100": [f"{sample[0]}\nSố hóa đơn: {ORDER[:-1]}2"],
        "00000": [
            "Mong muốn: cảm ơn", "Mong muốn: kiểm tra giúp",  # #3109: a courtesy alone supplies no goal
            f"Số đơn hàng:\n{TIME}\n{INVOICE}\n{USER}\nMong muốn:",
            "Mã đơn 31/12", "Số hóa đơn:\nNgày hóa đơn:", f"{USER} {ORDER}",
            f"{USER} 2024-11-02", "Liên hệ nv 0912345678", f"{USER} VanLTB",
            f"{INVOICE} ký hiệu:", "Hoá đơn này so với đơn trước", "Hoá đơn đa số khách lấy",
            "Hoá đơn đã cộng dồn", "Mã đơn … mong muốn: tìm ai sửa",
            "Số đơn hàng: 1234567890123456789", "Số đơn hàng: 31438106119179359339316789",
            f"Mã giao dịch: {ORDER}", "Mã tra cứu: 31438106119179359339316789",
            # Digits without an order label, or after another label, are never an order.
            ORDER, f"Số đơn hàng:\n{ORDER}", f"Check đơn {ORDER}", f"Đơn {ORDER}", f"Số ĐH: {ORDER}", f"SO: {ORDER}",
            f"Mã vận đơn: {ORDER}", f"Mã giao dịch đơn hàng: {ORDER}",
            f"Mã giao dịch gốc, không phải đơn: {ORDER}", f"Số điện thoại: {ORDER}",
            f"Mã tra cứu trên email:\n{{code}}\n{ORDER}\n{{code}}",
        ],
    }
    required = _required_rows()
    checks = [(text, expected) for expected, group in vectors.items() for text in group]
    rows = [dict(use_case="SR-23.3", required=required, provided={}, description=text,
                 summary="", comments=[], attachments=[], agent_comment_times=[]) for text, _ in checks]
    for (text, expected), actual in zip(checks, ticket_required_check(rows), strict=True):
        assert "".join(map(str, actual["present"])) == expected, text


def test_the_requester_question_does_not_supply_fields_or_route_keywords():
    from services.runtime.specs.expr_text import _fold_text, _regex_match
    from services.tests.test_ams_2077_sr223_routing import _derived

    golden = GOLDEN.with_name("wf_ams_w1_01.jsonl")
    ask = _cases(golden)["sr233_ask_once"]["expect"]["decisions"]["outputs.s05a_ask_text.rows_derived.0.body"]
    for text in (_required_rows()[0]["ask"], ask):
        for project in ("FADS", "TADS", "VADS", "LADS", "ADS247"):
            assert _derived(f"{project}-1", text)["kw_hit_rules"] == []
        # TADS-68538: only a text row's pattern is a regex (an image row's pattern is a minimum image count)
        assert not any(_regex_match(_fold_text(text), r["pattern"])
                       for r in _table("ams_required_fields")["rows"] if r["pattern"] and r["source"] == "text")
        assert not _regex_match(_fold_text(text), _required_rows()[0]["pattern"])


def test_w1_offline_scanner_asks_once_then_dispatches_a_requester_order():
    from services.tests.test_ams_w1_access_confirmation import _model

    from services.tests._golden_fake_engine import run_golden_by_tenant

    golden = GOLDEN.with_name("wf_ams_w1_01.jsonl")
    header, *lines = golden.read_text().splitlines()
    cases = [line for line in lines if json.loads(line)["id"].startswith("sr233_")]
    with TemporaryDirectory(dir=ROOT) as tmp:  # each case runs in its own tenant
        results = run_golden_by_tenant([header, *cases], Path(tmp), _load(W1), model=_model)
    assert "fptshop" in results
    for rc, scores, _ in results.values():
        assert rc == 0 and scores["metrics"]["decision_strict"] == 1, [
            case for case in scores["cases"] if not case["strict"]
        ]


def test_ams_approval_gates_the_conclusion_attachment_and_absence_reply():
    from services.tests.test_s1_w1_pack import _model

    w2 = compile_workflows(_load(W2), TENANT)
    w1 = compile_workflows(_load(W1), TENANT)
    for name, hand, approval_step in (
        (FOUND, CONCLUSION, "s05c_conclusion_approval"),
        (ABSENT, REPLY, "s03_approval"),
    ):
        _, child = _run_case(name, w2, edit_issue=lambda issue: issue.update(monitor_name="70480"))
        sent = child["outputs"][hand]
        defs = GOLDEN.with_name(sent["target_workflow"] + ".jsonl")
        config = json.loads(defs.read_text().splitlines()[0])["golden_config"]
        issue = _cases()[name]["mock"]["records"]["jira"][0]
        ticket = issue["outputs"]["jira_get_issue"]
        ticket.update(status="0. OPEN", monitor_name="70480", issuetype="Support Request",
                      created="2026-11-27T08:00:00.000+0700", updated="2026-11-27T09:00:00.000+0700",
                      priority="Medium")
        for decision in ("rejected", "approved"):
            mocks = GoldenMocks(config["mock_servers"])
            for server in ("jira", "jira-requester-read"):
                mocks.state(server).seed_records([issue])
            engine = GoldenEngine(w1, mocks, tenant=TENANT, model=_model)
            response = engine._start({
                "workflow_id": f"{sent['target_workflow']}.{TENANT}",
                "inputs": {**sent["inputs"], "_handoff": {"parent_run_id": child["run_id"]}},
            }, "finance.lead")
            assert response.status_code == 200, response.text
            run = engine.runs[response.json()["run_id"]]
            assert len(run["approvals"]) == 1, (name, run["status"], run["error"])
            (approval,) = run["approvals"]
            assert approval["step_id"] == approval_step
            assert approval["approver_role"] == "ams.approver"
            assert not mocks.state("jira-write").stats()["writes"]
            assert not mocks.state("jira-files-write").stats()["writes"]

            approved = engine._decide(approval["approval_id"], {"status": decision}, "ams.approver")
            assert approved.status_code == 200 and run["status"] == "succeeded", run["error"]
            if decision == "rejected":
                assert not mocks.state("jira-write").stats()["writes"]
                assert not mocks.state("jira-files-write").stats()["writes"]
            elif hand == CONCLUSION:
                assert run["outputs"]["s06ka_jira_add_attachment"]["succeeded"] == 1
                fields = _records(run, "s02e_transform")[0]["fields"]
                assert fields["assignee"] == {"name": "VanLTB8"}
                reply = run["outputs"]["s08k_reply_handoff"]
                assert reply["target_workflow"] == "wf_ams_w1_04.fptshop"
                assert reply["inputs"]["result"] == sent["inputs"]["reply_result"]
            else:
                assert run["outputs"]["s04_jira_add_comment"]
                assert not mocks.state("jira-write").stats()["calls"].get("jira-write.jira_transition")


def test_a_missing_required_table_cannot_start_a_sales_read():
    pack = _load(W2)
    gate = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s00r_required")
    gate["inputs"]["rows"][0]["required"] = []
    engine, run = _run_case(FOUND, compile_workflows(pack, TENANT))
    assert _records(run, "s03a_detect", "decisions")[0]["check_id"] == "missing_info"
    assert run["outputs"][READ]["count"] == 0
    for server in ("ict-order-read", "ict-einvoice-read"):
        assert not engine.mocks.state(server).stats()["calls"]
