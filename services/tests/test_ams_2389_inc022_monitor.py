"""#2389 — wf_ams_inc_02_2 1.1.0 against docs/ams-e2e-flow-standard.md (spec ams-inc-02-2-aegis R-2, R-7..R-12,
AD-2, AD-5..AD-10, AD-12, AD-18, AD-21; owner duyệt 2026-11-23), through the REAL path (library definition →
compiled step → ``step_for_each`` / golden engine), never by calling an op directly (#2323).

* §3 quy ước 1 — every aegis read (UPC-only gate, web, PIM portal) is a one-item ``for_each`` acting as the
  ticket's Monitor (``actor_from``); the three aegis servers are ``item_actor_sso`` for THIS workflow only, the
  ticket and its pictures stay on the owner's Jira credential (AD-2). A Monitor without a session parks the
  run (``awaiting_login``, the new reads are HARD) — pinned on the real ``step_for_each.run_items``; a 403 stays
  an item error (⇒ ``lookup_error``, golden ``inc022_lookup_forbidden``).
* The new library skills: one tool each, read L0, credential required, no write anywhere (AD-18); each passes
  the contract trial on its mock; the planned mocks fptshop-web / cms left the pack (AD-12).
* §4.2 / §5.2 — the W1-02 / W1-04 cards: input names ⊂ the target's inputs on origin/ci, PL only from input
  (never the conclusion code, #2386), exactly one hand-off per run, greeting only to the requester; the
  used-device long code never reaches a card, the result table or the evidence (AD-21).
* W1 §2.4 (AD-9 / AD-10) — the FADS · INC-02.2 fields row; keyword rows + allowed target: test_ams_2389_inc022_w1_routing.py.

Offline, no DB. Red when reverted: each test names what it pins.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest

from services.runtime import step_for_each as fe
from services.runtime.executor import _resolve_value
from services.runtime.operations.base import AwaitingLoginError
from services.runtime.session_resume import is_awaiting_login_failure
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w4_inc022_doubles import doubles

ROOT = Path(__file__).resolve().parents[2]
PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_02_2"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{WF}.jsonl"
MON = "monitor.mau01@mock.example"
AS_MONITOR = ("ict-pim-portal-read", "ict-product-read", "ict-product-search")
#: step → the list its one item comes from
READS = {"s00d_get_upc_only": "${s00c_inputs.rows_derived.0.upc_items}",
         "s00e_get_upc_skus": "${s00c_inputs.rows_derived.0.upc_items}",
         "s01a_get_products_by_skus": "${s00f_target.rows_derived.0.items}",
         "s01b_get_product_variant": "${s00f_target.rows_derived.0.items}",
         "s01d_get_product_attributes": "${s00f_target.rows_derived.0.items}",
         "s02a_get_sku_by_sku": "${s00f_target.rows_derived.0.items}",
         "s02b_get_upc_by_upc": "${s00f_target.rows_derived.0.items}",
         "s02d_get_spec_template": "${s02c_pim_scope.rows_derived.0.template_items}"}
HARD = tuple(s for s in READS if s != "s01b_get_product_variant")
TO_REQ = ("need_input", "need_media", "product_unresolved", "spec_match")
NEW_SKILLS = {"mcp_ict_product_read_get_product_attributes": ("library-ict-product", "ict-product-read",
                                                              "getProductAttributes"),
              "mcp_ict_pim_portal_read_get_sku_by_sku": ("library-ict-pim-portal", "ict-pim-portal-read", "getSkuBySku"),
              "mcp_ict_pim_portal_read_get_upc_by_upc": ("library-ict-pim-portal", "ict-pim-portal-read", "getUpcByUpc"),
              "mcp_ict_pim_portal_read_get_skus_by_product_id": ("library-ict-pim-portal", "ict-pim-portal-read",
                                                                 "getSkusByProductId"),
              "mcp_ict_pim_portal_read_get_spec_template": ("library-ict-pim-portal", "ict-pim-portal-read",
                                                            "getSpecTemplate")}


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or load_pack(PACK_ID))["workflows"] if w["id"] == WF)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _records(value):
    return value["records"] if isinstance(value, dict) and "records" in value else value or []


# ── identity (§3 quy ước 1) ──────────────────────────────────────────────────────────────────

def test_every_aegis_read_acts_as_the_tickets_monitor_and_the_ticket_stays_on_the_owner():
    pack = load_pack(PACK_ID)
    assert _wf(pack)["definition"]["mcp_server_strategies"] == {
        **{k: "item_actor_sso" for k in AS_MONITOR}, "jira-files": "skill_owner_secret",
        "jira-requester-read": "skill_owner_secret"}
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    # the pack defaults stay: INC-02.1 / INC-02.3 / INC-09.1 do not inherit the override
    assert {k: servers[k]["token_strategy"] for k in AS_MONITOR} == {k: "user" for k in AS_MONITOR}
    assert {k: servers[k]["transport"] for k in AS_MONITOR + ("jira-files",)} == {
        k: "aegis" for k in AS_MONITOR + ("jira-files",)}
    steps = _steps(pack)
    assert steps["s00a_jira_get_issue"]["skill_ref"] == {
        "skill_id": "mcp_jira_requester_read_jira_get_issue", "version": "1.1.0"}      # soft ⇒ unreadable
    assert steps["s00b_media_check"]["inputs"]["rows"][0]["monitor_email"] == "${s00a_jira_get_issue.monitor_email?}"
    for sid, over in READS.items():
        each = steps[sid]["for_each"]
        assert (each["over"], each["actor_from"], each["as"]) == (over, "${it.monitor_email}", "it"), sid
        assert each["on_item_error"] == "continue", sid
        assert each["max_items"] == (6 if sid == "s02d_get_spec_template" else 1), sid
    assert "actor_from" not in steps["s01e_jira_get_attachment"]["for_each"]       # the owner's jira-files


def test_the_new_reads_are_hard_and_the_variant_stays_the_published_soft_read():
    steps = _steps()
    for sid in HARD:
        ref = steps[sid]["skill_ref"]
        lib, _, _ = NEW_SKILLS.get(ref["skill_id"], ("library-ict-pim-portal", None, None))
        if ref["skill_id"] in NEW_SKILLS:
            entry = next(e for e in load_pack(lib)["skills"] if e["skill_id"] == ref["skill_id"])
            assert "on_tool_error" not in entry["spec"]["operations"][0]["params"], sid
    assert steps["s01b_get_product_variant"]["skill_ref"] == {
        "skill_id": "mcp_ict_product_read_get_product_variant", "version": "1.0.0"}    # AD-8


def _golden_runs(tmp_path, monkeypatch):
    kw = doubles(monkeypatch, WF)
    code, _scores, engine = run_golden(GOLDEN, tmp_path, compile_workflows(load_pack(PACK_ID), "fptshop"),
                                       tenant="fptshop", **kw)
    assert code == 0
    cases = {json.loads(x)["trigger"]["inputs"]["issue_key"]: json.loads(x)
             for x in GOLDEN.read_text("utf-8").splitlines()[1:]}
    for state in engine._state.values():
        if state["compiled"].canonical.split(".")[0] != WF:
            continue
        vars_ = state["vars"]
        yield vars_, {s["id"]: s for s in state["compiled"].definition["steps"]}, cases[vars_["issue_key"]]


def test_each_read_item_names_the_tickets_monitor(tmp_path, monkeypatch):
    """``_item_actor_sub`` the platform stamps on each read item = the ticket's Monitor."""
    seen = 0
    for vars_, steps, _case in _golden_runs(tmp_path, monkeypatch):
        for sid in READS:
            if sid not in vars_ or vars_.get(sid, {}).get("skipped") or not vars_[sid].get("count"):
                continue                                   # guarded off ⇒ no item, nothing dialled
            items = fe.resolve_items(steps[sid], vars_, _resolve_value)
            assert len(items) == 1, sid
            assert fe.child_step(steps[sid], 0, items[0])["inputs"].get("_item_actor_sub") == MON, sid
            seen += 1
    assert seen > 80


