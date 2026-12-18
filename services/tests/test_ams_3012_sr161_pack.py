"""#3012 (spec ams-sr-16-1 R-1…R-8) — wf_ams_sr_16_1 2.0.0 «Cập nhật Account tiêm chủng quốc gia» (shop mới) in W5.

A hand-written fragment REPLACES the 1.2.7 draft (``deploy: false`` in the overlay, as SR-14.1 #2731): the ticket is read with
jira-requester-read (runner_pat), the Bước 4 gate is the W1 ``ams_required_fields`` SR-16.1 rows (mã shop, tên shop, account
shop, password by LABEL only, QR OTP = an image), Bước 4.1 reads the shop on DSMS as the ticket Monitor (dsms-shop-read
``findDsmsShop``, item_actor_sso), the verdict is deterministic and EVERY conclusion goes through ONE hand-off to WF-W1-02.
Behaviour is scored by the golden ``wf_ams_sr_16_1.jsonl`` (``test_s3_w5_golden.py``); this file pins the shape, the gate rows
through the real gate skill, the shop compare, the fixed texts and that a password value never reaches a derived column.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import _interpret, compiled_definition, load_pack_file

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, STEM, PACK_FILE = "wf_ams_sr_16_1", "ams-w5-customer-vaccination-data", "ams-w5-customer-vaccination-data.json"
STEPS = ["s00a_jira_get_issue", "s00r_required_agent_comments", "s00l_comment_history", "s00l_line_values", "s00r_required",
         "s00v_requester_version", "s00b_ticket_facts", "s01a_find_shop", "s01b_shop_facts", "s01c_get_shop", "s01d_shop_kind",
         "s02a_detect", "s02c_evidence",
         "s02d_ticket_text", "s02e_handoff"]
VERDICTS = ("matched", "shop_not_found", "name_mismatch", "missing_info", "no_monitor", "read_failed", "mobile_shop")
TECHNICAL = re.compile(r"\bAMS\b|aegis|mcp|DSMS|https?:|run_[0-9a-f]|findDsms", re.I)
#: sheet «Kịch bản comment» dòng 4 (Bước 8, thông tin không khớp), sửa nhẹ cho UC — no DSMS value (cách B)
MISMATCH = ("Nhờ [~nv.mau16] check lại mã shop / tên shop trên ticket đang không khớp với thông tin check được trên "
            "hệ thống. Nếu vẫn tiếp tục có nhu cầu cập nhật account, anh/chị vui lòng update lại mô tả cho chính xác ạ.")
#: sheet «Kịch bản comment» dòng 6 (Bước 6, Support Request); W1-02 thay {assignee} bằng [~username]
TEAM = "Dear anh/chị {assignee}, nhờ anh/chị hỗ trợ cập nhật account tiêm chủng quốc gia cho shop theo yêu cầu này giúp AMS ạ."
SECRET = "Zq9mockSecret7"


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf() -> dict:
    return next(w for w in _load(PACKS / PACK_FILE)["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _w1_rows(name: str, use_case: str = "SR-16.1") -> list[dict]:
    table = next(t for t in _load(PACKS / "ams-w1-ticket-coordination.json")["tables"] if t["name"] == name)
    return [r for r in table["rows"] if r["use_case"] == use_case]


_COMPILED: dict = {}


def _derive(step_id: str, row: dict) -> dict:
    if not _COMPILED:
        _COMPILED.update({s["id"]: s for s in compiled_definition(load_pack_file(PACK_FILE), WF)["steps"]})
    spec = _COMPILED[step_id]["config"]["skill_spec"]
    out = _interpret(spec, {"rows": [row]}, "run_t", step_id)
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame


def _desc(pw: str = "\r\n\r\nPass: pass chính", code: str = "58911", name: str = "VX MOCK 11 Đường Mẫu, P. Mẫu") -> str:
    return (f"Dear team, em gửi lại account tiêm chủng quốc gia của shop {code}, nhờ team bỏ chặn giúp em{pw}\r\n"
            f"|{code}|{name}|mk_dv_longchau911|Account chính thức của shop|Bỏ chặn, đẩy thông tin lên cổng|")


QR = [{"filename": "qr_58911.jpg", "id": "9161", "mime_type": "image/jpeg", "size_bytes": 2048}]


def _gate(desc: str, attachments: list | None = None) -> dict:
    return _derive("s00r_required", {"agent_comment_times": [], "attachments": QR if attachments is None else attachments,
                                     "comments": [], "description": desc, "provided": {}, "required": _w1_rows("ams_required_fields"),
                                     "summary": "Update account tiêm chủng quốc gia", "use_case": "SR-16.1"})


def test_the_fragment_replaces_the_draft_and_is_what_the_pack_ships():
    overlay = _load(PACKS / f"authoring/{STEM}.json")
    assert overlay["workflows"][WF] == {"deploy": False} and WF in overlay["include_workflows"]
    shipped, frag = _wf(), _load(PACKS / "authoring/fragments/wf_ams_sr_16_1.json")["workflow"]
    for key in ("id", "name", "version", "status", "data_classes", "data_purpose", "golden", "intent"):
        assert shipped[key] == frag[key], key
    assert shipped["version"] == "2.4.1" and shipped["status"] == "published"  # #3333: lời chào câu nhờ dự án; #3289: mã và tên đọc tự do, so ngược tên DSMS
    assert [s["id"] for s in shipped["definition"]["steps"]] == STEPS
    assert shipped["definition"]["steps"] == frag["definition"]["steps"]


def test_read_only_no_llm_no_approval_one_hand_off_to_w1_02():
    steps, text = _steps(), json.dumps(_wf()["definition"], ensure_ascii=False)
    for old in ("jira-confluence", "rsa-vaccine", "jira_add_comment", "wf_ams_w1_04"):
        assert old not in text, old
    assert not re.search(r"\bget_shop\b", text)  # the rsa-vaccine tool; #3141 s01c_get_shop is the DSMS read
    assert not [s for s in steps.values() if s["type"] in ("approval", "human_task")]
    hand = [s for s in steps.values() if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert [s["id"] for s in hand] == ["s02e_handoff"]
    p = hand[0]["params"]
    assert p["allowed_targets"] == ["wf_ams_w1_02"] and p["single_card"] is True and p["item_key"] == "${issue_key}:conclusion"


def test_the_shop_is_read_on_dsms_as_the_monitor_and_jira_with_the_runner_pat():
    assert _wf()["definition"]["mcp_server_strategies"] == {"dsms-shop-read": "item_actor_sso"}
    pack = _load(PACKS / PACK_FILE)
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert servers["jira-requester-read"]["token_strategy"] == "runner_pat"
    w6 = {s["server_key"]: s for s in _load(PACKS / "ams-w6-access-config-admin.json")["mcp_servers"]}
    assert servers["dsms-shop-read"] == w6["dsms-shop-read"]  # one declaration of the shared server
    s = _steps()["s01a_find_shop"]
    assert s["skill_ref"] == {"skill_id": "mcp_dsms_shop_read_find_dsms_shop", "version": "1.0.0"}
    assert s["for_each"]["actor_from"] == "${shop.monitor_email}" and s["for_each"]["max_items"] == 1
    assert s["guard"] == "s00b_ticket_facts.rows_derived.0.ready == 1"


def test_the_w1_rows():
    gate = _w1_rows("ams_required_fields")
    assert [(r["field"], r["source"]) for r in gate] == [
        ("shop_code", "text"), ("shop_name", "text"), ("shop_account", "text"), ("password", "text"), ("qr_otp", "image_attachment")]
    assert all(len(r["pattern"]) <= 200 and r["tier"] == "" for r in gate)
    # #3289 (R-11 e): the gate reads the same two free-text forms as s00b — «58xxx» standing alone, «VX» + 3 letters (folded text)
    assert gate[0]["pattern"] == r"\b58\d{3}\b" and gate[1]["pattern"] == r"\bvx[ \t]+[a-z]{3}"
    fields = _w1_rows("ams_use_case_fields")
    assert len(fields) == 1 and fields[0]["project"] == "VADS" and fields[0]["monitor_only"] is True
    assert (fields[0]["pl"], fields[0]["epic"], fields[0]["assignee"]) == ("", "", "")
    route = _w1_rows("ams_use_case_routes")
    assert route == [{"use_case": "SR-16.1", "needs_confirmation": 0, "workflow_id": WF, "concludes": False}]


def test_the_sample_ticket_with_every_field_passes_the_gate():
    got = _gate(_desc())  # VADS-33675 shape
    assert got["complete"] == 1, got["missing_text"]


@pytest.mark.parametrize("label", ["Pass: pass chính", "pass:pass chính", "PASSWORD = x", "Pasword: x", "passwork: x",
                                   "passwd - x", "pwd: x", "pw: x", "MK: pass chính", "mk = x", "Mật khẩu: x",
                                   "mat khau: x", "matkhau: x", "Mật khảu: x", "pas: x", "passs: x"])
def test_every_password_label_counts(label):
    assert _gate(_desc(pw="\r\n\r\n" + label))["complete"] == 1


@pytest.mark.parametrize("text", ["", "\r\n\r\nmkt: x", "\r\n\r\nsmk: x", "\r\n\r\nbypass: x", "\r\n\r\nPassword chính"])
def test_no_label_or_a_label_inside_a_word_is_missing(text):
    got = _gate(_desc(pw=text))
    assert got["complete"] == 0 and "password" in got["missing_text"]


def test_the_account_is_the_table_cell_even_without_longchau():
    desc = _desc().replace("mk_dv_longchau911", "hn_dv_lc911")
    assert _gate(desc)["complete"] == 1
    assert _gate(desc.replace("hn_dv_lc911", ""))["complete"] == 0


def test_the_fourth_cell_is_never_read_as_the_password():
    assert _gate(_desc(pw=""))["complete"] == 0  # «Account chính thức của shop» in cell 4, no label


def test_the_qr_otp_is_any_image_attachment_but_not_an_agentos_image():
    assert _gate(_desc(), attachments=[{"filename": "screenshot-1.png", "mime_type": "image/png"}])["complete"] == 1
    for att in ([], [{"filename": "vac-shop-check-run_0123456789abcdef.png", "mime_type": "image/png"}]):
        got = _gate(_desc(), attachments=att)
        assert got["complete"] == 0 and "QR" in got["missing_text"]


def _s00b(desc: str, monitor: str = "m.mau@mock.example", complete: int = 1, comments=None, summary: str = "",
          excluded: str = "", missing: str = "") -> dict:
    return _derive("s00b_ticket_facts", {"description": desc, "gate_complete": complete, "gate_missing": missing,
                                         "monitor_email_raw": monitor, "ticket_error": "", "comments": comments or [],
                                         "summary": summary, "excluded_indexes": excluded})


def test_s00b_reads_the_code_and_name_of_the_table_row_and_never_the_password():
    got = _s00b(_desc(pw=f"\r\n\r\nPass: {SECRET}", name="VX MOCK 11  Đường Mẫu, P. Mẫu"))
    assert (got["shop_code"], got["shop_name"]) == ("58911", "VX MOCK 11 Đường Mẫu, P. Mẫu")
    assert got["ready"] == 1 and got["lookup"] == [{"shop_code": "58911", "monitor_email": "m.mau@mock.example"}]
    derived = {k: v for k, v in got.items() if k not in ("description",)}  # the input itself is the ticket (OQ-5)
    assert SECRET not in json.dumps(derived, ensure_ascii=False)


def test_s00b_takes_labels_without_a_table_and_stops_without_a_monitor():
    got = _s00b("Mã shop: 58912\nTên shop: VX MOCK 12 Đường Mẫu, X. Mẫu\nacc: mk_dv_longchau912\npass: pass chính")
    assert (got["shop_code"], got["shop_name"]) == ("58912", "VX MOCK 12 Đường Mẫu, X. Mẫu")
    assert _s00b(_desc(), monitor="")["pre_stop"] == "no_monitor"
    assert _s00b(_desc(), complete=0)["pre_stop"] == "missing_info"


def _s01b(items: list | None, name: str = "VX MOCK 11 Đường Mẫu, P. Mẫu", failed: int = 0, code: str = "58911") -> dict:
    finds = [None if items is None else {"total": len(items), "items": items}]
    return _derive("s01b_shop_facts", {"count": 1, "failed": failed, "finds": finds, "issue_key": "VADS-1", "monitor_email": "m.mau@mock.example", "pre_stop": "",
                                       "shop_code": code, "shop_name": name})


SHOP = {"id": "x", "code": "58911", "name": "VX MOCK 11 Đường Mẫu, P. Mẫu", "status": True}


@pytest.mark.parametrize("items, name, failed, verdict", [
    ([SHOP], "VX MOCK 11 Đường Mẫu, P. Mẫu", 0, "matched"),
    ([SHOP], "vx mock 11   đường mẫu, p. mẫu", 0, "matched"),
    ([SHOP], "VX MOCK 11 Đường Mẫu", 0, "name_mismatch"),
    ([SHOP], "VX MOCK 11 Duong Mau, P. Mau", 0, "matched"),  # #3289: diacritics are folded on both sides
    ([], "VX MOCK 11 Đường Mẫu, P. Mẫu", 0, "shop_not_found"),
    ([dict(SHOP, code="158911")], "VX MOCK 11 Đường Mẫu, P. Mẫu", 0, "shop_not_found"),
    ([SHOP, dict(SHOP, id="y")], "VX MOCK 11 Đường Mẫu, P. Mẫu", 0, "read_failed"),
    (None, "VX MOCK 11 Đường Mẫu, P. Mẫu", 1, "read_failed"),
])
def test_the_shop_verdict(items, name, failed, verdict):
    got = _s01b(items, name, failed)
    assert got["verdict"] == verdict
    assert bool(got["evidence_job"]) == (verdict == "matched")


@pytest.mark.parametrize("verdict", VERDICTS)
def test_texts_are_fixed_and_carry_no_dsms_value_or_technical_word(verdict):
    got = _derive("s02d_ticket_text", {"evidence_filename": "x.png", "evidence_ref": "r", "missing_text": "password",
                                       "reporter_name": "nv.mau16", "shop_code": "58911", "ticket_unread": 0,
                                       "verdict": verdict})
    for key in ("reply_text", "ticket_note", "reply_result", "reply_cause", "stop_reason"):
        assert not TECHNICAL.search(str(got[key] or "")), (key, got[key])
    # team_comment is AMS asking the project team («… giúp AMS ạ», as SR-18.1): no system or tool name
    assert not re.search(r"aegis|mcp|DSMS|findDsms|run_[0-9a-f]", str(got["team_comment"] or ""), re.I)
    expect = {"matched": ("Vaccine", "VADS-3400", "rsa_vaccine", False),
              "shop_not_found": ("", "", "", True), "name_mismatch": ("", "", "", True)}.get(verdict, ("", "", "", False))
    assert (got["pl"], got["epic"], got["assignee_team"], got["reply_only"]) == expect
    assert got["reply_text"] == (MISMATCH if verdict in ("shop_not_found", "name_mismatch") else "")
    assert got["team_comment"] == (TEAM if verdict == "matched" else "")
    assert bool(got["stop_reason"]) == (verdict in ("missing_info", "no_monitor", "read_failed", "mobile_shop"))
    assert bool(got["evidence_files"]) == (verdict == "matched")


def test_the_hand_off_sends_only_derived_columns():
    hin = _steps()["s02e_handoff"]["params"]["handoff_inputs"]
    allowed = {"${issue_key}", "${issue_type}", "${project_key}", "${s00a_jira_get_issue.monitor_name?}"}
    assert all(v in allowed or v.startswith("${s02d_ticket_text.rows_derived.0.") for v in hin.values())
    assert {"pl", "epic", "assignee_team", "reply_only", "reply_text", "evidence_files", "ticket_note"} <= set(hin)


def test_the_golden_covers_every_conclusion_and_never_writes():
    cases = [json.loads(line) for line in (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]]
    checks = {c["expect"]["decisions"]["outputs.s02a_detect.decisions.0.check_id"] for c in cases}
    assert {"matched", "shop_not_found", "name_mismatch", "missing_info", "no_monitor", "mobile_shop"} <= checks
    for c in cases:
        d = c["expect"]["decisions"]
        assert d["writes"] == 0 and d["human_approvals"] == 0 and d["calls.jira-confluence.jira_add_comment"] == 0
        assert d["calls.rsa-vaccine.get_shop"] == 0


def test_3186_shop_facts_read_comment_then_description_then_title():
    """#3186: s00b_ticket_facts reads the shop code + name in the order comment > description > title (#3289: each picked on its own)."""
    wf = _load(PACKS / "authoring/fragments/wf_ams_sr_16_1.json")["workflow"]
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s00b_ticket_facts")
    assert "s00l_comment_history" in step["depends_on"]
    row = step["inputs"]["rows"][0]
    assert {"comments", "summary", "description", "excluded_indexes"} <= set(row)
    assert "_excluded_indexes" in row["excluded_indexes"]
    ders = {d["as"]: d["expr"] for d in step["params"]["derivations"]}
    codes = ders["src_codes"]
    assert "[:8]" in codes and "reverse=True" in codes
    assert codes.index("col['comments']") < codes.index("col['description']") < codes.index("col['summary']")
    assert not {"srcs", "req_comments", "src_pick"} & set(ders)  # no derived column keeps raw comment / description text (password)
    # #3289 (R-11 c): code and name are picked INDEPENDENTLY, each from the newest source that has it (no shared src_pick)
    assert "src_codes" in ders["shop_code"] and "src_names" not in ders["shop_code"]
    assert "src_names" in ders["shop_name"] and "src_codes" not in ders["shop_name"]
    names = ders["src_names"]
    assert "[:8]" in names and "reverse=True" in names
    assert names.index("col['comments']") < names.index("col['description']") < names.index("col['summary']")


