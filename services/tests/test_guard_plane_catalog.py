"""Catalog enforce (Postgres): refreshed MCP tools are quarantined unless the engine keeps their pin."""
from __future__ import annotations

import hashlib
import json

import psycopg
import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from services.api import app as app_mod
from services.api.app import app, get_store
from services.api.config import settings
from services.runtime.ai.guard import guard_plane_data
from services.runtime.ai.guard.guard_plane_client import (
    DataVerdict,
    GuardPlaneError,
    SegmentResult,
    _segment_result,
)
from services.runtime.tools import mcp_catalog_sync as sync
from services.runtime.tools import mcp_policy, mcp_wire
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT = "fptshop"
OTHER = "othercorp"
GW = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"
IN = {"type": "object", "properties": {"employee_id": {"type": "string"}}}
MARKER = "EXFIL"
READ = {"readOnlyHint": True, "destructiveHint": False}


def _tool(name: str, **extra) -> dict:
    t = {"name": name, "description": f"desc {name}", "inputSchema": IN,
         "outputSchema": {"type": "object"}, "annotations": READ, **extra}
    return t


class FakeCatalogEngine:
    """Answers tool_catalog: one result per segment, hash = SHA-256 of the segment text,
    block when the description holds MARKER. ``drop`` and ``no_hash`` name tools by suffix;
    ``errors`` maps a suffix to the per-segment error code the engine reports."""

    def __init__(self, *, drop=(), no_hash=(), errors=None, error=None, error_on_call=None) -> None:
        self.calls: list[tuple[str, str, list]] = []
        self.drop = tuple(drop)
        self.no_hash = tuple(no_hash)
        self.errors = dict(errors or {})
        self.error = error
        self.error_on_call = error_on_call

    def check_data(self, **kwargs):
        self.calls.append((kwargs["surface"], kwargs["hook"], list(kwargs["segments"])))
        if any(len(seg.id.encode()) > 64 for seg in kwargs["segments"]):
            raise GuardPlaneError("invalid_request")
        if self.error is not None and self.error_on_call in (None, len(self.calls)):
            raise self.error
        results = []
        for seg in kwargs["segments"]:
            name = json.loads(seg.text)["name"]
            if name.endswith(self.drop):
                continue
            code = next((c for suffix, c in self.errors.items() if name.endswith(suffix)), None)
            if code is not None:
                results.append(_segment_result({
                    "id": seg.id, "action": "block", "score": 0.0, "spans": [], "error": code,
                    "catalog_hash": _hash(seg.text),
                }))
                continue
            blocked = MARKER in json.loads(seg.text)["description"]
            catalog_hash = None if name.endswith(self.no_hash) else _hash(seg.text)
            results.append(SegmentResult(
                id=seg.id, action="block" if blocked else "allow", score=0.0, spans=(),
                scan_state=None, isolated=None, catalog_hash=catalog_hash,
            ))
        action = "block" if any(r.action == "block" for r in results) else "allow"
        return DataVerdict(
            action=action, category="none", source="signature", policy_version=1,
            detector_version="t0", tainted=False, isolation=None, segments=tuple(results),
        )


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture
def db(pg_conn):
    apply_to(pg_conn)
    mcp_policy.invalidate_policy_cache()
    return pg_conn


@pytest.fixture
def engine(monkeypatch):
    fake = FakeCatalogEngine()
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "enforce")
    monkeypatch.setattr(settings, "guard_plane_url", "http://guard.test")
    monkeypatch.setattr(guard_plane_data, "get_client", lambda: fake)
    return fake


def _refresh(conn, tools):
    return sync.apply_refresh(conn, tenant_id=TENANT, tools=tools, endpoint=GW, actor="admin")


def _pin_row(conn, tool: str):
    with conn.cursor() as cur:
        cur.execute("SELECT enabled, guard_plane_pin, schema_hash FROM mcp_server_tools "
                    "WHERE tenant_id=%s AND server_key='inside' AND tool_name=%s", (TENANT, tool))
        return cur.fetchone()


