"""WF-HR-07b ``wf_hr_07b`` — nhắc ký HĐLĐ trên eContract (H5 worker, spec
``docs/specs/hr-07b-econtract-signing-reminder.html`` T-9, GitLab #2319).

Offline: the pack shape (triggers, tenants, sources, approval, digests, result tables, the
BU template text) and the golden on the fake engine — eContract answered by the
``portal-session`` double (``_golden_fake_portal``: the REAL ``portal_session_api``).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import load_pack_file
from services.tests.test_hr_bhxh_decrease_pack import GOLDEN, TEMPLATE, _records, _run

ROOT = Path(__file__).resolve().parents[2]
PACK_FILE = "hr-h5-labor-contract-review.json"
WF = "wf_hr_07b"
BU = json.loads((ROOT / "services/tests/fixtures/hr07b_bu_template_nhac_ky.json")
                .read_text(encoding="utf-8"))
DEFAULT_RECIPIENTS = "huynh56@fpt.com, hoant195@fpt.com"  # Long Châu: B 2026-11-25; nhilny bỏ 11-30
FPTSHOP_RECIPIENTS = "thaodt70@fpt.com, duyenltk5@fpt.com"  # B 2026-12-03 (hr-07-fptshop AD-24)
RESULTS = ["s09a_da_nhac_lan1", "s09b_da_nhac_lan2", "s09c_qua_han", "s09e_loi_du_lieu",
           "s09f_loi_gui_lan1", "s09g_loi_gui_lan2", "s09h_cho_xu_ly"]
TITLES = {"s09a_da_nhac_lan1": "Đã nhắc lần 1", "s09b_da_nhac_lan2": "Đã nhắc lần 2",
          "s09c_qua_han": "Quá hạn", "s09e_loi_du_lieu": "Lỗi dữ liệu",
          "s09f_loi_gui_lan1": "Lỗi gửi lần 1", "s09g_loi_gui_lan2": "Lỗi gửi lần 2",
          "s09h_cho_xu_ly": "Chờ xử lý của HR"}


def _pack() -> dict:
    return load_pack_file(PACK_FILE)


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def golden_run(tmp_path: Path, name: str = WF):
    # no upload intake, no report template: a placeholder keeps the shared runner's shape
    return _run(tmp_path, GOLDEN / f"{name}.jsonl", "long_chau", _pack(),
                intakes={"_none_": "_none_"}, templates={"_none_": TEMPLATE})


# ── offline: shape ───────────────────────────────────────────────────────────


def test_triggers_chat_only_and_inputs_hidden():
    """B 2026-11-25: no schedule trigger in the pack (a pack schedule acts as the worker owner,
    who holds no eContract session — the HR session owner arms the schedule) and the run form
    shows no field: run date = the run's day, send mode = test, recipients = the pack list."""
    assert _wf()["triggers"] == [{"kind": "chat"}]
    inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert all(i.get("handoff_only") is True for i in inputs.values())
    assert inputs["run_date"]["default"] == {"relative": "D"}
    assert inputs["send_mode"]["default"] == "test"
    assert inputs["test_recipient"]["default"] == "${tenant.hr07b_test_recipient}"
    params = _pack()["deployment"]["tenant_params"]
    assert {t: v["hr07b_test_recipient"] for t, v in params.items()} == {
        "long_chau": DEFAULT_RECIPIENTS, "fptshop": FPTSHOP_RECIPIENTS}


def test_both_tenants_and_worker_h5():
    """B 2026-11-30 (spec hr-07-fptshop R-9): FPT Shop runs the same wf_hr_07b — same bot
    FLC.BanNhanSu, same test recipients — so the workflow is scoped to both tenants."""
    from services.runtime.workforce_seed import pack_v2

    pack = _pack()
    assert pack_v2.deployment_tenants(pack, None) == ["fptshop", "long_chau"]
    assert pack_v2.workflow_scope(pack, WF) == ["fptshop", "long_chau"]
    assert WF in {w["id"] for w in pack_v2.pack_workflows(pack)}