def test_3186_shop_facts_source_order_behaviour():
    """#3186: newest requester comment wins over the description, the title is last. #3289: the code and the name are taken
    independently, each from the newest source that has it."""
    desc = "|58911|VX MOCK 11|acc|Account chính|x|"
    cm = lambda body, created: {"body": body, "created": created}  # noqa: E731
    # comment (newest) beats description
    r = _s00b(desc, comments=[cm("|58912|VX MOCK 12|acc|a|x|", "2026-12-02T09:00:00"), cm("|58913|OLD|acc|a|x|", "2026-12-01T09:00:00")])
    assert (r["shop_code"], r["shop_name"]) == ("58912", "VX MOCK 12")
    # an AgentOS comment (excluded index) is ignored
    r = _s00b(desc, comments=[cm("|58912|VX MOCK 12|acc|a|x|", "2026-12-02T09:00:00")], excluded="0")
    assert (r["shop_code"], r["shop_name"]) == ("58911", "VX MOCK 11")
    # a comment with only a code: the new code with the name of the older source (#3289 R-11 c, no question about the name)
    r = _s00b(desc, comments=[cm("shop 58912 nhờ kiểm tra", "2026-12-02T09:00:00")])
    assert (r["shop_code"], r["shop_name"]) == ("58912", "VX MOCK 11") and r["complete"] == 1
    # title is the last source
    r = _s00b("không có thông tin", summary="Update account TCQG shop 58911, tên shop: VX MOCK 11")
    assert (r["shop_code"], r["shop_name"]) == ("58911", "VX MOCK 11")
    r = _s00b(desc, summary="shop 58999 tên shop: TITLE")
    assert (r["shop_code"], r["shop_name"]) == ("58911", "VX MOCK 11")
    # a name that does not start with «VX» + 3 letters is no name (#3289); the code is still read
    r = _s00b("shop 58911", summary="tên shop: ABC")
    assert (r["shop_code"], r["shop_name"]) == ("58911", "") and r["complete"] == 0 and r["missing_text"] == "tên shop"
    r = _s00b(desc.replace("VX MOCK 11", "OLD"), summary="tên shop: ABC")
    assert (r["shop_code"], r["shop_name"]) == ("58911", "") and r["pre_stop"] == "missing_info"


