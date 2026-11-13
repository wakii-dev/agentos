"""INC-03.1 2.0.0 in the W2 pack (spec ams-inc-03-1-aegis): the W1-02 hand-off reads the PL of
``ams_w2_conclusions`` by the TICKET conclusion (R-9, AMS may override), and the table rows are
paid ⇒ PL1.2 / BE RSA Ecom, not_paid / mixed ⇒ PL1.1 / payment, project TADS.
Split from test_s3_w2_pack.py (size budget)."""
from __future__ import annotations

from services.tests.test_s3_w2_pack import _pack

INC031 = "wf_ams_inc_03_1"


def _workflow() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == INC031)


def test_the_w1_02_hand_off_takes_the_tables_pl_by_the_ticket_conclusion():
    wf = _workflow()
    assert wf["version"] == "2.0.0"
    hand = next(s for s in wf["definition"]["steps"] if s["id"].endswith("_handoff")
                and "wf_ams_w1_02" in s["params"]["allowed_targets"])
    assert hand["id"] == "s06i_handoff"
    assert hand["params"]["handoff_inputs"]["pl"] == "${pl || s06d_conclusion.rows_mapped.0.pl}"
    assert hand["guard"] == (
        "s06c_ticket_decision.decisions.0.check_id in ['paid', 'not_paid', 'mixed'] "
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
    """ADR-0103: only INC-03.1 overrides the pack default for the two LC servers."""
    wf = _workflow()
    assert wf["definition"]["mcp_server_strategies"] == {
        "lc-payment-read": "item_actor_sso", "lc-rsa-order-read": "item_actor_sso"}