def _item_vars() -> dict:
    item = {"key": "ticket", "monitor_email": MON, "sku": "99022001", "slug": "dien-thoai/mau-a",
            "upc": "UPC-MOCK-2201"}
    tpl = {**item, "step": 2, "cat": "CAT-MOCK-PHONE", "sub": "CAT-MOCK-SMARTPHONE"}
    return {"s00c_inputs": {"rows_derived": [{"upc_items": [item]}]},
            "s00f_target": {"rows_derived": [{"items": [item]}]},
            "s02c_pim_scope": {"rows_derived": [{"template_items": [tpl]}]},
            "s01c_fe_target": {"rows_derived": [{"fe_slug": "dien-thoai/mau-a?sku=99022001", "sku": "99022001"}]},
            "s00d_get_upc_only": {"items": [{"productId": 2208}]},
            "s02a_get_sku_by_sku": {"items": [{"upc": "UPC-MOCK-2201"}]}}


@pytest.mark.parametrize("sid", HARD)
def test_a_monitor_without_a_session_parks_the_run_not_the_item(sid):
    """The gateway's 401 for the Monitor = ``AwaitingLoginError``; ``on_item_error: continue`` must let it
    through so the run waits for THAT Monitor (#2244); a plain refusal (403) stays an item error."""
    compiled = compile_workflows(load_pack(PACK_ID), "fptshop")
    definition = next(c.definition for k, c in compiled.items() if k.startswith(WF))
    step = next(s for s in definition["steps"] if s["id"] == sid)
    vars_ = {k: v for k, v in _item_vars().items() if k != sid}
    dialled: list[str] = []

    async def child(c: dict, scope: dict):
        dialled.append(c["inputs"].get("_item_actor_sub"))
        raise AwaitingLoginError("Monitor cần đăng nhập lại")

    with pytest.raises(AwaitingLoginError) as exc:
        asyncio.run(fe.run_items(step, vars_, _resolve_value, child, propagate=is_awaiting_login_failure))
    assert is_awaiting_login_failure(exc.value) and dialled == [MON]
    assert sid not in vars_

    async def refused(c: dict, scope: dict):
        raise RuntimeError("upstream 403")

    out, _ = asyncio.run(fe.run_items(step, vars_, _resolve_value, refused, propagate=is_awaiting_login_failure))
    assert (out["failed"], out["items"]) == (1, [None])


