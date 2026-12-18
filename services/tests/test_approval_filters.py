"""Approvals list filter + facets (spec approvals-filter R-12 / R-13, #2179).

Two levels:

* the pure predicate / facets / parameter validation of ``services/api/_approval_filters``
  (no database), every group asserted against a row set where removing the group would
  return MORE rows;
* ``GET /approvals`` and ``GET /approvals/facets`` through the real routes on a real
  PostgreSQL clone: no filter ⇒ the rows of the pre-filter pipeline, a filter only
  NARROWS what the caller may see (``_only_assigned``, tenant, cross-tenant merge), and
  facets never name a value of an approval the caller cannot see.

Who may see a DECIDED approval follows R-6 of ``approvals-rejected-block-failed-runs``
(admin, a holder of ``approvals.view_domain`` who leads / audits the run's domain, or the
person who decided it), so the route tests list as ``VIEWER`` — an AMS auditor who also
holds ``finance.approver`` for the pending cards — and the row that "must stay hidden" is a
decided approval of another domain, visible to its own decider.

Red when reverted:
  * priority / project / ticket / created / decided_by group dropped from ``approval_matches``
                                                         → test_*_group_* and test_route_*
  * ``mail_view.ticket_key`` / ``subject``, ``payload.title`` / ``summary`` dropped from the search,
    or ``mail_view`` dropped from ``project_of``         → test_mail_*, test_a_card_with_only_*
  * ``NONE_TOKEN`` handling                              → test_priority_none_*, test_project_none_*
  * missing ``created_at`` kept while a range is given   → test_created_range_*
  * ``f.apply`` moved before ``_only_assigned``/merge     → test_route_filter_never_widens_*,
                                                            test_route_filter_applies_to_cross_tenant_*
  * facets computed on ``list_approvals`` instead of the visible rows
                                                         → test_route_facets_do_not_leak_*
  * a malformed value ignored instead of 422             → test_invalid_*, test_route_invalid_*
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api import routes_approvals
from services.api._approval_filters import (
    MAX_TICKET_LEN,
    NONE_TOKEN,
    FilterParams,
    approval_facets,
    approval_matches,
    parse_filter_params,
    priority_of,
    project_of,
)
from services.api.app import app
from services.api.auth import SEED_USERS, Principal, make_dev_token
from services.api.errors import AppException

# ── pure: the rows ─────────────────────────────────────────────────────────────


def _row(approval_id: str, *, key=None, title=None, priority=None, decided_by=None,
         created_at="2026-11-10T09:00:00+00:00") -> dict:
    view = {k: v for k, v in (("issue_key", key), ("title", title), ("priority", priority))
            if v is not None}
    row = {"approval_id": approval_id, "created_at": created_at, "decided_by": decided_by}
    if view:
        row["payload"] = {"ticket_view": view}
    return row


ROWS = [
    _row("a1", key="TADS-1", title="Reset password", priority="High"),
    _row("a2", key="tads-12", title="VPN broken", priority="medium"),
    _row("a3", key="FADS-7", title="Invoice export", priority="HIGH"),
    _row("a4", key="TADS-123", priority="Low"),
    _row("a5", key="not a key", title="Odd one"),  # a ticket, but no priority / project
    _row("a6"),  # not a ticket at all
]


def _ids(rows, **raw) -> list[str]:
    params = parse_filter_params(**raw)
    return [r["approval_id"] for r in rows if approval_matches(r, params)]


def test_no_filter_matches_everything_and_is_inactive():
    params = parse_filter_params()
    assert not params.active and FilterParams() == params
    assert params.apply(ROWS) is ROWS
    assert _ids(ROWS) == [r["approval_id"] for r in ROWS]


@pytest.mark.parametrize("raw", [
    {"priority": [""]}, {"priority": ["  "]}, {"project": [" "]}, {"decided_by": [" "]},
    {"ticket": "   "}, {"created_from": ""}, {"created_to": "  "},
], ids=str)
def test_blank_values_switch_the_group_off(raw):
    assert not parse_filter_params(**raw).active


def test_priority_group_is_or_and_case_insensitive():
    assert _ids(ROWS, priority=["high"]) == ["a1", "a3"]  # red if the group is dropped
    assert _ids(ROWS, priority=["High", "LOW"]) == ["a1", "a3", "a4"]
    assert _ids(ROWS, priority=["MEDIUM"]) == ["a2"]
    assert _ids(ROWS, priority=["urgent"]) == []


def test_priority_none_token_selects_rows_without_a_priority_and_mixes_with_values():
    assert _ids(ROWS, priority=[NONE_TOKEN]) == ["a5", "a6"]
    assert _ids(ROWS, priority=["__NONE__", "low"]) == ["a4", "a5", "a6"]


def test_project_group_is_the_uppercase_key_prefix():
    assert _ids(ROWS, project=["TADS"]) == ["a1", "a2", "a4"]  # tads-12 counts as TADS
    assert _ids(ROWS, project=["fads"]) == ["a3"]
    assert _ids(ROWS, project=["tads", "FADS"]) == ["a1", "a2", "a3", "a4"]


def test_project_none_token_selects_rows_without_a_project_and_mixes_with_values():
    assert _ids(ROWS, project=[NONE_TOKEN]) == ["a5", "a6"]  # malformed key + no ticket_view
    assert _ids(ROWS, project=["FADS", NONE_TOKEN]) == ["a3", "a5", "a6"]


@pytest.mark.parametrize("key", ["TADS-", "-12", "TADS-1-2", "1ABC-1", "TADS12", "TADS-12a",
                                 "TA DS-1", "", "   ", 7, None])
def test_a_malformed_issue_key_has_no_project(key):
    assert project_of({"payload": {"ticket_view": {"issue_key": key}}}) is None


@pytest.mark.parametrize("key,project", [("AB_C-9", "AB_C"), (" tads-5 ", "TADS"),
                                         ("Tads-0", "TADS"), ("X-1", "X")])
def test_a_wellformed_issue_key_gives_its_uppercase_prefix(key, project):
    assert project_of({"payload": {"ticket_view": {"issue_key": key}}}) == project


def test_ticket_search_is_a_case_insensitive_substring_of_key_or_title():
    assert _ids(ROWS, ticket="tads-12") == ["a2", "a4"]  # TADS-12 and TADS-123, not TADS-1
    assert _ids(ROWS, ticket="ads-1") == ["a1", "a2", "a4"]
    assert _ids(ROWS, ticket="RESET PASS") == ["a1"]  # title
    assert _ids(ROWS, ticket="invoice") == ["a3"]
    assert _ids(ROWS, ticket="odd") == ["a5"]  # a malformed key's title is still searchable
    assert _ids(ROWS, ticket="  vpn ") == ["a2"]  # trimmed
    assert _ids(ROWS, ticket="zzz") == []


def _batch_row(approval_id: str, **view) -> dict:
    return {"approval_id": approval_id, "payload": {"ticket_view": view}}


def test_ticket_search_matches_any_key_in_issue_keys():
    rows = [_batch_row("b1", issue_keys=["TADS-11", " TADS-12 ", ""], title="AUTO REMIND"),
            _batch_row("b2", issue_keys=["FADS-7"])]
    assert _ids(rows, ticket="tads-12") == ["b1"]
    assert _ids(rows, ticket="fads") == ["b2"]
    assert _ids(rows, ticket="tads-99") == []  # a key outside the set
    assert _ids(rows, ticket="remind") == ["b1"]  # title still searched


def test_issue_keys_does_not_change_single_ticket_search():
    assert _ids(ROWS, ticket="tads-12") == ["a2", "a4"]


@pytest.mark.parametrize("bad", ["TADS-12", {"k": "TADS-12"}, 12, None, [12, None, ["TADS-12"]]])
def test_issue_keys_of_the_wrong_type_is_ignored(bad):
    assert _ids([_batch_row("w", issue_keys=bad)], ticket="tads-12") == []


def test_description_and_captured_at_are_not_searched():
    row = _batch_row("d", issue_key="TADS-1", description="needs the vpnword token",
                     captured_at="2026-11-10T09:00:00+00:00")
    assert _ids([row], ticket="vpnword") == []
    assert _ids([row], ticket="2026-11") == []


def _mail_row(approval_id: str, *, ticket_key=None, subject=None, title=None, summary=None,
              mail_view="__build__", ticket_view=None) -> dict:
    payload: dict = {}
    if title is not None:
        payload["title"] = title
    if summary is not None:
        payload["summary"] = summary
    if mail_view == "__build__":
        view = {k: v for k, v in (("ticket_key", ticket_key), ("subject", subject))
                if v is not None}
        mail_view = view or None
    if mail_view is not None:
        payload["mail_view"] = mail_view
    if ticket_view is not None:
        payload["ticket_view"] = ticket_view
    return {"approval_id": approval_id, "payload": payload}


def test_mail_approval_is_found_by_ticket_key_case_insensitively_and_by_subject_part():
    rows = [_mail_row("m1", ticket_key="TADS-12", subject="Re: Reset password for Linh"),
            _mail_row("m2", ticket_key="FADS-7", subject="Invoice")]
    assert _ids(rows, ticket="tads-12") == ["m1"]  # red if mail_view.ticket_key not read
    assert _ids(rows, ticket="FADS") == ["m2"]
    assert _ids(rows, ticket="reset pass") == ["m1"]  # red if mail_view.subject not read
    assert _ids(rows, ticket="nothing") == []


def test_a_card_with_only_a_payload_title_or_summary_is_searchable_by_them():
    rows = [_mail_row("t1", title="Send the weekly report"), _mail_row("t2", summary="Quota bump"),
            _mail_row("t3")]
    assert _ids(rows, ticket="WEEKLY") == ["t1"]  # red if payload.title not read
    assert _ids(rows, ticket="quota") == ["t2"]  # red if payload.summary not read
    assert _ids(rows, ticket="zzz") == []


def test_mail_project_is_the_uppercase_ticket_key_prefix():
    row = _mail_row("m1", ticket_key="tads-12")
    assert project_of(row) == "TADS"
    assert _ids([row, _mail_row("m2")], project=["tads"]) == ["m1"]
    assert _ids([row, _mail_row("m2")], project=[NONE_TOKEN]) == ["m2"]


@pytest.mark.parametrize("key", ["junk", "TADS-", "TADS-1-2", "", "  ", 7, None])
def test_a_malformed_mail_ticket_key_has_no_project(key):
    assert project_of(_mail_row("m", ticket_key=key, mail_view={"ticket_key": key})) is None


def test_ticket_view_issue_key_wins_over_mail_view():
    row = _mail_row("m", ticket_key="FADS-1", ticket_view={"issue_key": "TADS-2"})
    assert project_of(row) == "TADS"
    bad_view = _mail_row("m", ticket_key="FADS-1", ticket_view={"issue_key": "junk"})
    assert project_of(bad_view) == "FADS"  # a malformed ticket_view key does not shadow it


def test_facets_include_the_project_of_a_mail_approval():
    facets = approval_facets([_mail_row("m1", ticket_key="FADS-3"), _row("a", key="TADS-1")])
    assert facets["projects"] == ["FADS", "TADS"] and facets["has_no_project"] is False


@pytest.mark.parametrize("bad", ["text", 5, ["TADS-1"]])
def test_a_mail_view_that_is_not_an_object_is_ignored(bad):
    row = _mail_row("m", mail_view=bad, title="Hello")
    assert project_of(row) is None
    assert _ids([row], ticket="tads") == []
    assert _ids([row], ticket="hello") == ["m"]  # the rest of the payload is still read


def test_other_mail_view_fields_are_not_searched():
    row = _mail_row("m", mail_view={"to": ["boss@example.com"], "body": "secretword"})
    assert _ids([row], ticket="secretword") == []
    assert _ids([row], ticket="boss") == []


def test_ticket_search_is_plain_text_not_a_pattern():
    rows = [_row("p1", key="TADS-1", title="100% done"), _row("p2", key="TADS-2", title="x_y")]
    assert _ids(rows, ticket="%") == ["p1"]
    assert _ids(rows, ticket="_") == ["p2"]
    assert _ids(rows, ticket=".*") == []


CREATED = [
    _row("c1", created_at="2026-11-01T00:00:00+07:00"),  # 2026-10-31T17:00Z
    _row("c2", created_at="2026-11-05T16:59:59.999000+00:00"),
    _row("c3", created_at="2026-11-06T00:00:00+00:00"),
    _row("c4", created_at=None),
    _row("c5", created_at="garbage"),
    _row("c6", created_at="2026-11-05T12:00:00"),  # naive ⇒ read as UTC
    _row("c7", created_at=datetime(2026, 11, 5, 23, 0, tzinfo=timezone.utc)),
]


def test_created_range_is_inclusive_on_both_ends_and_excludes_unreadable_dates():
    both = _ids(CREATED, created_from="2026-11-01T00:00:00.000+07:00",
                created_to="2026-11-05T23:59:59.999+07:00")  # = …T16:59:59.999Z
    assert both == ["c1", "c2", "c6"]  # c1 on the lower bound, c2 on the upper one
    assert _ids(CREATED, created_from="2026-11-05T00:00:00+00:00") == ["c2", "c3", "c6", "c7"]
    assert _ids(CREATED, created_to="2026-11-05T16:59:59.999+00:00") == ["c1", "c2", "c6"]


def test_created_range_off_keeps_rows_whose_date_is_unreadable():
    assert _ids(CREATED) == [r["approval_id"] for r in CREATED]


def test_created_range_is_compared_as_instants_across_offsets():
    row = [_row("z", created_at="2026-11-05T01:00:00+07:00")]  # = 2026-11-04T18:00Z
    assert _ids(row, created_from="2026-11-04T17:59:59+00:00") == ["z"]
    assert _ids(row, created_from="2026-11-04T18:00:01+00:00") == []
    assert _ids(row, created_to="2026-11-05T01:00:00+07:00") == ["z"]


DECIDED = [_row("d1", decided_by="alice"), _row("d2", decided_by="bob"),
           _row("d3", decided_by="Alice"), _row("d4"), _row("d5", decided_by="")]


def test_decided_by_is_an_exact_match_and_never_matches_an_undecided_row():
    assert _ids(DECIDED, decided_by=["alice"]) == ["d1"]  # not Alice, not undecided
    assert _ids(DECIDED, decided_by=["alice", "bob"]) == ["d1", "d2"]
    assert _ids(DECIDED, decided_by=["nobody"]) == []


def test_groups_and_together_values_within_a_group_or():
    rows = ROWS
    assert _ids(rows, priority=["high"], project=["TADS"]) == ["a1"]
    assert _ids(rows, priority=["high", "low"], project=["TADS"]) == ["a1", "a4"]
    assert _ids(rows, priority=["high"], project=["TADS"], ticket="password") == ["a1"]
    assert _ids(rows, priority=["high"], project=["TADS"], ticket="invoice") == []
    both = [_row("m1", key="TADS-1", priority="High", decided_by="alice",
                 created_at="2026-11-05T10:00:00+00:00")]
    assert _ids(both, priority=["High"], decided_by=["alice"],
                created_from="2026-11-05T00:00:00+00:00") == ["m1"]
    assert _ids(both, priority=["High"], decided_by=["bob"],
                created_from="2026-11-05T00:00:00+00:00") == []


@pytest.mark.parametrize("row", [
    {"approval_id": "x"},
    {"approval_id": "x", "payload": None},
    {"approval_id": "x", "payload": "text"},
    {"approval_id": "x", "payload": {"ticket_view": ["a"]}},
    {"approval_id": "x", "payload": {"ticket_view": {"priority": 5, "issue_key": 7,
                                                     "title": ["t"]}}},
    {"approval_id": "x", "payload": {"ticket_view": {"priority": "  ", "issue_key": ""}}},
], ids=str)
def test_a_payload_without_a_usable_ticket_view_has_no_ticket_facts(row):
    assert priority_of(row) is None and project_of(row) is None
    assert approval_matches(row, parse_filter_params(priority=[NONE_TOKEN]))
    assert approval_matches(row, parse_filter_params(project=[NONE_TOKEN]))
    assert not approval_matches(row, parse_filter_params(priority=["High"]))
    assert not approval_matches(row, parse_filter_params(ticket="x"))


def test_parse_normalises_the_groups():
    params = parse_filter_params(priority=["High", " high ", "__None__"], project=["tads", "  "],
                                 decided_by=["alice"], ticket="  ReSet ")
    assert params.priorities == frozenset({"high", NONE_TOKEN})
    assert params.projects == frozenset({"TADS"})
    assert params.deciders == frozenset({"alice"})
    assert params.ticket == "reset"


# ── pure: 422 (fail loud, never ignored) ───────────────────────────────────────

def _refusal(**raw) -> AppException:
    with pytest.raises(AppException) as exc:
        parse_filter_params(**raw)
    return exc.value


@pytest.mark.parametrize("raw,field", [
    ({"created_from": "yesterday"}, "created_from"),
    ({"created_to": "2026-13-45T00:00:00+07:00"}, "created_to"),
    ({"created_from": "2026-11-01"}, "created_from"),  # a date, no offset
    ({"created_to": "2026-11-01T00:00:00"}, "created_to"),  # a datetime, no offset
    ({"created_from": "2026-11-02T00:00:00+00:00", "created_to": "2026-11-01T00:00:00+00:00"},
     "created_to"),  # from > to
    ({"ticket": "x" * (MAX_TICKET_LEN + 1)}, "ticket"),
], ids=str)
def test_invalid_filter_is_a_422_validation_problem_naming_the_parameter(raw, field):
    problem = _refusal(**raw)
    assert problem.definition.code == "VALIDATION_ERROR" and problem.definition.status == 422
    assert field in problem.extensions["fields"]
    assert problem.extensions["reason"] == "filter_invalid"


def test_every_invalid_parameter_is_reported_at_once():
    problem = _refusal(created_from="nope", ticket="x" * 101)
    assert set(problem.extensions["fields"]) == {"created_from", "ticket"}


def test_the_limits_themselves_are_valid():
    same = "2026-11-01T00:00:00+07:00"
    assert parse_filter_params(created_from=same, created_to=same).active
    assert parse_filter_params(ticket="x" * MAX_TICKET_LEN).active


# ── pure: facets ───────────────────────────────────────────────────────────────

def test_facets_list_distinct_sorted_values_and_the_missing_flags():
    facets = approval_facets([
        _row("f1", key="TADS-1", priority="high", decided_by="bob"),
        _row("f2", key="fads-2", priority="High", decided_by="alice"),
        _row("f3", key="TADS-3", priority="Low", decided_by="bob"),
        _row("f4", key="TADS-4", priority="  urgent "),
    ])
    assert facets == {"priorities": ["high", "Low", "urgent"],  # first-seen casing, one per case
                      "projects": ["FADS", "TADS"],
                      "deciders": ["alice", "bob"],
                      "has_no_priority": False, "has_no_project": False}


def test_facets_flag_rows_with_no_priority_or_no_project():
    facets = approval_facets([_row("f1", key="TADS-1"), _row("f2", key="junk", priority="High"),
                              _row("f3", decided_by="  "), _row("f4", decided_by=None)])
    assert facets == {"priorities": ["High"], "projects": ["TADS"], "deciders": [],
                      "has_no_priority": True, "has_no_project": True}


def test_facets_over_nothing_is_empty():
    assert approval_facets([]) == {"priorities": [], "projects": [], "deciders": [],
                                   "has_no_priority": False, "has_no_project": False}


# ── routes (PG) ────────────────────────────────────────────────────────────────

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
APPROVER = "finance.approver"  # the ``approver_role`` the seeded cards name
ASSIGNEE = "finance.lead"
VIEWER = "approvals.viewer"  # sees the pending cards by role, the decided ones by domain
VIEWER_ROLES = [APPROVER, "ams.auditor"]
DECIDER = "hidden.decider"  # decided the one approval the VIEWER may not see
VIEWER_DOMAIN, OTHER_DOMAIN = "ams", "finance"


def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def client(monkeypatch, pg_store) -> TestClient:
    monkeypatch.setattr(app_module, "_store", pg_store)
    for name, roles in ((VIEWER, VIEWER_ROLES), (DECIDER, [])):
        monkeypatch.setitem(SEED_USERS, name, {
            "password": "demo", "email": f"{name}@local", "name": name, "roles": list(roles),
            "groups": list(roles), "chain": TENANT})
    return TestClient(app, raise_server_exceptions=False)


def _approval(store, tenant: str, view: dict | None, *, created: str, assigned_sub=None,
              decided_by: str | None = None, status: str = "approved",
              domain: str = VIEWER_DOMAIN) -> str:
    workflow_id = f"wf_{domain}"
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status, domain) VALUES (?, ?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", (workflow_id, "n", "published", domain))
    run_id = store.create_run(workflow_id, "1", {"chain": tenant}, workspace="/tmp/ws",
                              initiator="seed")
    payload = {"summary": "x", **({"ticket_view": view} if view is not None else {})}
    approval_id = store.create_approval(run_id, "s1", APPROVER, payload,
                                        assigned_sub=assigned_sub)
    if decided_by:
        store.decide_approval(approval_id, status, decided_by=decided_by)
    with store._conn() as c:
        store._exec(c, "UPDATE approvals SET created_at=? WHERE approval_id=?",
                    (datetime.fromisoformat(created), approval_id))
    return approval_id


@pytest.fixture
def seeded(pg_store) -> dict[str, str]:
    """Newest first: rej_none > med_done > lo_fads > hidden > hi_tads. ``hidden`` is a decided
    approval of another domain (``OTHER_DOMAIN``): ``VIEWER`` must never see it, its decider
    does. ``assigned_sub`` is stamped too, but only PENDING cards follow it."""
    s = pg_store
    return {
        "hi_tads": _approval(s, TENANT, {"issue_key": "TADS-1", "title": "Reset password",
                                         "priority": "High"}, created="2026-11-01T10:00:00+00:00"),
        "hidden": _approval(s, TENANT, {"issue_key": "HID-2", "title": "Hidden ticket",
                                        "priority": "Blocker"}, created="2026-11-03T10:00:00+00:00",
                            assigned_sub=ASSIGNEE, decided_by=DECIDER, domain=OTHER_DOMAIN),
        "lo_fads": _approval(s, TENANT, {"issue_key": "FADS-9", "title": "Invoice export",
                                         "priority": "Low"}, created="2026-11-05T10:00:00+00:00"),
        "med_done": _approval(s, TENANT, {"issue_key": "TADS-50", "title": "Quota",
                                          "priority": "Medium"}, created="2026-11-10T10:00:00+00:00",
                              decided_by="alice"),
        "rej_none": _approval(s, TENANT, None, created="2026-11-12T10:00:00+00:00",
                              decided_by="bob", status="rejected"),
    }


def _get(client, path: str, params=None, user: str = VIEWER):
    return client.get(path, params=params, headers=_bearer(user))


def _list(client, params=None, user: str = VIEWER) -> list[str]:
    r = _get(client, "/approvals", params, user)
    assert r.status_code == 200, r.text
    return [a["approval_id"] for a in r.json()]


def _expect(seeded, *names: str) -> list[str]:
    return [seeded[n] for n in names]


def test_route_without_filter_returns_the_rows_of_the_pre_filter_pipeline(
        client, pg_store, seeded):
    viewer = Principal(username=VIEWER, email="", name="", roles=VIEWER_ROLES, groups=[],
                       tenant_id=TENANT)
    before = routes_approvals._visible_rows(pg_store, viewer, None)
    got = _list(client)
    assert got == [r["approval_id"] for r in before]
    assert got == _expect(seeded, "rej_none", "med_done", "lo_fads", "hi_tads")
    assert seeded["hidden"] not in got
    assert _list(client, {"status": "pending"}) == _expect(seeded, "lo_fads", "hi_tads")
    # blank filter values change nothing, byte for byte
    plain = _get(client, "/approvals").text
    assert _get(client, "/approvals", {"priority": "", "ticket": "", "created_from": ""}
                ).text == plain


def test_route_priority_group(client, seeded):
    assert _list(client, {"priority": "high"}) == _expect(seeded, "hi_tads")
    assert _list(client, [("priority", "HIGH"), ("priority", "low")]) == _expect(
        seeded, "lo_fads", "hi_tads")
    assert _list(client, {"priority": NONE_TOKEN}) == _expect(seeded, "rej_none")
    assert _list(client, {"priority": "Blocker"}) == []  # a hidden row's priority finds nothing


def test_route_project_group(client, seeded):
    assert _list(client, {"project": "tads"}) == _expect(seeded, "med_done", "hi_tads")
    assert _list(client, [("project", NONE_TOKEN), ("project", "FADS")]) == _expect(
        seeded, "rej_none", "lo_fads")


def test_route_ticket_search(client, seeded):
    assert _list(client, {"ticket": "RESET"}) == _expect(seeded, "hi_tads")  # title
    assert _list(client, {"ticket": "ads-9"}) == _expect(seeded, "lo_fads")  # key
    assert _list(client, {"ticket": "nothing like it"}) == []


def test_route_decided_by_group(client, seeded):
    assert _list(client, {"decided_by": "alice"}) == _expect(seeded, "med_done")
    assert _list(client, [("decided_by", "alice"), ("decided_by", "bob")]) == _expect(
        seeded, "rej_none", "med_done")
    assert _list(client, {"decided_by": "hidden.decider"}) == []


def test_route_created_group_takes_offset_datetimes(client, seeded):
    window = {"created_from": "2026-11-04T00:00:00.000+00:00",
              "created_to": "2026-11-10T23:59:59.999+00:00"}
    assert _list(client, window) == _expect(seeded, "med_done", "lo_fads")
    assert _list(client, {"created_from": "2026-11-10T00:00:00.000+00:00"}) == _expect(
        seeded, "rej_none", "med_done")
    assert _list(client, {"created_to": "2026-11-01T23:59:59.999+07:00"}) == _expect(
        seeded, "hi_tads")  # 2026-11-01T16:59:59.999Z: the row at 10:00Z is inside the end


def test_route_groups_and_together_and_combine_with_status(client, seeded):
    assert _list(client, {"priority": "High", "project": "TADS"}) == _expect(seeded, "hi_tads")
    assert _list(client, {"priority": "High", "project": "FADS"}) == []
    assert _list(client, {"status": "approved", "project": "TADS"}) == _expect(
        seeded, "med_done")
    assert _list(client, {"status": "pending", "decided_by": "alice"}) == []


def test_route_filter_never_widens_what_the_caller_may_see(client, seeded):
    """``hidden`` matches every filter below and is a decided approval of another domain."""
    for params in ({"ticket": "hidden"}, {"priority": "Blocker"}, {"project": "HID"},
                   {"decided_by": "hidden.decider"}, {"created_from": "2026-11-03T00:00:00Z"}):
        assert seeded["hidden"] not in _list(client, params), params
    assert _list(client, {"ticket": "hidden"}) == []
    # its decider does see it, and the same filter finds it
    assert _list(client, {"ticket": "hidden"}, user=DECIDER) == _expect(seeded, "hidden")
    assert seeded["hidden"] in _list(client, user=DECIDER)


def test_route_filter_applies_to_cross_tenant_rows_too(client, pg_store, seeded, monkeypatch):
    from services.api import _approval_cross_tenant

    other = _approval(pg_store, OTHER_TENANT, {"issue_key": "LCP-1", "title": "Cross tenant",
                                               "priority": "Critical"},
                      created="2026-11-20T10:00:00+00:00", decided_by="lc.person")
    assert other not in _list(client)  # another tenant's row is invisible…
    assert _list(client, {"project": "LCP"}) == []  # …and its values find nothing

    def _assigned_here(store, p, *, status, home):  # the person-assigned widening (R-10)
        return [r for r in store.list_approvals(status=status) if r["approval_id"] == other]

    monkeypatch.setattr(_approval_cross_tenant, "assigned_elsewhere", _assigned_here)
    assert _list(client)[0] == other  # merged in, newest first
    assert _list(client, {"project": "LCP"}) == [other]
    assert _list(client, {"priority": "critical", "decided_by": "lc.person"}) == [other]
    assert other not in _list(client, {"project": "TADS"})
    assert other not in _list(client, {"ticket": "reset"})
    assert other not in _list(client, {"created_to": "2026-11-15T00:00:00+00:00"})


@pytest.mark.parametrize("params,field", [
    ({"created_from": "2026-11-02T00:00:00+00:00", "created_to": "2026-11-01T00:00:00+00:00"},
     "created_to"),
    ({"ticket": "x" * 101}, "ticket"),
    ({"created_from": "not-a-date"}, "created_from"),
    ({"created_to": "2026-11-01"}, "created_to"),
], ids=str)
def test_route_invalid_filter_is_a_422_problem_not_an_ignored_filter(
        client, seeded, params, field):
    r = _get(client, "/approvals", params)
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["code"] == "VALIDATION_ERROR" and body["type"].endswith("/validation-error")
    assert field in body["fields"] and body["reason"] == "filter_invalid"
    assert r.headers["content-type"].startswith("application/problem+json")


def _facets(client, params=None, user: str = VIEWER) -> dict:
    r = _get(client, "/approvals/facets", params, user)
    assert r.status_code == 200, r.text
    return r.json()


def test_route_facets_cover_the_visible_rows(client, seeded):
    assert _facets(client) == {
        "priorities": ["High", "Low", "Medium"], "projects": ["FADS", "TADS"],
        "deciders": ["alice", "bob"], "has_no_priority": True, "has_no_project": True}
    assert _facets(client, {"status": "pending"}) == {
        "priorities": ["High", "Low"], "projects": ["FADS", "TADS"], "deciders": [],
        "has_no_priority": False, "has_no_project": False}


def test_route_facets_ignore_the_filter_parameters(client, seeded):
    assert _facets(client, {"priority": "High", "ticket": "reset", "decided_by": "alice"}
                   ) == _facets(client)


def test_route_facets_do_not_leak_values_of_approvals_the_caller_cannot_see(
        client, pg_store, seeded):
    _approval(pg_store, OTHER_TENANT, {"issue_key": "LCP-1", "priority": "Critical"},
              created="2026-11-20T10:00:00+00:00", decided_by="lc.person")
    seen = _facets(client)
    leaked = {"HID", "Blocker", "hidden.decider", "LCP", "Critical", "lc.person"}
    assert not leaked & {*seen["priorities"], *seen["projects"], *seen["deciders"]}
    # the decider sees the hidden row's values, an admin sees every tenant's
    mine = _facets(client, user=DECIDER)
    assert {"HID"} <= set(mine["projects"]) and "Blocker" in mine["priorities"]
    assert "hidden.decider" in mine["deciders"] and "LCP" not in mine["projects"]
    everything = _facets(client, user="admin.platform")
    assert {"HID", "LCP"} <= set(everything["projects"])
    assert {"lc.person", "hidden.decider"} <= set(everything["deciders"])


def test_route_facets_include_cross_tenant_rows_the_caller_is_assigned(
        client, pg_store, seeded, monkeypatch):
    from services.api import _approval_cross_tenant

    other = _approval(pg_store, OTHER_TENANT, {"issue_key": "LCP-1", "priority": "Critical"},
                      created="2026-11-20T10:00:00+00:00")
    monkeypatch.setattr(
        _approval_cross_tenant, "assigned_elsewhere",
        lambda store, p, *, status, home: [
            r for r in store.list_approvals(status=status) if r["approval_id"] == other])
    seen = _facets(client)
    assert "LCP" in seen["projects"] and "Critical" in seen["priorities"]