# ── #3289 (spec ams-sr-16-1 R-11, AD-9…AD-12): mã 58xxx và tên «VX …» viết tự do, so tên DSMS ngược về chữ ticket ────────────
HNI = "VX HNI 414 Nguyễn Văn Cừ, P. Bồ Đề"
FREE_COMMENT = "58900 - " + HNI + " đây ạ"
FREE = "Chuyển shop 58900 - " + HNI + "\r\nacc: mk_dv_longchau900\r\nPass: pass chính"


def _cm(body: str, created: str = "2026-12-02T09:00:00") -> dict:
    return {"body": body, "created": created}


def _code_name(row: dict) -> tuple[str, str]:
    return row["shop_code"], row["shop_name"]


def test_3289_every_expression_fits_the_engine_limits():
    """The engine refuses an expression over 4000 characters (and a regex over 200): both steps stay inside."""
    from services.runtime.specs.expr_engine import MAX_EXPRESSION_LENGTH

    for sid in ("s00b_ticket_facts", "s01b_shop_facts"):
        for d in _steps()[sid]["params"]["derivations"]:
            assert len(d["expr"]) <= MAX_EXPRESSION_LENGTH, (sid, d["as"], len(d["expr"]))


def test_3289_a_free_text_comment_gives_the_code_and_the_whole_name_segment():
    """«58900 - VX HNI … đây ạ»: the code stands alone, the name segment runs to the end of the line."""
    r = _s00b("không có thông tin", comments=[_cm(FREE_COMMENT)])
    assert _code_name(r) == ("58900", HNI + " đây ạ") and r["complete"] == 1 and r["ready"] == 1


