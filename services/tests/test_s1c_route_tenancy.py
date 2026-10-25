"""Stage S1c-route — R-14 ticket-trigger tenancy of HO-shared packs (W1 G-6, P1 security).

Failing pilot case: ``ams-w1-ticket-coordination`` is ``ho_shared [fptshop, long_chau]``
and its ticket trigger polled ``project in (FADS, TADS, VADS, LADS, ADS247)`` from BOTH
instances — every tenant's tickets spawned runs in each tenant. The fix is generic:
``deployment.tenant_params.<tenant>.<name>`` + ``${tenant.<name>}``, bound per instance at
install (``pack_v2.instance_view``); a shared pack whose ticket query is not scoped —
or binds to the same query for two tenants — is refused by the loader (and so by lint).

Offline tests need no DB; the poll test runs the real seed + publish + ``poll_once`` on
PostgreSQL with only the Jira search answered by a double that honours the JQL projects.
"""
from __future__ import annotations

import asyncio
import copy
import json
import re
import sys

import pytest

from services.runtime.workforce_seed import PackValidationError, pack_v2
from services.runtime.workforce_seed.loader import _validate_document
from services.tests._dwf_wire_support import (  # noqa: F401 — fixtures
    store, temporal,
)
from services.tests.test_s1c_route_support import (
    ROOT, definition, install, make_runnable, pack, runs,
)

W1 = "ams-w1-ticket-coordination"
TENANTS = ("fptshop", "long_chau")
UNSCOPED = 'project in (FADS, TADS, VADS, LADS, ADS247) AND statusCategory = "To Do"'
#: R-14 (B 2026-10-24): FADS → fptshop; TADS, VADS, LADS, ADS247 → long_chau.
PROJECTS = {"fptshop": {"FADS"}, "long_chau": {"TADS", "VADS", "LADS", "ADS247"}}


def _ticket_trigger(doc: dict, wf: str = "wf_ams_w1_01") -> dict:
    workflow = next(w for w in doc["workflows"] if w["id"].split(".")[0] == wf)
    return next(t for t in workflow["triggers"] if t["kind"] == "ticket")


def _refused(doc: dict, match: str) -> None:
    with pytest.raises(PackValidationError, match=match):
        _validate_document(doc, "<test>")


# ── offline: the loader refuses an unscoped shared trigger ───────────────────


def test_the_shipped_w1_pack_is_tenant_scoped_and_loads():
    _validate_document(pack(W1), "<test>")


def test_unscoped_ticket_query_in_a_shared_pack_is_refused():
    doc = pack(W1)
    _ticket_trigger(doc)["query"] = UNSCOPED  # the pilot case as first authored
    _refused(doc, r"no \$\{tenant\.<name>\}")


def test_lint_reports_the_unscoped_query():
    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_context import build_context
    from pack_lint import lint_pack

    doc = pack(W1)
    _ticket_trigger(doc)["query"] = UNSCOPED
    found = [f for f in lint_pack(doc, build_context()) if f.check == "loader"]
    assert found and "every instance would poll every tenant" in found[0].message


def test_two_tenants_bound_to_the_same_query_are_refused():
    doc = pack(W1)
    doc["deployment"]["tenant_params"]["long_chau"] = dict(
        doc["deployment"]["tenant_params"]["fptshop"])
    _refused(doc, "same query for two tenants")


def test_a_tenant_without_the_parameter_is_refused():
    doc = pack(W1)
    del doc["deployment"]["tenant_params"]["long_chau"]
    _refused(doc, r"tenant 'long_chau'.*no value")


@pytest.mark.parametrize("mutate, match", [
    (lambda d: d["deployment"]["tenant_params"].update({"other": {"ams_projects": "X"}}),
     "not in deployment.tenants"),
    (lambda d: d["deployment"]["tenant_params"]["fptshop"].update({"Bad-Name": "X"}),
     "not a parameter name"),
    (lambda d: d["deployment"]["tenant_params"]["fptshop"].update({"ams_projects": ""}),
     "non-empty string"),
])
def test_malformed_tenant_params_are_refused(mutate, match):
    doc = pack(W1)
    mutate(doc)
    _refused(doc, match)


