"""#2724 (spec ams-sr-01-1 R-1…R-8) — wf_ams_sr_01_1 2.0.0 «Cập nhật/gỡ mã TCQG trên profile khách hàng» in the W5 pack.

The workflow is a hand-written fragment that REPLACES the draft workflow of the same id (the overlay holds the draft
back with ``deploy: false``, as SR-15.1 in W5, #2655): the ticket is read with the runner's account, the right code,
the other code, the TCQG code and the image come from the ticket (the four W1 ``ams_required_fields`` SR-01.1 rows;
typed inputs win), both profiles are read (masked), the codes must be one customer, the right code must not hold
another TCQG, an AMS approval comes BEFORE the two writes (remove from the other code, THEN assign to the right
code), both profiles are read back, ONE WF-W1-02 card, no Jira write by the UC itself, no model, no phone anywhere.
The behaviour is scored by the golden ``wf_ams_sr_01_1.jsonl`` (``test_s3_w5_golden.py``); this file pins what a
golden cannot see — the shape of the pack, the order of the two writes, the text no phone gets into, the W1 rows.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF = "wf_ams_sr_01_1"
STEM = "ams-w5-customer-vaccination-data"
RIGHT, OTHER, TCQG = "LP202612040000000101", "LP202612040000000102", "790000000000101"
MASKED_PHONE = "090****131"
CASES = {
    "updated_after_approval", "rejected_no_write", "different_customer", "not_found", "conflict", "nothing_to_do",
    "need_info_one_code", "need_info_two_unlabelled_codes", "need_info_no_image", "out_of_scope_project",
    "typed_inputs_win", "masked_phone_in_no_text",
    "tcqg_repeated_twice", "write_failed_second_update", "not_verified", "read_failed",
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _fragment() -> dict:
    return _load(PACKS / "authoring/fragments/wf_ams_sr_01_1.json")


def _wf(pack: dict | None = None) -> dict:
    pack = pack or _load(PACKS / f"{STEM}.json")
    return next(w for w in pack["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _w1_table(name: str) -> dict:
    return next(t for t in _load(PACKS / "ams-w1-ticket-coordination.json")["tables"] if t["name"] == name)


# ── the fragment replaces the draft ─────────────────────────────────────────────────────────────


def test_the_fragment_replaces_the_draft_and_is_what_the_pack_ships():
    overlay = _load(PACKS / f"authoring/{STEM}.json")
    assert overlay["workflows"][WF] == {"deploy": False}  # the draft is held back ...
    assert WF in overlay["include_workflows"]  # ... and the fragment carries the body
    shipped = _wf()
    frag = _fragment()["workflow"]
    for key in ("id", "name", "version", "status", "data_classes", "data_purpose", "golden"):
        assert shipped[key] == frag[key], key
    assert shipped["version"] == "2.0.0" and shipped["status"] == "published"
    assert [s["id"] for s in shipped["definition"]["steps"]
            if not s["id"].endswith("_notice_approval")] == [s["id"] for s in frag["definition"]["steps"]]
    assert shipped["golden"] == "services/tests/fixtures/workflow_golden/wf_ams_sr_01_1.jsonl"


def test_the_pack_declares_what_the_fragment_calls():
    pack = _load(PACKS / f"{STEM}.json")
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert "get_customer" in servers["rsa-by-project"]["allow_tools"]
    assert "update_customer" in servers["rsa-vaccine"]["allow_tools"] and servers["rsa-vaccine"]["delegation_level"] == "L3"
    assert "jira_get_issue" in servers["jira-requester-read"]["allow_tools"]
    called = {step["skill_ref"]["skill_id"] for step in _wf(pack)["definition"]["steps"] if "skill_ref" in step}
    assert {"mcp_rsa_get_customer", "mcp_rsa_update_customer",
            "mcp_jira_requester_read_jira_get_issue"} <= called
    assert {t["name"] for t in pack["tables"]} == {"ams_w5_conclusions", "ams_w5_tcqg_conclusions"}
    assert "ams_required_fields" in _fragment()["external_tables"]  # owned by W1, one table one pack
    assert [t["name"] for t in _fragment()["tables"]] == ["ams_w5_tcqg_conclusions"]
    assert next(t for t in pack["tables"] if t["name"] == "ams_w5_tcqg_conclusions")["version"] == "1.0.0"


# ── R-4 / R-5: writes only after the approval, in order: other code first, then the right code ──


def test_the_two_writes_follow_the_approval_other_code_first():
    steps = _steps()
    order = [s["id"] for s in _wf()["definition"]["steps"]]
    writers = [sid for sid, s in steps.items()
               if s.get("skill_ref", {}).get("skill_id") == "mcp_rsa_update_customer"]
    assert writers == ["s04a_update_customer", "s04b_update_customer"]
    assert steps["s03_approval"]["type"] == "approval" and steps["s03_approval"]["approver_role"] == "ams.approver"
    assert "on_reject_steps" not in steps["s03_approval"]  # a rejection ends the run: no write, no card
    ready = "s02b_detect.decisions.0.check_id == 'ready_to_write'"
    assert steps["s03_approval"]["guard"] == ready
    assert steps["s03_approval"]["depends_on"] == ["s02b_detect"]
    assert steps["s04a_update_customer"]["depends_on"] == ["s03_approval"]
    assert steps["s04b_update_customer"]["depends_on"] == ["s04a_update_customer"]
    assert order.index("s03_approval") < order.index("s04a_update_customer") < order.index("s04b_update_customer")
    for sid in writers:
        assert steps[sid]["guard"].startswith(ready), sid
    # s04a removes the code from the OTHER customer, s04b assigns it to the right one, only after s04a worked
    assert steps["s04a_update_customer"]["params"] == {"customer_code": "${rec.other_code}",
                                                       "changes": {"tcqg_code": None}}
    assert steps["s04b_update_customer"]["params"] == {"customer_code": "${rec.right_code}",
                                                       "changes": {"tcqg_code": "${rec.tcqg}"}}
    assert "s04a_update_customer.succeeded == 1" in steps["s04b_update_customer"]["guard"]
    # both profiles are read again after the writes, never before the second one
    for sid in ("s05a_reread_customer", "s05b_reread_other"):
        assert steps[sid]["skill_ref"]["skill_id"] == "mcp_rsa_get_customer"
        assert {"s04a_update_customer", "s04b_update_customer"} <= set(steps[sid]["depends_on"]), sid


def test_the_run_writes_other_null_then_right_and_reads_back_after_the_approval(tmp_path, monkeypatch):
    seen = _record_mock_calls(monkeypatch)
    code, _scores, engine = _run_cases(tmp_path, "updated_after_approval")
    assert code == 0
    update = "rsa-vaccine.update_customer"
    assert [(c, a) for c, a in seen if c == update] == [
        (update, {"customer_code": OTHER, "changes": {"tcqg_code": None}}),
        (update, {"customer_code": RIGHT, "changes": {"tcqg_code": TCQG}})]
    rsa = [(c, a.get("customer_code")) for c, a in seen if c.startswith("rsa-")]
    read = "rsa-by-project.get_customer"  # two reads before the card, the two writes, the two reads back
    assert rsa == [(read, RIGHT), (read, OTHER), (update, OTHER), (update, RIGHT), (read, RIGHT), (read, OTHER)]
    (run,) = engine.runs.values()
    assert [a["status"] for a in run["approvals"]] == ["approved"]
    done = [s["step_id"] for s in run["steps"]]
    assert done.index("s03_approval") < done.index("s04a_update_customer") < done.index("s04b_update_customer")
    assert done.index("s04b_update_customer") < done.index("s05a_reread_customer")


def test_a_rejection_writes_nothing(tmp_path, monkeypatch):
    seen = _record_mock_calls(monkeypatch)
    code, _scores, engine = _run_cases(tmp_path, "rejected_no_write")
    assert code == 0
    assert [c for c, _ in seen if c.startswith("rsa-")] == ["rsa-by-project.get_customer"] * 2  # reads only
    (run,) = engine.runs.values()
    assert [a["status"] for a in run["approvals"]] == ["rejected"]
    assert not {"s04a_update_customer", "s04b_update_customer", "s09_handoff"} & {s["step_id"] for s in run["steps"]}


def test_the_golden_has_the_cases_of_the_spec_and_a_broken_one():
    golden = [json.loads(line) for line in (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines() if line.strip()]
    assert golden[0]["golden_config"]["workflow_id"] == WF and golden[0]["golden_config"]["synthetic"] is True
    assert {c["id"] for c in golden[1:]} == CASES
    for case in golden[1:]:
        text = json.dumps(case["mock"], ensure_ascii=False)
        assert "||*Shop*|" in text and "||*Mô tả*|" in text, case["id"]  # the real Jira table format
    broken = [json.loads(line) for line in (GOLDEN / f"{WF}_broken.jsonl").read_text("utf-8").splitlines()
              if line.strip()]
    assert len(broken) == 2 and broken[1]["kind"] == "broken"


# ── R-1 / R-7: reads, no Jira write, no model ───────────────────────────────────────────────────


def test_the_uc_reads_jira_and_never_writes_it_and_no_model_sees_the_data():
    steps = _steps()
    skills = {s["skill_ref"]["skill_id"] for s in steps.values() if "skill_ref" in s}
    assert not any("add_comment" in s or "jira_update" in s or "confluence" in s for s in skills)
    assert "extract" not in skills and "llm_generate" not in json.dumps(_wf()["definition"], ensure_ascii=False)
    assert steps["s00a_jira_get_issue"]["skill_ref"]["skill_id"] == "mcp_jira_requester_read_jira_get_issue"
    assert steps["s00r_required"]["skill_ref"]["skill_id"] == "ams_ticket_required_check"
    assert steps["s00r_required"]["inputs"]["rows"][0]["use_case"] == "SR-01.1"
    assert steps["s00r_required"]["inputs"]["rows"][0]["required"] == "${table.ams_required_fields}"
    for sid in ("s01a_get_customer", "s01b_get_customer_other"):  # profiles are read only when the ticket is ready
        assert steps[sid]["guard"] == "s00b_ticket_facts.rows_derived.0.ready == 1", sid


def test_one_w1_02_card_for_every_conclusion():
    handoffs = [s for s in _steps().values() if s.get("skill_ref", {}).get("skill_id") == "workflow_handoff"]
    assert [s["id"] for s in handoffs] == ["s09_handoff"]
    p = handoffs[0]["params"]
    assert p["target_workflow"] == "wf_ams_w1_02" and p["allowed_targets"] == ["wf_ams_w1_02"]
    assert p["single_card"] is True and p["item_key"] == "${issue_key}:conclusion"
    assert p["item_version"] == "${s00v_requester_version.rows_derived.0.version}"
    assert {"assignee", "pl", "reply_cause", "reply_result", "confirmed"} <= set(p["business_keys"])
    assert "ticket_note" in p["handoff_inputs"] and "evidence_files" in p["handoff_inputs"]


# ── the phone: never asked for, never in a text ─────────────────────────────────────────────────


def test_no_step_text_reads_a_phone():
    steps = _steps()
    for sid in ("s03_approval", "s07_evidence", "s08_text", "s09_handoff"):
        blob = json.dumps({k: v for k, v in steps[sid].items() if k in ("params", "payload", "inputs")},
                          ensure_ascii=False)
        assert "phone" not in blob.lower() and "sđt" not in blob.lower(), sid
    inputs = {i["name"] for i in _wf()["definition"]["inputs"] if not i.get("handoff_only")}
    assert inputs == {"issue_key", "project_key", "issue_type", "customer_code", "customer_code_other", "tcqg_code",
                      "attachment_id"}


def test_the_masked_phone_is_in_no_text_a_person_reads(tmp_path):
    """The masked phone is in the ticket AND in both profiles; it may sit in the read steps' own outputs (the data)
    but in no card, evidence row, ticket note, reply or hand-off input."""
    code, _scores, engine = _run_cases(tmp_path, "masked_phone_in_no_text")
    assert code == 0
    (run,) = engine.runs.values()
    assert MASKED_PHONE in json.dumps(run["outputs"]["s01a_get_customer"], ensure_ascii=False)  # not vacuous
    shown = {sid: out for sid, out in run["outputs"].items()
             if sid in ("s06_result", "s06b_conclusion", "s07_evidence", "s08_text", "s09_handoff")}
    assert set(shown) == {"s06_result", "s06b_conclusion", "s07_evidence", "s08_text", "s09_handoff"}
    blob = json.dumps(shown, ensure_ascii=False)
    assert "****" not in blob and MASKED_PHONE not in blob
    card = _card_text(engine, run)
    assert "VADS-9112" in card and RIGHT in card and OTHER in card and "chung_tu_1.jpg" in card
    assert MASKED_PHONE not in card and "****" not in card.replace("Ng*** V** M**", "")  # the masked NAME is shown


# ── R-6: PL + assignee, one source ──────────────────────────────────────────────────────────────


def test_the_conclusion_rows_follow_the_ams_assignee_table():
    rows = {r["conclusion"]: r for r in _fragment()["tables"][0]["rows"]}
    assert set(rows) == {"updated", "nothing_to_do", "need_info", "different_customer", "conflict", "not_found"}
    assert {r["use_case"] for r in rows.values()} == {"SR-01.1"} and {r["project"] for r in rows.values()} == {"VADS"}
    for name in ("different_customer", "conflict", "not_found"):  # no write ⇒ PL Vaccine + Truclt (the AMS table)
        assert (rows[name]["pl"], rows[name]["assignee"]) == ("Vaccine", "Truclt"), name
    for name in ("updated", "nothing_to_do", "need_info"):  # a reply to the Requester, W1-02 keeps the status
        assert (rows[name]["pl"], rows[name]["assignee"]) == ("", ""), name
    assert rows["need_info"]["requester_reply_result"] and rows["need_info"]["requester_reply_cause"]
    shared = next(t for t in _load(PACKS / f"{STEM}.json")["tables"] if t["name"] == "ams_w5_conclusions")
    assert [c["name"] for c in _fragment()["tables"][0]["columns"]] == [c["name"] for c in shared["columns"]]
    assert not [r for r in shared["rows"] if r["use_case"] == "SR-01.1"]  # the shared table is not touched


# ── the W1 rows: the four SR-01.1 fields the gate asks for ──────────────────────────────────────


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def _check(description: str, *, images: bool = True) -> dict:
    from services.tests._ams_required_check import required_check

    rows = [r for r in _w1_table("ams_required_fields")["rows"] if r["use_case"] == "SR-01.1"]
    attachments = [{"id": "90011", "filename": "chung_tu_1.jpg", "mime_type": "image/jpeg"}] if images else []
    return required_check([{"use_case": "SR-01.1", "required": rows, "summary": "Chuyển mã TCQG",
                            "description": description, "comments": [], "attachments": attachments, "provided": {},
                            "agent_comment_times": []}])[0]


def test_w1_has_the_four_sr_011_rows_with_unnamed_group_patterns():
    table = _w1_table("ams_required_fields")
    rows = {r["field"]: r for r in table["rows"] if r["use_case"] == "SR-01.1"}
    assert set(rows) == {"image", "customer_code", "customer_code_other", "tcqg_code"}
    assert rows["image"]["source"] == "image_attachment"
    for field in ("customer_code", "customer_code_other"):
        pat = re.compile(rows[field]["pattern"])
        assert pat.groups == 1 and not pat.groupindex, field  # unnamed group 1 = the LP code (no line_value group)
        assert "line_value" not in rows[field]["pattern"] and rows[field]["source"] == "text", field
        assert len(rows[field]["pattern"]) <= 200, field  # regex_match bound (expr_text)
        assert not pat.search(_fold(rows[field]["ask"])), field  # the ask must not satisfy its own row (#2394)
    assert re.compile(rows["tcqg_code"]["pattern"]).groups == 0
<<<<<<< HEAD
    assert table["version"] == "1.12.3"  # #2746: SR-01.2 rows
    assert next(w for w in _load(PACKS / "ams-w1-ticket-coordination.json")["workflows"]
                if w["id"] == "wf_ams_w1_01")["version"] == "1.95.8"
=======
    assert table["version"] == "1.13.0"  # #2731: + SR-14.1 lcv_code; #2746: SR-01.2 rows
    assert next(w for w in _load(PACKS / "ams-w1-ticket-coordination.json")["workflows"]
                if w["id"] == "wf_ams_w1_01")["version"] == "1.96.0"
>>>>>>> 6c7095fa7 (wip(ams): SR-14.1 dời pin còn sót sau rebase (#2731))


def _table_text(mota: str) -> str:
    return f"||*Shop*|58123|\n||*Mô tả*|{mota}|\n||*Lý do*|Shop tạo dư mã|\n||*Người báo*|NV Mẫu|\n||*OA*|OA Mẫu|"


def test_the_gate_accepts_two_labelled_codes_a_tcqg_and_an_image():
    got = _check(_table_text(f"Chuyển mã TCQG {TCQG} từ mã KH còn lại: {OTHER} sang mã KH đúng: {RIGHT}"))
    assert got["complete"] == 1 and got["missing_list"] == []
    got = _check(_table_text(f"Gắn TCQG {TCQG} vào mã KH cần gắn: {RIGHT}, cần gỡ: {OTHER}"))
    assert got["complete"] == 1  # «cần gắn» / «cần gỡ» are labels too


def test_the_gate_asks_for_what_is_missing():
    one = _check(_table_text(f"Chuyển mã TCQG {TCQG} sang mã KH đúng: {RIGHT}"))
    assert one["complete"] == 0 and len(one["missing_list"]) == 1  # only the other code
    unlabelled = _check(_table_text(f"Chuyển mã TCQG {TCQG} giữa hai mã KH {RIGHT} và {OTHER}"))
    assert unlabelled["complete"] == 0 and len(unlabelled["missing_list"]) == 2  # which is which? ask both
    no_image = _check(_table_text(f"Chuyển mã TCQG {TCQG} từ mã KH còn lại: {OTHER} sang mã KH đúng: {RIGHT}"),
                      images=False)
    assert no_image["complete"] == 0 and len(no_image["missing_list"]) == 1


def _sr011_values(text: str) -> dict:
    """What the two W1 label patterns read from a text (folded as the runner folds it): ``{field: code | None}``."""
    rows = {r["field"]: r for r in _w1_table("ams_required_fields")["rows"] if r["use_case"] == "SR-01.1"}
    out = {}
    for field in ("customer_code", "customer_code_other"):
        m = re.compile(rows[field]["pattern"]).search(_fold(text))
        out[field] = m.group(1) if m else None
    return out


def test_ordinary_words_are_not_a_label():
    """«đang dùng», the name «Dũng» and «báo sai» fold to dung / sai but are not a label: the code stays unlabelled."""
    got = _sr011_values(f"Khách đang dùng mã {OTHER}, cần gắn {RIGHT}")
    assert got == {"customer_code": RIGHT.lower(), "customer_code_other": None}
    assert _sr011_values(f"Anh Dũng nhờ xử lý {OTHER}") == {"customer_code": None, "customer_code_other": None}
    assert _sr011_values(f"Dũng: {OTHER}") == {"customer_code": None, "customer_code_other": None}
    assert _sr011_values(f"Shop báo sai {OTHER}") == {"customer_code": None, "customer_code_other": None}
    assert _sr011_values(f"đang dùng {OTHER}") == {"customer_code": None, "customer_code_other": None}
    one = _check(_table_text(f"Chuyển mã TCQG {TCQG}: khách đang dùng mã {OTHER}, cần gắn {RIGHT}"))
    assert one["complete"] == 0 and len(one["missing_list"]) == 1  # only the other code is missing


def test_the_labels_that_are_kept_still_read_the_code():
    assert _sr011_values(f"Mã KH đúng: {RIGHT}")["customer_code"] == RIGHT.lower()
    assert _sr011_values(f"mã khách hàng đúng {RIGHT}")["customer_code"] == RIGHT.lower()
    assert _sr011_values(f"nhận mã {RIGHT}")["customer_code"] == RIGHT.lower()
    assert _sr011_values(f"Mã KH còn lại: {OTHER}")["customer_code_other"] == OTHER.lower()
    assert _sr011_values(f"mã KH sai: {OTHER}")["customer_code_other"] == OTHER.lower()
    assert _sr011_values(f"cần gỡ {OTHER}")["customer_code_other"] == OTHER.lower()
    assert _sr011_values(f"xoá khỏi {OTHER}")["customer_code_other"] == OTHER.lower()


def test_the_gate_reads_a_short_lp_code_like_sr181_does():
    """#2730: on RSA VAC CI a customer code is LP + 7 digits (LP5842266); PROD tickets carry LP + 18 digits."""
    got = _check(_table_text(f"Chuyển mã TCQG {TCQG} từ mã KH còn lại: LP5842267 sang mã KH đúng: LP5842266"))
    assert got["complete"] == 1 and got["missing_list"] == []


