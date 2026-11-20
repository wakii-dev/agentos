"""Approval card for a per-item write (spec ams-w1-03-monitor-pat-auto R-11): a ``for_each``
MCP write behind an approval shows ONE row per item — the ticket, the text it will write and
who it is attributed to (``for_each.actor_from``) — instead of nothing (its arguments name
``${item.…}``, which the step-level resolve cannot read). Display only: such a row never
becomes an external egress binding. DB-free.

Red when reverted:
  * per-item rows in ``egress_candidates``          → test_for_each_write_shows_one_row_per_item
  * ITEM_FLAG skipped in ``bindings_for``            → test_item_rows_never_become_bindings
  * ``item`` actor + resolved name in the preview    → test_item_actor_row_names_the_resolved_person
  * ``actor_ref`` on a PAT item row (#2156)           → test_pat_item_row_carries_the_raw_actor_ref_*
  * per-argument resolve of an item row (#2156)      → test_argument_picked_after_the_approval_*
"""
from __future__ import annotations

from services.runtime.tools import approval_preview as ap
from services.runtime.tools.mcp_egress_bindings import ITEM_FLAG, bindings_for, egress_candidates
from services.runtime.workflow_resolve import _resolve

STEPS = [
    {"id": "s04", "type": "approval"},
    {"id": "s05", "depends_on": ["s04"], "activity": "mcp_call",
     "for_each": {"over": "${s03.stale}", "as": "item", "actor_from": "${item.monitor_email}"},
     "inputs": {"server": "jira-write", "tool": "jira_add_comment", "step_id": "s05",
                "arguments": {"issue_key": "${item.key}", "body": "${item.comment_body}"}}},
]
STALE = [{"key": "TADS-1", "comment_body": "Ticket TADS-1 đã hơn 5 phút…",
          "monitor_email": "AnhHH30@fpt.com"},
         {"key": "FADS-2", "comment_body": "Ticket FADS-2 đã hơn 5 phút…", "monitor_email": ""}]


def test_for_each_write_shows_one_row_per_item():
    rows = egress_candidates(STEPS, "s04", {"s03": {"stale": STALE}}, _resolve)
    assert [(r["step_id"], r["arguments"], r["actor"], r[ITEM_FLAG]) for r in rows] == [
        ("s05[0]", {"issue_key": "TADS-1", "body": "Ticket TADS-1 đã hơn 5 phút…"},
         "AnhHH30@fpt.com", True),
        ("s05[1]", {"issue_key": "FADS-2", "body": "Ticket FADS-2 đã hơn 5 phút…"}, "", True),
    ]


def test_unresolvable_list_gives_no_rows_not_an_error():
    assert egress_candidates(STEPS, "s04", {}, _resolve) == []


def test_item_rows_never_become_bindings():
    rows = egress_candidates(STEPS, "s04", {"s03": {"stale": STALE}}, _resolve)
    # even on an EXTERNAL server, a per-item preview row is never an egress binding
    import services.runtime.tools.mcp_external_call as ext
    orig = (ext.zone_lookup, ext.run_definition)
    ext.zone_lookup = lambda conn, tenant: (lambda server: "external")
    ext.run_definition = lambda conn, run_id: ({}, None)
    try:
        assert bindings_for(object(), tenant_id="t", run_id="r", candidates=rows) == []
    finally:
        ext.zone_lookup, ext.run_definition = orig


def test_item_actor_row_names_the_resolved_person(monkeypatch):
    from services.runtime import directory_subject as ds

    monkeypatch.setattr(ds, "find_enabled_user_by_email",
                        lambda e: {"username": "anhhh30"} if e.lower() == "anhhh30@fpt.com" else None)
    [row, blank] = egress_candidates(STEPS, "s04", {"s03": {"stale": STALE}}, _resolve)
    shown = ap.describe_action(row, strategy="item_actor_pat", owner="", runner="",
                               browse_url="https://reqs.example/browse/{key}")
    assert (shown["actor"], shown["actor_name"], shown["ticket"]) == (
        "item", "anhhh30 (AnhHH30@fpt.com)", "TADS-1")
    assert ap.describe_action(blank, strategy="item_actor_pat", owner="", runner="",
                              browse_url="")["actor_name"] == ""


def test_pat_item_row_carries_the_raw_actor_ref_for_the_decide_gate(monkeypatch):
    # #2156: the gate checks the PAT of exactly the reference the call resolves.
    from services.runtime import directory_subject as ds

    monkeypatch.setattr(ds, "find_enabled_user_by_email", lambda e: {"username": "anhhh30"})
    [row, blank] = egress_candidates(STEPS, "s04", {"s03": {"stale": STALE}}, _resolve)
    shown = ap.describe_action(row, strategy="item_actor_pat", owner="", runner="",
                               browse_url="")
    assert shown[ap.ACTOR_REF_KEY] == "AnhHH30@fpt.com"
    assert ap.ACTOR_REF_KEY not in ap.describe_action(
        blank, strategy="item_actor_pat", owner="", runner="", browse_url="")
    # an SSO-attributed item write is not a PAT the gate could check
    assert ap.ACTOR_REF_KEY not in ap.describe_action(
        row, strategy="item_actor_sso", owner="", runner="", browse_url="")


def test_argument_picked_after_the_approval_is_left_off_not_the_whole_row():
    # #2156 / OQ-11: a transition id chosen by a step AFTER the approval cannot resolve when
    # the card is built; the row still names the ticket and who it acts as.
    steps = [STEPS[0], {**STEPS[1], "inputs": {**STEPS[1]["inputs"], "tool": "jira_transition",
                                               "arguments": {"issue_key": "${item.key}",
                                                             "transition_id": "${s07b.id}"}}}]
    rows = egress_candidates(steps, "s04", {"s03": {"stale": STALE[:1]}}, _resolve)
    assert [(r["arguments"], r["actor"]) for r in rows] == [
        ({"issue_key": "TADS-1"}, "AnhHH30@fpt.com")]