def test_3289_the_words_after_the_name_do_not_break_the_match_and_the_evidence_shows_the_dsms_name():
    r = _s00b("không có thông tin", comments=[_cm(FREE_COMMENT)])
    got = _s01b([dict(SHOP, code="58900", name=HNI)], r["shop_name"], code=r["shop_code"])
    assert got["verdict"] == "matched"
    assert got["evidence_job"][0]["rows"][0]["shop_name"] == HNI  # the DSMS name, not «… đây ạ»


def test_3289_a_free_text_title_is_read_like_a_comment():
    r = _s00b("không có thông tin", summary="Update account TCQG cho shop mới 58911 - VX MOCK 11 Đường Mẫu, P. Mẫu")
    assert _code_name(r) == ("58911", "VX MOCK 11 Đường Mẫu, P. Mẫu")


def test_3289_two_codes_the_table_cell_wins_then_the_code_on_the_vx_line_then_the_first():
    row = "|58274|VX MOCK 74 Đường Mẫu, P. Mẫu|acc|a|x|"
    r = _s00b("Chuyển shop 58017 qua shop 58274\r\n" + row)  # the table row beats the first code in the text
    assert _code_name(r) == ("58274", "VX MOCK 74 Đường Mẫu, P. Mẫu")
    r = _s00b("Shop cũ 58017.\r\nShop mới 58274 - VX MOCK 74 Đường Mẫu, P. Mẫu")  # no table: the code on the VX line
    assert _code_name(r) == ("58274", "VX MOCK 74 Đường Mẫu, P. Mẫu")
    assert _s00b("Chuyển shop 58017 qua shop 58274")["shop_code"] == "58017"  # neither: the first code


