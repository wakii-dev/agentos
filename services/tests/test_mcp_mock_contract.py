"""Mock ⇄ registry contract: what the mock SERVES must equal what the DB ALLOWS.

Three representations of the same tool contract exist, by necessity:

1. ``tools/mcp_mock/fixtures/{inside,ssc}.json`` — what the mock publishes from
   ``list_tools`` and validates calls against;
2. ``services/runtime/workforce_seed/packs/hr-leave-request.json`` — what the
   installer writes into the registry (self-contained, so the API image needs
   nothing from ``tools/``);
3. ``mcp_server_tools`` rows — what the hub enforces at call time.

(The generic, every-fixture checks of the one mock framework — spec mcp-enabler R-3 —
are at the end of this file; catalog/bindings/kind wiring are in
``test_mcp_mock_catalog.py``.)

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

import json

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


# ── Inside leave (aegis) shape: no outputSchema, text results, JSON array return ────
#: aegis kong-routes f59d436 offers the lc-inside-service tools as two servers by capability.
AEGIS_LEAVE = {"lc-leave": ["getLeaveRequests", "getLeaveTypes"],
               "lc-leave-request": ["createLeaveRequest", "getEmployeeWarehouses",
                                    "getSubstituteEmployees"]}


def test_lc_inside_service_mock_serves_exactly_five_tools(mock_pkg):
    """The 5 aegis leave tools (3 spec + 2 mở OQ-6a), split read / write as aegis does."""
    for server, names in AEGIS_LEAVE.items():
        assert sorted(d["name"] for d in mock_pkg.tool_descriptors(server)) == names

def test_lc_inside_service_tools_have_empty_output_schema(mock_pkg):
    """Aegis contract: tools do NOT publish outputSchema (Higress publishes none)."""
    for descriptor in (d for s in AEGIS_LEAVE for d in mock_pkg.tool_descriptors(s)):
        # output_schema must be ABSENT per aegis wire contract (not present at all)
        assert "output_schema" not in descriptor, (
            f"{descriptor['name']} should not have output_schema key (aegis contract)")

def test_lc_inside_service_get_leave_types_no_args(mock_pkg):
    """getLeaveTypes accepts no required arguments."""
    mock_pkg.validate_arguments("lc-leave", "getLeaveTypes", {})
    # Should NOT accept random arguments either
    import jsonschema
    with pytest.raises(jsonschema.ValidationError):
        mock_pkg.validate_arguments("lc-leave", "getLeaveTypes",
                                    {"employee_id": "NV-TEST-0001"})

def test_lc_inside_service_get_leave_requests_no_args(mock_pkg):
    """getLeaveRequests accepts no required arguments."""
    mock_pkg.validate_arguments("lc-leave", "getLeaveRequests", {})

def test_lc_inside_service_create_leave_request_requires_fields(mock_pkg):
    """createLeaveRequest requires leaveTypeCode, startDate, endDate, reasonOff."""
    import jsonschema

    valid = {
        "leaveTypeCode": "ODY",
        "startDate": "01/11/2026",
        "endDate": "03/11/2026",
        "reasonOff": "Nghỉ lễ"
    }
    mock_pkg.validate_arguments("lc-leave-request", "createLeaveRequest", valid)

    # With optional substituteEmployeeCode
    with_substitute = {**valid, "substituteEmployeeCode": "NV-TEST-0002"}
    mock_pkg.validate_arguments("lc-leave-request", "createLeaveRequest", with_substitute)

    # Missing required field
    for field in ["leaveTypeCode", "startDate", "endDate", "reasonOff"]:
        invalid = {k: v for k, v in valid.items() if k != field}
        with pytest.raises(jsonschema.ValidationError):
            mock_pkg.validate_arguments("lc-leave-request", "createLeaveRequest", invalid)

def test_lc_inside_service_create_leave_request_default_returns_json_array(mock_pkg):
    """createLeaveRequest returns a JSON array with {result, mess}, success case."""
    result = mock_pkg.resolve_output(
        "lc-leave-request", "createLeaveRequest",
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
        "lc-leave-request", "createLeaveRequest",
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
    state.set_mode("lc-leave-request.createLeaveRequest", "__invalid_date__")
    state.set_mode("lc-leave-request.createLeaveRequest", "__rejected__")
    # Should not raise
    assert state.mode_of("lc-leave-request.createLeaveRequest") == "__rejected__"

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


# ── every fixture, generically (spec mcp-enabler R-3, T-1) ──────────────────
# One framework serves every fixtures/<server>.json, so every file is checked by the
# same rules — a new system gets these tests by adding its fixture, with no test edit.

ALL_SERVERS = __import__("tools.mcp_mock", fromlist=["server_keys"]).server_keys()


@pytest.mark.parametrize("server_key", ALL_SERVERS)
def test_every_fixture_meets_the_contract(mock_pkg, server_key):
    """Names, effects, levels, closed input, valid schemas, ``fixtures.default``, and every
    canned answer valid against its own ``output_schema`` (``contract.validate_fixture``)."""
    mock_pkg.validate_server(server_key)
    assert mock_pkg.wire_tools(server_key), f"{server_key} serves no tool"


#: Candidate strings for a ``pattern``-constrained argument (test-local argument synthesis).
_PATTERN_CANDIDATES = ("X-MOCK-1", "2026-10", "2026-10-01", "MOCK-1", "MOCK", "10001",
                       "customfield_10001", "https://mock.example/x", "text/plain", "nv.mau",
                       'type=user and user="10001"')


def _example(schema: dict):
    """Smallest argument value that satisfies ``schema`` (enough for every fixture today)."""
    import re

    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    kind = kind[0] if isinstance(kind, list) else kind
    if kind == "string":
        fmt = schema.get("format")
        if fmt in ("date", "date-time", "email", "uri"):
            return {"date": "2026-10-01", "date-time": "2026-10-01T00:00:00+07:00",
                    "email": "nv.mau@mock.example", "uri": "https://mock.example/x"}[fmt]
        pattern = schema.get("pattern")
        if not pattern:
            return "X-MOCK-1"
        for cand in _PATTERN_CANDIDATES:
            if re.search(pattern, cand):
                return cand
        pytest.fail(f"no test example matches pattern {pattern!r}")
    if kind in ("integer", "number"):
        return max(1, schema.get("minimum", 1))
    if kind == "boolean":
        return True
    if kind == "array":
        return [_example(schema["items"])]
    props = schema.get("properties") or {}
    want = set(schema.get("required") or [])
    for branch_key in ("anyOf", "oneOf"):  # first branch only (oneOf: exactly one)
        if schema.get(branch_key):
            want |= set(schema[branch_key][0].get("required") or [])
    if not want and props and schema.get("minProperties"):
        want = {next(iter(props))}
    return {k: _example(v) for k, v in props.items() if k in want}


@pytest.mark.parametrize("server_key", ALL_SERVERS)
def test_every_tool_answers_through_the_one_call_path(mock_pkg, server_key):
    """``run_call`` (the path BOTH transports use) answers each tool with valid arguments:
    the answer satisfies the tool's ``output_schema``; a write carries an ``audit_ref`` and
    one ledger entry, a read neither."""
    import jsonschema

    state = mock_pkg.MockState(server_key)
    tools = mock_pkg.load_fixture(server_key)["tools"]
    for tool in tools:
        args = _example(tool["input_schema"])
        if tool.get("serves_files"):  # AD-S5-2: a ref this server really answers with
            import re

            ref = re.search(r"minio://mock/tenants/\{tenant\}/[^\"]+",
                            json.dumps(mock_pkg.load_fixture(server_key))).group(0)
            args = {"ref": ref.replace("{tenant}", "fptshop")}
        out = mock_pkg.run_call(state, server_key, tool["name"], args, idempotency_key=None,
                                tenant="fptshop")
        # What the PLATFORM validates: the hub reads a bare JSON array (aegis/Higress)
        # as ``{"items": [...]}`` (``mcp_wire.tool_output``, mcp-aegis-inside R-5) and a
        # declared name → value map as entries (``contract_view``).
        jsonschema.validate(_hub_view(out.output, tool["output_schema"]),
                            tool["output_schema"])
        assert (out.audit_ref is not None) == (tool["effects"] == "write"), tool["name"]
    assert len(state.stats()["writes"]) == sum(t["effects"] == "write" for t in tools)


def test_a_write_returns_an_audit_ref_in_its_output_when_the_contract_declares_it(mock_pkg):
    state = mock_pkg.MockState("iam")
    args = {"username": "u", "role": "r", "scope": "s"}
    first = mock_pkg.run_call(state, "iam", "grant_permission", args, idempotency_key="K1")
    assert first.audit_ref and first.output["audit_ref"] == first.audit_ref
    assert first.replayed is False
    assert state.stats()["writes"] == [{"tool": "iam.grant_permission",
                                        "audit_ref": first.audit_ref, "idempotency_key": True,
                                        "run_id": "", "arguments": args,
                                        "reflected": True}]  # D-4: no run; R-21: default mode


def test_a_replayed_write_has_the_same_answer_and_no_second_side_effect(mock_pkg):
    """Idempotency-Key ⇒ the first answer and its audit_ref; counter + ledger unchanged."""
    state = mock_pkg.MockState("iam")
    args = {"username": "u", "role": "r", "scope": "s"}
    first = mock_pkg.run_call(state, "iam", "grant_permission", args, idempotency_key="K1")
    again = mock_pkg.run_call(state, "iam", "grant_permission", args, idempotency_key="K1")
    assert again.replayed is True
    assert again.output == first.output and again.audit_ref == first.audit_ref
    stats = state.stats()
    assert stats["calls"] == {"iam.grant_permission": 1}
    assert len(stats["writes"]) == 1 and stats["idempotency_keys"] == ["K1"]


def test_a_write_without_a_key_is_a_new_side_effect_each_time(mock_pkg):
    state = mock_pkg.MockState("uservices")
    args = {"summary": "s", "user": "u", "department": "d", "reason": "r"}
    a = mock_pkg.run_call(state, "uservices", "create_fim_ticket", args, idempotency_key=None)
    b = mock_pkg.run_call(state, "uservices", "create_fim_ticket", args, idempotency_key=None)
    assert a.audit_ref != b.audit_ref
    assert [w["idempotency_key"] for w in state.stats()["writes"]] == [False, False]


def test_an_idempotency_key_is_scoped_to_its_tool(mock_pkg):
    """A key reused for ANOTHER write must not replay the first tool's (differently shaped)
    answer — red when the idempotency map is keyed by the raw key alone."""
    state = mock_pkg.MockState("dsms")
    mock_pkg.run_call(state, "dsms", "create_warehouses",
                      {"shop_code": "S", "connector_code": "C", "sub_warehouses": ["A"]},
                      idempotency_key="K1")
    other = mock_pkg.run_call(state, "dsms", "upsert_shop",
                              {"shop_code": "S", "fields": {"name": "N"}}, idempotency_key="K1")
    assert other.replayed is False and "shop_id" in other.output


@pytest.mark.parametrize(("server_key", "tool", "args"), [
    ("rsa-ict", "check_return", {"order_code": "O", "lines": [{"sku": "S", "qty": 1}]}),
    ("rsa-pharmacy", "check_order_payment", {"order_code": "O"}),
])
def test_a_dry_run_never_mutates(mock_pkg, server_key, tool, args):
    """``check_*`` tools are reads: no ledger entry, no idempotency record, only the counter."""
    state = mock_pkg.MockState(server_key)
    out = mock_pkg.run_call(state, server_key, tool, args, idempotency_key="K1")
    assert out.audit_ref is None and out.replayed is False
    stats = state.stats()
    assert stats["writes"] == [] and stats["idempotency_keys"] == []
    assert stats["calls"] == {f"{server_key}.{tool}": 1}


def test_a_write_tool_named_as_a_dry_run_is_a_contract_break(mock_pkg):
    from tools.mcp_mock.contract import FixtureContractError, validate_fixture

    data = mock_pkg.load_fixture("rsa-ict")
    tool = next(t for t in data["tools"] if t["name"] == "check_return")
    tool["effects"] = "write"
    with pytest.raises(FixtureContractError, match="dry-run"):
        validate_fixture(data)


@pytest.mark.parametrize("mutate", [
    lambda t: t["input_schema"].pop("additionalProperties"),
    lambda t: t["fixtures"].pop("default"),
    lambda t: t.update(delegation_level="L9"),
    lambda t: t.update(description="ngắn"),
    lambda t: t["fixtures"].update(__broken__={"not_in_schema": 1}),
    lambda t: t.update(fixture_by_argument="no_such_input"),
    lambda t: t["annotations"].update(destructiveHint=True),
    lambda t: t.pop("annotations"),
    lambda t: t.update(verified_against="30/10/2026"),
    lambda t: t.update(verified_against="2026-13-45"),
])
def test_each_fixture_contract_break_is_caught(mock_pkg, mutate):
    from tools.mcp_mock.contract import FixtureContractError, validate_fixture

    data = mock_pkg.load_fixture("dsms")
    mutate(data["tools"][0])
    with pytest.raises(FixtureContractError):
        validate_fixture(data)


def test_an_off_contract_mode_must_be_declared(mock_pkg):
    """``inside.manager_of.__unknown__`` deliberately violates its schema; that is only
    legal because it is listed in ``off_contract_modes`` — never silently."""
    from tools.mcp_mock.contract import FixtureContractError, validate_fixture

    data = mock_pkg.load_fixture("inside")
    tool = next(t for t in data["tools"] if t["name"] == "manager_of")
    assert tool["off_contract_modes"] == ["__unknown__"]
    validate_fixture(data)
    tool.pop("off_contract_modes")
    with pytest.raises(FixtureContractError, match="__unknown__"):
        validate_fixture(data)


def test_a_state_refuses_another_servers_fixture_mode(mock_pkg):
    """``--server all`` keeps one state per server: ``/ssc/__fixture`` must not flip Inside."""
    with pytest.raises(mock_pkg.MockFixtureError):
        mock_pkg.MockState("ssc").set_mode("inside.leave_balance", "__negative__")


# ── aegis Jira/Confluence (spec mcp-aegis-jira-confluence R-2, R-7) ─────────────────────
# Five aegis-wired servers. Tool names + required inputs are pinned to the aegis Nacos
# definition (2026-10-26); the platform sets effects/level and the output_schema.

AEGIS_ATLASSIAN = {
    "jira": ("X-Jira-Token", {
        "jira_search": ["jql"], "jira_get_issue": ["issue_key"],
        "jira_list_issue_types": ["project_key"],
        "jira_list_create_fields": ["project_key", "issue_type_id"],
        "jira_get_transitions": ["issue_key"], "jira_get_edit_fields": ["issue_key"],
        "jira_get_user_access": ["username"],
        "jira_list_project_roles": ["project_key"],
        "jira_get_project_role": ["project_key", "role_id"],
        "jira_list_groups": [], "jira_list_projects": []}),  # R-6 list tools, live 2026-10-28
    "confluence": ("X-Confluence-Token", {
        "confluence_search": ["cql"], "confluence_get_page": ["page_id"],
        "confluence_get_user_groups": ["username"], "confluence_find_user": ["cql"],
        "confluence_list_groups": [], "confluence_list_spaces": []}),
    "jira-write": ("X-Jira-Token", {
        "jira_add_comment": ["issue_key", "comment_body"],
        "jira_create_issue": ["project_key", "issue_type", "summary"],
        "jira_update_issue": ["issue_key", "fields"],
        "jira_transition": ["issue_key", "transition_id"]}),
    "jira-files": ("X-Jira-Token", {"jira_get_attachment": ["attachment_id"]}),
    "jira-files-write": ("X-Jira-Token", {
        "jira_add_attachment": ["issue_key", "filename", "content_base64"]}),
    "jira-admin": ("X-Jira-Token", {
        "jira_add_user_to_project_role": ["project_key", "role_id", "username"],
        "jira_add_user_to_group": ["group", "username"]}),
    "confluence-admin": ("X-Confluence-Token", {
        "confluence_add_user_to_group": ["username", "group"]}),
}
AEGIS_WRITES = {"jira_add_comment", "jira_add_attachment", "jira_create_issue",
                "jira_update_issue", "jira_transition",
                "jira_add_user_to_project_role", "jira_add_user_to_group",
                "confluence_add_user_to_group"}
#: Synthetic: ``nv.mau01`` exists upstream, ``nv.moi01`` does not (spec R-5).
USER_OK, USER_NEW = "90001", "90099"  # synthetic numeric employee codes (probe 2026-10-27)


def _hub_view(answer, schema=None):
    """The answer as the hub sees it after the aegis text-JSON wire (``mcp_wire.tool_output``:
    a JSON array becomes ``{"items": [...]}``; ``contract_view``: a declared name → value map
    becomes entries) before ``output_schema`` validation."""
    from services.runtime.tools.mcp_wire import contract_view, tool_output

    text = json.dumps(answer, ensure_ascii=False)
    return contract_view(tool_output({"content": [{"type": "text", "text": text}]},
                                     qualified="t"), schema)


@pytest.mark.parametrize("server_key", sorted(AEGIS_ATLASSIAN))
def test_aegis_atlassian_fixture_is_the_platform_contract(mock_pkg, server_key):
    """Every tool aegis publishes, with Nacos input names/required, closed input, the
    platform labels, the aegis wire and the PAT header; loaded by the pack loader's
    contract source (``pack_tools``) exactly as a v2 pack installs it."""
    from services.runtime.workforce_seed.pack_tools import contract_tools, tool_index
    from services.runtime.workforce_seed.pack_v2 import SCHEMA_V2

    header, expected = AEGIS_ATLASSIAN[server_key]
    mock_pkg.validate_server(server_key)
    data = mock_pkg.load_fixture(server_key)
    assert data["credential_headers"] == [header]
    assert mock_pkg.wire_config(server_key) == {
        "mcp_path": f"/mcp/{server_key}", "annotations": False, "output_schema": False,
        "structured_content": False}
    contract = contract_tools(server_key)
    assert list(contract) == list(expected)
    index = tool_index({"schema": SCHEMA_V2, "mcp_servers": [{"server_key": server_key}]})
    for name, required in expected.items():
        decl = index[(server_key, name)]
        assert decl["_source"] == "contract"
        assert decl["input_schema"]["required"] == required, name
        assert decl["input_schema"]["additionalProperties"] is False, name
        assert set(required) <= set(decl["input_schema"]["properties"]), name
        want = ("write", "L3", "run_step") if name in AEGIS_WRITES else ("read", "L0", "none")
        assert (decl["effects"], decl["delegation_level"], decl["idempotency"]) == want, name
        assert decl["output_schema"]["type"] == "object", name
    for descriptor in mock_pkg.tool_descriptors(server_key):  # aegis publishes none
        assert "output_schema" not in descriptor


@pytest.mark.parametrize("server_key", sorted(AEGIS_ATLASSIAN))
def test_aegis_atlassian_canned_answers_meet_the_platform_output_schema(mock_pkg, server_key):
    """``validate_fixture`` skips output checks for a wire without outputSchema, so this is
    the guard: every canned answer, as the hub sees it, passes the contract output_schema."""
    import jsonschema

    for tool in mock_pkg.load_fixture(server_key)["tools"]:
        answers = {**tool["fixtures"], **(tool.get("fixture_overrides") or {})}
        for label, answer in answers.items():
            if mock_pkg.tool_error_text(answer) is not None:
                continue  # an upstream refusal, not data (its absent answer: next test)
            try:
                jsonschema.validate(_hub_view(answer, tool["output_schema"]),
                                    tool["output_schema"])
            except jsonschema.ValidationError as exc:
                pytest.fail(f"{server_key}.{tool['name']}.{label}: {exc.message}")


@pytest.mark.parametrize("server_key", sorted(AEGIS_ATLASSIAN))
def test_aegis_server_without_its_pat_header_is_refused_403(mock_pkg, server_key):
    """aegis refuses at the gateway before MCP — ``tools/list`` and ``tools/call`` alike —
    with 403 and ``client_pat_missing: <header in lower case>``. The mock's ``/mcp``
    wrapper (``server.require_bearer_on_mcp``) answers this body; the selftest drives it."""
    from tools.mcp_mock.contract import GATEWAY_FORBIDDEN_STATUS, gateway_credential_refusal

    header = AEGIS_ATLASSIAN[server_key][0]
    data = mock_pkg.load_fixture(server_key)
    assert GATEWAY_FORBIDDEN_STATUS == 403
    refused = {"error": "forbidden",
               "reason": f"token exchange failed: client_pat_missing: {header.lower()}"}
    assert gateway_credential_refusal(data, {}) == refused
    assert gateway_credential_refusal(data, {header.lower(): "  "}) == refused
    other = "x-confluence-token" if header == "X-Jira-Token" else "x-jira-token"
    assert gateway_credential_refusal(data, {other: "pat-x"}) == refused
    assert gateway_credential_refusal(data, {header.lower(): "pat-x"}) is None


def test_other_servers_keep_their_credential_behaviour(mock_pkg):
    """The 403 is driven by the fixture (credential_headers + aegis wire), not by name:
    an aegis server without credential headers and a contract server with them answer
    exactly as before (the latter refuses per ``tools/call`` as a tool error)."""
    from tools.mcp_mock.contract import gateway_credential_refusal

    assert gateway_credential_refusal(mock_pkg.load_fixture("lc-leave"), {}) is None
    assert gateway_credential_refusal(mock_pkg.load_fixture("jira-confluence"), {}) is None
    assert mock_pkg.credential_refusal("jira-confluence", {})


def test_aegis_list_tool_answers_a_json_array_as_text(mock_pkg):
    """``confluence_get_user_groups`` answers a bare JSON array (responseTemplate
    ``results.#.name``); the hub normalises it to ``{"items": [...]}``."""
    out = mock_pkg.run_call(mock_pkg.MockState("confluence"), "confluence",
                            "confluence_get_user_groups", {"username": USER_OK},
                            idempotency_key=None).output
    assert out == ["confluence-users", "tads-space-readers"]
    assert json.loads(json.dumps(out)) == out  # served as text JSON (wire: no structured)
    assert _hub_view(out) == {"items": out}


def test_aegis_unknown_user_is_the_real_404_tool_error(mock_pkg):
    """Spec R-5 / OQ-3 (probe 2026-10-27): aegis answers an unknown user with a TOOL
    ERROR whose text is ``call failed, status: 404, response: <upstream body>`` — the mock
    answers exactly that (no ``_meta`` code), counted as a call, never as a write. The
    read contracts declare ``x-agentos-absent-on: [404]``, so the hub reads it as the
    contract's absent answer (``{}`` / ``{"items": []}``), which the contract accepts — with
    the declared presence field ``found: false`` (``x-agentos-presence``), while every real
    answer reads ``found: true``, so "no group" and "no account" differ (review 2026-10-27)."""
    import jsonschema

    from services.runtime.tools.mcp_aegis_result import absent_output, upstream_status

    def call(server, tool, args):
        return mock_pkg.run_call(mock_pkg.MockState(server), server, tool, args,
                                 idempotency_key=None).output

    known = call("jira", "jira_get_user_access", {"username": USER_OK})
    assert known["name"] == USER_OK and known["active"] is True and known["groups"]
    from services.runtime.tools.mcp_wire import contract_view, hub_view

    for server, tool, absent in (("jira", "jira_get_user_access", {"found": False}),
                                 ("confluence", "confluence_get_user_groups",
                                  {"items": [], "found": False})):
        state = mock_pkg.MockState(server)
        with pytest.raises(mock_pkg.MockToolError) as err:
            mock_pkg.run_call(state, server, tool, {"username": USER_NEW},
                              idempotency_key=None)
        assert err.value.text.startswith("call failed, status: 404, response: ")
        assert state.stats()["writes"] == []
        result = {"isError": True, "content": [{"type": "text", "text": err.value.text}]}
        schema = next(t["output_schema"] for t in mock_pkg.load_fixture(server)["tools"]
                      if t["name"] == tool)
        assert schema["x-agentos-absent-on"] == [404]
        assert absent_output(schema, upstream_status(result)) == absent
        jsonschema.validate(absent, schema)
        assert contract_view(dict(absent), schema) == absent       # false stays false
        real = contract_view(hub_view(call(server, tool, {"username": USER_OK})), schema)
        assert real["found"] is True
        jsonschema.validate(real, schema)
    # an existing Confluence account with NO group is found — not absent
    empty = contract_view(hub_view([]), next(
        t["output_schema"] for t in mock_pkg.load_fixture("confluence")["tools"]
        if t["name"] == "confluence_get_user_groups"))
    assert empty == {"items": [], "found": True}
    # Jira answers a role add for an unknown user with success (aegis description):
    # the user is simply not among the actors.
    role = call("jira-admin", "jira_add_user_to_project_role",
                {"project_key": "TADS", "role_id": "10001", "username": USER_NEW})
    assert USER_NEW not in role["actors"]


def test_aegis_grants_are_recorded_as_writes(mock_pkg):
    """Role add / group add are writes the mock records (with their arguments and an
    audit ref); a read beside them records nothing."""
    calls = [("jira-admin", "jira_add_user_to_project_role",
              {"project_key": "TADS", "role_id": "10001", "username": USER_OK}),
             ("jira-admin", "jira_add_user_to_group",
              {"group": "tads-members", "username": USER_OK}),
             ("confluence-admin", "confluence_add_user_to_group",
              {"username": USER_OK, "group": "tads-space-readers"})]
    for server, tool, args in calls:
        state = mock_pkg.MockState(server)
        outcome = mock_pkg.run_call(state, server, tool, args, idempotency_key=None)
        assert outcome.audit_ref
        (write,) = state.stats()["writes"]
        assert write["tool"] == f"{server}.{tool}" and write["arguments"] == args
    role = mock_pkg.resolve_output("jira-admin", "jira_add_user_to_project_role",
                                   calls[0][2])
    assert USER_OK in role["actors"]
    reader = mock_pkg.MockState("jira")
    mock_pkg.run_call(reader, "jira", "jira_get_issue", {"issue_key": "TADS-9001"},
                      idempotency_key=None)
    assert reader.stats()["writes"] == []

