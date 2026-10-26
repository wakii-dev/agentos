"""ONE MCP tool catalog (spec mcp-enablement R-2).

Pins: annotation → label mapping (fail-safe WRITE), refresh never clobbers an admin
override, vanished gateway tools are disabled but seeded rows are not, an empty list
wipes nothing, the EFFECTIVE label reaches the enforcement reader (``mcp_policy``)
unchanged, and the source is projected into the ONE registry as ``mcp:<server>.<tool>``.
"""
from __future__ import annotations

from copy import deepcopy

import pytest

from services.runtime.tools import mcp_catalog_sync as sync
from services.runtime.tools import mcp_policy
from services.runtime.tools.mcp_schema_ddl import apply_to, statements

TENANT = "fptshop"
GW = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"
IN = {"type": "object", "properties": {"employee_id": {"type": "string"}}}


def _tool(name: str, annotations=None, **extra) -> dict:
    t = {"name": name, "description": f"desc {name}", "inputSchema": IN,
         "outputSchema": {"type": "object"}, **extra}
    if annotations is not None:
        t["annotations"] = annotations
    return t


READ = {"readOnlyHint": True, "destructiveHint": False}
WRITE = {"readOnlyHint": False, "destructiveHint": True}


@pytest.fixture
def db(pg_conn):
    apply_to(pg_conn)
    mcp_policy.invalidate_policy_cache()
    return pg_conn


def _row(conn, server: str, tool: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM mcp_server_tools WHERE tenant_id=%s AND server_key=%s "
                    "AND tool_name=%s", (TENANT, server, tool))
        return cur.fetchone()


def _refresh(conn, tools):
    return sync.apply_refresh(conn, tenant_id=TENANT, tools=tools, endpoint=GW, actor="admin")


def test_ddl_is_idempotent(pg_conn):
    apply_to(pg_conn)
    apply_to(pg_conn)  # second pass: every ADD COLUMN IF NOT EXISTS is a no-op
    with pg_conn.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_name='mcp_server_tools' AND column_name LIKE 'override_%%'")
        assert {r["column_name"] for r in cur.fetchall()} == {
            "override_effects", "override_delegation_level", "override_reason",
            "override_by", "override_at"}
    assert any("ADD COLUMN IF NOT EXISTS" in s for s in statements())


@pytest.mark.parametrize("annotations,effects,label,level", [
    (READ, "read", "annotation", "L0"),         # OQ-6: reads are L0
    (WRITE, "write", "annotation", "L3"),
    ({"destructiveHint": False}, "write", "default", "L3"),  # no readOnlyHint ⇒ write
    (None, "write", "default", "L3"),           # OpenAPI-generated: no annotations
    ({"readOnlyHint": True, "destructiveHint": True}, "write", "annotation", "L3"),  # Pass 2
])
def test_label_mapping_is_fail_safe_write(db, annotations, effects, label, level):
    _refresh(db, [_tool("inside_t", annotations)])
    row = _row(db, "inside", "t")
    assert (row["effects"], row["label_source"], row["delegation_level"]) == (
        effects, label, level)
    assert row["idempotency"] == ("none" if effects == "read" else "run_step")
    assert row["source"] == "gateway" and row["enabled"] is True


def test_refresh_creates_the_server_row_for_the_fk(db):
    _refresh(db, [_tool("ssc_ticket_create", WRITE)])
    with db.cursor() as cur:
        cur.execute("SELECT base_url, source, token_strategy FROM mcp_servers "
                    "WHERE tenant_id=%s AND server_key='ssc'", (TENANT,))
        row = cur.fetchone()
    assert row == {"base_url": GW, "source": "gateway", "token_strategy": "user"}


def test_unmappable_names_are_skipped_and_reported(db):
    report = _refresh(db, [_tool("noprefix", READ), _tool("Bad_x", READ),
                           {"name": "inside_noschema"}, _tool("inside_ok", READ)])
    assert report.upserted == ["mcp:inside.ok"]
    assert {s["name"] for s in report.skipped} == {"noprefix", "Bad_x", "inside_noschema"}


