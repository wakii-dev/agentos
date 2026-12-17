"""#2239 — W2 item-keyed handoffs pass the ticket's version (spec ams-w2-handoff-item-version
R-1 / R-3; E2E TADS-67161, TADS-67139).

Offline, no DB. A W2 use case that concluded once handed ``${issue_key}:conclusion`` to
W1-02; a rerun after the requester fixed the ticket was folded into that old hand forever
(``no_version``). Every item-keyed handoff of the W2 pack now pins ``workflow_handoff@1.2.0``
and passes ``item_version = ${s00a_jira_get_issue.updated?}`` — the #2190 rule
(:mod:`services.runtime.activities.handoff_version`), no new rule.

Red when reverted: any item-keyed handoff without ``item_version`` or back on 1.1.0 (the
scan is generic over every workflow of the finished pack AND the authoring overlay, so a new
use case cannot slip through), the four workflow versions, the #2239 changelog line.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest

from services.tests.test_ams_2158_inc03_unviewable_order_code import PACKS, W2, W2_OVERLAY, _load

LIBRARY_WORKFLOW = PACKS / "library-workflow.json"
LIBRARY_JIRA = PACKS / "library-atlassian-aegis.json"
HANDOFF = "workflow_handoff"
VERSION_EXPR = "${s00a_jira_get_issue.updated?}"
READ_STEP = "s00a_jira_get_issue"
#: Item-keyed W2 handoffs (#2239; INC-14.1 s03f gone, #2171) — the scan finds at least these.
KNOWN = {("wf_ams_inc_07_1", "s03d_handoff"), ("wf_ams_inc_14_1", "s03e_handoff"),
         ("wf_ams_inc_15_1", "s04e_handoff"),
         ("wf_ams_inc_15_2", "s04e_handoff")}
# #2451: later bumps (INC-07.1 #2177/#2427, INC-14.1 #2171/#2414, INC-15.1 #2297/#2409,
# INC-15.2 b179bf5c); pack and overlay must still agree (1.7.1 > CI hand-published 1.7.0)
VERSIONS = {"wf_ams_inc_07_1": "2.2.0", "wf_ams_inc_14_1": "2.5.0",  # 14.1 2.4.0 / 2.5.0: #2171
            "wf_ams_inc_15_1": "1.11.8",
            "wf_ams_inc_15_2": "2.2.9"}


def _finished_steps() -> dict[str, dict[str, dict]]:
    return {w["id"]: {s["id"]: s for s in w["definition"]["steps"]}
            for w in _load(W2)["workflows"]}


def _overlay_steps() -> dict[str, dict[str, dict]]:
    workflows = _load(W2_OVERLAY)["workflows"]
    return {wf: dict(body.get("steps") or {}) for wf, body in workflows.items()}


def _item_keyed(steps_by_wf: dict[str, dict[str, dict]]) -> dict[tuple[str, str], dict]:
    return {(wf, sid): s for wf, steps in steps_by_wf.items() for sid, s in steps.items()
            if (s.get("skill_ref") or {}).get("skill_id") == HANDOFF
            and str((s.get("params") or {}).get("item_key") or "").strip()}


def _library(path, skill_id: str, version: str) -> dict:
    return next(e for e in _load(path)["skills"]
                if e["skill_id"] == skill_id and e["version"] == version)


# ── R-1: every item-keyed handoff carries the ticket's version ─────────────────────────────

@pytest.mark.parametrize("source", ["finished", "overlay"])
def test_every_item_keyed_handoff_passes_the_tickets_updated(source):
    steps_by_wf = _finished_steps() if source == "finished" else _overlay_steps()
    found = _item_keyed(steps_by_wf)
    assert KNOWN <= set(found), sorted(KNOWN - set(found))       # the scan is not vacuous
    for (wf, sid), step in found.items():
        version = str(step["params"].get("item_version") or "").strip()
        # #2259 (spec ams-w1-02-single-card D-1): a single_card step whose workflow reads
        # no ticket has no version; its finished hand is reused only while the
        # business_keys agree, so a changed proposal is handed again (not "forever").
        params = step["params"]
        if params.get("target_workflow") == "wf_mail_send":
            # #3045 ⇄ #2830 (B 2026-12-08): ONE approval mail per ticket — the hand to
            # wf_mail_send is keyed by the ticket only and reused by later runs (resent only
            # when the earlier send failed), exactly like W7 ib_mail_send; never a version.
            assert params["item_key"] == "${issue_key}" and not version, (wf, sid)
            continue
        if not version and params.get("single_card") is True:
            assert params.get("business_keys"), (wf, sid, "single_card without business_keys")
        else:
            assert version, f"{wf}.{sid}: item_key without item_version ⇒ reused forever"
            if wf in {"wf_ams_sr_23_1", "wf_ams_sr_23_3", "wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac", "wf_ams_sr_02_3_vac", "wf_ams_sr_20_1"}:
                assert version == "${s00v_requester_version.rows_derived.0.version}"
            else:
                assert ".updated" in version, (wf, sid, version)
        # 1.1.0 declares no item_version: the value would never reach the handoff.
        # #2259: a step that keeps one open card (single_card, spec ams-w1-02-single-card
        # D-1/D-5) pins 1.3.0 — the version that declares single_card + business_keys.
        want = "1.3.0" if step["params"].get("single_card") is True else "1.2.0"
        assert step["skill_ref"] == {"skill_id": HANDOFF, "version": want}, (wf, sid)


@pytest.mark.parametrize(("wf", "sid"), sorted(KNOWN))
def test_the_version_comes_from_the_runs_own_ticket_read(wf, sid):
    steps = _finished_steps()[wf]
    assert steps[sid]["params"]["item_version"] == VERSION_EXPR
    read = steps[READ_STEP]
    assert read["skill_ref"]["skill_id"] == "mcp_jira_jira_get_issue"
    entry = _library(LIBRARY_JIRA, "mcp_jira_jira_get_issue", read["skill_ref"]["version"])
    assert '"name": "updated"' in json.dumps(entry["spec"]), read["skill_ref"]


@pytest.mark.parametrize(("wf", "sid"), sorted(KNOWN))
def test_the_pack_step_compiles_to_a_handoff_payload_with_the_version(wf, sid):
    from services.runtime.activities.handoff_compile import compile_handoff_step
    from services.runtime.triggers.workflows import handoff_payload
    from services.runtime.workflow_resolve import _resolve
    from services.runtime.workforce_seed.skill_library import apply_params

    step = _finished_steps()[wf][sid]
    # #2259: resolve against the version the step pins (1.3.0 once it declares single_card).
    version = step["skill_ref"]["version"]
    spec = apply_params(_library(LIBRARY_WORKFLOW, HANDOFF, version)["spec"], step["params"], sid)
    compiled = compile_handoff_step({"id": sid, "type": "ai_generated",
                                     "config": {"skill_spec": spec}})
    assert compiled["inputs"]["item_version"] == VERSION_EXPR
    assert compiled["inputs"]["item_key"] == step["params"]["item_key"]
    updated = "2026-11-17T15:02:11.000+0700"
    vars_ = {READ_STEP: {"updated": updated}}
    resolved = {"target_workflow": compiled["inputs"]["target_workflow"],
                "item_key": "TADS-67161:conclusion",
                "item_version": _resolve(VERSION_EXPR, vars_, fail_loud=True)}
    assert handoff_payload(compiled, resolved, run_id="run_x")["item_version"] == updated
    # The ticket read failed / gave no updated ⇒ no version ⇒ the pre-#2190 shape.
    resolved["item_version"] = _resolve(VERSION_EXPR, {READ_STEP: {}}, fail_loud=True)
    assert "item_version" not in handoff_payload(compiled, resolved, run_id="run_x")


# ── The #2190 rule on Jira's own timestamp form ────────────────────────────────────────────

class _ChainStore:
    """``chain_end`` reads one row: ``(open_runs, ended_at)`` of the old hand's chain."""

    def __init__(self, ended_at: datetime | None, open_runs: int = 0):
        self.row = {"open_runs": open_runs, "ended_at": ended_at}

    @contextmanager
    def _conn(self):
        yield object()

    def _fetchone(self, _conn, _sql, _params):
        return self.row