# ── helpers ─────────────────────────────────────────────────────────────────────────────────────


def _run_cases(tmp_path: Path, *ids: str):
    """The golden config + only the named cases, run on the fake engine as the long_chau instance."""
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

    lines = [line for line in (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines() if line.strip()]
    keep = [lines[0]] + [line for line in lines[1:] if json.loads(line)["id"] in ids]
    assert len(keep) == len(ids) + 1
    one = tmp_path / "one.jsonl"
    one.write_text("\n".join(keep) + "\n", encoding="utf-8")
    return run_golden(one, tmp_path / "out", compile_workflows(load_pack_file(f"{STEM}.json")), tenant="long_chau")


def _record_mock_calls(monkeypatch) -> list[tuple[str, dict]]:
    """``[(server.tool, arguments)]`` of every MCP call the fake engine makes, in order."""
    from services.tests._golden_fake_engine import GoldenMocks

    seen: list[tuple[str, dict]] = []
    real = GoldenMocks.run

    def run(self, server, tool, arguments, **kw):
        seen.append((f"{server}.{tool}", json.loads(json.dumps(arguments))))
        return real(self, server, tool, arguments, **kw)

    monkeypatch.setattr(GoldenMocks, "run", run)
    return seen


def _card_text(engine, run: dict) -> str:
    """What the AMS approver reads: the approval payload of the compiled step, resolved on the run's variables."""
    from services.runtime.executor import _resolve_value

    state = engine._state[run["run_id"]]
    step = next(s for s in state["compiled"].definition["steps"] if s["id"] == "s03_approval")
    return json.dumps(_resolve_value(step["payload"], state["vars"]), ensure_ascii=False)