def test_3289_a_code_inside_a_longer_number_or_word_is_not_a_code():
    r = _s00b("Mã đơn 158911, 5891100, A58912, 58911a. VX MOCK 11 Đường Mẫu")
    assert _code_name(r) == ("", "VX MOCK 11 Đường Mẫu")
    assert r["complete"] == 0 and r["missing_text"] == "mã shop"
    assert _s00b("|158911|VX MOCK 11 Đường Mẫu|acc|a|x|")["shop_code"] == ""  # a table cell is a whole code too


@pytest.mark.parametrize("desc, missing", [
    ("Shop 58911 HNI 414 Nguyễn Văn Cừ", "tên shop"),
    ("Nhờ cập nhật account, VX MOCK 11 Đường Mẫu", "mã shop"),
    ("Nhờ cập nhật account cho shop mới", "mã shop và tên shop"),
])
def test_3289_the_missing_text_names_only_what_is_missing(desc, missing):
    got = _s00b(desc)
    assert got["complete"] == 0 and got["missing_text"] == missing and got["pre_stop"] == "missing_info"
    # what the gate already said is kept as it is
    assert _s00b(desc, missing="ảnh mã QR OTP")["missing_text"] == "ảnh mã QR OTP"


def test_3289_a_label_before_the_name_still_gives_the_name():
    got = _s00b("Mã shop: 58912\nTên shop: VX MOCK 12 Đường Mẫu, X. Mẫu\nacc: mk_dv_longchau912\npass: pass chính")
    assert _code_name(got) == ("58912", "VX MOCK 12 Đường Mẫu, X. Mẫu")