# ── the library skills + mocks (AD-12, AD-18) ────────────────────────────────────────────────

@pytest.mark.parametrize("skill_id", list(NEW_SKILLS))
def test_the_new_skills_are_one_aegis_read_each_and_pass_the_contract_on_the_mock(skill_id):
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from tools.mcp_mock import load_fixture

    lib, server, tool = NEW_SKILLS[skill_id]
    entry = next(e for e in load_pack(lib)["skills"] if e["skill_id"] == skill_id)
    assert (entry["version"], entry["status"], entry["mcp_server"], entry["tools"]) == (
        "1.0.0", "published", server, [tool])
    assert (entry["credential"], entry["delegation_level"]) == ("required", "L0")
    (op,) = entry["spec"]["operations"]
    assert (op["kind"], op["params"]["server"], op["params"]["tool"]) == ("fetch", server, tool)
    assert entry["spec"]["provenance"]["library_key"] == f"mcp:{server}.{tool}"
    contract = next(t for t in load_fixture(server)["tools"] if t["name"] == tool)
    assert (contract["effects"], contract["delegation_level"]) == ("read", "L0")
    assert set(op["params"]["arguments"]) <= set(contract["input_schema"]["properties"])
    assert trial(mock, entry)


def test_the_pim_portal_server_opens_four_reads_and_no_cut_field():
    from tools.mcp_mock import load_fixture

    tools = {t["name"]: t for t in load_fixture("ict-pim-portal-read")["tools"]}
    assert set(tools) == {"getSkuBySku", "getUpcByUpc", "getSkusByProductId", "getSpecTemplate"}
    assert {t["effects"] for t in tools.values()} == {"read"}
    text = json.dumps([t["output_schema"] for t in tools.values()])
    for cut in ("creationBy", "lastModificationBy", "creationTime", "taxonomies", "measures", "oldAttributeValues",
                "rootCategories", "option"):
        assert f'"{cut}"' not in text, cut
    pack = load_pack(PACK_ID)
    keys = {s["server_key"] for s in pack["mcp_servers"]}
    assert "ict-pim-portal-read" in keys and not {"fptshop-web", "cms"} & keys        # AD-12
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "ict-pim-portal-read")
    assert server["allow_tools"] == ["getSkuBySku", "getSkusByProductId", "getSpecTemplate", "getUpcByUpc"]
    lib = load_pack("library-ict-pim-portal")
    assert lib["pack_version"] == "1.0.0" and lib["deployment"]["tenants"] == ["fptshop", "long_chau"]
    manifest = json.loads((ROOT / "services/runtime/workforce_seed/packs/sync/manifest.json").read_text("utf-8"))
    assert "library-ict-pim-portal" in manifest["libraries"]


