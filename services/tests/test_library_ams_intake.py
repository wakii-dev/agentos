"""Library pack ``library-ams-intake`` — one-job AMS intake skills (spec ams-w1-intake-skills).

R-1 / AD-1: ``ams_use_case_detect``, ``ams_use_case_route``, ``ams_ticket_fields_plan`` and
``ams_requester_ask_text`` keep W1-01's fields / derivations LITERAL in the definition and
declare no parameters. Until W1-01 binds them (T-5) its steps still carry the same params
inline, so this file pins the two equal (one source of logic); once a step binds the skill,
the check follows the binding instead.

R-2 / AD-3: ``ams_ticket_required_check`` reads the per-use-case rule table
(``ams_ticket_required_fields`` + optional ``source``) — run here through the SAME binder +
interpreter + ``derive_column`` op a workflow uses (no DB), against the logic it generalises:
SR-23.1 ``s00b_ticket_facts`` (table rows, fold_text) and INC-15.1 ``s00c_requester_info``.
Synthetic, PII-free tickets only.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

import tools.mcp_mock as mock
from services.runtime.skills.contract_trial import bind_usage, trial
from services.runtime.specs.expr_engine import evaluate
from services.runtime.specs.interpreter import Interpreter
from services.runtime.workforce_seed import load_pack
from services.runtime.workforce_seed.pack_sync import load_manifest
from services.runtime.workforce_seed.skill_library import LibraryError, validate_library_entries

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
LIB = PACKS / "library-ams-intake.json"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"

#: skill → (W1-01 step it was lifted from, the op param it bakes in)
LIFTED = {
    "ams_use_case_detect": ("s02_detect", "fields"),
    "ams_use_case_route": ("s07a_project_key", "derivations"),
    "ams_ticket_fields_plan": ("s07d_fields", "derivations"),
    "ams_requester_ask_text": ("s05a_ask_text", "derivations"),
}
CHECK = "ams_ticket_required_check"
#: #2332 (spec ams-use-case-contract R-1): ams_ticket_fields_plan 1.1.0 — applies = has a route;
#: #2357 (spec ams-w1-monitor-gate-no-route): 1.2.0 — applies = has a project_key;
#: #2412 / #2413 (spec ams-w1-monitor-label-uc-classify): fields_plan 1.3.0 (assignee from the
#: Monitor without a route), use_case_route 1.1.0 (none_of, no-diacritics match, code norm)
#: #2618 (spec ams-w1-01-group-route): use_case_route 1.2.2 — group from the ticket code first,
#: keywords score only inside the group (code is the fallback via route_keys, table canon);
#: 1.2.1 = review of MR !1137 (requester note column, one token, two digits, table suffix);
#: 1.2.2 = owner 07/12: leading zeros are padding, a third non-zero digit is still refused
#: #2681 (spec ams-inc-26-1-aegis): use_case_route 1.3.0 on top of 1.2.2 - optional issue_type + variants,
#: the chosen use case becomes variant_use_case on a matching row; 1.2.2 stays shipped (published on ci)
#: #2841: fields_plan 1.4.0 — + the ack_comment column (W1-02 posts it after the Monitor card)
VERSION = {"ams_ticket_fields_plan": "1.7.0",  # #3260 R-15 (1.6.0: #3166 R-14 (1.5.0: #2993 R-13)
           "ams_use_case_route": "1.5.0",  # #3069: ignore Jira field labels for none_of
           # #2333 (D-B): + source media_attachment (image OR clip)
           # #2613: + source template_attachment / + extract field export_rule
           # TADS-68538: 1.4.0 - image_attachment with pattern N needs N ticket images
           # #3100: 1.5.0 - pasted image links do not count + image_link_only
           # #3157: 1.6.0 - image_link_only reads every human comment after the bot's last one
           # #3259: 1.7.0 - + source column_rule / column_template (W1-01 only)
           "ams_ticket_required_check": "1.7.0",
           "ams_use_case_detect": "1.2.0",  # #3082: memo on extract_fields
           "ams_requester_ask_text": "1.3.0",  # #3230: re-ask once per person comment, ledger by UTC time (1.2.0 / 1.1.0 kept)
           # #2375 (AD-12): + optional mode / evidence_file_pattern
           "ams_requester_version": "1.1.0",
           "ams_mail_title_write": "1.1.0"}  # #3339: + subject_rest
#: #2375 AD-12: the one definition whose usage parameters choose the version RULE (mode,
#: evidence-file pattern) — not an op-chain edit; every other definition declares none (AD-1).
PARAMETERS = {"ams_requester_version": ["mode", "evidence_file_pattern"]}
#: Older versions the pack still ships because a usage pins them (W2 INC-15.1 ib_fields_plan and
#: the block ams_ticket_intake: fields plan 1.1.0 and route 1.0.0 — their chatbot branch always
#: has a route, #2357 AD-1); fields plan 1.2.0 is kept for the #2357 / #2412 comparison tests.
KEPT = {("ams_ticket_fields_plan", "1.1.0"), ("ams_ticket_fields_plan", "1.2.0"),
        ("ams_ticket_fields_plan", "1.3.0"), ("ams_ticket_fields_plan", "1.4.0"), ("ams_ticket_fields_plan", "1.5.0"), ("ams_ticket_fields_plan", "1.6.0"),  # #3260: W1-01 moved to 1.7.0  # #3166: W1-01 moved to 1.6.0  # #2993: W1-01 moved to 1.5.0; #2841: no workflow pins it any more; kept for the #2411 comparison
        ("ams_use_case_route", "1.0.0"), ("ams_use_case_route", "1.1.0"),
        ("ams_use_case_route", "1.2.2"), ("ams_use_case_route", "1.3.0"), ("ams_use_case_route", "1.4.0"),
        ("ams_requester_ask_text", "1.0.0"),
        ("ams_requester_ask_text", "1.1.0"),  # #2938: W1-01 moved to 1.2.0; kept (test_ams_2703 reads it)
        ("ams_requester_ask_text", "1.2.0"),  # #3230: W1-01 moved to 1.3.0; kept for the comparison (test_ams_3230)
        # #2613: W2, its fragments and the intake block still pin these (W1-01 1.87.0 moved, T-5)
        ("ams_ticket_required_check", "1.2.0"), ("ams_use_case_detect", "1.0.0"),
        ("ams_ticket_required_check", "1.3.0"),
        ("ams_ticket_required_check", "1.4.0"), ("ams_use_case_detect", "1.1.0"),
        ("ams_ticket_required_check", "1.5.0"),
        ("ams_ticket_required_check", "1.6.0"),
        ("ams_mail_title_write", "1.0.0")}  # #3339: W7 moved to 1.1.0; 1.0.0 kept (published on dev)  # #3259: W1-01 moved to 1.7.0; W5 SR-16.1 / SR-18.1 pin 1.6.0  # #3157: W1-01 moved to 1.6.0  # #3082: W1-01 / W7 moved to 1.2.0 (memo)  # #3100: W1-01 moved to 1.5.0  # TADS-68538: W1-01 moved to 1.4.0; kept like fields plan 1.3.0
#: Operation count per skill: one job each (P1.2). #2403: the required check is still ONE job
#: (has the ticket every required field?), built as a fixed 7-op pipeline: one row per comment,
#: parse each comment's created as UTC, drop the ones in the AgentOS ledger, group back to one
#: row per ticket, join to the ticket row, then the original presence check.
OPS = {CHECK: 7}
IMG = {"filename": "anh.png", "mime_type": "image/png"}
ORDER = "99001000000000000001502"


def _entries() -> dict[str, dict]:
    """The CURRENT version of every definition (``KEPT`` older ones are not in the map)."""
    return {e["skill_id"]: e for e in json.loads(LIB.read_text("utf-8"))["skills"]
            if (e["skill_id"], e["version"]) not in KEPT}


def _steps(pack: Path, wf_id: str) -> dict[str, dict]:
    wf = next(w for w in json.loads(pack.read_text("utf-8"))["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _run(skill_id: str, rows: list[dict]) -> list[dict]:
    """One usage of a definition (no params — it declares none) on ``rows``, through the
    loader's binder + the ONE skill-spec validator + the interpreter's derive_column op."""
    spec = bind_usage(_entries()[skill_id], {})
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"rows": pd.DataFrame(rows)}, extra={"run_id": "t", "step_id": "t"}))
    return result.outputs["rows_derived"].to_dict("records")


# ── (a) the pack loads, validates, ships, trials ────────────────────────────────


def test_pack_loads_and_every_definition_validates():
    pack = load_pack(str(LIB))  # the ONE pack loader (schema + library checks)
    assert pack["pack_id"] == "library-ams-intake"
    entries = validate_library_entries(json.loads(LIB.read_text("utf-8")))
    assert {(e["skill_id"], e["version"]) for e in entries
            if (e["skill_id"], e["version"]) in KEPT} == KEPT  # a pinned older version ships
    entries = [e for e in entries if (e["skill_id"], e["version"]) not in KEPT]
    assert sorted(e["skill_id"] for e in entries) == sorted(  # #2345; #2830 ams_reply_opinion; #3149 reply_approval_classify
        [*LIFTED, CHECK, "ams_requester_version", "ticket_agent_comments", "ams_reply_opinion",
         "reply_approval_classify", "ams_export_spec_classify",  # #3259
         "ams_mail_title_write",  # #3318
         "ams_required_value_find"])  # #3342
    for e in entries:
        assert (e["version"], e["status"], e["credential"], e["delegation_level"]) == \
            (VERSION.get(e["skill_id"], "1.0.0"), "published", "none", "L0"), e["skill_id"]
        assert [p["name"] for p in e["parameters"]] == PARAMETERS.get(e["skill_id"], []), \
            e["skill_id"]  # AD-1: logic is fixed in the definition (AD-12: one exception)
        assert len(e["spec"]["operations"]) == OPS.get(e["skill_id"], 1), e["skill_id"]  # one job each (P1.2)
        # no library key: the template generator never picks these by phrase
        assert "provenance" not in e["spec"], e["skill_id"]


def test_pack_is_synced_after_deploy_with_the_other_libraries():
    assert "library-ams-intake" in load_manifest()["libraries"]


@pytest.mark.parametrize("skill_id", [*LIFTED, CHECK])
def test_contract_trial_is_green(skill_id):
    assert trial(mock, _entries()[skill_id])


@pytest.mark.parametrize("skill_id", [*LIFTED, CHECK])
def test_a_usage_cannot_override_the_baked_logic(skill_id):
    _, key = LIFTED.get(skill_id, (None, "derivations"))
    with pytest.raises(LibraryError, match="not inputs declared by the definition"):
        bind_usage(_entries()[skill_id], {key: []})


# ── (b) one source of logic with W1-01 ───────────────────────────────────────────


@pytest.mark.parametrize("skill_id", list(LIFTED))
def test_baked_params_equal_the_w1_01_step(skill_id):
    step_id, key = LIFTED[skill_id]
    entry = _entries()[skill_id]
    baked = entry["spec"]["operations"][0]["params"]
    steps = _steps(W1, "wf_ams_w1_01")
    binding = [s for s in steps.values()
               if (s.get("skill_ref") or {}).get("skill_id") == skill_id]
    if binding:  # T-5 landed: W1-01 runs the library definition itself
        for step in binding:
            assert step["skill_ref"]["version"] == entry["version"], step["id"]
            assert key not in (step.get("params") or {}), step["id"]
        return
    step = steps[step_id]
    assert step["params"] == baked  # deep-equal: same fields / derivations, same order
    assert json.dumps(step["params"], ensure_ascii=False) == \
        json.dumps(baked, ensure_ascii=False)


# ── (c) ams_ticket_required_check ───────────────────────────────────────────────

#: INC-15.1 written as table rows: s00c_requester_info's four checks, patterns folded
#: (the step matches on fold_text). Synthetic fixture for this test (T-2 owns the data).
INC151 = [
    {"use_case": "INC-15.1", "field": "order_code", "label": "mã đơn hàng", "pattern": ""},
    {"use_case": "INC-15.1", "field": "customer_phone", "label": "SĐT khách hàng",
     "pattern": "(?<!\\d)(0|\\+?84)[ .\\-]?[35789](?:[ .\\-]?\\d){8}(?!\\d)", "source": "text"},
    {"use_case": "INC-15.1", "field": "points", "label": "điểm cần hoàn",
     "pattern": "(?<![\\d.,])\\d[\\d.,]*[ \\t]*diem|diem(?:[ \\t]+can[ \\t]+hoan)?"
                "[ \\t*|]*[:=\\-]?[ \\t*|]*\\d"},
    {"use_case": "INC-15.1", "field": "image", "label": "ảnh đính kèm", "pattern": "",
     "source": "image_attachment"},
]


def _ticket(**row) -> dict:
    base = {"use_case": "INC-15.1", "required": INC151, "summary": "", "description": None,
            "comments": None, "attachments": None, "agent_comment_times": [],
            "provided": {"order_code": ORDER, "customer_phone": None}}
    return {**base, **row}


def test_inc151_complete_ticket():
    out = _run(CHECK, [_ticket(description="Cần hoàn 50 điểm, SĐT khách 0901 234 567",
                               attachments=[IMG])])[0]
    assert (out["has_rules"], out["complete"], out["missing_list"], out["missing_text"]) == \
        (1, 1, [], "")
    assert out["missing_sentence"] == ""
    assert [r["field"] for r in out["rules"]] == [r["field"] for r in INC151]


def test_inc151_missing_phone_and_image_in_table_order():
    out = _run(CHECK, [_ticket(description="Cần hoàn 50 điểm",
                               attachments=[{"filename": "bb.pdf",
                                             "mime_type": "application/pdf"}])])[0]
    assert out["complete"] == 0
    assert out["missing_list"] == ["SĐT khách hàng", "ảnh đính kèm"]
    assert out["missing_text"] == "SĐT khách hàng, ảnh đính kèm"
    assert out["missing_sentence"] == ("Requester chưa cung cấp đủ thông tin trên ticket, còn "
                                       "thiếu: SĐT khách hàng, ảnh đính kèm.")


def test_a_use_case_without_rows_is_complete_and_says_so():
    out = _run(CHECK, [_ticket(use_case="INC-99.9", description="x")])[0]
    assert (out["has_rules"], out["complete"], out["missing_list"]) == (0, 1, [])
    out = _run(CHECK, [_ticket(required=None, description="x")])[0]
    assert (out["has_rules"], out["complete"]) == (0, 1)


@pytest.mark.parametrize(("provided", "order_missing"), [
    ({"order_code": ORDER}, False),
    ({"order_code": ""}, True),        # a blank run input is not a value
    ({"order_code": None}, True),
    (None, True),
    ({}, True),
])
def test_a_filled_run_input_makes_the_field_present(provided, order_missing):
    out = _run(CHECK, [_ticket(description="hoàn 20 điểm, SĐT 0901234567",
                               attachments=[IMG], provided=provided)])[0]
    assert ("mã đơn hàng" in out["missing_list"]) is order_missing
    assert out["missing_list"] == (["mã đơn hàng"] if order_missing else [])


def test_a_typed_phone_counts_and_an_unknown_source_is_missing_not_silent():
    out = _run(CHECK, [_ticket(description="hoàn 20 điểm", attachments=[IMG],
                               provided={"order_code": ORDER,
                                         "customer_phone": "0901234567"})])[0]
    assert out["complete"] == 1
    rows = [*INC151[:3], {**INC151[3], "source": "video"}]
    out = _run(CHECK, [_ticket(required=rows, description="hoàn 20 điểm, SĐT 0901234567",
                               attachments=[IMG])])[0]
    assert out["invalid_sources"] == ["image"]
    assert out["missing_list"] == ["ảnh đính kèm"]


#: INC-15.1 s00c_requester_info cases (test_s3_w2_inc151_requester_info) — the table rows
#: above must give the SAME missing list as the step they replace (R-2 / R-6).
S00C_CASES = [
    {"description": "Cần hoàn 50 điểm, SĐT khách 0901 234 567", "attachments": [IMG]},
    {"description": "x", "comments": [{"body": "SĐT: +84 901 234 567"},
                                      {"body": "Điểm cần hoàn: 1.250"}],
     "attachments": [{"filename": "IMG_01.JPG", "mime_type": ""}]},
    {"customer_phone": "0901234567", "description": "hoàn 20 điểm", "attachments": [IMG]},
    {"description": "Cần hoàn 50 điểm", "attachments": [IMG]},
    {"description": "SĐT khách 0901234567", "attachments": [IMG]},
    {"description": "Đơn huỷ chưa hoàn điểm. SĐT 0901234567", "attachments": [IMG]},
    {"description": "Cần hoàn 50 điểm, SĐT 0901234567", "attachments": []},
    {"order_code": "", "description": "Cần hoàn 50 điểm, SĐT 0901234567",
     "attachments": [IMG]},
    {"order_code": "", "description": None, "attachments": None},
    {"description": f"Đơn {ORDER} hoàn 5 điểm", "attachments": [IMG]},
    {"description": f"||*SO/Chứng từ*|{ORDER}|\r\n||*SĐT*|0901234567|\r\n||*Điểm*|35|",
     "attachments": [IMG]},
    {"description": "||*Điểm cần hoàn*| 1.250 |\r\n||*SĐT*|0901234567|", "attachments": [IMG]},
    {"description": "||*Điểm*| |\r\n||*SĐT*|0901234567|", "attachments": [IMG]},
]


def _s00c(row: dict) -> dict:
    col = {"order_code": ORDER, "customer_phone": None, "description": None,
           "comments": None, "attachments": None, **row}
    from services.tests.test_ams_2275_intake_block import S00C_181  # #2275: s00c 1.8.1

    for name, expr in S00C_181:
        col[name] = evaluate(expr, {"col": col})
    return col


def test_inc151_rows_give_the_same_answer_as_s00c():
    rows = [_ticket(description=c.get("description"), comments=c.get("comments"),
                    attachments=c.get("attachments"),
                    provided={"order_code": c.get("order_code", ORDER),
                              "customer_phone": c.get("customer_phone")})
            for c in S00C_CASES]
    got = _run(CHECK, rows)
    for case, out in zip(S00C_CASES, got, strict=True):
        want = _s00c(case)
        assert (out["missing_text"], out["complete"]) == \
            (want["missing_text"], want["requester_ok"]), case
        assert out["missing_sentence"] == want["requester_sentence"], case


def _sr231_rows() -> list[dict]:
    doc = json.loads(W1.read_text("utf-8"))  # #2333: ams_required_fields is pack W1's
    table = next(t for t in doc["tables"] if t["name"] == "ams_required_fields")
    return table["rows"]


def _s00b_missing(ticket: dict, goal: str | None) -> list[str]:
    """Run the workflow's gate and capture; an optional chat goal is never ticket evidence."""
    from services.tests.test_ams_2121_sr23_gapfix import _derive

    row = {**ticket, "goal": goal, "required": _sr231_rows(), "ticket_error": None}
    facts = _derive("wf_ams_sr_23_1", "s00b_ticket_facts", [row])[0]
    return [r["label"] for r, present in zip(facts["rules"], facts["present"], strict=True) if not present]