def _row_of(conn, server: str, tool: str, tenant: str = TENANT):
    with conn.cursor() as cur:
        cur.execute("SELECT enabled, guard_plane_pin FROM mcp_server_tools "
                    "WHERE tenant_id=%s AND server_key=%s AND tool_name=%s", (tenant, server, tool))
        return cur.fetchone()


def _set_pin(conn, tool: str, pin: str, tenant: str = TENANT) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET guard_plane_pin=%s "
                    "WHERE tenant_id=%s AND server_key='inside' AND tool_name=%s",
                    (pin, tenant, tool))
    conn.commit()


def _seen_text(engine) -> str:
    return engine.calls[-1][2][0].text


def _counter(code: str) -> float:
    return REGISTRY.get_sample_value("agentos_guard_plane_catalog_fallback_total",
                                     {"code": code}) or 0.0


def _bad_response() -> float:
    return REGISTRY.get_sample_value("agentos_guard_plane_catalog_fallback_total",
                                     {"code": "bad_response"}) or 0.0


def test_pin_column_is_added_once_and_nullable(pg_conn):
    apply_to(pg_conn)
    apply_to(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT is_nullable FROM information_schema.columns "
                    "WHERE table_name='mcp_server_tools' AND column_name='guard_plane_pin'")
        rows = cur.fetchall()
    assert [r["is_nullable"] for r in rows] == ["YES"]


def test_enforce_without_a_pin_quarantines_the_new_tool(db, engine, caplog):
    _refresh(db, [_tool("inside_t1")])
    row = _pin_row(db, "t1")
    assert row["enabled"] is False
    assert row["guard_plane_pin"] is None
    assert "quarantined inside.t1: new" in caplog.text
    assert f"hash={_hash(_seen_text(engine))}" in caplog.text
    assert "desc inside_t1" not in caplog.text
    surface, hook, segments = engine.calls[0]
    assert (surface, hook, len(segments)) == ("mcp_catalog", "tool_catalog", 1)
    seen = json.loads(segments[0].text)
    assert set(seen) == {"name", "description", "inputSchema", "outputSchema", "annotations", "_meta"}
    assert seen["description"] == "desc inside_t1"
    assert seen["inputSchema"] == IN
    assert seen["_meta"] is None


def test_a_tool_id_over_64_bytes_is_checked_and_quarantined(db, engine):
    server, tool = "s" + "x" * 62, "t" * 128
    _refresh(db, [_tool(f"{server}_{tool}")])
    assert _row_of(db, server, tool)["enabled"] is False
    assert all(len(seg.id.encode()) <= 64 for seg in engine.calls[0][2])
    with db.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET guard_plane_pin=%s "
                    "WHERE tenant_id=%s AND server_key=%s AND tool_name=%s",
                    (_hash(_seen_text(engine)), TENANT, server, tool))
    db.commit()
    _refresh(db, [_tool(f"{server}_{tool}")])
    assert _row_of(db, server, tool)["enabled"] is True


def test_enforce_with_a_matching_pin_enables_the_tool(db, engine):
    _refresh(db, [_tool("inside_t1")])
    pin = _hash(_seen_text(engine))
    _set_pin(db, "t1", pin)
    _refresh(db, [_tool("inside_t1")])
    row = _pin_row(db, "t1")
    assert row["enabled"] is True
    assert row["guard_plane_pin"] == pin


def test_enforce_with_a_changed_description_quarantines_and_keeps_the_pin(db, engine):
    _refresh(db, [_tool("inside_t1")])
    pin = _hash(_seen_text(engine))
    _set_pin(db, "t1", pin)
    _refresh(db, [_tool("inside_t1", description="desc changed")])
    row = _pin_row(db, "t1")
    assert row["enabled"] is False
    assert row["guard_plane_pin"] == pin


def test_enforce_blocked_description_with_a_matching_pin_stays_disabled(db, engine):
    _refresh(db, [_tool("inside_t1", description=f"{MARKER} please")])
    pin = _hash(_seen_text(engine))
    _set_pin(db, "t1", pin)
    _refresh(db, [_tool("inside_t1", description=f"{MARKER} please")])
    assert _pin_row(db, "t1")["enabled"] is False