def test_tenant_references_need_a_shared_pack():
    doc = copy.deepcopy(pack(W1))
    params = doc.pop("deployment")["tenant_params"]
    doc["tenant_id"] = "fptshop"
    _refused(doc, "ho_shared pack only")
    doc["deployment"] = {"kind": "tenant", "tenant_params": params}
    with pytest.raises(PackValidationError):
        _validate_document(doc, "<test>")


def test_each_instance_binds_its_own_projects():
    for tenant in TENANTS:
        view = pack_v2.instance_view(pack(W1), tenant)
        assert "${tenant." not in json.dumps(view["workflows"], ensure_ascii=False)
        query = _ticket_trigger(view)["query"]
        assert set(re.findall(r"[A-Z]+[0-9]*", query.split(")")[0])) == PROJECTS[tenant]
        reminder = next(w for w in view["workflows"] if w["id"].startswith("wf_ams_w1_03"))
        jql = reminder["definition"]["steps"][0]["params"]["jql"]
        assert set(re.findall(r"[A-Z]+[0-9]*", jql.split(")")[0])) == PROJECTS[tenant]


# ── PG: real seed + publish + poll; a ticket never spawns in the other tenant ──


POOL = [{"key": f"{p}-{i}", "summary": "Ticket mẫu", "status": "To Do", "priority": "High",
         "duedate": None, "updated": f"2026-10-25T09:0{i}:00.000+0700", "assignee": None,
         "reporter": None} for i, p in enumerate(["FADS", "TADS", "VADS", "LADS", "ADS247"])]


def _jira_double(monkeypatch, seen: list):
    """``jira_search`` answered from one pool of ALL projects, honouring the JQL's
    ``project in (…)`` — as Jira does. What decides the result is the cursor's query."""
    from services.runtime.triggers import ticket_poll

    async def fake(store, cursor, target):
        seen.append(cursor["query"])
        listed = re.search(r"project in \(([^)]*)\)", cursor["query"])
        projects = {p.strip() for p in listed.group(1).split(",")} if listed else None
        issues = [i for i in POOL if projects is None or i["key"].split("-")[0] in projects]
        return {"issues": copy.deepcopy(issues), "total": len(issues)}, None

    monkeypatch.setattr(ticket_poll, "_search", fake)


@pytest.fixture
def db(store, monkeypatch):  # noqa: F811
    from services.runtime import store as store_mod

    # GOV2: AMS workflows declare personal data ⇒ they publish only on self-hosted LLM tiers
    for tier in ("LIGHT", "STANDARD", "VISION"):
        monkeypatch.setenv(f"LLM_PROVIDER_{tier}", "openai_compat")

    monkeypatch.setattr(store_mod, "Store", lambda: store)
    return store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def test_each_tenant_instance_polls_only_its_projects(db, vault, temporal, monkeypatch,
                                                      tmp_path):
    from services.runtime.migrations.trigger_cursor import TABLE_CURSOR
    from services.runtime.triggers.ticket_poll import poll_once, trigger_key

    install(db, (W1,))
    owner = pack(W1)["worker"]["owner_sub"]
    seen: list[str] = []
    _jira_double(monkeypatch, seen)
    spawned: dict[str, set[str]] = {}
    for tenant in TENANTS:
        wf = f"wf_ams_w1_01.{tenant}"
        stored = _ticket_trigger({"workflows": [{"id": wf, **definition(db, wf)}]})
        assert "${tenant." not in stored["query"]
        make_runnable(db, vault, workflow_id=wf, tenant=tenant, owner=owner)
        with db._conn() as conn:  # armed on publish, with the instance's own query
            cursor = db._fetchone(conn, f"SELECT query FROM {TABLE_CURSOR} WHERE "
                                        "tenant_id = %s AND trigger_key = %s",
                                  (tenant, trigger_key(wf, 0)))
        assert cursor["query"] == stored["query"]
        asyncio.run(poll_once(db, tenant_id=tenant, key=trigger_key(wf, 0),
                              workspace=str(tmp_path)))
        rows = runs(db, wf)
        assert {r["tenant_id"] for r in rows} == {tenant}
        spawned[tenant] = {r["inputs_json"]["ticket"]["key"].split("-")[0] for r in rows}
    assert spawned == PROJECTS
    assert len(seen) == 2 and seen[0] != seen[1]