@pytest.mark.parametrize(("version", "want"), [
    ("2026-11-17T15:02:11.000+0700", None),          # updated after the chain ⇒ hand again
    ("2026-11-17T14:30:00.000+0700", "not_newer"),   # W1-02's own comment ⇒ still reused
    ("", "no_version"),                              # before #2239: reused forever
])
def test_reuse_reason_on_a_jira_updated(version, want):
    from services.runtime.activities.handoff_version import reuse_reason

    ended = datetime(2026, 11, 17, 7, 45, tzinfo=timezone.utc)   # 14:45 +07:00
    found = {"run_id": "run_aa6c", "item_version": ""}
    assert reuse_reason(_ChainStore(ended), found, version) == want


# ── R-3: versions + changelog ──────────────────────────────────────────────────────────────

def test_the_versions_and_the_changelog_follow_the_change():
    finished = {w["id"]: w["version"] for w in _load(W2)["workflows"]}
    overlay = _load(W2_OVERLAY)
    assert {wf: finished[wf] for wf in VERSIONS} == VERSIONS
    assert {wf: overlay["workflows"][wf]["version"] for wf in VERSIONS} == VERSIONS
    assert overlay["pack"]["pack_version"] == _load(W2)["pack_version"] == "0.7.53"  # 0.7.53: SR-23.2 promo log (#2912); 0.7.5: SR-23.2 Monitor SSO (#2523); 0.7.4: INC-06.1 carrier (#2499); 0.7.2: #2489; #2451: 0.7.1 SR-24.01 (#2377, 7a057e85); 0.7.0: + INC-06.1 (#2025); 0.4.1: #2253; 0.5.0: #2219; 0.6.0: #2293
    for comments in (_load(W2)["_comment"], overlay["pack"]["_comment"]):
        assert any(c.startswith("#2239 (spec ams-w2-handoff-item-version") for c in comments)