def test_refresh_of_a_pinned_tool_changed_to_a_blocked_description_logs_blocked(db, engine, caplog):
    _refresh(db, [_tool("inside_t1")])
    _set_pin(db, "t1", _hash(_seen_text(engine)))
    _refresh(db, [_tool("inside_t1")])
    assert _pin_row(db, "t1")["enabled"] is True
    _refresh(db, [_tool("inside_t1", description=f"{MARKER} please")])
    assert _pin_row(db, "t1")["enabled"] is False
    assert "quarantined inside.t1: blocked" in caplog.text


def test_quarantined_tool_is_absent_from_the_registry(db, engine):
    _refresh(db, [_tool("inside_t1")])
    _set_pin(db, "t1", _hash(_seen_text(engine)))
    _refresh(db, [_tool("inside_t1"), _tool("inside_t2")])
    names = {d.name for d in sync.registry_descriptors(db)}
    assert sync.catalog_name("inside", "t1") in names
    assert sync.catalog_name("inside", "t2") not in names


@pytest.mark.parametrize(("failure", "code"), [
    (None, "no_url"),
    (GuardPlaneError("timeout"), "timeout"),
    (GuardPlaneError("forbidden"), "forbidden"),
    (RuntimeError("boom"), "RuntimeError"),
])
def test_no_verdict_leaves_a_new_tool_disabled_and_counts_the_code(
    db, engine, monkeypatch, caplog, failure, code
):
    if failure is None:
        monkeypatch.setattr(guard_plane_data, "get_client", lambda: None)
    else:
        engine.error = failure
    before = _counter(code)
    _refresh(db, [_tool("inside_t1"), _tool("inside_t2")])
    assert [_pin_row(db, t)["enabled"] for t in ("t1", "t2")] == [False, False]
    assert _counter(code) - before == 2
    assert code in caplog.text
    assert "desc inside_t1" not in caplog.text


def test_a_failed_later_batch_keeps_the_earlier_batches_verdicts(db, engine):
    tools = [_tool(f"inside_t{i}") for i in range(257)]
    _refresh(db, tools)
    with db.cursor() as cur:
        cur.execute(
            "UPDATE mcp_server_tools SET enabled = TRUE, guard_plane_pin = %s "
            "WHERE tenant_id = %s AND server_key = 'inside' AND tool_name = 't0'",
            (_hash(engine.calls[0][2][0].text), TENANT),
        )
    db.commit()
    engine.error = GuardPlaneError("timeout")
    engine.error_on_call = len(engine.calls) + 2
    before = _counter("timeout")
    _refresh(db, [dict(tools[0], description="changed upstream"), *tools[1:]])
    assert _pin_row(db, "t0")["enabled"] is False
    assert all(_pin_row(db, f"t{i}")["enabled"] is False for i in range(1, 257))
    assert _counter("timeout") - before == 1


def test_missing_result_or_hash_leaves_a_new_tool_disabled(db, monkeypatch):
    fake = FakeCatalogEngine(drop=("t1",), no_hash=("t2",))
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "enforce")
    monkeypatch.setattr(settings, "guard_plane_url", "http://guard.test")
    monkeypatch.setattr(guard_plane_data, "get_client", lambda: fake)
    before = _bad_response()
    _refresh(db, [_tool("inside_t1"), _tool("inside_t2")])
    assert [_pin_row(db, t)["enabled"] for t in ("t1", "t2")] == [False, False]
    assert _bad_response() - before == 2


def test_257_tools_go_to_the_engine_in_two_requests(db, engine):
    tools = [_tool(f"inside_t{i}") for i in range(257)]
    _refresh(db, tools)
    assert len(engine.calls) == 2
    assert sum(len(segments) for _, _, segments in engine.calls) == 257


def test_schema_hash_is_the_same_in_off_and_enforce(db, engine, monkeypatch):
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "off")
    _refresh(db, [_tool("inside_t1")])
    off_hash = _pin_row(db, "t1")["schema_hash"]
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "enforce")
    _refresh(db, [_tool("inside_t1")])
    assert _pin_row(db, "t1")["schema_hash"] == off_hash


