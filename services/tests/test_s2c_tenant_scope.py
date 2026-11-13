"""Stage S2c — SSC ticket-trigger tenant scope for HO-shared packs (H6 WF-HR-08, OQ-H6-2).

Failing pilot case: ``ssc.search_tickets`` took only a ``category`` enum, so the WF-HR-08
ticket trigger of the ``ho_shared [fptshop, long_chau]`` H6 pack would have polled the ONE
SSC queue from both instances (every BHXH ticket a run in each tenant) — the H6 slice kept
it chat-only. The fix is generic, on ONE contract:

* the tool contract marks its tenant filter (``company_code``,
  ``"x-agentos-tenant-scope": true``) — the catalog says it, never the pack;
* a ticket query may carry named arguments (``category=bhxh; company_code=${tenant.x}``,
  ``triggers.ticket_query.named_arguments``) — the stored ``query`` text is unchanged;
* in an ``ho_shared`` pack the loader (``pack_checks.check_tenant_scoped_triggers``) and
  lint (steps: ``tenant_scope_problem`` in ``check_tools``) refuse a tenant-scope input
  that is not a ``${tenant.<name>}`` reference; the reference is bound per instance from
  ``deployment.tenant_params`` exactly like the Jira trigger (S1c-route).

The PG test runs the real seed + publish + ``poll_once`` with the real poll-argument
builder and the real SSC mock contract (only the hub transport is doubled): each instance
spawns runs for its own company's tickets only.
"""
from __future__ import annotations

import asyncio
import copy
import json
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services.runtime.triggers.targets import SpawnRefused
from services.runtime.triggers.ticket_query import build_poll_arguments, named_arguments
from services.runtime.workforce_seed import PackValidationError, pack_v2
from services.runtime.workforce_seed.loader import _validate_document
from services.tests._dwf_wire_support import (  # noqa: F401 — fixtures
    store, temporal,
)
from services.tests.test_s1c_route_support import ROOT, definition, install, make_runnable, pack, runs

H6 = "hr-h6-social-insurance"
WF = "wf_hr_08"
TENANTS = ("fptshop", "long_chau")
#: what the SSC mock lists per company (tools/mcp_mock/fixtures/ssc.json, synthetic)
OWN_TICKETS = {"fptshop": {"SSC-MOCK-0101"}, "long_chau": {"SSC-MOCK-0104", "SSC-MOCK-0106"}}
SINCE = datetime(2026, 10, 1, tzinfo=timezone.utc)


def _ssc_schema() -> dict:
    from services.runtime.workforce_seed.pack_tools import contract_tools

    return contract_tools("ssc")["search_tickets"]["input_schema"]


def _trigger(doc: dict) -> dict:
    wf = next(w for w in doc["workflows"] if w["id"].split(".")[0] == WF)
    return next(t for t in wf["triggers"] if t["kind"] == "ticket")


def _step(doc: dict, step_id: str) -> dict:
    wf = next(w for w in doc["workflows"] if w["id"].split(".")[0] == WF)
    return next(s for s in wf["definition"]["steps"] if s["id"] == step_id)


# ── the contract and the query ───────────────────────────────────────────────


def test_the_ssc_contract_names_its_tenant_scope_and_the_catalog_says_so():
    from services.runtime.workforce_seed.pack_checks import scope_arguments
    from services.runtime.workforce_seed.pack_tools import contract_tools

    assert scope_arguments(contract_tools("ssc")["search_tickets"]) == ["company_code"]
    sys.path.insert(0, str(ROOT / "docs" / "specs" / "_tools"))
    import dwf_catalog

    tool = next(t for t in dwf_catalog.SERVER_INDEX["ssc"][4] if t[0] == "search_tickets")
    assert "company_code" in tool[3] and "${tenant.*}" in tool[3]


def test_a_named_argument_query_becomes_the_poll_arguments():
    args = build_poll_arguments(_ssc_schema(), query="category=bhxh; company_code=LONGCHAU",
                                since=SINCE)
    assert args == {"category": "bhxh", "company_code": "LONGCHAU",
                    "updated_since": SINCE.isoformat()}
    # a plain value still goes to the only other required input (legacy shape)
    assert build_poll_arguments(_ssc_schema(), query="bhxh", since=SINCE) == {
        "category": "bhxh", "updated_since": SINCE.isoformat()}
    assert named_arguments({"properties": {"jql": {}}}, "a=b") is None  # JQL keeps its '='


@pytest.mark.parametrize("query, match", [
    ("category=bhxh; nope=1", "không phải tham số"),
    ("category=bhxh; category=resignation", "hai lần"),
    ("category=; company_code=X", "rỗng"),
    ("company_code=X", r"thiếu tham số bắt buộc \['category'\]"),
    ("category=bhxh; updated_since=2026", "không phải tham số"),
    ("category=bhxh; garbage", "không phải tên=giá trị"),
])
def test_a_malformed_named_query_fails_loud(query, match):
    with pytest.raises(SpawnRefused, match=match):
        build_poll_arguments(_ssc_schema(), query=query, since=SINCE)


# ── offline: the shipped pack, the loader, lint ──────────────────────────────


def test_the_shipped_h6_trigger_is_scoped_and_each_instance_polls_its_company():
    doc = pack(H6)
    _validate_document(copy.deepcopy(doc), "<test>")
    assert _trigger(doc)["query"] == "category=bhxh; company_code=${tenant.ssc_company}"
    queries = {}
    for tenant in TENANTS:
        view = pack_v2.instance_view(doc, tenant)
        assert "${tenant." not in json.dumps(view["workflows"], ensure_ascii=False)
        queries[tenant] = build_poll_arguments(_ssc_schema(), query=_trigger(view)["query"],
                                               since=SINCE)["company_code"]
        assert _step(view, "s01a_search_tickets")["params"]["company_code"] == queries[tenant]
    assert queries == {"fptshop": "FPTSHOP", "long_chau": "LONGCHAU"}