def test_sr231_conclusion_and_reply_pass_the_same_content_version_with_distinct_card_keys():
    from services.runtime.executor import _resolve_value
    from services.runtime.triggers.workflows import handoff_payload
    from services.tests.test_ams_2126_sr231_pack import TENANT, _pack, _run_sr_case, _sr_steps, compile_workflows

    definitions = compile_workflows(_pack(), TENANT)
    steps = _sr_steps(definitions)
    for case, sid, suffix, keys in (
        ("c_complete_ticket_reads_the_order_step_5", "s03e_handoff", "conclusion",
         ["assignee", "assignee_team", "confirmed", "pl", "monitor", "reply_cause", "reply_result"]),
        # #3354: the ask to the requester is the same W1-02 card (same key, the version changes with the ticket)
        ("b3_order_not_found", "s03e_handoff", "conclusion",
         ["assignee", "assignee_team", "confirmed", "pl", "monitor", "reply_cause", "reply_result"]),
    ):
        engine, run = _run_sr_case(case, definitions)
        state = engine._state[run["run_id"]]["vars"]
        step = steps[sid]
        assert step["inputs"]["item_version"] == "${s00v_requester_version.rows_derived.0.version}"
        payload = handoff_payload(step, _resolve_value(step["inputs"], state, fail_loud=True), run_id=run["run_id"])
        assert payload["item_key"] == f"{state['issue_key']}:{suffix}"
        assert payload["item_version"].startswith("sha256:")
        assert payload["single_card"] is True and payload["business_keys"] == keys
