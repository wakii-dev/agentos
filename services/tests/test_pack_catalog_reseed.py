"""GitLab #1800 — a contract-SEEDED catalog row follows the CURRENT contract at install.

Pinned (red when the rule is reverted):
  * ``pack_tools.reseeded``: a ``source='seed'`` row takes the contract-owned fields
    (output_schema always; description + input_schema only while no live ``tools/list``
    listed it); admin-owned columns are never part of the rewrite; a gateway row and an
    identical row are left alone; effects / level only RISE (a write never becomes a read,
    an override is never touched);
  * the CI failure (2026-11-03, ci-40612): the W2 INC-08.1 reconcile guard reads
    ``s01a_get_order_by_order_code.omsPayments`` — a v1.2.0-seeded fptshop row without it
    now resolves to the current contract (offline, via ``tool_index``), a gateway row
    still fails loud;
  * PG: the install rewrites the seeded row, audits ``pack.catalog.reseed`` and installs;
    the same row as a gateway row still fails the install with the PackValidationError.
"""
from __future__ import annotations

import copy
import json

import pytest

from services.runtime.workforce_seed import pack_checks
from services.runtime.workforce_seed.pack_tools import (
    RESEED_EVENT, SOURCE_CATALOG, SOURCE_RESEED, contract_tools, reseeded, seed_schema_hash,
    tool_index,
)
from services.runtime.tools.mcp_contract_keys import refreshed_contract_schema
from services.tests._golden_fake_engine import PACKS, compiled_definition, install_libraries
from services.tests.test_s1c_route_support import libraries_of

PACK_ID = "ams-w2-order-payment-investigation"
INC08 = "wf_ams_inc_08_1"
SERVER, TOOL = "ict-order-read", "getOrderByOrderCode"
TENANT = "fptshop"
#: read from the pack file: a fixed list went stale when W2 moved its ticket reads to the
#: aegis Jira library (mcp_jira_requester_read_*, f5870f0b #1948) and later aegis reads
#: W2's intake block (INC-21.1 s00r_required, #2333) reads W1's tables: W1 installs first
W1_PACK = "ams-w1-ticket-coordination"
LIBRARIES = tuple(libraries_of((W1_PACK, PACK_ID)))
_SCHEMA_IN = {"type": "object", "properties": {"code": {"type": "string"}}}
_SCHEMA_OUT = {"type": "object", "properties": {"id": {"type": "string"}}}
_WIDER_OUT = {"type": "object", "properties": {"id": {"type": "string"},
                                               "extra": {"type": "array"}}}


def _contract(**over) -> dict:
    return {"name": "t", "description": "contract text", "effects": "read",
            "delegation_level": "L0", "idempotency": "none", "input_schema": _SCHEMA_IN,
            "output_schema": _WIDER_OUT, "annotations": {"readOnlyHint": True}, **over}


def _row(**over) -> dict:
    """A ``catalog_lookup`` row: declaration columns + the ``_ROW_META`` bookkeeping."""
    return {"description": "contract text", "input_schema": _SCHEMA_IN,
            "output_schema": _SCHEMA_OUT, "effects": "read", "delegation_level": "L0",
            "idempotency": "none", "annotations": {"readOnlyHint": True},
            "row_source": "seed", "listed": False, "schema_hash": "old",
            "override_effects": None, "override_delegation_level": None, **over}


# ── the decision (pure) ─────────────────────────────────────────────────────


def test_a_seeded_row_takes_the_widened_contract_and_keeps_admin_fields():
    row = _row(description="old text", input_schema={"type": "object"})
    out = reseeded(row, _contract())
    assert out["output_schema"] == _WIDER_OUT
    assert out["description"] == "contract text" and out["input_schema"] == _SCHEMA_IN
    assert out["effects"] == "read" and out["delegation_level"] == "L0"
    # admin/label columns are never part of the rewrite
    assert not {"annotations", "enabled", "override_effects", "override_delegation_level",
                "label_source", "row_source"} & set(out)
    meta = out["_reseed"]
    assert meta["fields"] == ["description", "input_schema", "output_schema"]
    assert meta["old_hash"] == "old"
    assert meta["new_hash"] == seed_schema_hash(_SCHEMA_IN, _WIDER_OUT)


def test_a_listed_seed_row_takes_only_the_output_schema():
    """Once a live ``tools/list`` listed it, description + input schema are the server's."""
    out = reseeded(_row(listed=True, description="live text", input_schema={"type": "object"}),
                   _contract())
    assert out["_reseed"]["fields"] == ["output_schema"]
    assert "description" not in out and "input_schema" not in out
    assert out["_reseed"]["new_hash"] == seed_schema_hash({"type": "object"}, _WIDER_OUT)


