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

The direction is **pack ⊆ mock** (spec mcp-enablement T-8, a deliberate change): every
tool the PACK installs must be served by the mock with byte-identical schemas and
governance. The reverse ("every mock tool is in the pack") stopped being the contract
once the tenant catalog (``mcp_server_tools``) was written by the gateway refresh FROM
the mock itself (S1-B, R-2): a tool the mock serves reaches the catalog without any
pack, so ``inside.new_hires`` / ``inside.onboarding_update`` (the onboarding lane) must
NOT be forced into the unrelated leave pack. What a pack declares is still checked
field by field — that is the half that can drift.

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

#: fixture server key → the pack server key it must match (every server the pack
#: installs is served by a mock of the same key).
SERVERS = tuple(sorted(s["server_key"] for s in load_pack(PACK_ID)["mcp_servers"]))


def _published(mock_pkg, server_key: str, field: str) -> bool:
    """Whether the mock publishes ``field`` for ``server_key``. An aegis-shaped fixture
    (``wire.output_schema: false``) publishes no ``outputSchema``: the pack owns it."""
    return field != "output_schema" or bool(mock_pkg.wire_config(server_key)["output_schema"])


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


def _mock_rows(mock_pkg) -> dict[tuple[str, str], dict]:
    """Every tool the mock serves (descriptor + governance), keyed (server, tool)."""
    return {(server_key, row["name"]): row
            for server_key in SERVERS for row in mock_pkg.seed_rows(server_key)}


def test_every_pack_tool_is_served_by_the_mock(mock_pkg):
    """pack ⊆ mock — a tool the pack installs but the mock does not serve would make
    every golden step that calls it fail upstream (see the module docstring for why
    the reverse direction is no longer required)."""
    served = _mock_rows(mock_pkg)
    declared = _pack_tools()
    assert declared, "the pack declares no MCP tool — the contract would be vacuous"
    for key in declared:
        assert key in served, (
            f"the pack installs {key[0]}.{key[1]} but the mock does not serve it")


@pytest.mark.parametrize("server_key", SERVERS)
def test_schemas_are_byte_identical_between_mock_and_pack(mock_pkg, server_key):
    """The deep-equal that keeps the two files one contract (every PACK tool)."""
    served = _mock_rows(mock_pkg)
    for (pack_server, name), pack_tool in _pack_tools().items():
        if pack_server != server_key:
            continue
        descriptor = served[(server_key, name)]
        assert descriptor["input_schema"] == pack_tool["input_schema"], (
            f"input_schema drifted for {server_key}.{name}")
        if _published(mock_pkg, server_key, "output_schema"):
            assert descriptor["output_schema"] == pack_tool["output_schema"], (
                f"output_schema drifted for {server_key}.{name}")


@pytest.mark.parametrize("server_key", SERVERS)
def test_governance_metadata_matches(mock_pkg, server_key):
    """``effects`` / ``delegation_level`` / ``idempotency`` decide the gate, so a
    mismatch would mean the mock and the registry disagree about how dangerous the
    same tool is (every PACK tool)."""
    served = _mock_rows(mock_pkg)
    for (pack_server, name), pack_tool in _pack_tools().items():
        if pack_server != server_key:
            continue
        row = served[(server_key, name)]
        for field in ("effects", "delegation_level", "idempotency"):
            assert row[field] == pack_tool[field], (
                f"{field} drifted for {server_key}.{name}")


# ── fixture ⇄ the installed DB snapshot ──────────────────────────────────────


def test_installed_registry_rows_deep_equal_the_mock_descriptors(mock_pkg, pg_store):
    """End of the chain: after a real pack install, every row the hub enforces equals
    the descriptor the mock publishes for it (pack ⊆ mock, as above)."""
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
    served = _mock_rows(mock_pkg)

    assert set(_pack_tools()) <= set(installed), "the pack install wrote fewer tools"
    for key, db_row in installed.items():
        assert key in served, f"{key} is installed but the mock does not serve it"
        row = served[key]
        for field in ("input_schema", "output_schema", "description", "effects",
                      "delegation_level", "idempotency"):
            if _published(mock_pkg, key[0], field):
                assert db_row[field] == row[field], f"{field} drifted for {key}"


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





# ── the onboarding tools (spec mcp-enablement T-8, lane mcp_onboarding) ─────

#: (server, tool) → (effects, delegation_level, idempotency) the lane relies on.
ONBOARDING_TOOLS = {("inside", "new_hires"): ("read", "L1", "none"),
                    ("inside", "onboarding_update"): ("write", "L3", "run_step")}


@pytest.mark.parametrize("key", sorted(ONBOARDING_TOOLS))
def test_onboarding_tools_validate_their_fixtures_against_their_own_schemas(mock_pkg, key):
    """Every canned answer of the two onboarding tools (default, named modes and
    per-argument overrides) must satisfy the tool's OWN ``output_schema`` — a fixture
    that does not would make the platform's output validation, not the flow, fail the
    lane. The lane's run inputs must satisfy the ``input_schema`` too."""
    import jsonschema

    server_key, tool_name = key
    entry = next(t for t in mock_pkg.load_fixture(server_key)["tools"]
                 if t["name"] == tool_name)
    assert (entry["effects"], entry["delegation_level"], entry["idempotency"]) \
        == ONBOARDING_TOOLS[key]
    jsonschema.Draft202012Validator.check_schema(entry["input_schema"])
    jsonschema.Draft202012Validator.check_schema(entry["output_schema"])
    outputs = [*entry["fixtures"].values(), *(entry.get("fixture_overrides") or {}).values()]
    assert outputs
    for output in outputs:
        jsonschema.validate(output, entry["output_schema"])
    lane_inputs = {"new_hires": {"from": "2026-10-01", "to": "2026-10-31"},
                   "onboarding_update": {"employee_id": "NV-E2E-0001",
                                         "status": "account_created"}}[tool_name]
    mock_pkg.validate_arguments(server_key, tool_name, lane_inputs)


