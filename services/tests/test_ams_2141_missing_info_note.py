"""#2141 — a ticket handed to W1-02 while info is missing tells AMS what is missing.

W1-01 ``s07e_fields_handoff`` hands over without waiting for the completeness check, so the
missing-info text (``s03_evaluator.verdict.reasons_text``) was lost. It now travels as
``ticket_note`` (already a W1-02 input), and the W1-02 approval card summary shows it.
Not built here: defaulting Monitor / Assignee to the approving AMS (needs approval-engine
support for an approver-valued default — open on the issue).

Red when reverted: each test below.
"""
from __future__ import annotations

import json
from pathlib import Path

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")


def _steps(wid: str) -> dict[str, dict]:
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"] if w["id"] == wid)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def test_w1_01_handoff_carries_the_missing_info_text_after_the_evaluator():
    s = _steps("wf_ams_w1_01")
    e = s["s07e_fields_handoff"]
    # #2333: the text is s03b_ask_reasons' — the evaluator's remaining reasons + the question of
    # every missing row of ams_ticket_required_fields (the same text the ask-back comment carries)
    assert e["params"]["handoff_inputs"]["ticket_note"] == (
        "${s03b_ask_reasons.rows_derived.0.ask_text || ''}")
    assert {"s03_evaluator", "s03b_ask_reasons"} <= set(e["depends_on"])
    order = list(s)
    assert order.index("s03_evaluator") < order.index("s03b_ask_reasons") < \
        order.index("s07e_fields_handoff")


def test_w1_02_the_ticket_note_reaches_the_card_through_the_comment_row():
    """#2335 (spec ams-use-case-contract R-5): the card summary no longer repeats the note (Mã
    đơn twice); the note stays on the comment, which the card shows as its planned write."""
    steps = _steps("wf_ams_w1_02")
    assert "ticket_note_block" not in steps["s05_approval"]["payload"]["summary"]
    # #2451: #2360 (85959f95) — the comment body comes from s04e_comment_text.old_body
    assert steps["s06b_jira_add_comment"]["params"]["comment_body"] == (
        "${s04e_comment_text.rows_derived.0.comment_body}")
    assert "s02e_transform.rows_derived.0.ticket_note_block" in (
        steps["s04e_comment_text"]["inputs"]["rows"][0]["old_body"])