def test_a_listed_seed_row_follows_the_bound_the_contract_widened():
    """#1899: AgentOS owns the value bounds of a seeded tool (T-2c). A contract moving size to
    1..500 must reach a row a live tools/list already listed (the schema the server answers has
    no bound), or every call is refused before dialling. The server's shape stays; a following
    refresh keeps the new bound. Red when a listed row keeps the stored bound."""
    stored = {"type": "object", "properties": {
        "size": {"type": "integer", "minimum": 1, "maximum": 100, "description": "live"},
        "extra": {"type": "string"}}}
    declared = {"type": "object", "properties": {
        "size": {"type": "integer", "minimum": 1, "maximum": 500},
        "gone": {"type": "string", "pattern": "^a$"}}}
    out = reseeded(_row(listed=True, description="live", input_schema=stored,
                        output_schema=_WIDER_OUT), _contract(input_schema=declared))
    assert out["_reseed"]["fields"] == ["input_schema"]
    props = out["input_schema"]["properties"]
    assert props["size"] == {"type": "integer", "minimum": 1, "maximum": 500,
                             "description": "live"}
    assert set(props) == {"size", "extra"} and "description" not in out
    upstream = {"server_key": "s", "tool_name": "t", "input_schema": {
        "type": "object", "properties": {"size": {"type": "integer"}}}}
    again = refreshed_contract_schema({"input_schema": out["input_schema"], "source": "seed"},
                                      upstream)
    assert again["properties"]["size"]["maximum"] == 500


def test_a_listed_seed_row_with_the_same_bound_is_not_rewritten():
    stored = {"type": "object", "properties": {"size": {"type": "integer", "maximum": 500}}}
    assert reseeded(_row(listed=True, description="live", input_schema=stored,
                         output_schema=_WIDER_OUT), _contract(input_schema=stored)) is None


@pytest.mark.parametrize("row,contract", [
    (_row(row_source="gateway"), _contract()),        # a live-refresh row: never rewritten
    (_row(), None),                                   # no contract tool: nothing to follow
    (_row(output_schema=_WIDER_OUT), _contract()),    # identical: no write (every deploy)
    (_row(output_schema=_WIDER_OUT), _contract(output_schema={})),  # empty never blanks
])
def test_rows_kept_as_they_are(row, contract):
    assert reseeded(row, contract) is None


def test_a_write_is_never_relabeled_a_read_nor_its_level_lowered():
    row = _row(effects="write", delegation_level="L3", idempotency="run_step",
               annotations=None)
    out = reseeded(row, _contract())  # contract says read L0
    assert (out["effects"], out["delegation_level"], out["idempotency"]) == (
        "write", "L3", "run_step")
    assert out["_reseed"]["fields"] == ["output_schema"]


def test_a_contract_write_raises_a_seeded_read_unless_an_admin_decided():
    raised = reseeded(_row(), _contract(effects="write", delegation_level="L2"))
    # the level the seed itself would store for the contract's write (``_from_contract``)
    assert (raised["effects"], raised["delegation_level"], raised["idempotency"]) == (
        "write", "L2", "run_step")
    assert reseeded(_row(delegation_level="L4"), _contract(effects="write",
                                                           delegation_level="L2")
                    )["delegation_level"] == "L4"  # a level never drops
    kept = reseeded(_row(override_effects="read", override_delegation_level="L1",
                         delegation_level="L1"),
                    _contract(effects="write", delegation_level="L4"))
    assert (kept["effects"], kept["delegation_level"]) == ("read", "L1")
    assert kept["_reseed"]["fields"] == ["output_schema"]


# ── the CI failure, offline: tool_index over a fake tenant catalog ───────────


def _old_order_schema() -> dict:
    """``getOrderByOrderCode`` as the v1.2.0 install seeded it: no ``omsPayments``."""
    schema = copy.deepcopy(contract_tools(SERVER)[TOOL]["output_schema"])
    schema["properties"].pop("omsPayments")
    if "omsPayments" in (schema.get("required") or []):
        schema["required"].remove("omsPayments")
    return schema


def _pack() -> dict:
    return json.loads((PACKS / f"{PACK_ID}.json").read_text(encoding="utf-8"))