def test_fetch_ops_are_the_one_portal_session_read_get_only():
    steps = _steps()
    reads = [s for s in steps.values()
             if (s.get("skill_ref") or {}).get("skill_id") == "portal_session_read"]
    assert sorted(s["id"] for s in reads) == ["s01a_cho_phan_hoi", "s01c_cho_xu_ly",
                                              "s06_chi_tiet"]
    for s in reads:
        assert s["params"]["portal"] == "econtract_fpt_com"
        assert s["params"]["refresh_url"] == "https://econtract.fpt.com/app/"
    search = steps["s01a_cho_phan_hoi"]["params"]["query"]["search"]
    assert search == {"owner": "{{session.claim.ui.login}}",
                      "orgIn": "{{session.claim.ui.orgIn}}"}  # R-9: never typed in
    detail = steps["s06_chi_tiet"]["params"]
    assert detail["each_input"] == "rows" and detail["rows_path"] == "header.fields"
    assert detail["path"].endswith("/v2/model/{envelope_id}")


def test_approval_step_shape():
    ap = _steps()["s07_duyet"]
    assert ap["type"] == "approval" and ap["approver_role"] == "hr.approver"
    assert ap["auto_approve_allowed"] is True and ap["guard"]


@pytest.mark.parametrize("sid,lan", [("s08a_gui_lan1", "lan1"), ("s08b_gui_lan2", "lan2")])
def test_digest_configs(sid, lan):
    step = _steps()[sid]
    fan = {"lan1": "s06i_gui_lan1", "lan2": "s06j_gui_lan2"}[lan]
    assert step["activity"] == "notify_send" and step["depends_on"] == [fan, "s07_duyet"]
    assert step["inputs"]["items"] == "${%s.rows_unnested}" % fan  # one row per recipient
    cfg = step["config"]
    d = cfg["digest"]
    assert cfg["on_failure"] == "report" and cfg["channel"] == "fptchat"
    assert d["per_item"] is True and d["run_link"] is False and d["max_recipients"] == 200
    assert d["once_key"] == "{envelope_id}:{email_gui}:" + lan  # R-20: recipient in the key
    assert d["recipient_field"] == "email_gui" and d["report_field"] == "envelope_id"
    assert cfg["bot"] == "flc_ban_nhan_su"  # R-23: BU's bot FLC.BanNhanSu, not the default


@pytest.mark.parametrize("sid,lan,han", [("s08a_gui_lan1", "lan1", "{han_lan1}"),
                                         ("s08b_gui_lan2", "lan2", "{han_lan2}")])
def test_template_text_matches_bu_sheet_sentences(sid, lan, han):
    """The message = the BU sheet text (verbatim, B 2026-11-23) with only the placeholder
    notes replaced by the values."""
    d = _steps()[sid]["config"]["digest"]
    text = d["title"] + "\n" + d["line"]
    bu = BU[lan]
    for note in ("(ngày ký HĐLĐ)", "(ngày hoàn thành đóng dấu + 3)",
                 "(ngày hoàn thành đóng dấu + 4)"):
        bu = bu.replace(" " + note, "")
    filled = text.replace("{ngay_ky_text}", "01-12-2025")
    assert filled.replace(han, "20/11/2025" if lan == "lan1" else "09/10/2025") == bu
    # BU sheet 2026-11-25 fixed "ThAnh/Chị/Kiểm tra" (the 11-23 sheet) to "thanh tra/kiểm tra"
    assert "thanh tra/kiểm tra" in text and "ThAnh" not in text


def test_result_tables_titles_and_independence():
    wf = _wf()
    steps = _steps()
    assert [r["step"] for r in wf["definition"]["result_steps"]] == RESULTS
    for sid, title in TITLES.items():
        assert steps[sid]["title"] == title
    send = {"s08a_gui_lan1", "s08b_gui_lan2"}
    for sid in RESULTS:
        if not sid.startswith("s09f") and not sid.startswith("s09g"):
            assert not set(steps[sid]["depends_on"]) & send  # R-15


def test_no_llm_step():
    from services.tests._golden_fake_engine import MODEL_KINDS, compiled_definition

    for step in compiled_definition(_pack(), WF)["steps"]:
        spec = (step.get("config") or {}).get("skill_spec") or {}
        assert not {op.get("kind") for op in spec.get("operations") or []} & MODEL_KINDS


# ── offline: the golden on the fake engine ───────────────────────────────────