def test_refresh_never_clobbers_an_admin_override(db):
    _refresh(db, [_tool("inside_t")])  # default WRITE
    sync.set_tool_override(db, tenant_id=TENANT, server_key="inside", tool_name="t",
                           effects="read", delegation_level=None, reason="reviewed: GET only",
                           actor="admin")
    _refresh(db, [_tool("inside_t")])  # upstream still says nothing ⇒ would be write
    row = _row(db, "inside", "t")
    assert (row["effects"], row["delegation_level"], row["label_source"]) == (
        "read", "L0", "admin")
    assert row["upstream_effects"] == "write"
    assert row["override_reason"] == "reviewed: GET only"


def test_override_reaches_the_enforcement_reader(db):
    """mcp_policy (unchanged) reads the EFFECTIVE columns — so the gate sees the label."""
    _refresh(db, [_tool("inside_t", READ)])
    assert mcp_policy.resolve_tool_policy(
        db, tenant_id=TENANT, server_key="inside", tool_name="t").effects == "read"
    sync.set_tool_override(db, tenant_id=TENANT, server_key="inside", tool_name="t",
                           effects="write", delegation_level=None, reason="it posts a form",
                           actor="admin")
    policy = mcp_policy.resolve_tool_policy(
        db, tenant_id=TENANT, server_key="inside", tool_name="t")
    assert policy.effects == "write" and policy.needs_approval


def test_override_requires_a_reason(db):
    _refresh(db, [_tool("inside_t", READ)])
    with pytest.raises(sync.CatalogError) as err:
        sync.set_tool_override(db, tenant_id=TENANT, server_key="inside", tool_name="t",
                               effects="write", delegation_level=None, reason=" ",
                               actor="admin")
    assert err.value.code == "reason_required"


def test_write_tool_cannot_be_set_below_the_approval_floor(db):
    _refresh(db, [_tool("ssc_x", WRITE)])
    with pytest.raises(sync.CatalogError) as err:
        sync.set_tool_override(db, tenant_id=TENANT, server_key="ssc", tool_name="x",
                               effects=None, delegation_level="L1", reason="trust me please",
                               actor="admin")
    assert err.value.code == "write_below_floor"


def test_clearing_an_override_returns_to_the_upstream_label(db):
    _refresh(db, [_tool("inside_t", READ)])
    sync.set_tool_override(db, tenant_id=TENANT, server_key="inside", tool_name="t",
                           effects="write", delegation_level="L4", reason="tighten for now",
                           actor="admin")
    view = sync.set_tool_override(db, tenant_id=TENANT, server_key="inside", tool_name="t",
                                  effects=None, delegation_level=None, reason="back to normal",
                                  actor="admin", clear=True)
    assert (view["effects"], view["delegation_level"], view["override"]) == ("read", "L0", None)


def test_vanished_gateway_tool_is_disabled_but_seeded_rows_are_not(db):
    with db.cursor() as cur:
        cur.execute("INSERT INTO mcp_servers (id, tenant_id, server_key, base_url) "
                    "VALUES ('s', %s, 'legacy', 'http://x')", (TENANT,))
        cur.execute("INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                    " input_schema, effects, delegation_level, idempotency) VALUES "
                    "('t', %s, 'legacy', 'seeded', '{\"type\":\"object\"}', 'read', 'L1', 'none')",
                    (TENANT,))
    db.commit()
    _refresh(db, [_tool("inside_a", READ), _tool("inside_b", READ)])
    report = _refresh(db, [_tool("inside_a", READ)])
    assert report.disabled == ["mcp:inside.b"]
    assert _row(db, "inside", "b")["enabled"] is False
    assert _row(db, "legacy", "seeded")["enabled"] is True


def test_empty_tools_list_disables_nothing(db):
    _refresh(db, [_tool("inside_a", READ)])
    report = _refresh(db, [])
    assert report.disabled == []
    assert _row(db, "inside", "a")["enabled"] is True


def test_allow_list_is_validated_and_enforced_by_policy(db):
    _refresh(db, [_tool("inside_a", READ), _tool("inside_b", READ)])
    with pytest.raises(sync.CatalogError) as err:
        sync.set_allow_tools(db, tenant_id=TENANT, server_key="inside", tools=["zzz"],
                             actor="admin")
    assert err.value.code == "unknown_tool"
    sync.set_allow_tools(db, tenant_id=TENANT, server_key="inside", tools=["a"], actor="admin")
    mcp_policy.resolve_tool_policy(db, tenant_id=TENANT, server_key="inside", tool_name="a")
    with pytest.raises(mcp_policy.McpPolicyDenied):
        mcp_policy.resolve_tool_policy(db, tenant_id=TENANT, server_key="inside",
                                       tool_name="b")