# ── the cards (§4.2 / §5.2) ──────────────────────────────────────────────────────────────────

def _ci_inputs(target: str) -> set[str]:
    raw = subprocess.run(["git", "show", "origin/ci:services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"],
                         capture_output=True, text=True, cwd=ROOT)
    w1 = json.loads(raw.stdout) if raw.returncode == 0 else load_pack("ams-w1-ticket-coordination")
    return {i["name"] for i in next(w for w in w1["workflows"] if w["id"] == target)["definition"]["inputs"]}


def test_the_hand_off_cards_follow_the_standard():
    pack = load_pack(PACK_ID)
    steps = _steps(pack)
    w102, ask = steps["s03f_handoff"]["params"], steps["s03e_reply_handoff"]["params"]
    assert w102["business_keys"] == [
        "assignee_team", "pl", "pl_classify_only", "monitor", "ticket_note",
        "reply_only", "reply_to_testing", "reply_text", "epic",
    ]
    assert ask["business_keys"] == ["reply_result", "reply_cause", "reply_action", "reply_greeting",
                                    "pl", "epic", "monitor"]
    assert (w102["item_key"], w102["single_card"]) == ("${issue_key}:conclusion", True)
    assert (ask["item_key"], ask["single_card"]) == ("${issue_key}:conclusion", True)
    assert w102["item_version"] == ask["item_version"] == "${s00a_jira_get_issue.updated?}"
    assert w102["handoff_inputs"]["pl"] == "${s03d_ticket_note.rows_derived.0.handoff_pl}"
    assert w102["handoff_inputs"]["monitor"] == "${s00a_jira_get_issue.monitor_name?}"
    assert set(w102["handoff_inputs"]) <= _ci_inputs("wf_ams_w1_02")
    assert ask["handoff_inputs"]["reply_only"] is True
    assert ask["handoff_inputs"]["pl"] == "${s03d_ticket_note.rows_derived.0.handoff_pl}"
    assert "reply_to_testing" not in ask["handoff_inputs"]
    assert ask["handoff_inputs"]["evidence_files"] == "${s03d_ticket_note.rows_derived.0.evidence_files}"
    assert set(ask["handoff_inputs"]) <= _ci_inputs("wf_ams_w1_02")
    assert steps["s03c_evidence"]["skill_ref"] == {"skill_id": "table_evidence_image", "version": "1.1.0"}
    assert {steps[s]["skill_ref"]["version"] for s in ("s03e_reply_handoff", "s03f_handoff")} == {"1.3.0"}
    # AD-28 + AD-32 (#2602): FADS · INC-02.2 · spec_mismatch & spec_match -> PL ICT2.1 in ams_w4_conclusions
    # (1.3.0 kể từ INC-09.1 #2176 thêm dòng kết luận của mình)
    concl = next(t for t in pack["tables"] if t["name"] == "ams_w4_conclusions")
    assert concl["version"] == "1.7.0"  # #3227 hàng INC-02.2/web_display_mismatch; 1.6.0 #3204 hàng INC-02.1/web_display_mismatch; 1.5.1 #3037 dòng chỉ phân loại; 1.4.0 #2999
    assert {"use_case": "INC-02.2", "project": "FADS", "conclusion": "spec_mismatch",
            "pl": "ICT2.1", "in_masterdata": True, "labels": []} in concl["rows"]
    assert {"use_case": "INC-02.2", "project": "FADS", "conclusion": "spec_match",
            "pl": "ICT2.1", "in_masterdata": True, "labels": []} in concl["rows"]
    w1 = load_pack("ams-w1-ticket-coordination")
    by_pl = next(t for t in w1["tables"] if t["name"] == "ams_assignee_by_pl")["rows"]
    assert any(r["project"] == "FADS" and r["pl"] == "ICT2.1" and r["assignee"] == "DoanNT19" for r in by_pl)


