"""Mock ⇄ registry contract: what the mock SERVES must equal what the DB ALLOWS.

Three representations of the same tool contract exist, by necessity:

1. ``tools/mcp_mock/fixtures/{inside,ssc}.json`` — what the mock publishes from
   ``list_tools`` and validates calls against;
2. ``services/runtime/workforce_seed/packs/hr-leave-request.json`` — what the
   installer writes into the registry (self-contained, so the API image needs
   nothing from ``tools/``);
3. ``mcp_server_tools`` rows — what the hub enforces at call time.

They are separate files for a real reason (the pack must ship in the services
image; the mock must not), and THIS test is what keeps them one contract. If it is
deleted, a schema can drift between the mock and the registry and every golden run
still passes while the platform and the upstream system disagree.

Deliberately imports only the PURE half of the mock (``tools.mcp_mock``), never
``tools.mcp_mock.server``: the ``mcp`` SDK is incompatible with the services
dependency closure and is absent from this virtualenv (see
``tools/mcp_mock/requirements.txt``). The pure half is the same source the server
wraps, so this is testing the real thing, not a copy.
"""
from __future__ import annotations

import pytest

from services.runtime.tools.mcp_schema_ddl import apply_to
from services.runtime.workforce_seed import load_pack, seed_worker_pack

TENANT = "fptshop"
PACK_ID = "hr-leave-request"

#: fixture server key → the pack server key it must match.
SERVERS = ("inside", "ssc")


@pytest.fixture
def mock_pkg():
    """The pure mock package, or skip with a clear reason if it is unreachable.

    A skip here would hide a drift, so it is ONLY tolerated for an import failure
    that means "this checkout cannot see tools/" — never for a contract mismatch.
    """
    try:
        import tools.mcp_mock as pkg
    except ImportError as exc:  # pragma: no cover - repo layout problem, not drift
        pytest.fail(f"tools.mcp_mock must be importable without the mcp SDK: {exc}")
    return pkg


def _pack_tools() -> dict[tuple[str, str], dict]:
    pack = load_pack(PACK_ID)
    out: dict[tuple[str, str], dict] = {}
    for server in pack["mcp_servers"]:
        for tool in server["tools"]:
            out[(server["server_key"], tool["name"])] = tool
    return out


# ── the pure half must not need the SDK ──────────────────────────────────────


def test_the_pure_mock_half_imports_without_the_mcp_sdk(mock_pkg):
    """If this ever needs ``mcp``, the contract becomes untestable in CI — the SDK
    cannot be installed alongside the services' starlette pin."""
    import importlib.util

    assert importlib.util.find_spec("mcp") is None, (
        "the mcp SDK must stay OUT of the services virtualenv (it forces "
        "starlette>=0.49, which fastapi 0.115.2 rejects)")
    assert set(mock_pkg.server_keys()) >= set(SERVERS)


# ── fixture ⇄ pack ───────────────────────────────────────────────────────────


def test_every_mock_tool_is_declared_in_the_pack(mock_pkg):
    declared = _pack_tools()
    for server_key in SERVERS:
        for descriptor in mock_pkg.tool_descriptors(server_key):
            assert (server_key, descriptor["name"]) in declared, (
                f"mock serves {server_key}.{descriptor['name']} but the pack does "
                "not install it — a step could never call it")


@pytest.mark.parametrize("server_key", SERVERS)
def test_schemas_are_byte_identical_between_mock_and_pack(mock_pkg, server_key):
    """The deep-equal that keeps the two files one contract."""
    declared = _pack_tools()
    for descriptor in mock_pkg.tool_descriptors(server_key):
        pack_tool = declared[(server_key, descriptor["name"])]
        assert descriptor["input_schema"] == pack_tool["input_schema"], (
            f"input_schema drifted for {server_key}.{descriptor['name']}")
        assert descriptor["output_schema"] == pack_tool["output_schema"], (
            f"output_schema drifted for {server_key}.{descriptor['name']}")


@pytest.mark.parametrize("server_key", SERVERS)
def test_governance_metadata_matches(mock_pkg, server_key):
    """``effects`` / ``delegation_level`` / ``idempotency`` decide the gate, so a
    mismatch would mean the mock and the registry disagree about how dangerous the
    same tool is."""
    declared = _pack_tools()
    for row in mock_pkg.seed_rows(server_key):
        pack_tool = declared[(server_key, row["name"])]
        for field in ("effects", "delegation_level", "idempotency"):
            assert row[field] == pack_tool[field], (
                f"{field} drifted for {server_key}.{row['name']}")


