"""#2575 (chủ use case chốt 30/11/2026, FADS-52826) — INC-02.3: one comment for the requester.

The ticket got TWO comments: the W1-02 summary (s04k, a drafted narrative) and the requester reply
«Kết quả / Nguyên nhân» (sheet step 8), the result sentence in both. INC-02.3 hands W1-02
``reply_only: true`` (as SR-04.2, #2497): with a ready reply W1-02 drops its proposal comment and the
summary; without one it still writes it. Offline. Red when reverted: each test.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.workforce_seed import load_pack

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"


def _steps(pack_id: str, wf_id: str) -> dict:
    wf = next(w for w in load_pack(pack_id)["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def test_inc023_hands_reply_only_with_its_reply():
    h = _steps("ams-w4-channel-integration-check", "wf_ams_inc_02_3")["s03e_handoff"]["params"]["handoff_inputs"]
    assert h["reply_only"] is True
    assert h["reply_result"] and h["reply_cause"]  # the reply that makes W1-02 reply_ready


def test_the_authoring_overlay_says_the_same():
    ov = json.loads((PACKS / "authoring" / "ams-w4-channel-integration-check.json").read_text("utf-8"))
    body = ov["workflows"]["wf_ams_inc_02_3"]
    assert body["version"] == "1.18.0"  # #2812; #2814; #2866; #2895; #2992; #3006; #3079; #3113; #3201; #3315
    assert body["steps"]["s03e_handoff"]["params"]["handoff_inputs"]["reply_only"] is True


def test_w1_02_drops_only_the_proposal_comment_and_the_summary_when_the_reply_is_ready():
    steps = _steps("ams-w1-ticket-coordination", "wf_ams_w1_02")
    gate = "not (reply_only and s00_run_inputs.rows_derived.0.reply_ready)"
    for sid in ("s06b_jira_add_comment", "s06kb_jira_add_comment", "s04k_conclusion_narrative"):
        assert gate in steps[sid]["guard"], sid