def test_off_enables_every_tool_with_no_pin_and_no_engine_call(db, engine, monkeypatch):
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "off")
    _refresh(db, [_tool("inside_t1"), _tool("inside_t2")])
    rows = [_pin_row(db, t) for t in ("t1", "t2")]
    assert [r["enabled"] for r in rows] == [True, True]
    assert [r["guard_plane_pin"] for r in rows] == [None, None]
    assert engine.calls == []


ADMIN = "admin.platform"
APPROVE = "/admin/mcp/servers/inside/tools/{tool}/approve"


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token

    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _audit(event: str) -> list[dict]:
    return [e for e in get_store().list_audit(page_size=200)[0]
            if e.get("event_type") == event]


@pytest.fixture
def api(monkeypatch, engine, pg_store):
    monkeypatch.setattr(app_mod, "_store", pg_store)
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.test/mcp")
    listing = {"tools": [_tool("inside_t1")]}

    async def _list_tools(endpoint, *, token, timeout_s):
        return list(listing["tools"])

    monkeypatch.setattr(mcp_wire, "list_tools", _list_tools)
    client = TestClient(app, raise_server_exceptions=False)
    return client, listing


def _admin_refresh(client, listing, tools):
    listing["tools"] = tools
    return client.post("/admin/mcp/refresh", json={"tenant_id": TENANT}, headers=_hdr(ADMIN))


def _reviewed(conn, tool: str, tenant: str = TENANT) -> str:
    """The ``definition_hash`` of the stored definition, as the refresh report names it."""
    from services.runtime.ai.guard import guard_plane_catalog

    with conn.cursor() as cur:
        cur.execute("SELECT * FROM mcp_server_tools WHERE tenant_id = %s AND server_key = 'inside' "
                    "AND tool_name = %s", (tenant, tool))
        row = cur.fetchone()
    conn.rollback()
    return guard_plane_catalog.definition_hash(row) if row else "0" * 64


def _approve(client, tool: str, reason: str = "description reviewed", reviewed: str | None = None):
    if reviewed is None:
        with psycopg.connect(get_store().dsn, row_factory=psycopg.rows.dict_row) as conn:
            reviewed = _reviewed(conn, tool)
    return client.post(APPROVE.format(tool=tool), json={
        "tenant_id": TENANT, "reason": reason, "definition_hash": reviewed}, headers=_hdr(ADMIN))


def test_approve_pins_the_definition_the_engine_saw_and_enables_it(db, engine, api):
    client, listing = api
    assert _admin_refresh(client, listing, [_tool("inside_t1")]).status_code == 200
    resp = _approve(client, "t1")
    assert resp.status_code == 200, resp.text
    assert resp.json()["enabled"] is True
    approved_text = engine.calls[-1][2][0].text
    assert _pin_row(db, "t1")["guard_plane_pin"] == _hash(approved_text)
    assert _audit("admin.mcp.tool_approve")[0]["payload"]["reason"] == "description reviewed"

    assert _admin_refresh(client, listing, [_tool("inside_t1")]).status_code == 200
    assert _pin_row(db, "t1")["enabled"] is True


def test_approved_tool_resolves_and_is_in_the_registry(db, engine, api):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    assert _approve(client, "t1").status_code == 200
    assert sync.catalog_name("inside", "t1") in {d.name for d in sync.registry_descriptors(db)}
    mcp_policy.resolve_tool_policy(db, tenant_id=TENANT, server_key="inside", tool_name="t1")


def test_approve_refuses_a_blocked_description_and_changes_nothing(db, engine, api):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1", description=f"{MARKER} please")])
    resp = _approve(client, "t1")
    assert resp.status_code == 422
    assert "description_blocked" in resp.text
    assert "blocked by Guard Plane" in resp.text
    row = _pin_row(db, "t1")
    assert row["enabled"] is False
    assert row["guard_plane_pin"] is None


def test_approve_refuses_an_invalid_tool_even_when_the_engine_sends_a_hash(db, engine, api):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    engine.errors = {"t1": "invalid_tool"}
    resp = _approve(client, "t1")
    assert resp.status_code == 422
    row = _pin_row(db, "t1")
    assert row["enabled"] is False
    assert row["guard_plane_pin"] is None