def test_each_golden_run_sends_exactly_one_card_the_right_way(tmp_path, monkeypatch):
    cards = {"s03f_handoff": 0, "s03e_reply_handoff": 0, "none": 0}
    for vars_, steps, case in _golden_runs(tmp_path, monkeypatch):
        decision = (vars_.get("s03a_detect") or {}).get("decisions", [{}])[0].get("check_id")
        sent_ids = [sid for sid in ("s03e_reply_handoff", "s03f_handoff")
                    if sid in vars_ and not vars_[sid].get("skipped") and vars_[sid].get("target_workflow")]
        assert len(sent_ids) <= 1, case["id"]
        if not sent_ids:
            cards["none"] += 1
            continue
        sid = sent_ids[0]
        sent = _resolve_value(steps[sid]["inputs"], vars_)["inputs"]
        # .get, never [] : a missing key must FAIL the assertion (a KeyError would read as a skip)
        if sid == "s03f_handoff":
            cmp0 = _records(vars_["s02e_spec_compare"]["rows_derived"])[0]
            typed = case["trigger"]["inputs"].get("pl")
            want_pl = "ICT2.1" if decision == "spec_match" else (typed or "ICT2.1")  # #3037
            assert sent.get("pl") == want_pl, case["id"]
            assert sent.get("pl") != decision and sent.get("monitor") == "monitor.mau01", case["id"]
            assert sent.get("assignee_team") == "", case["id"]
            assert sent.get("skip_narrative") is True, case["id"]
            assert str(sent.get("evidence_filename") or "").startswith("inc-02-2-evidence-"), case["id"]
            note = str(sent.get("ticket_note") or "")
            is_app = _records(vars_["s00c_inputs"]["rows_derived"])[0]["channel"] == "app"
            want_hdr = "||Thông số||PIM||Web||Ảnh App||Kết quả||" if is_app else "||Thông số||PIM||Web||Kết quả||"
            assert "Requester báo:" in note and "SKU:" in note and "Kết luận:" in note, case["id"]
            if decision == "spec_match":
                assert sent.get("pl_classify_only") is True, case["id"]
                assert sent.get("reply_only") is True and sent.get("reply_to_testing") is True, case["id"]
                issue = (case.get("mock", {}).get("records", {}).get("jira-requester-read") or [{}])[0].get(
                    "outputs", {}).get("jira_get_issue", {})
                rname, rdisp = str(issue.get("reporter_name") or ""), str(issue.get("reporter") or "")
                want_greet = (f"Dear anh/chị [~{rname}]," if rname else (f"Dear anh/chị {rdisp}," if rdisp else "Dear anh/chị,"))
                assert sent.get("reply_greeting") == want_greet, case["id"]
                assert "[~reporter]" not in str(sent.get("reply_greeting") or ""), case["id"]
                rtxt = str(sent.get("reply_text") or "")
                cause = str(sent.get("reply_cause") or "")
                assert rtxt and "Nguyên nhân:" not in rtxt and "mở lại ticket" in rtxt, case["id"]
                assert want_hdr not in note and want_hdr not in cause and want_hdr not in rtxt, case["id"]
                if cmp0["n_compared"] == 0 and cmp0.get("n_both_empty_named", 0) > 0:
                    assert sent.get("evidence_ref") == "", case["id"]
                    assert "chưa có dữ liệu" in cause and "ảnh đính kèm" not in rtxt, case["id"]
                else:
                    assert sent.get("evidence_ref"), case["id"]
                    assert "Requester báo:" in cause and "Đã đối chiếu" in cause and "Chi tiết trong ảnh đính kèm." in rtxt, case["id"]
                    if cmp0["named_rows_n"] == 0:
                        assert "không xác định được thông số requester nêu" in cause.lower(), case["id"]
            else:
                assert sent.get("evidence_ref"), case["id"]
                # #3037: unchecked is classified only, unless AMS typed a PL (team hand-over)
                assert sent.get("pl_classify_only") is (decision == "spec_unchecked" and not typed), case["id"]
                assert sent.get("reply_only") is False, case["id"]
                assert sent.get("reply_to_testing") is False and sent.get("reply_text") == "", case["id"]
                if decision == "spec_mismatch":
                    assert want_hdr in note, case["id"]
                else:
                    assert "Thông số chưa đối chiếu được:" in note and want_hdr not in note, case["id"]
                if cmp0["named_rows_n"] == 0:
                    assert "không xác định được thông số requester nêu" in note.lower(), case["id"]
            cards[sid] += 1
        else:
            assert decision != "spec_match", case["id"]
            assert sent.get("reply_only") is True and "reply_to_testing" not in sent, case["id"]
            assert sent.get("monitor") == "monitor.mau01", case["id"]
            issue = (case.get("mock", {}).get("records", {}).get("jira-requester-read") or [{}])[0].get(
                "outputs", {}).get("jira_get_issue", {})
            rname, rdisp = str(issue.get("reporter_name") or ""), str(issue.get("reporter") or "")
            want_greet = (f"Dear anh/chị [~{rname}]," if rname else (f"Dear anh/chị {rdisp}," if rdisp else "Dear anh/chị,"))
            assert sent.get("reply_greeting") == (want_greet if decision in TO_REQ else ""), case["id"]
            assert "[~reporter]" not in str(sent.get("reply_greeting") or ""), case["id"]
            ev_files = sent.get("evidence_files") or []
            assert ev_files == [], case["id"]
            cards[sid] += 1
        # AD-21: the used-device long code never reaches a card
        assert "MDT-MOCK" not in json.dumps(sent, ensure_ascii=False), case["id"]
    assert cards["s03f_handoff"] >= 46 and cards["s03e_reply_handoff"] >= 12 and cards["none"] >= 4