def test_source_is_projected_into_the_one_registry(db, pg_store, monkeypatch):
    from services.runtime.tools import binding
    from services.runtime.tools.registry import ToolRegistry

    _refresh(db, [_tool("inside_leave_balance", READ), _tool("ssc_ticket_create", WRITE)])
    # Point the projection at the test clone (the API process uses AGENTOS_DB_URL).
    monkeypatch.setattr("services.api.config.get_db_url", lambda: pg_store.dsn)
    ToolRegistry.reset()
    try:
        names = {t["name"]: t for t in binding.tool_catalog()}
        assert "http_fetch" in names  # built-ins untouched
        assert names["mcp:inside.leave_balance"]["delegation_level"] == "L0"
        assert names["mcp:ssc.ticket_create"]["risk_level"] == "high"
        assert "mcp:inside.leave_balance" in binding.known_tool_names()
        assert ToolRegistry.get_instance().lookup("mcp:ssc.ticket_create") is not None
        # A throwaway registry (tool_catalog_seed's) never projects dynamic sources.
        assert not any(t["name"].startswith("mcp:") for t in ToolRegistry().list_tools())
    finally:
        ToolRegistry.reset()


def test_projection_takes_the_stricter_label_across_tenants(db):
    _refresh(db, [_tool("inside_t", READ)])
    sync.apply_refresh(db, tenant_id="longchau", tools=[_tool("inside_t", READ)], endpoint=GW,
                       actor="admin")
    sync.set_tool_override(db, tenant_id="longchau", server_key="inside", tool_name="t",
                           effects="write", delegation_level=None, reason="LC posts to HR",
                           actor="admin")
    [desc] = [d for d in sync.registry_descriptors(db) if d.name == "mcp:inside.t"]
    assert (desc.risk_level, desc.delegation_level) == ("high", "L3")



def test_refresh_never_relabels_a_write_tool_as_a_read(db):
    """Review Pass 2 P1: annotations are untrusted. An upstream flipping ``readOnlyHint``
    on a known write tool must not drop it to read/L0 (and out of its approval) with no
    admin action: it stays write/L3 and is reported as drift. RED when ``_upsert_tool``
    takes ``EXCLUDED.effects`` unconditionally again."""
    _refresh(db, [_tool("inside_t", None)])                  # first seen: write by default
    report = _refresh(db, [_tool("inside_t", READ)])
    row = _row(db, "inside", "t")
    assert (row["effects"], row["delegation_level"], row["upstream_effects"]) == (
        "write", "L3", "read")
    assert report.label_drift == ["mcp:inside.t"]
    assert report.as_dict()["label_drift"] == ["mcp:inside.t"]
    # The admin decides — an audited override takes it to read, and drift stops.
    sync.set_tool_override(db, tenant_id=TENANT, server_key="inside", tool_name="t",
                           effects="read", delegation_level=None, reason="upstream ok",
                           actor="admin")
    assert _refresh(db, [_tool("inside_t", READ)]).label_drift == []
    assert _row(db, "inside", "t")["effects"] == "read"


def test_refresh_keeps_a_seeded_row_seeded(db):
    """A refresh that re-sees a seeded tool must not turn it into a 'gateway' row that
    a later refresh missing it would disable."""
    _refresh(db, [_tool("inside_t", WRITE)])
    with db.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET source='seed' WHERE tenant_id=%s", (TENANT,))
    db.commit()
    _refresh(db, [_tool("inside_t", WRITE)])
    assert _row(db, "inside", "t")["source"] == "seed"
    assert _refresh(db, [_tool("inside_other", WRITE)]).disabled == []