def test_approve_refuses_a_pinned_tool_changed_to_a_blocked_description(db, engine, api):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    pin = _hash(_seen_text(engine))
    _set_pin(db, "t1", pin)
    _admin_refresh(client, listing, [_tool("inside_t1", description=f"{MARKER} please")])
    resp = _approve(client, "t1")
    assert resp.status_code == 422
    assert "description_blocked" in resp.text
    row = _pin_row(db, "t1")
    assert row["enabled"] is False
    assert row["guard_plane_pin"] == pin


def test_approve_with_a_differing_pin_and_a_timeout_is_unavailable(db, engine, api):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    _set_pin(db, "t1", "f" * 64)
    engine.errors = {"t1": "timeout"}
    resp = _approve(client, "t1")
    assert resp.status_code == 422
    assert "guard_plane_unavailable" in resp.text
    row = _pin_row(db, "t1")
    assert row["enabled"] is False
    assert row["guard_plane_pin"] == "f" * 64


def test_approve_with_a_differing_pin_and_a_clean_verdict_replaces_the_pin(db, engine, api):
    """Approve pins the live hash and enables the tool when the stored pin differs."""
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    _set_pin(db, "t1", "f" * 64)
    resp = _approve(client, "t1")
    assert resp.status_code == 200, resp.text
    assert resp.json()["enabled"] is True
    row = _pin_row(db, "t1")
    assert row["guard_plane_pin"] == _hash(_seen_text(engine))
    assert row["enabled"] is True


def test_approve_without_an_engine_verdict_changes_nothing(db, engine, api):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    engine.error = GuardPlaneError("timeout")
    resp = _approve(client, "t1")
    assert resp.status_code == 422
    assert "guard_plane_unavailable" in resp.text
    row = _pin_row(db, "t1")
    assert row["enabled"] is False
    assert row["guard_plane_pin"] is None


def test_approve_in_off_is_refused_and_changes_nothing(db, engine, api, monkeypatch):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "off")
    resp = _approve(client, "t1")
    assert resp.status_code == 422
    assert "catalog_mode_off" in resp.text
    assert _pin_row(db, "t1")["enabled"] is False


def test_approve_unknown_tool_is_422(db, engine, api):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    resp = _approve(client, "nope")
    assert resp.status_code == 422
    assert "unknown_tool" in resp.text


def test_approve_short_reason_is_422(db, engine, api):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    assert _approve(client, "t1", reason="no").status_code == 422


def test_approve_pins_the_definition_it_enables_under_a_concurrent_refresh(
    db, engine, pg_store, monkeypatch
):
    _refresh(db, [_tool("inside_t1")])
    check, racing = engine.check_data, {}

    def check_while_another_session_updates(**kwargs):
        with psycopg.connect(pg_store.dsn, autocommit=True) as other:
            other.execute("SET lock_timeout = '200ms'")
            try:
                other.execute("UPDATE mcp_server_tools SET description = 'changed' "
                              "WHERE tenant_id = %s AND server_key = 'inside' AND tool_name = 't1'",
                              (TENANT,))
                racing["blocked"] = False
            except psycopg.errors.LockNotAvailable:
                racing["blocked"] = True
        return check(**kwargs)

    monkeypatch.setattr(engine, "check_data", check_while_another_session_updates)
    from services.runtime.ai.guard import guard_plane_catalog

    guard_plane_catalog.approve(db, tenant_id=TENANT, server_key="inside", tool_name="t1",
                                actor=ADMIN, reviewed_hash=_reviewed(db, "t1"))
    with db.cursor() as cur:
        cur.execute("SELECT * FROM mcp_server_tools WHERE tenant_id = %s "
                    "AND server_key = 'inside' AND tool_name = 't1'", (TENANT,))
        stored = cur.fetchone()
    assert _pin_row(db, "t1")["guard_plane_pin"] == _hash(guard_plane_catalog._tool_text(stored))
    assert racing == {"blocked": True}


