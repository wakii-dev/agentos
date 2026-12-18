"""INC-03.1 2.1.0 in the W2 pack (spec ams-inc-03-1-aegis): the W1-02 hand-off reads the PL of
``ams_w2_conclusions`` by the TICKET conclusion (R-9, AMS may override), and the table rows are
paid ⇒ PL1.2 / BE RSA Ecom, not_paid / mixed ⇒ PL1.1 / payment, project TADS.
Split from test_s3_w2_pack.py (size budget)."""
from __future__ import annotations

import json

from services.tests.test_s3_w2_pack import OVERLAY, _pack

INC031 = "wf_ams_inc_03_1"


def _workflow() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == INC031)


def test_the_w1_02_hand_off_takes_the_tables_pl_by_the_ticket_conclusion():
    wf = _workflow()
    assert wf["version"] == "2.22.0"  # #3144 detail-number candidates;  # 2.20.0: #3089 B1; 2.19.1: #2823 R-5b source; 2.19.0: #2823 T-13; 2.18.0: #2823 T-5c; 2.17.0: #2823; 2.16.1: #2500; 2.15.0: #2489; 2.14.0: #2426; 2.13.0: (detail re-read, partial); #2420 (aegis image shrink: s02a max_bytes / max_px, a 422 asks the requester again); 2.12.0: #2415 (near code ⇒ Monitor, other picture named, reply template); 2.11.0: #2383 (code by its 23-digit shape, epic TADS-18205, team comment template); 2.10.0: #2368 (code from the picture's OCR text); 2.9.0: #2360; 2.8.0: #2354 (picture usable by its read, size = hint only); 2.7.1: #2323 (cross_text bound to the extract op); 2.7.0: #2305 (pictures read on the image, double read with the OCR, Monitor for a disagreeing read); 2.6.0: #2304 (image kind by a rule on the OCR text, suffix = end of the code, cause sentences); 2.5.0: #2266 (evidence per order: description codes, transfer + detail image, confirmations); 2.4.2: #2259 (s06i/s06j single_card); 2.2.0: #2158 (order_unviewable, image order code); 2.2.1: #2175 (wallet codes); 2.2.2: #2190 (RSA 403 ⇒ order_not_found); 2.2.3: #2212 (handoff monitor = username); 2.3.0: #2217 (wallet rule); 2.3.1: #2231 (history read failed ⇒ lookup_error); 2.4.0: #2252 (amount rule); 2.4.1: #2253 (intent: INC-20.1 merged)
    hand = next(s for s in wf["definition"]["steps"] if s["id"].endswith("_handoff")
                and "wf_ams_w1_02" in s["params"]["allowed_targets"])
    assert hand["id"] == "s06i_handoff"
    assert hand["params"]["handoff_inputs"]["pl"] == "${pl || s06d_conclusion.rows_mapped.0.pl}"
    assert hand["guard"] == (
        "s06c_ticket_decision.decisions.0.check_id in ['paid', 'not_paid', 'mixed', 'partial'] "  # #2426: + partial
        "and (pl or s06d_conclusion.rows_mapped.0.pl)")
    assert hand["degrade_when_skipped"]["reason"]


def test_the_conclusion_rows_of_inc_03_1():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    rows = [r for r in table["rows"] if r["use_case"] == "INC-03.1"]
    assert {r["conclusion"]: (r["pl"], r["team"]) for r in rows} == {
        "paid": ("PL1.2", "rsa_ecom_be"), "not_paid": ("PL1.1", "payment"),
        "mixed": ("PL1.1", "payment")}
    assert all(r["project"] == "TADS" and r["in_masterdata"] and r["labels"] == []
               and r["priority"] is None and r["assignee"] is None for r in rows)


def test_the_rsa_reads_carry_the_monitors_own_sso():
    """ADR-0103: only INC-03.1 overrides the pack default for the two LC servers. #2054: it
    also reads the ticket and its images with the owner's Jira credential (as SR-10.1's
    ``jira`` server) — never the runner's session; the other W2 workflows keep runner_pat."""
    wf = _workflow()
    assert wf["definition"]["mcp_server_strategies"] == {
        "jira-files": "skill_owner_secret", "jira-requester-read": "skill_owner_secret",
        "lc-payment-read": "item_actor_sso", "lc-rsa-order-read": "item_actor_sso"}
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    for key in ("jira-files", "jira-requester-read"):
        assert servers[key]["token_strategy"] == "runner_pat"   # pack default unchanged
        assert servers[key]["credential_headers"] == ["X-Jira-Token"]
    others = [w["id"] for w in _pack()["workflows"]
              if w["id"] not in (INC031, "wf_ams_inc_03_2", "wf_ams_inc_11_1", "wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac")
              and "jira-requester-read" in (w["definition"].get("mcp_server_strategies") or {})]
    # INC-03.2 (#2064) and INC-11.1 (#2091, AD-8) read Jira the same way; no other workflow does
    assert others == []


def test_the_inc_20_1_chat_examples_now_propose_inc_03_1():
    """#2253 (AMS 2026-11-17): INC-20.1 is merged into INC-03.1 — every INC-20.1 chat example is
    an INC-03.1 example (overlay = finished pack), none is a negative one; INC-20.1 keeps its
    definition and version for its history, and is declared ``tested`` (R-2: the loader only
    publishes a ``published`` pack workflow, so a new DB never publishes it again)."""
    from services.runtime.workforce_seed.pack_v2 import DECLARED_STATUSES

    old = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_inc_20_1")
    intent = _workflow()["intent"]
    assert set(old["intent"]["examples"]) <= set(intent["examples"])
    assert not set(intent["examples"]) & set(intent["negative_examples"])
    assert len(intent["examples"]) == len(set(intent["examples"]))
    overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))["workflows"]
    assert overlay[INC031]["intent"] == intent
    assert old["version"] == "1.2.10"  # #2259: s06b_handoff single_card (ci 1.2.7 = #2253)
    assert old["status"] == overlay["wf_ams_inc_20_1"]["status"] == "tested"
    assert "tested" in DECLARED_STATUSES
