"""#2317 — W1-02 ``s04_narrative`` must not fail a hand-over that names no team (regression of #2241).

#2241 handed the narrative 13 named columns of ``s02e_transform`` as REQUIRED references. ``team_person``
(``… or None``) is empty whenever the calling workflow passes no ``assignee_team`` — SR-22.2 (PL only), the
Bước 8 branches of INC-07.1 / INC-19.1, INC-13.1 ``missing_fields`` — so the run failed with
``UNRESOLVED_REFERENCE`` before writing anything (E2E CI 2026-11-19, run_5e0ebf59e9d746bd). The context
feeds a text draft: an empty value only drops its line.

Red when reverted: test 2 (the executor's fail-loud resolver raises on the empty ``team_person``).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
OVERLAY = PACKS / "authoring" / "ams-w1-ticket-coordination.json"
_REF = re.compile(r"^\$\{(?P<body>[^}]*)\}$")


def _w1_02() -> dict:
    return next(w for w in json.loads(W1.read_text("utf-8"))["workflows"] if w["id"] == "wf_ams_w1_02")


def _narrative() -> dict:
    return next(s for s in _w1_02()["definition"]["steps"] if s["id"] == "s04_narrative")


def test_every_narrative_column_is_optional_in_the_pack_and_the_overlay():
    overlay = json.loads(OVERLAY.read_text("utf-8"))["workflows"]["wf_ams_w1_02"]
    assert _w1_02()["version"] == overlay["version"] == "1.30.0"  # #2334: reply → W1-04
    for due in (_narrative()["inputs"]["context"]["due"],
                overlay["steps"]["s04_narrative"]["inputs"]["context"]["due"]):
        for col, value in due.items():
            body = _REF.match(value).group("body")
            assert body.endswith("?") or "||" in body, (col, value)


def test_a_hand_over_without_a_team_resolves_the_narrative_context():
    from services.runtime.executor import _resolve_value

    row = {c: None for c in ("sla_days", "due_date", "due_date_rule", "due_write", "assignee_final",
                             "team_person", "pl_list", "pl_unmatched", "chain_value", "skip_note",
                             "ticket_note_block", "monitor_only_block")}
    row.update(due_date="2026-11-26", pl_list=["PL1.1"], team_person=None)  # no assignee_team
    vars_ = {
        "issue_key": "TADS-1",
        "s00_run_inputs": {"rows_derived": [{"labels_in": None, "pl_all": "PL1.1"}]},
        "s01_mapping": {"rows_mapped": []},
        "s02a_jira_get_issue": {"description": "mô tả", "summary": "tiêu đề", "priority": "High"},
        "s02e_transform": {"rows_derived": [row]},
        "s03_mapping": {"rows_mapped": []},
    }
    ctx = _resolve_value(_narrative()["inputs"], vars_, fail_loud=True)["context"]
    assert ctx["due"]["team_person"] is None and ctx["due"]["due_date"] == "2026-11-26"