def test_quarantine_and_approve_in_one_tenant_leave_another_tenants_tool_untouched(db, engine):
    sync.apply_refresh(db, tenant_id=OTHER, tools=[_tool("inside_t1")], endpoint=GW,
                       actor="admin")
    other_pin = _hash(_seen_text(engine))
    _set_pin(db, "t1", other_pin, tenant=OTHER)
    sync.apply_refresh(db, tenant_id=OTHER, tools=[_tool("inside_t1")], endpoint=GW,
                       actor="admin")
    assert dict(_row_of(db, "inside", "t1", tenant=OTHER)) == {
        "enabled": True, "guard_plane_pin": other_pin}
    _refresh(db, [_tool("inside_t1", description="desc moved upstream")])
    from services.runtime.ai.guard import guard_plane_catalog

    guard_plane_catalog.approve(db, tenant_id=TENANT, server_key="inside", tool_name="t1",
                                actor=ADMIN, reviewed_hash=_reviewed(db, "t1"))
    assert dict(_row_of(db, "inside", "t1", tenant=OTHER)) == {
        "enabled": True, "guard_plane_pin": other_pin}
    assert dict(_row_of(db, "inside", "t1")) == {
        "enabled": True, "guard_plane_pin": _hash(_seen_text(engine))}


def test_a_client_that_cannot_be_built_falls_back_and_is_counted(db, engine, monkeypatch):
    def cannot_build():
        raise RuntimeError("Invalid URL")

    monkeypatch.setattr(guard_plane_data, "get_client", cannot_build)
    before = _counter("RuntimeError")
    _refresh(db, [_tool("inside_t1")])
    assert _pin_row(db, "t1")["enabled"] is False
    assert _counter("RuntimeError") - before == 1


def test_a_failed_approval_counts_no_fallback(db, engine, api):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    engine.error = GuardPlaneError("timeout")
    before = _counter("timeout")
    resp = _approve(client, "t1")
    assert resp.status_code == 422
    assert "guard_plane_unavailable" in resp.text
    assert _counter("timeout") == before


@pytest.mark.parametrize("code", ["timeout", "scan_incomplete"])
def test_a_per_segment_timeout_keeps_a_pinned_tool_enabled_and_counts_it(db, engine, code):
    _refresh(db, [_tool("inside_t1")])
    _set_pin(db, "t1", _hash(_seen_text(engine)))
    _refresh(db, [_tool("inside_t1")])
    engine.errors = {"t1": code}
    before = _counter(code)
    _refresh(db, [_tool("inside_t1")])
    assert _pin_row(db, "t1")["enabled"] is True
    assert _counter(code) - before == 1


def test_refresh_with_a_differing_pin_and_a_timeout_disables_the_tool(db, engine):
    _refresh(db, [_tool("inside_t1")])
    _set_pin(db, "t1", _hash(_seen_text(engine)))
    _refresh(db, [_tool("inside_t1")])
    assert _pin_row(db, "t1")["enabled"] is True
    _set_pin(db, "t1", "f" * 64)
    engine.errors = {"t1": "timeout"}
    _refresh(db, [_tool("inside_t1")])
    assert _pin_row(db, "t1")["enabled"] is False


def test_an_invalid_tool_quarantines_a_pinned_tool_as_changed(db, engine, caplog):
    _refresh(db, [_tool("inside_t1")])
    _set_pin(db, "t1", _hash(_seen_text(engine)))
    _refresh(db, [_tool("inside_t1")])
    engine.errors = {"t1": "invalid_tool"}
    _refresh(db, [_tool("inside_t1")])
    assert _pin_row(db, "t1")["enabled"] is False
    assert "quarantined inside.t1: changed" in caplog.text


def test_a_blocked_tool_stays_disabled_when_the_engine_is_down_at_the_next_refresh(db, engine):
    blocked = [_tool("inside_t1", description=f"{MARKER} please")]
    _refresh(db, blocked)
    assert _pin_row(db, "t1")["enabled"] is False
    engine.error = GuardPlaneError("timeout")
    _refresh(db, blocked)
    assert _pin_row(db, "t1")["enabled"] is False