# ── lc-inside-service (aegis) shape: no outputSchema, text results, JSON array return ────

def test_lc_inside_service_mock_serves_exactly_five_tools(mock_pkg):
    """Aegis lc-inside-service shape: 5 tools (3 spec + 2 mở OQ-6a)."""
    descriptors = mock_pkg.tool_descriptors("lc-inside-service")
    names = [d["name"] for d in descriptors]
    assert sorted(names) == ["createLeaveRequest", "getEmployeeWarehouses", "getLeaveRequests", "getLeaveTypes", "getSubstituteEmployees"]
    assert len(descriptors) == 5

def test_lc_inside_service_tools_have_empty_output_schema(mock_pkg):
    """Aegis contract: tools do NOT publish outputSchema (Higress publishes none)."""
    for descriptor in mock_pkg.tool_descriptors("lc-inside-service"):
        # output_schema must be ABSENT per aegis wire contract (not present at all)
        assert "output_schema" not in descriptor, (
            f"{descriptor['name']} should not have output_schema key (aegis contract)")

def test_lc_inside_service_get_leave_types_no_args(mock_pkg):
    """getLeaveTypes accepts no required arguments."""
    mock_pkg.validate_arguments("lc-inside-service", "getLeaveTypes", {})
    # Should NOT accept random arguments either
    import jsonschema
    with pytest.raises(jsonschema.ValidationError):
        mock_pkg.validate_arguments("lc-inside-service", "getLeaveTypes",
                                    {"employee_id": "NV-TEST-0001"})

def test_lc_inside_service_get_leave_requests_no_args(mock_pkg):
    """getLeaveRequests accepts no required arguments."""
    mock_pkg.validate_arguments("lc-inside-service", "getLeaveRequests", {})

def test_lc_inside_service_create_leave_request_requires_fields(mock_pkg):
    """createLeaveRequest requires leaveTypeCode, startDate, endDate, reasonOff."""
    import jsonschema

    valid = {
        "leaveTypeCode": "ODY",
        "startDate": "01/11/2026",
        "endDate": "03/11/2026",
        "reasonOff": "Nghỉ lễ"
    }
    mock_pkg.validate_arguments("lc-inside-service", "createLeaveRequest", valid)

    # With optional substituteEmployeeCode
    with_substitute = {**valid, "substituteEmployeeCode": "NV-TEST-0002"}
    mock_pkg.validate_arguments("lc-inside-service", "createLeaveRequest", with_substitute)

    # Missing required field
    for field in ["leaveTypeCode", "startDate", "endDate", "reasonOff"]:
        invalid = {k: v for k, v in valid.items() if k != field}
        with pytest.raises(jsonschema.ValidationError):
            mock_pkg.validate_arguments("lc-inside-service", "createLeaveRequest", invalid)

def test_lc_inside_service_create_leave_request_default_returns_json_array(mock_pkg):
    """createLeaveRequest returns a JSON array with {result, mess}, success case."""
    result = mock_pkg.resolve_output(
        "lc-inside-service", "createLeaveRequest",
        {
            "leaveTypeCode": "ODY",
            "startDate": "01/11/2026",
            "endDate": "03/11/2026",
            "reasonOff": "Nghỉ lễ"
        }
    )
    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["result"] is True
    assert "mess" in result[0]

def test_lc_inside_service_create_leave_request_rejected_fixture(mock_pkg):
    """createLeaveRequest __rejected__ mode returns result: false."""
    result = mock_pkg.resolve_output(
        "lc-inside-service", "createLeaveRequest",
        {"leaveTypeCode": "ODY", "startDate": "01/11/2026", "endDate": "03/11/2026", "reasonOff": "test"},
        mode="__rejected__"
    )
    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["result"] is False
    assert "mess" in result[0]

def test_lc_inside_service_fixture_modes_exist(mock_pkg):
    """Verify __invalid_date__ and __rejected__ modes exist for negative branches."""
    state = mock_pkg.MockState()
    state.set_mode("lc-inside-service.createLeaveRequest", "__invalid_date__")
    state.set_mode("lc-inside-service.createLeaveRequest", "__rejected__")
    # Should not raise
    assert state.mode_of("lc-inside-service.createLeaveRequest") == "__rejected__"

def test_existing_inside_ssc_servers_still_work(mock_pkg):
    """Regression: inside and ssc continue to work with the optional output_schema change."""
    inside_tools = mock_pkg.tool_descriptors("inside")
    ssc_tools = mock_pkg.tool_descriptors("ssc")

    # Both should have output_schema (required for these older servers)
    for tool in inside_tools + ssc_tools:
        assert "output_schema" in tool
        assert tool["output_schema"]  # non-empty



def test_onboarding_update_answers_per_employee(mock_pkg):
    """The lane's golden reads ``updated`` to prove WHICH employee was written: only
    the new hire the read step returned gets ``updated: true``."""
    hire = mock_pkg.resolve_output("inside", "new_hires", {"from": "2026-10-01",
                                                           "to": "2026-10-31"})["next"]
    hit = mock_pkg.resolve_output("inside", "onboarding_update",
                                  {"employee_id": hire["employee_id"], "status": "done"})
    miss = mock_pkg.resolve_output("inside", "onboarding_update",
                                   {"employee_id": "someone-else", "status": "done"})
    assert hit["updated"] is True and hit["employee_id"] == hire["employee_id"]
    assert miss["updated"] is False