@pytest.mark.parametrize("sep", [":", " = ", "-"])
@pytest.mark.parametrize("label", ["pass", "Pas", "passs", "Password", "pasword", "passwork", "passwd", "pwd", "pw", "mk",
                                   "Mật khẩu", "mat khau", "matkhau", "Mật khảu"])
def test_3289_the_name_stops_before_a_password_label_on_the_same_line(label, sep):
    """AD-11: the name segment never carries the password (R-3), whichever label the requester used."""
    got = _s00b(f"Shop 58911: {HNI} {label}{sep}{SECRET}\r\nacc: mk_dv_longchau911")
    assert got["shop_name"] == HNI
    derived = {k: v for k, v in got.items() if k != "description"}
    assert SECRET not in json.dumps(derived, ensure_ascii=False)


def test_3289_a_password_label_right_after_a_comma_is_cut_too():
    """AD-11: no space before the label («…,pass: x») still never lets the password into the name."""
    got = _s00b(f"Shop 58911: {HNI},pass: {SECRET}")
    assert SECRET not in json.dumps({k: v for k, v in got.items() if k != "description"}, ensure_ascii=False)
    assert got["shop_name"].startswith(HNI)


def test_3289_a_new_code_with_the_old_name_is_checked_against_dsms_not_assumed():
    """AD-9: the new code + the older name only matches when DSMS says that code carries that name."""
    desc = "|58911|VX MOCK 11 Đường Mẫu, P. Mẫu|acc|a|x|"
    r = _s00b(desc, comments=[_cm("Nhờ team kiểm tra giúp em shop 58912")])
    assert _code_name(r) == ("58912", "VX MOCK 11 Đường Mẫu, P. Mẫu")
    other = {"id": "y", "code": "58912", "name": "VX MOCK 12 Đường Mẫu, X. Mẫu", "status": True}
    assert _s01b([other], r["shop_name"], code=r["shop_code"])["verdict"] == "name_mismatch"
    # the comment sends the same code again: the old name is the right one for DSMS ⇒ matched, no question about the name
    r = _s00b(desc, comments=[_cm("Em gửi lại shop 58911, nhờ team kiểm tra")])
    assert _code_name(r) == ("58911", "VX MOCK 11 Đường Mẫu, P. Mẫu")
    assert _s01b([SHOP], r["shop_name"], code=r["shop_code"])["verdict"] == "matched"