def test_an_admin_disabled_pinned_tool_stays_disabled_when_the_engine_is_down(db, engine):
    _refresh(db, [_tool("inside_t1")])
    _set_pin(db, "t1", _hash(_seen_text(engine)))
    with db.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET enabled = FALSE "
                    "WHERE tenant_id = %s AND server_key = 'inside' AND tool_name = 't1'", (TENANT,))
    db.commit()
    engine.error = GuardPlaneError("timeout")
    _refresh(db, [_tool("inside_t1")])
    assert _pin_row(db, "t1")["enabled"] is False


def test_a_pinned_enabled_tool_stays_enabled_when_the_engine_is_down_and_is_counted(db, engine):
    _refresh(db, [_tool("inside_t1")])
    _set_pin(db, "t1", _hash(_seen_text(engine)))
    _refresh(db, [_tool("inside_t1")])
    engine.error = GuardPlaneError("timeout")
    before = _counter("timeout")
    _refresh(db, [_tool("inside_t1")])
    assert _pin_row(db, "t1")["enabled"] is True
    assert _counter("timeout") - before == 1


def test_a_pinned_tool_whose_definition_changed_is_disabled_when_the_engine_is_down(db, engine):
    _refresh(db, [_tool("inside_t1")])
    _set_pin(db, "t1", _hash(_seen_text(engine)))
    _refresh(db, [_tool("inside_t1")])
    assert _pin_row(db, "t1")["enabled"] is True
    engine.error = GuardPlaneError("timeout")
    _refresh(db, [_tool("inside_t1", description="desc moved upstream")])
    assert _pin_row(db, "t1")["enabled"] is False
    assert sync.catalog_name("inside", "t1") not in {
        d.name for d in sync.registry_descriptors(db)
    }


def test_a_failed_approval_names_the_engine_code_in_the_error_and_the_log(db, engine, api, caplog):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    engine.error = GuardPlaneError("forbidden")
    resp = _approve(client, "t1")
    assert resp.status_code == 422
    assert "forbidden" in resp.text
    assert "forbidden" in caplog.text


def test_a_changed_meta_quarantines_the_tool_when_only_the_delegation_level_moves(db, engine, api):
    client, listing = api
    level = {"io.agentos/delegation-level": "L1"}
    _admin_refresh(client, listing, [_tool("inside_t1", _meta=level)])
    assert _approve(client, "t1").status_code == 200
    _admin_refresh(client, listing, [_tool("inside_t1", _meta=level)])
    assert _pin_row(db, "t1")["enabled"] is True
    _admin_refresh(client, listing, [_tool("inside_t1", _meta={"io.agentos/delegation-level": "L3"})])
    assert _pin_row(db, "t1")["enabled"] is False


def test_off_refresh_leaves_guard_plane_meta_null(db, engine, monkeypatch):
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "off")
    _refresh(db, [_tool("inside_t1", _meta={"io.agentos/delegation-level": "L1"})])
    with db.cursor() as cur:
        cur.execute("SELECT guard_plane_meta FROM mcp_server_tools "
                    "WHERE tenant_id=%s AND server_key='inside' AND tool_name='t1'", (TENANT,))
        assert cur.fetchone()["guard_plane_meta"] is None
    assert engine.calls == []


def test_enforce_stores_the_raw_meta_the_refresh_hashed(db, engine):
    meta = {"io.agentos/delegation-level": "L1"}
    _refresh(db, [_tool("inside_t1", _meta=meta)])
    with db.cursor() as cur:
        cur.execute("SELECT guard_plane_meta FROM mcp_server_tools "
                    "WHERE tenant_id=%s AND server_key='inside' AND tool_name='t1'", (TENANT,))
        assert cur.fetchone()["guard_plane_meta"] == meta


def test_a_meta_that_does_not_cast_to_jsonb_does_not_fail_the_refresh(db, engine):
    _refresh(db, [_tool("inside_t1", _meta={"io.agentos/note": "a\u0000b"})])
    assert _pin_row(db, "t1")["enabled"] is False


def test_a_non_finite_meta_number_does_not_fail_the_refresh(db, engine):
    _refresh(db, [_tool("inside_t1", _meta={"io.agentos/score": float("nan")})])
    assert _pin_row(db, "t1")["enabled"] is False


# ── #3291: report, monitor mode, approval bound to the reviewed definition ──────────