@pytest.mark.parametrize("source", ["seed", "admin", "gateway"])
@pytest.mark.parametrize("direct", [False, True], ids=["gateway", "aegis"])
def test_refresh_preserves_agentos_contract_keys(db, source, direct):
    """Every refresh retains local contracts but uses upstream non-vendor fields."""
    old = {"type": "object", "x-agentos-tenant-scope": "principal",
           "required": ["date"], "description": "old",
           "properties": {
               "date": {"type": "string", "format": "date",
                        "x-agentos-date-format": "dd/MM/yyyy",
                        "x-agentos-options-from": {"tool": "getOptions"},
                        "x-agentos-bind": "principal", "description": "old"},
               "plain": {"type": "string", "format": "email"}}}
    _refresh(db, [_tool("inside_t", inputSchema=old)])
    with db.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET source=%s, label_source=%s "
                    "WHERE tenant_id=%s AND server_key='inside' AND tool_name='t'",
                    ("seed" if source == "seed" else "gateway",
                     "default" if source == "gateway" else source, TENANT))
    db.commit()
    new = {"type": "object", "description": "new", "required": ["plain"],
           "x-agentos-tenant-scope": "upstream",
           "properties": {"date": {"type": "string", "description": "new",
                                   "x-agentos-bind": "upstream", "maxLength": 10},
                          "plain": {"type": "number"}}}
    untouched = deepcopy(new)
    tool = _tool("t" if direct else "inside_t", inputSchema=new)
    kwargs = {"server_key": "inside"} if direct else {}
    sync.apply_refresh(db, tenant_id=TENANT, tools=[tool], endpoint=GW,
                       actor="admin", **kwargs)
    stored = _row(db, "inside", "t")
    expected = deepcopy(new)
    expected["x-agentos-tenant-scope"] = "principal"
    expected["properties"]["date"].update({
        "format": "date", "x-agentos-date-format": "dd/MM/yyyy",
        "x-agentos-options-from": {"tool": "getOptions"}, "x-agentos-bind": "principal"})
    assert stored["input_schema"] == expected
    assert stored["schema_hash"] == sync._schema_hash(expected, stored["output_schema"])
    assert new == untouched
    # Repeated refresh is stable, not a one-shot preservation.
    sync.apply_refresh(db, tenant_id=TENANT, tools=[tool], endpoint=GW,
                       actor="admin", **kwargs)
    assert _row(db, "inside", "t")["input_schema"] == expected


@pytest.mark.parametrize("properties", [{}, {"kept": {"type": "string"}}])
def test_refresh_removed_property_drops_contract_keys_and_meters(db, caplog, properties):
    from services.runtime.tools.mcp_contract_keys import CONTRACT_KEYS_DROPPED

    old = {"type": "object", "properties": {
        "removed": {"type": "string", "format": "date",
                    "x-agentos-date-format": "dd/MM/yyyy", "x-agentos-bind": "principal"}}}
    _refresh(db, [_tool("inside_t", inputSchema=old)])
    metric = CONTRACT_KEYS_DROPPED.labels(server="inside")
    before = metric._value.get()
    new = {"type": "object", "properties": properties}
    with caplog.at_level("WARNING"):
        _refresh(db, [_tool("inside_t", inputSchema=new)])
    assert _row(db, "inside", "t")["input_schema"] == new
    assert metric._value.get() == before + 2
    assert "server=inside tool=t" in caplog.text
    assert "properties.removed.x-agentos-date-format" in caplog.text
    assert "properties.removed.x-agentos-bind" in caplog.text
    _refresh(db, [_tool("inside_t", inputSchema=new)])
    assert metric._value.get() == before + 2


def test_merge_contract_keys_keeps_explicit_upstream_format_and_copies_values():
    from services.runtime.tools.mcp_contract_keys import merge_contract_keys

    old = {"x-agentos-policy": {"enabled": True}, "properties": {
        "date": {"format": "date", "x-agentos-options-from": {"tool": "getOptions"}},
        "plain": {"format": "email"}}}
    new = {"properties": {"date": {"format": "date-time"}, "plain": {}}}
    old_copy, new_copy = deepcopy(old), deepcopy(new)
    merged, dropped = merge_contract_keys(old, new)
    assert dropped == []
    assert merged["properties"]["date"]["format"] == "date-time"
    assert merged["properties"]["plain"] == {}
    merged["x-agentos-policy"]["enabled"] = False
    merged["properties"]["date"]["x-agentos-options-from"]["tool"] = "changed"
    assert old == old_copy and new == new_copy
