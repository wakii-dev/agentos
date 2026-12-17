"""#3287 (spec ams-w1-02-monitor-stale-guard R-7, R-9): the W1-02 Monitor confirm card
``s05m_monitor_confirm_approval``.

* R-7: its editable ``monitor`` field carries the step's own label «Monitor sẽ ghi» (the ticket
  block says «Monitor hiện tại trên ticket»); the workflow input ``monitor`` keeps its label.
* R-9: the card says whose account the write runs as — its planned ``s06ma`` row (built the way
  the card builds it: ``egress_candidates`` → ``approval_preview.describe_action``) has actor
  ``item`` named after the ticket Monitor, with the raw reference the decide gate checks.

Offline, no DB: the compiled pack definition (``_golden_fake_engine.compile_workflows``)."""
from __future__ import annotations

import json

from services.runtime.executor import _resolve_value
from services.runtime.tools import approval_preview as ap
from services.runtime.tools.mcp_egress_bindings import ITEM_FLAG, egress_candidates
from services.tests import _golden_fake_engine as fe
from services.tests.test_s1_w1_pack import PACK_PATH, TENANT

CARD = "s05m_monitor_confirm_approval"
WRITE = "s06ma_jira_update_issue"
KEY = "TADS-69016"
MONITOR_EMAIL = "giamsatmau@example.com"


def _definition() -> dict:
    pack = json.loads(PACK_PATH.read_text("utf-8"))
    return fe.compile_workflows(pack, TENANT)[f"wf_ams_w1_02.{TENANT}"].definition


def _step(definition: dict, sid: str) -> dict:
    return next(s for s in definition["steps"] if s["id"] == sid)


def test_s05m_monitor_field_has_the_step_label_and_the_input_keeps_its_own():
    definition = _definition()
    [entry] = _step(definition, CARD)["editable_inputs"]
    assert (entry["name"], entry["label"]) == ("monitor", "Monitor sẽ ghi")
    pack = json.loads(PACK_PATH.read_text("utf-8"))
    w102 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")
    spec = next(i for i in w102["definition"]["inputs"] if i["name"] == "monitor")
    assert spec["label"] == "Monitor (username Jira)"  # the workflow input is not renamed


def test_s05m_card_write_is_attributed_to_the_ticket_monitor(monkeypatch):
    from services.runtime import directory_subject as ds

    monkeypatch.setattr(ds, "find_enabled_user_by_email",
                        lambda e: {"username": "giamsatmau"} if e == MONITOR_EMAIL else None)
    definition = _definition()
    vars_ = {
        "issue_key": KEY,
        "s00_run_inputs": {"rows_derived": [{"monitor_confirm_run": True}]},
        "s02e_transform": {"rows_derived": [{"monitor_stale": False, "fields": {}}]},
        "s04c_actor": {"rows_derived": [{"key": KEY, "monitor_email": MONITOR_EMAIL}]},
    }
    rows = [c for c in egress_candidates(definition["steps"], CARD, vars_, _resolve_value)
            if c["step_id"].split("[", 1)[0] == WRITE]
    assert len(rows) == 1 and rows[0][ITEM_FLAG] is True and rows[0]["actor"] == MONITOR_EMAIL
    strategy = definition["mcp_server_strategies"][rows[0]["server"]]
    assert strategy == "item_actor_pat"
    shown = ap.describe_action(rows[0], strategy=strategy, owner="", runner="", browse_url="")
    assert shown["actor"] == "item"
    assert shown["actor_name"] == f"giamsatmau ({MONITOR_EMAIL})"
    assert shown[ap.ACTOR_REF_KEY] == MONITOR_EMAIL
    assert shown["ticket"] == KEY