# ── fixture ⇄ the installed DB snapshot ──────────────────────────────────────


def test_mock_descriptors_deep_equal_the_installed_registry_rows(mock_pkg, pg_store):
    """End of the chain: after a real install, the rows the hub enforces equal the
    descriptors the mock publishes."""
    with pg_store._conn() as conn:
        apply_to(conn)
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    seed_worker_pack(pg_store, PACK_ID, tenant_id=TENANT)

    with pg_store._conn() as conn:
        rows = pg_store._fetchall(
            conn,
            "SELECT server_key, tool_name, description, input_schema, "
            " output_schema, effects, delegation_level, idempotency "
            "FROM mcp_server_tools WHERE tenant_id = ?", (TENANT,))
    installed = {(r["server_key"], r["tool_name"]): r for r in rows}

    for server_key in SERVERS:
        for row in mock_pkg.seed_rows(server_key):
            key = (server_key, row["name"])
            assert key in installed, f"{key} is served by the mock but not installed"
            db_row = installed[key]
            assert db_row["input_schema"] == row["input_schema"]
            assert db_row["output_schema"] == row["output_schema"]
            assert db_row["description"] == row["description"]
            assert db_row["effects"] == row["effects"]
            assert db_row["delegation_level"] == row["delegation_level"]
            assert db_row["idempotency"] == row["idempotency"]


def test_base_urls_point_at_the_in_cluster_mock_services():
    """The registry's ``base_url`` IS the egress allow-list, so it must name the
    ClusterIP Services the manifest creates — not a public host."""
    for server in load_pack(PACK_ID)["mcp_servers"]:
        url = server["base_url"]
        assert url.startswith("http://mcp-mock-"), url
        assert ".agentos.svc.cluster.local:8000" in url, url


# ── the mock's own behaviour the golden script depends on ────────────────────


def test_mock_validates_arguments_against_its_published_schema(mock_pkg):
    import jsonschema

    mock_pkg.validate_arguments("inside", "leave_balance",
                                {"employee_id": "finance.lead"})
    with pytest.raises(jsonschema.ValidationError):
        mock_pkg.validate_arguments("inside", "leave_balance", {"employee_id": 1})


def test_negative_fixture_mode_exists_and_returns_zero_balance(mock_pkg):
    """Golden step b11 flips this mode to exercise the insufficient-balance branch;
    if the mode vanished the negative test would silently assert nothing."""
    normal = mock_pkg.resolve_output(
        "inside", "leave_balance", {"employee_id": "finance.lead"})
    assert normal["balance_days"] > 0
    negative = mock_pkg.resolve_output(
        "inside", "leave_balance", {"employee_id": "finance.lead"},
        mode="__negative__")
    assert negative["balance_days"] == 0


def test_setting_an_unknown_fixture_mode_fails_loudly(mock_pkg):
    """A typo must not leave the happy-path answer in place — that would make a
    negative-branch assertion pass while testing nothing."""
    state = mock_pkg.MockState()
    with pytest.raises(mock_pkg.MockFixtureError):
        state.set_mode("inside.leave_balance", "__typo__")


def test_mock_state_counts_calls_and_replays_an_idempotency_key(mock_pkg):
    """The property golden step b14 asserts: same key ⇒ same answer, counter +0."""
    state = mock_pkg.MockState()
    output = {"ticket_id": "SSC-123"}
    assert state.replay("K1") is None
    state.record_call("ssc", "ticket_create")
    state.remember("K1", output)
    assert state.stats()["calls"] == {"ssc.ticket_create": 1}
    assert state.replay("K1") == output
    # A replay must NOT bump the counter — the caller short-circuits before
    # record_call, which is why the counter stays at one here.
    assert state.stats()["calls"] == {"ssc.ticket_create": 1}


def test_fixture_server_key_cannot_escape_the_fixture_directory(mock_pkg):
    """``server_key`` arrives from an HTTP path segment."""
    with pytest.raises(mock_pkg.MockFixtureError):
        mock_pkg.load_fixture("../../../etc/passwd")
