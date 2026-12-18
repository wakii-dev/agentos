"""#2757 / #2954 (spec ams-sr-09-1 R-2, R-5…R-7, RW-1…RW-9) — wf_ams_sr_09_1 3.0.0 «Phân quyền IAM» in the W6 pack, khuôn SR-06.1.

A hand-written fragment REPLACES the 1.1.7 draft (the overlay holds the draft back with ``deploy: false``) and includes the shared
block ``ams_confirm_evidence`` (Monitor check, ticket read, opinions, Inside titles, picture OCR — the SR-06.1 expressions verbatim).
The confirm rule is SR-06.1's plus the system owner: reporter with a title the tenant policy exempts ⇒ no confirm; a valid confirmer is the owner (PIC) of
the system in ``ams_system_owners`` or a person whose title the policy exempts (``ams_title_policy_*``, #3007); a confirm picture counts. Missing ⇒ ONE hand-off to WF-W1-04
(keep_status), never a 2.3 card, never a comment written by the use case. IAM is read through aegis as the ticket Monitor, nothing is
written to IAM; a conclusion is ONE hand-off to WF-W1-02. No ticket trigger and no reminder workflow: «1. Confirm» is a To Do status,
so W1-01 re-scans the ticket when the project comments (spec OQ-15). Assignee = Monitor is set once by W1 at the scan
(``ams_use_case_fields`` monitor_only), so no hand-off passes ``assignee`` / ``monitor_only``.
Behaviour is scored by the goldens ``wf_ams_sr_09_1*.jsonl`` (OCR double :data:`OCR`); this file pins the shape and both sides of
each hand-off. Red when reverted: the 2.x cards / labels / trigger / reminder back, the owner dropped from the rule, the block's
expressions drifting from SR-06.1's, or a second hand-off on one path.
"""
from __future__ import annotations

import base64
import copy
import json
import re
import sys
from pathlib import Path

import pytest

from services.runtime.specs.guard import eval_guard_tristate
from services.tests._golden_fake_engine import _interpret, compiled_definition, load_pack_file

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden"
PACK_FILE = "ams-w6-access-config-admin.json"
W1_FILE = "ams-w1-ticket-coordination.json"
WF, REMIND = "wf_ams_sr_09_1", "wf_ams_sr_09_1_remind"
BLOCK, SR06_BLOCK = "ams_confirm_evidence", "ams_data_export"
#: keys W1 sets once at the scan; SR-09.1 never passes them (Assignee = Monitor comes from ams_use_case_fields monitor_only)
SCAN_ONLY = ("assignee", "monitor_only")
OUTCOMES = ("has_role", "granted", "to_project", "ask_requester", "not_found", "cannot_check", "not_granted", "unresolved", "waiting")
TO_W102 = {"has_role", "granted", "to_project", "not_found"}
#: the OCR double of the golden: synthetic picture bytes → the text the self-hosted vision tier would read
OCR = {base64.b64encode(b"MOCK-PNG-sr091-confirm.png").decode(): "<!-- attachment: 1 -->\nZalo HuyTN20: Đồng ý cấp quyền cho bạn này nhé.",
       base64.b64encode(b"MOCK-PNG-sr091-screen.png").decode(): "<!-- attachment: 1 -->\nMock Billing — màn hình đăng nhập"}