@pytest.fixture(scope="module")
def golden(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("h7b")
    code, scores, engine = golden_run(tmp)
    return code, scores, engine, _records(tmp)


def test_the_golden_passes_every_r8_gate(golden):
    code, scores, _engine, _rec = golden
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    m = scores["metrics"]
    assert m["decision_strict"] == 1.0 and m["evidence_rate"] == 1.0 and m["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = golden_run(tmp_path, f"{WF}_broken")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def _records_of(value):
    return value["records"] if isinstance(value, dict) else value


def test_send_mode_test_redirects_every_message_to_the_test_recipient(golden):
    _code, _scores, _engine, rec = golden
    out = rec["h7b_test_mode_recipient"]["run"]["outputs"]
    rows = _records_of(out["s06g_lan1"]["matched"]) + _records_of(out["s06h_lan2"]["matched"])
    assert rows and all(r["email_gui"] == ["hr.test07b@example.test"] for r in rows)
    sent = (_records_of(out["s06i_gui_lan1"]["rows_unnested"])
            + _records_of(out["s06j_gui_lan2"]["rows_unnested"]))
    assert {r["email_gui"] for r in sent} == {"hr.test07b@example.test"}
    assert len(sent) == len(rows)
    real = _records_of(rec["h7b_rules_real"]["run"]["outputs"]["s06g_lan1"]["matched"])
    assert all(r["email_gui"] == [r["email"]] for r in real)


def test_no_recipient_input_sends_one_message_per_default_recipient(golden):
    """The hidden field left empty ⇒ the pack list: each envelope once per test recipient."""
    _code, _scores, _engine, rec = golden
    out = rec["h7b_default_recipients"]["run"]["outputs"]
    rows = _records_of(out["s06g_lan1"]["matched"]) + _records_of(out["s06h_lan2"]["matched"])
    sent = (_records_of(out["s06i_gui_lan1"]["rows_unnested"])
            + _records_of(out["s06j_gui_lan2"]["rows_unnested"]))
    expected = {e.strip() for e in DEFAULT_RECIPIENTS.split(",")}
    assert {r["email_gui"] for r in sent} == expected
    assert len(sent) == len(rows) * len(expected)
    assert len({(r["envelope_id"], r["email_gui"]) for r in sent}) == len(sent)


def test_test_mode_without_recipient_sends_nothing(golden):
    _code, _scores, engine, rec = golden
    run_id = rec["h7b_test_mode_no_recipient"]["run_id"]
    assert not [n for n in engine.notified if n["run_id"] == run_id
                and n["step_id"] in ("s08a_gui_lan1", "s08b_gui_lan2")]


def test_the_detail_api_is_read_only_for_envelopes_to_remind(golden):
    _code, _scores, _engine, rec = golden
    run = rec["h7b_rules_real"]["run"]
    detail = run["outputs"]["s06_chi_tiet"]["rows"]
    detail = detail["records"] if isinstance(detail, dict) else detail
    assert {r["envelope_id"] for r in detail} == {
        "ENV-MOCK-01", "ENV-MOCK-02", "ENV-MOCK-03", "ENV-MOCK-08", "ENV-MOCK-10",
        "ENV-MOCK-11"}


def test_the_runner_is_told_the_run_result_on_fpt_chat(golden):
    """AD-27: after the result tables, the person who ran it (pressed run, or armed the
    schedule — ``_on_behalf_of``) gets the run summary (counts per table + link), every run."""
    step = _steps()["s10_bao_nguoi_chay"]
    assert step["activity"] == "notify_send" and "digest" not in step["config"]
    assert set(step["depends_on"]) == set(RESULTS)
    assert step["config"]["recipients"] == ["initiator", "input:_on_behalf_of"]
    assert step["config"]["bot"] == "flc_ban_nhan_su" and step["config"]["on_failure"] == "report"
    _code, _scores, engine, rec = golden
    for case in ("h7b_rules_real", "h7b_nothing_due"):
        run_id = rec[case]["run_id"]
        assert [n for n in engine.notified if n["run_id"] == run_id
                and n["step_id"] == "s10_bao_nguoi_chay"], case


def test_each_tenant_install_gets_its_own_test_recipients():
    """AD-24 (B 2026-12-03): the published copy per tenant binds ``${tenant.hr07b_test_recipient}``
    through the install-time binder — FPT Shop tests go to its HR, Long Châu keeps its list;
    red when the default goes back to one shared list or the parameter is missing."""
    from services.runtime.workforce_seed import pack_v2

    pack = _pack()
    bound = {tenant: wf for tenant, wf in pack_v2.tenant_bound_workflows(pack, pack["workflows"])
             if wf["id"] == "wf_hr_07b"}
    defaults = {t: next(i["default"] for i in wf["definition"]["inputs"]
                        if i["name"] == "test_recipient") for t, wf in bound.items()}
    assert defaults == {"long_chau": DEFAULT_RECIPIENTS, "fptshop": FPTSHOP_RECIPIENTS}