def test_a_shared_ssc_trigger_without_the_company_scope_is_refused():
    """The pre-S2c query (category only): the R-14 rule already refuses it (no tenant ref)."""
    doc = pack(H6)
    _trigger(doc)["query"] = "category=bhxh"
    with pytest.raises(PackValidationError, match="no \\$\\{tenant"):
        _validate_document(doc, "<test>")


def test_a_tenant_ref_elsewhere_does_not_scope_the_company():
    """Red without the S2c rule: the query HAS a ${tenant.*} (R-14 passes) and binds to two
    different queries, but the company filter — the tool's tenant scope — is a literal:
    both instances would poll FPTSHOP's tickets."""
    doc = pack(H6)
    _trigger(doc)["query"] = "category=bhxh; company_code=FPTSHOP; status=${tenant.ssc_company}"
    with pytest.raises(PackValidationError, match="'company_code' is the tool's tenant scope"):
        _validate_document(doc, "<test>")


def test_an_untakeable_query_is_refused_at_install_not_at_the_first_poll():
    doc = pack(H6)
    _trigger(doc)["query"] = "category=bhxh; company_code=${tenant.ssc_company}; bogus=1"
    with pytest.raises(PackValidationError, match="bogus"):
        _validate_document(doc, "<test>")


def _lint(doc: dict) -> list:
    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_context import build_context
    from pack_lint import lint_pack

    return lint_pack(doc, build_context())


def test_lint_reports_an_unscoped_ssc_step_of_a_shared_pack():
    clean = [f.check for f in _lint(pack(H6))]
    assert clean == []  # signed RAI record clears `rai`
    for value in ("FPTSHOP", None):
        doc = pack(H6)
        params = _step(doc, "s01a_search_tickets")["params"]
        if value is None:
            params.pop("company_code")
        else:
            params["company_code"] = value
        found = [f for f in _lint(doc) if f.check == "tenants"]
        assert found and "s01a_search_tickets" in found[0].where, value
        assert "tenant scope" in found[0].message


def test_a_single_tenant_pack_may_name_its_company_literally():
    doc = pack(H6)
    doc["deployment"] = {"kind": "tenant"}
    doc["tenant_id"] = "fptshop"
    _trigger(doc)["query"] = "category=bhxh; company_code=FPTSHOP"
    _step(doc, "s01a_search_tickets")["params"]["company_code"] = "FPTSHOP"
    from services.runtime.workforce_seed.pack_checks import check_tenant_scoped_triggers
    from services.runtime.workforce_seed.pack_tools import tool_index

    check_tenant_scoped_triggers(doc, doc["workflows"], tool_index(doc))  # no raise
    assert not [f for f in _lint(doc) if f.check == "tenants" and "scope" in f.message]


# ── PG: seed + publish + poll; no ticket of one company runs in the other tenant ──


@pytest.fixture
def db(store, monkeypatch):  # noqa: F811
    from services.runtime import store as store_mod
    from services.runtime.workers import org_seed

    org_seed.seed_organisation(store)  # the H6 worker's org_unit (hr-operations) must exist
    monkeypatch.setattr(store_mod, "Store", lambda: store)
    return store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def _ssc_hub(monkeypatch, seen: list) -> None:
    """The hub transport only: the call is answered by the REAL SSC mock contract
    (argument validation + ``fixture_by_argument: company_code``)."""
    import tools.mcp_mock as mock
    from services.runtime.tools import mcp_client_hub

    state = mock.MockState("ssc")

    async def call_tool(conn, *, tenant_id, server_key, tool_name, arguments, **_kw):
        seen.append((tenant_id, dict(arguments)))
        out = mock.run_call(state, server_key, tool_name, arguments, idempotency_key=None,
                            tenant=tenant_id).output
        return SimpleNamespace(output=out, identity=None, latency_ms=1.0)

    monkeypatch.setattr(mcp_client_hub, "call_tool", call_tool)


@pytest.mark.usefixtures("self_hosted_llm")
def test_each_tenant_instance_polls_only_its_company(db, vault, temporal, monkeypatch,
                                                     tmp_path):
    from services.runtime.migrations.trigger_cursor import TABLE_CURSOR
    from services.runtime.triggers.ticket_poll import poll_once, trigger_key

    install(db, (H6,))
    owner = pack(H6)["worker"]["owner_sub"]
    seen: list = []
    _ssc_hub(monkeypatch, seen)
    spawned: dict[str, set[str]] = {}
    for tenant in TENANTS:
        wf = f"{WF}.{tenant}"
        stored = _trigger({"workflows": [{"id": wf, **definition(db, wf)}]})
        assert "${tenant." not in stored["query"]
        make_runnable(db, vault, workflow_id=wf, tenant=tenant, owner=owner)
        with db._conn() as conn:
            cursor = db._fetchone(conn, f"SELECT query FROM {TABLE_CURSOR} WHERE "
                                        "tenant_id = %s AND trigger_key = %s",
                                  (tenant, trigger_key(wf, 0)))
        assert cursor["query"] == stored["query"]
        asyncio.run(poll_once(db, tenant_id=tenant, key=trigger_key(wf, 0),
                              workspace=str(tmp_path)))
        rows = runs(db, wf)
        assert {r["tenant_id"] for r in rows} == {tenant}
        spawned[tenant] = {r["inputs_json"]["ticket"]["id"] for r in rows}
    assert spawned == OWN_TICKETS
    assert [(t, a["company_code"]) for t, a in seen] == [("fptshop", "FPTSHOP"),
                                                         ("long_chau", "LONGCHAU")]