def fake_read_document(data, params, ctx) -> dict:
    """Stands in for ``_ref_document.read_document`` (object store + vision tier) offline; a picture the double does not know
    has no text, as the real reader says (``image_no_text``)."""
    import pandas as pd

    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d) for d in (data if isinstance(data, list) else [data])]
    texts = [OCR.get(str(r)) for r in refs]
    if not all(texts):
        raise OperationError("read_ref (document): [image_no_text] không đọc được chữ nào từ tệp đính kèm", kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _pack() -> dict:
    return _load(PACKS / PACK_FILE)


def _wf(wf_id: str, pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(wf_id)["definition"]["steps"]}


def _w1_inputs(wf_id: str) -> set[str]:
    wf = next(w for w in _load(PACKS / W1_FILE)["workflows"] if w["id"] == wf_id)
    inputs = wf["definition"]["inputs"]
    return set(inputs) if isinstance(inputs, dict) else {i["name"] if isinstance(i, dict) else i for i in inputs}


def _handoffs(wf_id: str = WF) -> list[dict]:
    return [s for s in _wf(wf_id)["definition"]["steps"] if s.get("skill_ref", {}).get("skill_id") == "workflow_handoff"]


def _block(name: str) -> dict:
    return _load(PACKS / "authoring" / "blocks" / f"{name}.json")


_COMPILED: dict = {}


def _derive(step_id: str, row: dict) -> dict:
    """The one record of the column_derive ``step_id`` of WF on ``row``, by the repo's own engine."""
    if not _COMPILED:
        _COMPILED.update({s["id"]: s for s in compiled_definition(load_pack_file(PACK_FILE), WF)["steps"]})
    out = _interpret(_COMPILED[step_id]["config"]["skill_spec"], {"rows": [row]}, "run_t", step_id)
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame


# ── fragment + block, overlay, nothing of 2.x / 1.1.7 left ───────────────────────────────────────────


def test_fragment_with_its_block_is_the_shipped_workflow():
    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_from_template_blocks import insert_blocks

    frag = _load(PACKS / f"authoring/fragments/{WF}.json")
    wf = copy.deepcopy(frag["workflow"])
    insert_blocks(copy.deepcopy(_pack()), wf, frag["include_blocks"], WF)
    assert wf == _wf(WF)
    assert frag["include_blocks"] == [{"block": BLOCK, "params": {"use_case": "SR-09.1"}, "before": "s00v_requester_version"}]


def test_overlay_holds_the_draft_back_and_the_reminder_is_gone():
    ov = _load(PACKS / f"authoring/{PACK_FILE}")
    assert ov["workflows"][WF] == {"deploy": False}
    assert ov["include_workflows"] == [WF]
    assert _wf(WF)["version"] == "3.9.0"  # 3.9.0 = #3167 C (IAM by mail); 3.8.0 = #3179; 2.0.1 = #2920; 2.2.0 = #2926; 2.2.1 = #2984; 3.0.0 = #2954; 3.1.0, 3.2.0 = #3076; 3.3.0 = #3142 / #3132 (dev did not take it); 3.4.0 = #3146; 3.5.0 = #3153 (dev did not take it); 3.6.0 = #3162; 3.7.0 = #3167
    pack = _pack()
    assert REMIND not in {w["id"] for w in pack["workflows"]}
    assert f"workflow:{REMIND}" not in pack["intent_labels"] and REMIND not in pack["deployment"]["workflow_tenants"]
    assert not (PACKS / f"authoring/fragments/{REMIND}.json").exists()
    assert not list(GOLDEN.glob(f"{REMIND}*.jsonl"))


def test_only_the_chat_trigger_and_no_label_of_its_own():
    # RW-5 / OQ-15: no ticket trigger, no reminder; W1-01 re-scans a «1. Confirm» ticket (a To Do status)
    assert _wf(WF)["triggers"] == [{"kind": "chat"}]
    text = json.dumps(_wf(WF), ensure_ascii=False)
    assert "ams-sr-09-1-awaiting" not in text and "labels" not in _steps()["s06_handoff"]["params"]["handoff_inputs"]


def test_the_ticket_is_read_once_through_the_block_on_the_jira_server():
    # RW-6: mcp_jira_jira_get_issue (server jira) as SR-06.1 — not jira-requester-read
    steps = _steps()
    reads = [sid for sid, s in steps.items() if "get_issue" in (s.get("skill_ref") or {}).get("skill_id", "")]
    assert reads == ["ib_ticket"] and steps["ib_ticket"]["skill_ref"] == {"skill_id": "mcp_jira_jira_get_issue", "version": "1.2.0"}
    assert _wf(WF)["definition"]["mcp_server_strategies"] == {
        "iam-catalog": "item_actor_sso", "iam-user-access": "item_actor_sso",
        "ict-employee-title": "item_actor_sso", "lc-employee-title": "item_actor_sso",
        "jira-files": "skill_owner_secret"}  # #3076 C: the picture download reads with the owner connection


def test_monitor_comes_from_w1_and_is_never_chosen_or_written():
    # RW-8: ib_start guards the read; nothing in the workflow writes the Monitor field
    steps = _steps()
    assert steps["ib_ticket"]["guard"] == "ib_start.rows_derived.0.has_monitor == 1"
    assert steps["ib_start"]["inputs"]["rows"][0] == {"monitor": "${monitor?}"}
    skills = {(s.get("skill_ref") or {}).get("skill_id", "") for s in steps.values()}
    assert not any("update_issue" in s or "add_comment" in s or "transition" in s for s in skills), skills


def test_no_remnant_of_the_1_1_7_draft_or_the_2_x_flow():
    pack = _pack()
    assert "iam" not in {s["server_key"] for s in pack["mcp_servers"]}
    text = json.dumps(_wf(WF, pack), ensure_ascii=False)
    for gone in ("grant_permission", "get_user_permissions", "jira_add_comment", "s02b_received_approval",
                 "s02c_confirm_approval", "s05ar_outcome", "s06r_handoff", "confirm_facts", "jira-requester-read.jira_get_issue"):
        assert gone not in text, gone
    approvals = {sid for sid, s in _steps().items() if s["type"] == "approval"}
    assert approvals == {"s01c_app_card", "s04_grant_approval"}  # RW-2: no card at 2.3


# ── the block is SR-06.1's, not a copy that drifts (RW-1, RW-3, RW-9) ────────────────────────────────


def _exprs(step: dict) -> dict[str, str]:
    return {d["as"]: d["expr"] for d in step["params"].get("derivations", [])}


def test_the_block_reuses_the_sr_06_1_steps_verbatim():
    mine = {s["id"]: s for s in _block(BLOCK)["steps"]}
    theirs = {s["id"]: s for s in _block(SR06_BLOCK)["steps"]}
    for sid in ("ib_start", "ib_ticket", "ib_opinion", "ib_image_fetch", "ib_image_ocr", "ib_title_ict", "ib_title_lc"):
        a, b = copy.deepcopy(mine[sid]), copy.deepcopy(theirs[sid])
        for s in (a, b):
            s.pop("source_ref", None)
            s.pop("title", None)
        assert a == b, sid
    assert mine["ib_opinion"]["skill_ref"] == {"skill_id": "ams_reply_opinion", "version": "1.0.0"}
    assert mine["ib_opinion"]["inputs"]["rows"][0]["words"] == "${table.ams_data_export_words}"
    for name in ("said", "long_comments", "who", "ams_accounts", "ticket_unread", "image_max_bytes", "image_max_px"):
        assert _exprs(mine["ib_facts"])[name] == _exprs(theirs["ib_facts"])[name], name
    for name in ("image_texts", "image_failed", "worded_images", "refused_images", "image_flags", "affirmed_images"):
        assert _exprs(mine["ib_images"])[name] == _exprs(theirs["ib_template"])[name], name
    titles = _exprs(mine["ib_titles"])
    for name, expr in _exprs(theirs["ib_titles"]).items():  # only «which Inside first» comes from an input (a tenant default)
        assert titles[name] == expr.replace("'{{title_first}}' == 'ict'", "cell_text(col['first']) != 'lc'"), name
    assert set(_block(BLOCK)["external_tables"]) == {"ams_monitors", "ams_data_export_words", "ams_title_policy_ict", "ams_title_policy_lc"}


def test_which_inside_first_is_a_tenant_default():
    inputs = {i["name"]: i for i in _wf(WF)["definition"]["inputs"]}
    assert inputs["title_first"]["default"] == "${tenant.ams_title_first}"
    params = _pack()["deployment"]["tenant_params"]
    assert (params["fptshop"]["ams_title_first"], params["long_chau"]["ams_title_first"]) == ("ict", "lc")


def test_w7_owns_the_tables_the_block_reads_and_installs_before_w6():
    # the tables are bound BY NAME at install: W7 (owner of ams_data_export_words / ams_title_policy_*, #3007) must install first
    w7 = {t["name"] for t in _load(PACKS / "ams-w7-data-export.json")["tables"]}
    assert {"ams_data_export_words", "ams_title_policy_ict", "ams_title_policy_lc"} <= w7
    assert not {"ams_data_export_words", "ams_title_policy_ict", "ams_title_policy_lc"} & {t["name"] for t in _pack()["tables"]}
    workers = _load(PACKS / "sync/manifest.json")["workers"]
    assert workers.index("ams-w7-data-export") < workers.index("ams-w6-access-config-admin")


# ── 2.3: SR-06.1's rule + the system owner (RW-2, RW-3) ──────────────────────────────────────────────


def _person(code, verdict, title="Chức danh mẫu"):
    return {"code": code, "name": code, "title": title, "source": "LC", "verdict": verdict}


def _confirm_row(**over):
    row = {"stage": "ready", "reporter_name": "nv.tao", "confirmers": [], "people": [_person("nv.tao", "no", "Nhân viên Báo cáo")],
           "confirm_images": [], "image_failed": [], "long_comments": [], "who": "[~nv.tao]", "pics": ["HuyTN20"],
           "pic_line": "HuyTN20", "iam_state": "no_role", "conclusion_exists": 0, "project_commented": 0,
           "tag_confirmers": None, "tagged": []}  # #3167 E: no tag step ran (system in the table)
    return {**row, **over}


def _who(account):
    return {"account": account, "name": account}


@pytest.mark.parametrize(("over", "state"), [
    ({"people": [_person("nv.tao", "yes", "Phó phòng Kế toán")]}, "none-title"),             # reporter title exempted by the policy
    ({"reporter_name": "huytn20", "people": [_person("huytn20", "no")]}, "none-owner"),    # #2954 2026-12-10: reporter is the owner
    ({"reporter_name": "HuyTN20", "people": []}, "none-owner"),                              # owner reporter, no title needed
    ({"reporter_name": "HuyTN20", "pics": [], "pic_line": "", "people": [_person("HuyTN20", "no")]}, "confirm-missing"),  # owner of another system
    ({"confirmers": [_who("huytn20")]}, "owner"),                                              # the owner, any case
    ({"confirmers": [_who("HuyTN20")], "people": []}, "owner"),                                # owner even without the reporter title
    ({"confirmers": [_who("pp.mau")], "people": [_person("nv.tao", "no"), _person("pp.mau", "yes")]}, "title"),
    ({"confirmers": [_who("pp.mau")], "people": [_person("pp.mau", "yes")]}, "title"),     # B 2026-12-10: Phó/Trưởng phòng
    ({"confirmers": [_who("pp.mau")], "people": [_person("nv.tao", "unknown"), _person("pp.mau", "yes")]}, "title"),  # wins the reporter title
    ({"confirm_images": [{"file": "zalo.png"}]}, "image"),                                     # a confirm picture, no person check
    ({"confirmers": [_who("tn.mau")], "people": [_person("nv.tao", "no"), _person("tn.mau", "no")]}, "confirm-missing"),
    ({}, "confirm-missing"),
    # #3076 A (B 11/12): a reporter without a title is only «not exempt» — never stops before the confirm check
    ({"people": []}, "confirm-missing"),
    ({"people": [_person("nv.tao", "unknown")]}, "confirm-missing"),
    ({"people": [], "confirm_images": [{"file": "zalo.png"}]}, "image"),                     # TADS-68709: picture of the confirm
    ({"people": [_person("nv.tao", "unknown")], "confirm_images": [{"file": "zalo.png"}]}, "image"),
    ({"people": [], "confirmers": [_who("pp.mau")], "image_failed": []}, "confirm-missing"),  # pp.mau not found on Inside
    ({"people": [_person("nv.tao", "read-failed")]}, "title-read-failed"),                  # a system error: rerun, no question
    ({"people": [_person("nv.tao", "read-failed")], "confirm_images": [{"file": "zalo.png"}]}, "image"),
    ({"image_failed": ["shot.png"]}, "image-read-failed"),                                    # fail loud: never «no confirm»
    ({"long_comments": ["x"], "confirmers": [_who("HuyTN20")]}, "comment-too-long"),
])
def test_who_may_confirm_is_sr_06_1_plus_the_owner(over, state):
    rec = _derive("s02a_confirm", _confirm_row(**over))
    assert rec["state"] == state
    assert rec["confirmed"] == (1 if state in ("none-owner", "owner", "none-title", "title", "image") else 0)
    assert rec["to_w104"] == (1 if state == "confirm-missing" else 0)


def test_the_owner_counts_only_for_the_system_of_the_ticket():
    rec = _derive("s02a_confirm", _confirm_row(confirmers=[_who("HuyTN20")], pics=[], pic_line=""))
    assert rec["state"] == "confirm-missing" and "HuyTN20" in rec["wrong_line"]


def test_the_w1_04_question_names_the_owner_and_says_why():
    rec = _derive("s02a_confirm", _confirm_row(confirmers=[_who("tn.mau")], people=[_person("nv.tao", "no", "Nhân viên Báo cáo"),
                                                                                    _person("tn.mau", "no")]))
    why = ("Người tạo ticket có chức danh Nhân viên Báo cáo (chưa được miễn confirm) nên cần confirm của trưởng bộ phận "
           "(từ Phó phòng trở lên) hoặc owner hệ thống (HuyTN20).")
    assert rec["reply_cause"].startswith(why) and "tn.mau chưa hợp lệ" in rec["reply_cause"]
    assert rec["reply_text"].startswith("Dear anh/chị [~nv.tao], " + why)
    no_owner = _derive("s02a_confirm", _confirm_row(pics=[], pic_line=""))
    assert "hoặc owner hệ thống." in no_owner["reply_cause"] and "()" not in no_owner["reply_text"]
    missing = _derive("s02a_confirm", _confirm_row(people=[]))  # #3076 A: asks the confirm, never «update your title»
    assert missing["reply_cause"] == ("Chưa tra được chức danh của người tạo ticket trên Inside (FPT Shop và Long Châu) nên "
                                      "cần confirm của trưởng bộ phận (từ Phó phòng trở lên) hoặc owner hệ thống (HuyTN20).")
    assert "cập nhật chức danh" not in missing["reply_text"] and missing["reply_text"].startswith("Dear anh/chị [~nv.tao], Chưa tra")


# ── hand-offs: one per path, both sides of the contract ──────────────────────────────────────────────


def test_every_handoff_key_is_a_declared_input_of_its_target_and_no_scan_only_key():
    hos = _handoffs()
    assert [(s["id"], s["params"]["allowed_targets"]) for s in hos] == [("s06_handoff", ["wf_ams_w1_02"]),
                                                                        ("s07_w104", ["wf_ams_w1_04"])]
    for step in hos:
        params = step["params"]
        keys = set(params["handoff_inputs"])
        target = params["allowed_targets"][0]
        assert keys <= _w1_inputs(target), (step["id"], sorted(keys - _w1_inputs(target)))
        assert not keys & set(SCAN_ONLY), (step["id"], sorted(keys & set(SCAN_ONLY)))
        assert not set(params.get("business_keys") or []) & set(SCAN_ONLY), step["id"]
    w104 = _steps()["s07_w104"]["params"]
    assert w104["handoff_inputs"]["keep_status"] is True and w104["item_key"] == "${issue_key}:reply" and w104["single_card"] is True
    cases = {c["review"] for c in _steps()["s06_handoff"]["degrade_when_skipped"]["cases"]}
    assert cases == {"cannot_check", "not_granted", "unresolved"}


def _text_row(outcome: str, reason: str = "") -> dict:
    return {"outcome": outcome, "confirm_names": "HuyTN20", "reason": reason, "reread_note": "chưa thấy role Mock Editor",
            "key": "TADS-92001", "project": "TADS", "reporter_name": "nv.mau09", "monitor_name": "monitor.mau09", "code": "90001",
            "title_text": "01096", "system_name": "Mock Billing", "doc_link": "", "app_name": "Mock Billing",
            "roles_now": ["Mock Editor"] if outcome == "has_role" else [], "declared": "Mock Editor", "fields": [],
            "evidence_ref": "", "evidence_filename": "iam-access-check-run_t.png", "ticket_unread": 0, "ticket_mail": "",
            "review_reason": "Chức danh chưa rõ cấp (x: «y»)." if outcome == "unresolved" else ""}


@pytest.mark.parametrize(("outcome", "reason"), [(o, "") for o in OUTCOMES if o != "cannot_check"]
                         + [("cannot_check", r) for r in ("iam_failed", "no_user", "user_mismatch", "ticket_unread", "no_monitor", "roles_failed")])
def test_exactly_one_handoff_per_path_at_most(outcome, reason):
    rec = _derive("s05d_ticket_text", _text_row(outcome, reason))
    state = {"s05d_ticket_text": {"rows_derived": [rec]}}
    to_w102 = eval_guard_tristate(_steps()["s06_handoff"]["guard"], state) is True
    to_w104 = eval_guard_tristate(_steps()["s07_w104"]["guard"], state) is True
    assert (to_w102, to_w104) == (outcome in TO_W102, outcome == "ask_requester")
    if outcome in ("cannot_check", "not_granted", "unresolved"):  # no hand-off: the run is degraded with a clear reason
        assert rec["attention"] == 1 and rec["stop_reason"] and "[~" not in rec["stop_reason"]
    else:
        assert rec["attention"] == 0
    if outcome == "unresolved":
        assert rec["stop_reason"] == "Chức danh chưa rõ cấp (x: «y»)."


def _s01f_row(roles, ticket_text, role_names=("Mock Viewer", "Mock Editor")):
    return {"count": 1, "failed": 0, "status": "succeeded", "tool_error": "",
            "users": [{"userId": "u-90001", "employeeCode": "90001"}], "user_found_in": 1, "pick_ok": 1, "mismatch": 0, "ucount": 1, "ufailed": 0,
            "ustatus": "succeeded", "utool_error": "", "user_roles": [{"name": r, "isGroup": False} for r in roles],
            "code": "90001", "codes": ["90001"], "ticket_unread": 0,
            "has_monitor": 1, "app_ok": 1, "apps_read_ok": 1, "app_name": "Mock Billing",
            "iam_roles": [{"name": n} for n in role_names], "rcount": 1, "rfailed": 0, "rstatus": "succeeded", "rtool_error": "",
            "srcs": [ticket_text], "conclusion_exists": 0}


@pytest.mark.parametrize(("roles", "text", "state"), [
    (["Mock Editor"], "phan quyen mock billing, can role mock editor", "has_role"),      # named + held
    (["mock  editor"], "can role mock editor", "has_role"),                              # case / space insensitive
    (["Mock Editor"], "phan quyen mock billing cho user nay", "no_role"),                # holds a role, ticket names none
    (["Mock Viewer"], "can role mock editor", "no_role"),                                # holds another role only
    ([], "can role mock editor", "no_role"),                                             # no role at all
])
def test_has_role_only_when_the_ticket_names_the_role_and_the_user_holds_it(roles, text, state):
    assert _derive("s01f_iam_state", _s01f_row(roles, text))["iam_state"] == state


def test_a_role_through_a_group_counts_and_a_failed_user_roles_read_is_never_no_role():
    # #3132: the roles of the user come from listIamUserRoles (group roles included); 403 / error => cannot_check
    group = _s01f_row(["Mock Editor"], "can role mock editor")
    group["user_roles"] = [{"name": "Mock Editor", "isGroup": True}]
    assert _derive("s01f_iam_state", group)["iam_state"] == "has_role"
    for bad in ({"ucount": 0, "ufailed": 1, "ustatus": "failed"}, {"ustatus": "failed"}):
        out = _derive("s01f_iam_state", {**_s01f_row([], "can role mock editor"), **bad})
        assert (out["iam_state"], out["reason"]) == ("cannot_check", "user_roles_failed")
    empty = _derive("s01f_iam_state", _s01f_row([], "can role mock editor"))  # [] = the user has no role
    assert (empty["iam_state"], empty["reason"]) == ("no_role", "")
def test_the_roles_read_failing_is_cannot_check_only_when_the_user_has_roles():
    bad = {**_s01f_row(["Mock Editor"], "can role mock editor"), "rcount": 0, "rfailed": 1, "rstatus": "failed"}
    assert _derive("s01f_iam_state", bad)["reason"] == "roles_failed"
    none = {**_s01f_row([], "can role mock editor"), "rcount": 0, "rfailed": 1, "rstatus": "failed"}
    assert _derive("s01f_iam_state", none)["iam_state"] == "no_role"


# ── tables, cards ───────────────────────────────────────────────────────────────────────────────────


def test_owner_table_is_in_the_w6_pack_not_in_w1():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_system_owners")
    assert table["version"] == "1.0.0" and table["rows"]
    assert {c["name"] for c in table["columns"]} == {"chain", "project", "system", "match", "owner", "pic", "doc_link", "active"}
    assert "ams_system_owners" not in {t["name"] for t in _load(PACKS / W1_FILE)["tables"]}
    for row in table["rows"]:
        assert re.fullmatch(r"[A-Za-z0-9._-]{2,64}", row["pic"]), row


def test_grant_card_6_1_requires_the_granted_role():
    card = _steps()["s04_grant_approval"]
    assert card["type"] == "approval" and card["approver_role"] == "ams.approver"
    fields = {f["name"]: f for f in card["editable_inputs"]}
    assert set(fields) == {"granted_roles"} and fields["granted_roles"]["required"] is True
    assert fields["granted_roles"]["multiple"] is True


# ── #2926: câu comment Jira theo «Kịch bản comment» của sheet AMS v02 (5.1, Bước 8) ──────────────────
EVID = " (Ảnh kết quả đính kèm ticket.)"


def _say(outcome: str, **over) -> dict:
    return _derive("s05d_ticket_text", {**_text_row(outcome), "evidence_ref": "ref-1", **over})


def test_project_note_asks_the_project_without_tagging_the_assignee():
    note = _say("to_project", confirm_names="HuyTN20", doc_link="https://x.example/doc", title_text="chức danh 01096")["ticket_note"]
    assert note.splitlines()[0] == "Nhờ team dự án hỗ trợ cập nhật tài liệu phân quyền cho yêu cầu này giúp AMS ạ."
    assert note.splitlines()[1:] == ["Người dùng: mã Inside 90001, chức danh 01096.", "Hệ thống: Mock Billing.",
                                     "Người confirm: HuyTN20.", "Tài liệu phân quyền: https://x.example/doc"]
    assert "@" not in note and "[~" not in note


def test_conclusion_comments_follow_the_sheet_and_has_role_no_longer_claims_a_grant():
    granted = _say("granted", roles_now=[], declared="Mock Editor")["reply_text"]
    assert granted == ("Yêu cầu phân quyền đã được hỗ trợ hoàn tất: người dùng mã Inside 90001 đã có role Mock Editor trên Mock Billing. "
                       "Nhờ [~nv.mau09] kiểm tra lại giúp em nhé." + EVID)
    has_role = _say("has_role")["reply_text"]
    assert has_role == ("Kiểm tra trên IAM thấy người dùng mã Inside 90001 đã có sẵn role Mock Editor trên Mock Billing nên không cần cấp thêm. "
                        "Nhờ [~nv.mau09] kiểm tra lại giúp em nhé." + EVID)
    assert _say("has_role", evidence_ref="")["reply_text"].endswith("giúp em nhé.")  # không có ảnh: bỏ câu ảnh
    assert _say("ask_requester")["reply_text"] == ""  # RW-4: the 2.4 question is W1-04's (s02a_confirm), not a W1-02 text


def test_not_found_comment_is_only_for_an_answer_from_iam_and_goes_to_the_requester():
    rec = _derive("s05d_ticket_text", _text_row("not_found", "no_user"))
    assert rec["reply_text"] == ("Nhờ [~nv.mau09] check lại thông tin mã Inside 90001 đang không khớp với thông tin AMS kiểm tra được trên IAM. "
                                 "Nếu vẫn cần phân quyền, anh/chị vui lòng cập nhật lại mô tả / ảnh đính kèm cho chính xác ạ.")
    assert (rec["reply_only"], rec["pl_classify_only"], rec["reply_to_testing"], rec["to_w102"], rec["to_w104"], rec["attention"]) == (
        True, True, False, 1, 0, 0)
    for reason in ("iam_failed", "apps_failed", "roles_failed", "no_app"):
        rec = _derive("s05d_ticket_text", _text_row("cannot_check", reason))
        assert rec["to_w102"] == 0 and rec["attention"] == 1 and rec["reply_text"] == ""
    s05a = _exprs(_steps()["s05a_outcome"])["outcome"]
    assert "'not_found' if col['reason'] in ['no_user', 'user_mismatch'] and col['conclusion_exists'] == 0" in s05a
    both = _derive("s05d_ticket_text", {**_text_row("not_found", "user_mismatch"), "ticket_mail": "x@example.com"})  # #3167 C: asks for both
    assert "mã Inside 90001 và mail trên ticket" in both["reply_text"] and "x@example.com" not in both["reply_text"]


# ── golden (offline, OCR double) ─────────────────────────────────────────────────────────────────────


def run_golden_with_ocr(name: str, out: Path):
    """The SR-09.1 golden on the shared fake engine with the OCR double (for test_s1_w6_pack too)."""
    from services.runtime.operations import _ref_document
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
    from services.tests.test_ams_2613_w7_flow import mock_title_policy

    # the shipped W7 title policies exempt no one (Portal sets them, #3007): the golden binds
    # the same synthetic policies as the SR-06.1 golden (the pack's own tables win the bind)
    pack = copy.deepcopy(load_pack_file(PACK_FILE))
    pack.setdefault("tables", []).extend(
        {"name": name, "rows": rows} for name, rows in mock_title_policy().items())
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(_ref_document, "read_document", fake_read_document)
        code, scores, _ = run_golden(GOLDEN / name, out,
                                     compile_workflows(pack, "long_chau"), tenant="long_chau")
        return code, scores


def test_the_golden_covers_every_case_of_the_e2e_list():
    ids = {json.loads(ln)["id"] for ln in (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:] if ln}
    assert {"reporter_deputy_head_needs_no_confirm", "reporter_is_the_owner_needs_no_confirm",
            "pic_confirmed_goes_straight_to_the_project", "deputy_head_confirms_by_comment",
            "confirm_by_image_ocr", "confirmer_below_deputy_head_is_not_valid", "reporter_title_missing_asks_through_w1_04",
            "project_commented_card_grant_reread_granted", "waiting_no_comment_of_the_project"} <= ids

# the golden itself runs in test_s1_w6_pack.test_golden_passes_and_the_broken_set_exits_non_zero (through run_golden_with_ocr)


def test_the_picture_download_uses_the_owner_connection():
    """#3076 C: ib_image_fetch reads jira-files; W6 declares it runner_pat, so without this override the Portal lists no
    connection for the step (SR-18.1 / SR-06.1 bind the owner's Jira connection the same way)."""
    strategies = _wf(WF)["definition"]["mcp_server_strategies"]
    assert strategies["jira-files"] == "skill_owner_secret"
    assert {k: v for k, v in strategies.items() if k != "jira-files"} == {
        "iam-catalog": "item_actor_sso", "iam-user-access": "item_actor_sso",
        "ict-employee-title": "item_actor_sso", "lc-employee-title": "item_actor_sso"}
    assert any(s["id"] == "ib_image_fetch" for s in _wf(WF)["definition"]["steps"])