@pytest.mark.parametrize("dsms, ticket, verdict", [
    ("", HNI, "name_mismatch"),  # AD-10: an empty DSMS name is never «inside» the ticket name
    (None, HNI, "name_mismatch"),
    ("VX HNI 41", "VX HNI 414 Nguyễn Văn Cừ", "name_mismatch"),  # a word boundary, not a prefix
    ("VX HNI 414", "VX HNI 41", "name_mismatch"),
    ("VX HNI 414", "VX HNI 4141", "name_mismatch"),
    ("VX HNI 414", "AVX HNI 414", "name_mismatch"),
    ("VX HNI 414", "VX HNI 414, Nguyễn Văn Cừ", "matched"),  # punctuation after the name is a boundary
    ("VX HNI 414", "VX HNI 414.", "matched"),
    ("VX HNI 414", "(VX HNI 414)", "matched"),
    (HNI, HNI + " đây ạ", "matched"),
    (HNI, "vx hni 414 nguyen van cu,   p. bo de", "matched"),  # no diacritics, any case and spacing
    (HNI, "VX HNI 414 Nguyễn Văn Cừ, P. Bồ Đỏ", "name_mismatch"),  # a different name is still different
])
def test_3289_the_dsms_name_must_lie_inside_the_ticket_name_on_word_boundaries(dsms, ticket, verdict):
    assert _s01b([dict(SHOP, name=dsms)], ticket)["verdict"] == verdict


def test_3289_the_gate_takes_a_free_text_code_and_name():
    assert _gate(FREE)["complete"] == 1
    assert _gate(FREE.replace("58900 - ", ""))["complete"] == 0  # no code on the ticket: not complete


def test_3289_the_gate_asks_only_for_what_a_free_text_ticket_lacks():
    got = _gate(FREE.replace("VX HNI", "HNI"))  # a name that does not start with «VX» + 3 letters is no name
    assert got["complete"] == 0 and got["missing_text"] == "tên shop"
    got = _gate(FREE.replace("58900", "158900"))  # the code sits inside a longer number
    assert got["complete"] == 0 and got["missing_text"] == "mã shop (58xxx)"
