"""#2465 (spec ams-sr-04-2) — SR-04.2 «Xoá tài khoản gia đình».

* R-1 / R-2 / R-3 — W1-01: SĐT + khách đồng ý (ams_required_fields), confirm Trưởng bộ phận CSKH
  through the shared confirm gate, accepted only from an ams_confirmers username; «cf» approves.
* R-4 — ams_use_case_fields TADS · SR-04.2 · PL FP · Epic TADS-59033.
* R-6 / R-7 — wf_ams_sr_04_2 2.0.0: read via aegis as the Monitor, card before the only write,
  re-read by id, modified_by = the acting Monitor, note «<key>: <summary>».
* the mock's reflected `set` (the re-read sees the write).
Pure: packs, derive_column and the mock fixtures; no database, no network. The golden itself
runs in test_s3_w5_golden.py (one golden + one broken set per W5 workflow)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
W1, W5 = "ams-w1-ticket-coordination.json", "ams-w5-customer-vaccination-data.json"
UC, WF = "SR-04.2", "wf_ams_sr_04_2"


def _pack(name: str) -> dict:
    return json.loads((PACKS / name).read_text(encoding="utf-8"))


def _table(name: str) -> dict:
    return next(t for t in _pack(W1)["tables"] if t["name"] == name)


def _steps(pack: str, wf: str) -> dict[str, dict]:
    w = next(w for w in _pack(pack)["workflows"] if w["id"] == wf)
    return {s["id"]: s for s in w["definition"]["steps"]}


def _derive(pack: str, wf: str, sid: str, row: dict) -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_steps(pack, wf)[sid]["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


# ── W1: data ────────────────────────────────────────────────────────────────
def test_sr_04_2_opts_in_to_the_confirm_gate_and_has_its_required_rows():
    route = next(r for r in _table("ams_use_case_routes")["rows"] if r["use_case"] == UC)
    assert (route["workflow_id"], route["needs_confirmation"]) == (WF, 1)
    rows = [r for r in _table("ams_required_fields")["rows"] if r["use_case"] == UC]
    assert [r["field"] for r in rows] == ["customer_phone", "customer_consent",
                                          "confirmation_approved"]
    assert rows[2]["pattern"] == ""  # only the gate fills it (provided), never the ticket text


def test_the_confirmer_list_is_usernames_with_no_person_name():
    from services.runtime.workforce_seed.pack_tables import person_like, table_problems

    table = _table("ams_confirmers")
    assert table_problems(_pack(W1)) == []
    rows = [r for r in table["rows"] if r["use_case"] == UC and r["active"]]
    assert sorted(r["username"] for r in rows) == ["07426", "36588"]
    assert not [h for r in table["rows"] for v in r.values() if isinstance(v, str)
                for h in person_like(v)]


def test_fields_row_sets_pl_fp_and_the_fixed_epic():
    row = next(r for r in _table("ams_use_case_fields")["rows"] if r["use_case"] == UC)
    assert (row["project"], row["pl"], row["epic"], row["assignee"]) == (
        "TADS", "FP", "TADS-59033", "monitor")


@pytest.mark.parametrize("text,want", [
    ("KH vẫn yêu cầu xóa, đồng ý mất các quyền lợi liên quan", True),   # the sample ticket's wording
    ("khach chap nhan mat quyen loi", True),
    ("KH muốn xoá tài khoản gia đình", False),
])
def test_consent_pattern_reads_the_folded_ticket_text(text, want):
    from services.runtime.specs.expr_text import _fold_text
    import re

    row = next(r for r in _table("ams_required_fields")["rows"]
               if r["use_case"] == UC and r["field"] == "customer_consent")
    assert bool(re.search(row["pattern"], _fold_text(text))) is want


# ── W1: the gate ────────────────────────────────────────────────────────────
COMMENTS = [{"author": "Monitor Mẫu", "author_name": "70480", "created": None,
             "body": "Nhờ chị lấy thêm confirm của Trưởng bộ phận CSKH giúp em"},
            {"author": "Trưởng CSKH Mẫu", "author_name": "36588", "created": None,
             "body": "cf [~70480]"},
            {"author": "Người Khác Mẫu", "author_name": "99999", "created": None,
             "body": "cf [~70480]"}]


def _facts(confirmer: str, quote: str = "cf [~70480]", use_case: str = UC) -> dict:
    return _derive(W1, "wf_ams_w1_01", "s08c_confirm_facts", {
        "reporter": "nv.mau42", "reporter_name": "nv.mau42", "comments": COMMENTS,
        "confirmer": confirmer, "quote": quote, "evidence_image": "", "images": None,
        "use_case": use_case, "confirmers": _table("ams_confirmers")["rows"]})


@pytest.mark.parametrize("confirmer,allowed", [("Trưởng CSKH Mẫu", 1), ("Người Khác Mẫu", 0)])
def test_only_a_listed_username_confirms_and_cf_is_an_approval(confirmer, allowed):
    got = _facts(confirmer)
    assert (got["approval_word"], got["quote_in_confirmer_comment"]) == (1, 1)
    assert (got["has_allowlist"], got["confirmer_allowed"]) == (1, allowed)


def test_a_use_case_without_rows_keeps_the_old_gate():
    got = _facts("Người Khác Mẫu", use_case="SR-10.1")
    assert (got["has_allowlist"], got["confirmer_allowed"]) == (0, 1)


@pytest.mark.parametrize("allowed,want", [(1, "ok"), (0, "")])
def test_the_gate_fills_the_required_row_only_for_a_valid_listed_confirmation(allowed, want):
    got = _derive(W1, "wf_ams_w1_01", "s08k_confirm_gate", {
        "needs_confirmation": 1, "status": "2. In Progress", "quote": "cf [~70480]",
        "confirmer": "Trưởng CSKH Mẫu", "confirmer_is_reporter": 0, "approval_word": 1,
        "quote_in_confirmer_comment": 1, "confirmer_allowed": allowed, "open_cfg": []})
    assert got["confirmation_approved"] == want
    steps = _steps(W1, "wf_ams_w1_01")
    assert steps["s03r_required"]["inputs"]["rows"][0]["provided"]["confirmation_approved"] == \
        "${s08k_confirm_gate.rows_derived.0.confirmation_approved || ''}"
    assert "s08k_confirm_gate" in steps["s03r_required"]["depends_on"]


# ── SR-04.2 workflow ────────────────────────────────────────────────────────
def test_the_only_write_runs_after_the_card_as_the_monitor_with_the_ticket_reason():
    steps = _steps(W5, WF)
    card, write = steps["s02_approval"], steps["s03_inactivate"]
    assert card["type"] == "approval" and card["approver_role"] == "ams.approver"
    assert write["depends_on"] == ["s02_approval"] and write["guard"] == card["guard"]
    assert write["skill_ref"]["skill_id"] == "mcp_lc_family_write_inactivate_family"
    # #2491: the write runs with the approver's SSO (ADR-0111), the card belongs to the Monitor
    assert "actor_from" not in write["for_each"] and card["approver_from"] == "${monitor?}"
    wf = next(w for w in _pack(W5)["workflows"] if w["id"] == WF)
    assert wf["definition"]["mcp_server_strategies"] == {
        "lc-family-read": "item_actor_sso", "lc-family-write": "approver_sso"}
    assert write["params"]["modified_by"] == "${s00b_ticket_facts.rows_derived.0.actor}"
    assert steps["s04a_reread_family"]["skill_ref"]["skill_id"] == \
        "mcp_lc_family_read_get_family_by_id"
    lib = {s["skill_id"]: s for s in _pack("library-lc.json")["skills"]}
    assert lib["mcp_lc_family_write_inactivate_family"]["delegation_level"] == "L3"
    writes = [s for s in steps.values() if "family_write" in json.dumps(s.get("skill_ref"))]
    assert [s["id"] for s in writes] == ["s03_inactivate"]


def test_facts_take_the_typed_phone_when_the_ticket_has_none_and_never_put_it_in_the_reason():
    # #2653: a phone on the ticket wins over the typed one (title / description rule,
    # test_ams_2653_sr042_phone_place); the typed phone is used when the ticket text has none.
    got = _derive(W5, WF, "s00b_ticket_facts", {
        "issue_key": "TADS-9427", "phone_input": "0100 000 421",
        "summary": "Xóa TKGĐ", "description": "", "monitor_email": "m@mock.example",
        "monitor_name": "monitor.mau42", "monitor": "Monitor Mẫu 42", "reporter_name": "nv.mau42",
        "ticket_error": ""})
    assert (got["phone"], got["phone_ok"], got["actor"]) == ("0100000421", 1, "monitor.mau42")
    assert got["note_text"] == "TADS-9427: Xóa TKGĐ"
    assert got["actor_name"] == "monitor.mau42 - Monitor Mẫu 42"  # «<mã NV> - <tên>» like Helpdesk
    assert got["lookup"] == [{"phone": "0100000421", "monitor_email": "m@mock.example"}]


@pytest.mark.parametrize("status,want", [("ACTIVE", "active"), ("INACTIVE", "already_inactive"),
                                         ("Inactive", "already_inactive"), ("PENDING_VERIFY", "active")])
def test_only_an_active_family_reaches_the_card(status, want):
    got = _derive(W5, WF, "s01c_family_state", {
        "ticket_unread": 0, "phone_ok": 1, "has_monitor": 1, "customer_id": "C1", "find_status": "",
        "family_id": "F1", "family_name": "", "status": status, "member_count": 2,
        "family_read_status": ""})
    assert got["state"] == want


def test_done_only_when_the_re_read_says_inactive():
    base = {"state": "active", "family_id": "F1", "family_name": "", "before": "Active",
            "members": 2, "write_status": "", "write_after": "Inactive", "issue_key": "TADS-1",
            "note_text": "TADS-1: x", "actor": "m"}
    assert _derive(W5, WF, "s04b_result", {**base, "after": "Inactive"})["outcome"] == "done"
    assert _derive(W5, WF, "s04b_result", {**base, "after": "Active"})["outcome"] == "not_inactive"


# ── the mock: a reflected `set` ─────────────────────────────────────────────
def test_the_family_re_read_reflects_the_inactivate_of_the_same_run():
    from tools.mcp_mock.contract import FixtureContractError, check_reflects
    from tools.mcp_mock.reflects import apply_reflects

    tool = next(t for t in json.loads((ROOT / "tools/mcp_mock/fixtures/lc-family-read.json")
                                      .read_text("utf-8"))["tools"] if t["name"] == "getFamilyById")
    check_reflects(tool, "lc-family-read.getFamilyById")
    write = {"tool": "lc-family-write.inactivateFamily", "arguments": {"id": "F1"}}
    assert apply_reflects(tool, {"familyId": "F1"}, {"status": "ACTIVE"}, [write])["status"] == \
        "INACTIVE"
    assert apply_reflects(tool, {"familyId": "F2"}, {"status": "ACTIVE"}, [write])["status"] == \
        "ACTIVE"
    bad = {**tool, "reflects": [{"write": "lc-family-write.inactivateFamily",
                                 "match": {"familyId": "id"}, "set": {"nope": "x"}}]}
    with pytest.raises(FixtureContractError):
        check_reflects(bad, "bad")
