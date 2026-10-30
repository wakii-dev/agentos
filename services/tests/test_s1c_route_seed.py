"""Stage S1c-route — ``credential_headers``: ONE shape at the pack boundary (W1 G-5, W3 P-2).

Failing pilot case: the pack schema (``WorkerPackV2McpServer.credential_headers``) is an
array of header NAMES; the seed writer wanted the stored object ``{"Header": "secret"}``.
Lint passed only the array, the seed refused it — so W1/W3/W6/W7 left it out and every
test patched the server row with SQL. Now the writer takes the schema's array and stores
the admin door's form; the object is refused at the pack boundary (one shape).
"""
from __future__ import annotations

import copy
import sys

import pytest

from services.runtime.workforce_seed import PackValidationError, seed_worker_pack
from services.tests._dwf_wire_support import store  # noqa: F401 — fixture
from services.tests.test_s1c_route_support import ROOT, install_libraries, pack

W1 = "ams-w1-ticket-coordination"
#: W1's first server that names a credential header — read from the pack (#1604: a fixed
#: key went stale when W1 moved to the aegis servers).
SERVER = next(s["server_key"] for s in pack(W1)["mcp_servers"] if s.get("credential_headers"))
TENANTS = ("fptshop", "long_chau")


def _with_headers(value) -> dict:
    doc = copy.deepcopy(pack(W1))
    next(s for s in doc["mcp_servers"] if s["server_key"] == SERVER)["credential_headers"] = value
    return doc


def test_the_array_is_what_the_pack_schema_accepts():
    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_checks import check_schema
    from _pack_lint_context import build_context

    ctx = build_context()
    assert check_schema(_with_headers(["X-Jira-Token"]), ctx) == []
    assert check_schema(_with_headers({"X-Jira-Token": "secret"}), ctx) != []


def _row(store, tenant: str) -> dict:
    with store._conn() as conn:
        return store._fetchone(conn, "SELECT credential_headers FROM mcp_servers WHERE "
                                     "tenant_id = %s AND server_key = %s", (tenant, SERVER))


def test_the_schema_array_seeds_the_stored_form_in_every_instance(store,  # noqa: F811
                                                                   monkeypatch):
    from services.runtime import store as store_mod
    from services.runtime.tools.mcp_credentials_resolve import credential_headers

    monkeypatch.setattr(store_mod, "Store", lambda: store)  # the maintainer CLI's store

    install_libraries(store, (W1,))
    seed_worker_pack(store, _with_headers(["X-Jira-Token"]))
    for tenant in TENANTS:
        assert _row(store, tenant)["credential_headers"] == {"X-Jira-Token": "secret"}
        with store._conn() as conn:  # the hub's own rule reads it back
            assert credential_headers(conn, tenant_id=tenant, server_key=SERVER) == {
                "X-Jira-Token": "secret"}


@pytest.mark.parametrize("value", [
    {"X-Jira-Token": "secret"},   # the stored form is not the pack's
    [],                           # empty
    ["Authorization"],            # reserved (the hub's rule, inside the transaction)
])
def test_other_shapes_are_refused_at_the_pack_boundary(store, value):  # noqa: F811
    with pytest.raises(PackValidationError):
        seed_worker_pack(store, _with_headers(value))