SR231_TICKETS = [
    {"summary": "Đơn hàng bị sai", "description": "58000000000000000000123\n"
     "User: *nv_mock_011*\nHành động: hủy đơn sau khi chốt.\nMong muốn: xác nhận ai chốt đơn."},
    {"summary": "Kiểm tra đơn", "description": "Nhờ kiểm tra giúp đơn này"},
    {"summary": "Hóa đơn", "description": "User: 12345\n||*Mong muốn*| |"},
    {"summary": "Sửa đơn", "description": "NV: abc123 đã sửa đơn hôm qua"},
]


@pytest.mark.parametrize("goal", [None, "kiểm tra nguyên nhân"])
@pytest.mark.parametrize("ticket", SR231_TICKETS)
def test_sr231_rows_behave_as_s00b_ticket_facts(ticket, goal):
    want = _s00b_missing(ticket, goal)
    out = _run(CHECK, [{"use_case": "SR-23.1", "required": _sr231_rows(),
                        "summary": ticket["summary"], "description": ticket["description"],
                        "comments": [], "attachments": [], "provided": {},
                        "agent_comment_times": []}])[0]
    assert out["has_rules"] == 1
    assert out["missing_list"] == want
    assert out["complete"] == (1 if not want else 0)


def test_the_sr231_fixtures_cover_both_outcomes():
    """Guard against a vacuous parity test: the tickets above hit complete AND missing."""
    results = [_s00b_missing(t, None) for t in SR231_TICKETS]
    assert any(not m for m in results) and any(m for m in results)