def _catalog(row_source: str):
    contract = contract_tools(SERVER)[TOOL]
    row = _row(description=contract["description"], input_schema=contract["input_schema"],
               output_schema=_old_order_schema(), effects="read",
               delegation_level=contract["delegation_level"], idempotency="none",
               annotations=contract.get("annotations"), row_source=row_source, listed=True)
    return lambda server, tool: dict(row) if (server, tool) == (SERVER, TOOL) else None


def test_w2_seeded_row_older_than_its_contract_resolves_to_the_current_contract():
    pack = _pack()
    tools = tool_index(pack, _catalog("seed"))
    decl = tools[(SERVER, TOOL)]
    assert decl["_source"] == SOURCE_RESEED
    assert "omsPayments" in decl["output_schema"]["properties"]
    assert not {"row_source", "listed", "schema_hash"} & set(decl)  # bookkeeping stays out
    pack_checks.check_result_refs(compiled_definition(pack, INC08), tools)  # no raise


def test_w2_gateway_row_older_than_its_contract_still_fails_loud():
    pack = _pack()
    tools = tool_index(pack, _catalog("gateway"))
    assert tools[(SERVER, TOOL)]["_source"] == SOURCE_CATALOG
    with pytest.raises(ValueError, match="omsPayments"):
        pack_checks.check_result_refs(compiled_definition(pack, INC08), tools)


# ── PG: the install path (pending where no DB is reachable) ──────────────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL",
                       "http://ext-gw.agentos-external.svc.cluster.local/mcp")
    return pg_store


def _age_the_row(conn, source: str) -> None:
    """The fptshop row as CI had it: seeded at v1.2.0, then listed by the aegis refresh."""
    with conn.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET output_schema = %s::jsonb, source = %s, "
                    "last_seen_at = NOW(), description = 'live text', schema_hash = 'old' "
                    "WHERE tenant_id = %s AND server_key = %s AND tool_name = %s",
                    (json.dumps(_old_order_schema()), source, TENANT, SERVER, TOOL))
        assert cur.rowcount == 1
    conn.commit()


def _tool_row(conn) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM mcp_server_tools WHERE tenant_id = %s AND server_key = %s "
                    "AND tool_name = %s", (TENANT, SERVER, TOOL))
        return dict(cur.fetchone())


def _reseed_audits(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT payload_json FROM audit_events WHERE event_type = %s "
                    "AND tenant_id = %s", (RESEED_EVENT, TENANT))
        rows = [r["payload_json"] for r in cur.fetchall()]
    return [json.loads(p) if isinstance(p, str) else p for p in rows]


@pytest.mark.usefixtures("self_hosted_llm")
def test_pg_install_reseeds_the_seeded_row_audits_it_and_installs(db, pg_conn):
    from services.runtime.workforce_seed.loader import seed_worker_pack

    install_libraries(LIBRARIES)
    seed_worker_pack(db, W1_PACK)  # the tables W2 binds
    seed_worker_pack(db, PACK_ID)
    _age_the_row(pg_conn, "seed")
    seed_worker_pack(db, PACK_ID)  # CI: PackValidationError ... does not declare omsPayments
    row = _tool_row(pg_conn)
    assert "omsPayments" in row["output_schema"]["properties"]
    assert row["description"] == "live text"  # listed: the live server owns it
    assert row["source"] == "seed" and row["enabled"] is True
    assert row["schema_hash"] == seed_schema_hash(row["input_schema"], row["output_schema"])
    audits = _reseed_audits(pg_conn)
    assert len(audits) == 1 and audits[0]["server_key"] == SERVER
    assert audits[0]["tool"] == TOOL and audits[0]["fields"] == ["output_schema"]
    assert audits[0]["old_hash"] == "old" and audits[0]["new_hash"] == row["schema_hash"]
    seed_worker_pack(db, PACK_ID)  # identical now: no write, no second audit
    assert len(_reseed_audits(pg_conn)) == 1


@pytest.mark.usefixtures("self_hosted_llm")
def test_pg_install_over_a_gateway_row_still_fails_loud(db, pg_conn):
    from services.runtime.workforce_seed.loader import PackValidationError, seed_worker_pack

    install_libraries(LIBRARIES)
    seed_worker_pack(db, W1_PACK)  # the tables W2 binds
    seed_worker_pack(db, PACK_ID)
    _age_the_row(pg_conn, "gateway")
    with pytest.raises(PackValidationError, match="omsPayments"):
        seed_worker_pack(db, PACK_ID)
    assert "omsPayments" not in _tool_row(pg_conn)["output_schema"]["properties"]
    assert _reseed_audits(pg_conn) == []
