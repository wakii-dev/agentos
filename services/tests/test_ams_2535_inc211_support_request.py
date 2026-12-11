"""#2535 (chủ dự án 2026-11-27, chỉ INC-21.1) — a no-error INC-21.1 conclusion turns the ticket into a
«Support Request».

Reproduced on Jira (reqs.frt.vn) FADS-52710: ``PUT /rest/api/2/issue`` with
``{"fields": {"issuetype": {"name": "Support Request"}}}`` changes the type and keeps the status
(0. OPEN); aegis ``jira-write.jira_update_issue`` sends ``fields`` to that same PUT.

Pinned here (red when the change is removed):
  * ONE source of «no error»: ``s05f.reply_to_testing`` (#2506) — ``issue_type_to`` is
    'Support Request' exactly when it is true, '' otherwise, and s05h hands it to WF-W1-02;
  * WF-W1-02 adds ``issuetype`` to the fields it writes after the card only when ``issue_type_to``
    is given and differs from the ticket's current type; empty ⇒ fields as before (every other
    use case passes nothing);
  * published pack and authoring overlay agree.
Offline: the shipped packs, the real ``derive_column`` / ``_resolve_value`` / guard evaluation."""
from __future__ import annotations

import json

import pytest

from services.tests import test_ams_2498_inc211_sku_tokens as fx
from services.tests import test_ams_2513_inc211_one_comment as one
from services.tests._ams_need_info_w102 import resolve_handoff, w102
from services.tests._golden_fake_engine import PACKS

SR = "Support Request"
NO_ERROR = ["boom_shown", "no_stock", "no_masterdata", "no_hotsale_promotion"]
KEEP = ["need_info", "not_in_boom_data", "price_not_positive", "print_config_suspect"]


def _handoff(out: dict) -> dict:
    h = fx.steps(fx.pack())["s05h_handoff"]["params"]
    bb = {"s05f_ticket_text": {"rows_derived": [out]}, "issue_key": "FADS-1", "project_key": "FADS",
          "issue_type": "Incident", "s00a_jira_get_issue": {"monitor_name": "31184"},
          "s05c_conclusion_order": {"rows_sorted": [{"labels": []}]}}
    return resolve_handoff(h["handoff_inputs"], bb)


@pytest.mark.parametrize("cid", NO_ERROR)
def test_a_no_error_conclusion_hands_support_request(cid):
    out = one._render([one._row(cid, sku="00001001")])
    assert out["reply_to_testing"] is True
    assert out["issue_type_to"] == SR
    assert _handoff(out)["issue_type_to"] == SR


@pytest.mark.parametrize("cid", KEEP)
def test_an_error_or_need_info_conclusion_keeps_the_type(cid):
    out = one._render([one._row(cid, sku="00001001")])
    assert out["issue_type_to"] == ""


def test_a_no_error_top_row_with_a_need_info_sku_keeps_the_type():
    out = one._render([one._row("boom_shown", sku="00001001"), one._row("need_info", sku="00001002")])
    assert out["reply_to_testing"] is False and out["issue_type_to"] == ""


def test_one_derivation_and_the_overlay_agrees():
    pack = fx.pack()
    st = fx.steps(pack)
    ds = st["s05f_ticket_text"]["params"]["derivations"]
    assert [d["expr"] for d in ds if d["as"] == "issue_type_to"] == [
        "'Support Request' if col['reply_to_testing'] else ''"]
    assert "issue_type_to" in st["s05h_handoff"]["params"]["business_keys"]
    overlay = json.loads((PACKS / f"authoring/{fx.W2}.json").read_text("utf-8"))["workflows"][fx.WF]
    assert next(w for w in pack["workflows"] if w["id"] == fx.WF)["version"] == overlay["version"] == "1.13.1"
    for sid in ("s05f_ticket_text", "s05h_handoff"):
        assert {k: st[sid].get(k) for k in overlay["steps"][sid]} == overlay["steps"][sid]


def _w1_02_inputs(**over) -> dict:
    base = {"issue_key": "FADS-1", "project_key": "FADS", "issue_type": "Incident", "pl": "Data",
            "pl_classify_only": True, "monitor": "31184", "_handoff_parent": "run_x"}
    base.update(over)
    return base


def test_w1_02_writes_the_type_only_when_handed_and_different():
    got = w102(_w1_02_inputs(issue_type_to=SR), ticket_monitor="31184")["s02e"]
    assert got["type_to"] == SR
    assert got["fields"]["issuetype"] == {"name": SR}
    assert "Loại ticket: Incident → Support Request" in got["card_plan_note"]

    same = w102(_w1_02_inputs(issue_type="Support Request", issue_type_to=SR), ticket_monitor="31184")["s02e"]
    assert same["type_to"] == "" and "issuetype" not in same["fields"]


@pytest.mark.parametrize("given", [None, ""])
def test_w1_02_without_the_input_writes_the_same_fields_as_before(given):
    over = {} if given is None else {"issue_type_to": given}
    got = w102(_w1_02_inputs(**over), ticket_monitor="31184")["s02e"]
    assert got["type_to"] == "" and "issuetype" not in got["fields"]
    assert "Loại ticket" not in got["card_plan_note"]


def test_w1_02_input_is_declared_handoff_only_and_versions_agree():
    from services.tests._ams_need_info_w102 import _wf

    wf = _wf()
    decl = next(i for i in wf["definition"]["inputs"] if i["name"] == "issue_type_to")
    assert (decl["required"], decl["handoff_only"], decl["type"]) == (False, True, "string")
    overlay = json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json").read_text("utf-8"))
    assert wf["version"] == overlay["workflows"]["wf_ams_w1_02"]["version"] == "1.68.0"  # #2934: W1-02 1.65.0