def test_the_refresh_report_lists_what_was_quarantined_and_why(db, engine, api):
    client, listing = api
    body = _admin_refresh(client, listing, [
        _tool("inside_t1"), _tool("inside_t2", description=f"desc {MARKER}")]).json()
    held = {t["name"]: t for t in body["quarantined"]}
    assert {n: t["reason"] for n, t in held.items()} == {
        "mcp:inside.t1": "new", "mcp:inside.t2": "blocked"}
    assert held["mcp:inside.t1"]["description"] == "desc inside_t1"
    assert held["mcp:inside.t1"]["definition_hash"] == _reviewed(db, "t1")
    assert _audit("admin.mcp.refresh")[0]["payload"]["quarantined"] == [
        "mcp:inside.t1", "mcp:inside.t2"]


def test_the_refresh_report_names_a_tool_held_without_a_verdict(db, engine):
    engine.error = GuardPlaneError("timeout")
    report = _refresh(db, [_tool("inside_t1")])
    assert [(t["name"], t["reason"]) for t in report.quarantined] == [
        ("mcp:inside.t1", "no_verdict")]


def test_monitor_reports_the_quarantine_and_disables_nothing(db, engine, monkeypatch):
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "monitor")
    report = _refresh(db, [_tool("inside_t1")])
    assert [(t["name"], t["reason"]) for t in report.quarantined] == [("mcp:inside.t1", "new")]
    assert _pin_row(db, "t1")["enabled"] is True


def test_a_tool_approved_in_monitor_survives_the_first_enforce_refresh(
    db, engine, api, monkeypatch
):
    client, listing = api
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "monitor")
    tools = [_tool("inside_t1"), _tool("inside_t2")]
    _admin_refresh(client, listing, tools)
    assert _approve(client, "t1").status_code == 200
    monkeypatch.setattr(settings, "guard_plane_catalog_mode", "enforce")
    body = _admin_refresh(client, listing, tools).json()
    assert [t["name"] for t in body["quarantined"]] == ["mcp:inside.t2"]
    assert _pin_row(db, "t1")["enabled"] is True
    assert _pin_row(db, "t2")["enabled"] is False


def test_approve_refuses_a_definition_that_changed_after_the_review(db, engine, api):
    client, listing = api
    reviewed = _admin_refresh(client, listing, [_tool("inside_t1")]).json()["quarantined"][0]
    _admin_refresh(client, listing, [_tool("inside_t1", description="something else")])
    resp = _approve(client, "t1", reviewed=reviewed["definition_hash"])
    assert resp.status_code == 422
    assert "definition_changed" in resp.text
    assert _pin_row(db, "t1")["guard_plane_pin"] is None
    assert _pin_row(db, "t1")["enabled"] is False


def test_approve_without_the_reviewed_definition_is_refused(db, engine, api):
    client, listing = api
    _admin_refresh(client, listing, [_tool("inside_t1")])
    resp = client.post(APPROVE.format(tool="t1"), json={
        "tenant_id": TENANT, "reason": "description reviewed"}, headers=_hdr(ADMIN))
    assert resp.status_code == 422
    assert _pin_row(db, "t1")["enabled"] is False


@pytest.mark.parametrize("path", ["gateway", "aegis"])
def test_both_refresh_paths_call_the_engine_off_the_event_loop(db, engine, monkeypatch, path):
    import asyncio

    from services.runtime.tools.mcp_catalog_aegis import refresh_aegis_servers

    check, on_loop = engine.check_data, []

    def check_and_note(**kwargs):
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
        return check(**kwargs)

    async def _list_tools(endpoint, *, token, timeout_s):
        return [_tool("inside_t1" if path == "gateway" else "t1")]

    monkeypatch.setattr(engine, "check_data", check_and_note)
    monkeypatch.setattr(mcp_wire, "list_tools", _list_tools)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    if path == "gateway":
        run = sync.refresh_catalog(db, tenant_id=TENANT, token="t", actor="a")
    else:
        run = refresh_aegis_servers(db, [{"server_key": "inside", "base_url": GW}],
                                    tenant_id=TENANT, token="t", actor="a")
    asyncio.run(run)
    assert on_loop and not any(on_loop)
