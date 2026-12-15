"""#2655 (spec ams-sr-15-1 R-1…R-8) — wf_ams_sr_15_1 2.0.0 «Hỗ trợ kiểm tra thông tin ZNS/SMS» in the W5 pack.

The workflow is a hand-written fragment that REPLACES the draft workflow of the same id (the overlay holds the
draft back with ``deploy: false``, as SR-13.1 in W2, #2172): the ticket is read with the runner's account, phone /
date / time come from the ticket (the W1 ``ams_required_fields`` SR-15.1 row), the window is ± 2 h or the whole day,
PTT ``list_messages`` 1.1.0 and the call log ``list_calls`` are read-only, any message or call in the window ⇒
``system_sent``, none ⇒ ``not_sent`` (PL + assignee from the W5 table ``ams_w5_conclusions``), missing phone / date ⇒
``need_info``, ONE WF-W1-02 card, no Jira write by the UC itself. The behaviour is scored by the golden
``wf_ams_sr_15_1.jsonl`` (``test_s3_w5_golden.py``); this file pins what a golden cannot see — the shape of the pack.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF = "wf_ams_sr_15_1"
STEM = "ams-w5-customer-vaccination-data"


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _fragment() -> dict:
    return _load(PACKS / "authoring/fragments/wf_ams_sr_15_1.json")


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
    assert shipped["version"] == frag["version"] == "2.2.1" and shipped["status"] == "published"
    assert [s["id"] for s in shipped["definition"]["steps"]
            if not s["id"].endswith("_notice_approval")] == [s["id"] for s in frag["definition"]["steps"]]


def test_the_pack_declares_what_the_fragment_calls():
    pack = _load(PACKS / f"{STEM}.json")
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert "list_messages" in servers["ptt-notify"]["allow_tools"]
    assert "list_calls" in servers["rsa-vaccine"]["allow_tools"]  # only this workflow calls it
    # #2724 SR-01.1 ships its own table beside the shared one (a fragment table, test_ams_2724_sr011_pack.py)
    assert "ams_w5_conclusions" in {t["name"] for t in pack["tables"]}  # other W5 UCs own their own tables
    assert "ams_required_fields" in _fragment()["external_tables"]  # owned by W1, one table one pack


# ── R-1 … R-5: what the steps read and decide ───────────────────────────────────────────────────


def test_both_logs_are_read_only_after_the_input_check_and_never_write_jira():
    steps = _steps()
    ready = "s00c_ticket_fields.rows_derived.0.state == 'ready'"
    assert steps["s02_list_messages"]["skill_ref"] == {"skill_id": "mcp_ptt_notify_list_messages", "version": "1.1.0"}
    assert steps["s02c_list_calls"]["skill_ref"] == {"skill_id": "mcp_rsa_list_calls", "version": "1.0.0"}
    for sid in ("s02_list_messages", "s02c_list_calls"):
        assert steps[sid]["guard"] == ready and steps[sid]["depends_on"] == ["s00d_window"], sid
    assert steps["s02b_count"]["depends_on"] == ["s02_list_messages", "s02c_list_calls"]
    # the call log takes dates: the day(s) of the window; the hours are filtered in s02b_count
    assert steps["s02c_list_calls"]["params"]["from"] == "${s00d_window.rows_derived.0.date_from_d}"
    assert steps["s02c_list_calls"]["params"]["to"] == "${s00d_window.rows_derived.0.date_to_d}"
    skills = {s["skill_ref"]["skill_id"] for s in steps.values() if "skill_ref" in s}
    assert not any("add_comment" in s or "update" in s for s in skills)  # the UC never writes Jira
    text = json.dumps(_wf()["definition"], ensure_ascii=False)
    assert "extract" not in skills and "llm_generate" not in text  # no model sees the data


def test_the_decision_counts_messages_and_calls():
    rules = {r["id"]: r for r in _steps()["s03_detect"]["params"]["rules"]}
    assert set(rules) == {"out_of_scope", "need_info", "system_sent", "not_sent"}
    sent = [c for c in rules["system_sent"]["conditions"] if c["column"] == "sent_count"]
    none = [c for c in rules["not_sent"]["conditions"] if c["column"] == "sent_count"]
    assert sent == [{"column": "sent_count", "op": ">", "value": 0}]
    assert none == [{"column": "sent_count", "op": "==", "value": 0}]
    facts = _steps()["s03_detect"]["inputs"]["facts"][0]
    assert facts["sent_count"] == "${s02b_count.rows_derived.0.sent_count || 0}"
    # only records inside the window count (messages AND calls)
    derive = {d["as"]: d["expr"] for d in _steps()["s02b_count"]["params"]["derivations"]}
    assert "window_from" in derive["kept"] and "window_from" in derive["kept_calls"]
    assert derive["sent_count"] == "col['msg_count'] + col['call_count']"


def test_one_w1_02_card_for_every_conclusion_and_the_note_has_no_phone():
    handoff = _steps()["s06_handoff"]
    p = handoff["params"]
    assert p["target_workflow"] == "wf_ams_w1_02" and p["allowed_targets"] == ["wf_ams_w1_02"]
    assert p["single_card"] is True and p["item_key"] == "${issue_key}:conclusion"
    assert {"assignee", "pl", "reply_cause", "reply_result"} <= set(p["business_keys"])
    for sid, step in _steps().items():  # R-8: the phone is never in a text a person reads
        blob = json.dumps({k: v for k, v in step.items() if k in ("params", "title")}, ensure_ascii=False)
        if sid in ("s05_text", "s05h_evidence", "s06_handoff"):
            assert "${customer_phone" not in blob and "col['phone']" not in blob, sid
    assert _wf()["definition"]["inputs"][0]["name"] == "issue_key"


# ── R-7: PL + assignee, one source ──────────────────────────────────────────────────────────────


def test_the_conclusion_rows_follow_the_ams_assignee_table():
    rows = {r["conclusion"]: r for r in _fragment()["tables"][0]["rows"]}
    assert set(rows) == {"system_sent", "not_sent", "need_info"}
    assert {r["use_case"] for r in rows.values()} == {"SR-15.1"} and {r["project"] for r in rows.values()} == {"VADS"}
    # not_sent ⇒ the AMS row «PTT/BApp – VADS» of W1 ams_assignee_by_pl (PL Vaccine, DungDV18)
    w1 = [r for r in _w1_table("ams_assignee_by_pl")["rows"]
          if r["project"] == "VADS" and r["pl"] == rows["not_sent"]["pl"] and r["assignee"] == rows["not_sent"]["assignee"]]
    assert [r["assignee_role"] for r in w1] == ["Dev phụ trách PTT/BApp – VADS"]
    assert rows["system_sent"]["pl"] == "" and rows["need_info"]["pl"] == ""  # W1-02 keeps the status
    # #3212: the Epic Link of «2.3.1.VR. Hỗ trợ kiểm tra thông tin ZNS/SMS» rides with the PL only
    assert rows["not_sent"]["epic"] == "VADS-2192"
    assert rows["system_sent"]["epic"] == "" and rows["need_info"]["epic"] == ""
    assert rows["need_info"]["requester_reply_result"] and rows["need_info"]["requester_reply_cause"]


def test_the_w1_required_row_is_the_sr131_one_for_sr151():
    rows = _w1_table("ams_required_fields")["rows"]
    one = {r["use_case"]: r for r in rows if r["use_case"] in ("SR-13.1", "SR-15.1")}
    assert set(one) == {"SR-13.1", "SR-15.1"}
    assert {**one["SR-15.1"], "use_case": "SR-13.1"} == one["SR-13.1"]  # one phone rule for both
    assert one["SR-15.1"]["field"] == "customer_phone"


# ── the generator: a fragment may widen a pack server (the draft it replaces was the only caller) ──


def test_a_fragment_widens_a_server_but_never_changes_its_identity():
    import _pack_from_template_include as inc
    from _pack_from_template_finish import FinishError

    have = [{"server_key": "rsa-vaccine", "allow_tools": ["get_shop"], "delegation_level": "L0",
             "token_strategy": "skill_owner_secret"}]
    out = inc._merge_servers(have, [{"server_key": "rsa-vaccine", "allow_tools": ["list_calls"],
                                     "delegation_level": "L3", "token_strategy": "skill_owner_secret"}], "t")
    assert out[0]["allow_tools"] == ["get_shop", "list_calls"] and out[0]["delegation_level"] == "L3"
    assert have[0]["allow_tools"] == ["get_shop"]  # the input is not mutated
    new = inc._merge_servers(out, [{"server_key": "ptt-notify", "allow_tools": ["list_messages"]}], "t")
    assert [s["server_key"] for s in new] == ["rsa-vaccine", "ptt-notify"]
    with pytest.raises(FinishError, match="differs"):
        inc._merge_servers(out, [{"server_key": "rsa-vaccine", "allow_tools": [], "token_strategy": "user"}], "t")