def test_the_used_device_code_stays_out_of_the_result_and_the_evidence(tmp_path, monkeypatch):
    for vars_, steps, case in _golden_runs(tmp_path, monkeypatch):
        if case["id"] != "inc022_used_device_code":
            continue
        result = _records(vars_["s03b_result"]["rows_templated"])
        assert result and "MDT-MOCK" not in json.dumps(result, ensure_ascii=False)
        header = _resolve_value(steps["s03c_evidence"]["inputs"]["header"], vars_)
        assert header[0]["sku"] == "máy đổi trả" and "MDT-MOCK" not in json.dumps(header, ensure_ascii=False)
        note = _records(vars_["s03d_ticket_note"]["rows_derived"])[0]
        assert "MDT-MOCK" not in json.dumps({k: note[k] for k in ("ticket_note", "reply_result", "reply_cause")},
                                            ensure_ascii=False)
        return
    raise AssertionError("golden case inc022_used_device_code not run")


# ── W1 data (R-12, AD-9 / AD-10) ─────────────────────────────────────────────────────────────

def test_w1_carries_the_fields_row_and_no_required_fields_row():
    w1 = load_pack("ams-w1-ticket-coordination")
    tables = {t["name"]: t for t in w1["tables"]}
    rows = [r for r in tables["ams_use_case_fields"]["rows"] if r["use_case"] == "INC-02.2"]
    # + ack_comment (#2841) and required_in_use_case (#2798): new columns, their defaults here
    assert rows == [{"project": "FADS", "use_case": "INC-02.2", "pl": "", "epic": "", "assignee": "",
                     "monitor_only": True, "monitor_ams_required": False, "ack_comment": "",
                     "required_in_use_case": False, "labels": [], "final_assign_manual": False}]
    assert tuple(map(int, tables["ams_use_case_fields"]["version"].split("."))) >= (1, 24, 0)
    assert {"use_case": "INC-02.2", "workflow_id": WF, "needs_confirmation": 0, "concludes": False} in tables["ams_use_case_routes"]["rows"]
    assert not [r for r in tables["ams_required_fields"]["rows"] if r.get("use_case") == "INC-02.2"]
    names = {i["name"] for i in _wf()["definition"]["inputs"]}
    assert {"sku", "pl", "product_ref"} <= names                      # W1-01 hands «sku» / «pl»
    assert all(not i["required"] for i in _wf()["definition"]["inputs"] if i["name"] in ("sku", "product_ref", "pl"))

def test_the_workflow_writes_nothing_and_calls_no_planned_mock():
    text = json.dumps(_wf()["definition"]["steps"])
    assert "fptshop_web" not in text and "mcp_cms_" not in text           # R-2
    compiled = compile_workflows(load_pack(PACK_ID), "fptshop")
    definition = next(c.definition for k, c in compiled.items() if k.startswith(WF))
    calls = [s for s in definition["steps"] if s.get("activity") == "mcp_call"]
    assert calls and all(s["inputs"]["compiled_effects"] == "read" for s in calls)
