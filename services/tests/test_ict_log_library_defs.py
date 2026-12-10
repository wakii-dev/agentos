"""Spec ams-log-trace-worker R-5 / R-11 / AD-4 / AD-6 / AD-10, T-1 — the FPTShop (RSA ICT)
log reads served by aegis (``ict-log-read``, Log Center behind aegis).

Pinned (red when the property is broken):
  * ``library-log-center`` (spec ams-log-trace-multi-chain R-6 / AD-4, replaces
    ``library-ict-log``): ONE definition per tool ROLE (search / profile / views / errors), the
    server + tool bound from the run's data inside a declared ``allowed_targets`` list that
    covers every Log Center tool of every chain (ict / lc / vac); read L0, credential required
    (the chain's read-only key, AD-8), on_tool_error degrade (R-8); arguments mapped 1:1; every
    declared output a field of every listed contract; it passes the contract trial on every pair;
  * the input contract carries the value shape aegis does NOT check (T-0): phrase pattern
    ``^[A-Za-z0-9_-]{4,40}$`` + maxLength 40, size 1..500, no free query, no extra argument;
  * the output is the AD-10 allowlist (outer fields of a log line) — no body, header, name or
    phone field at any depth;
  * the synthetic records: a create → promotion → pay → confirm → remove promotion → e-invoice
    sequence, a confirm answered 500, an order with no hits; default = no hits;
  * the REAL-SHAPE order (#1866): rsa-v2 outbound calls with absolute URLs, a line without
    method/path, inbound lines carrying ``kind`` + employee, rsa-ecom without employee_code.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tools" / "mcp_mock" / "fixtures" / "ict-log-read.json"
MANIFEST = ROOT / "services" / "runtime" / "workforce_seed" / "packs" / "sync" / "manifest.json"
PACK_ID, SERVER = "library-log-center", "ict-log-read"
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
#: the ICT search tools (one per log source; the index is fixed at aegis, AD-6).
TOOLS = ("searchRsaOrderLogs", "searchRsaEcomLogs", "searchEinvoiceLogs",
         "searchPaymentGatewayLogs")
#: role definition → (server suffix, tool name test, arguments) — every chain's tools listed
ROLES = {"mcp_log_search": ("read", lambda n: n.startswith("search") and "ErrorLogs" not in n,
                            ["phrase", "from", "to", "size", "scope"]),
         "mcp_log_profile": ("read", lambda n: n.startswith("profile"),
                             ["phrase", "from", "to", "interval"]),
         "mcp_log_views": ("read", lambda n: n.startswith("summarize"),
                           ["phrase", "from", "to", "after"]),
         "mcp_log_errors": ("errors", lambda n: n.endswith("ErrorLogs"), ["phrase", "from", "to"])}
CHAINS = ("ict", "lc", "vac")
ARGS = ["phrase", "from", "to", "size", "scope"]
OUTPUTS = [("hits", "array"), ("total", "integer"), ("truncated", "boolean")]
HIT_FIELDS = ["id", "index", "ts", "method", "path", "status", "employee_code", "trace_id",
              "request_id", "kind"]  # kind: optional logger family, declared before aegis sends it (#1866)
#: Name fragments that must never cross the aegis boundary (R-11, AD-10).
FORBIDDEN = ("body", "header", "name", "phone", "email", "address", "customer", "idcard",
             "token", "authorization", "cookie")
O1, O2, O3, O4, O5 = (f"00000TEST0000000{n}" for n in (1, 2, 3, 4, 5))
#: ams-inc-12-1-aegis AD-13: the PIS provider-call source is NO log_index_registry row ⇒ not a
#: role tool (not in mcp_log_search's allowed_targets); its own one-tool definition reads it.
PPC, PPC_DEF = "searchPisPartnerCallLogs", "mcp_ict_log_read_search_pis_partner_call_logs"
ONE_TOOL = {PPC}
#: #2912 (spec ams-sr-23-ict-order-checks AD-17): a FIXED read of the RSA ICT log (one server, one
#: tool) — the role definition binds server / tool from data, so a fixed one takes its own
#: one-tool definition; the tool stays in mcp_log_search's list too (both read it).
ROD_DEF = "mcp_ict_log_read_search_rsa_order_logs_scoped"


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _tools() -> dict[str, dict]:
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return {t["name"]: t for t in doc["tools"]}


def _entries() -> dict[str, dict]:
    return {e["skill_id"]: e for e in load_pack(PACK_ID)["skills"]}


def _served(kind: str, picks) -> set[tuple[str, str]]:
    out = set()
    for chain in CHAINS:
        server = f"{chain}-log-{kind}"
        doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
        out |= {(server, t["name"]) for t in doc["tools"]
                if picks(t["name"]) and t["name"] not in ONE_TOOL}
    return out


def test_the_pack_ships_one_bound_read_per_role_and_is_auto_loaded():
    pack = load_pack(PACK_ID)
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"]}
    assert [(e["skill_id"], e["version"]) for e in pack["skills"]] == [
        (sid, "1.0.0") for sid in ROLES] + [(PPC_DEF, "1.0.0"), (ROD_DEF, "1.0.0")]
    assert pack["pack_version"] == "1.2.1"
    for sid, (kind, picks, args) in ROLES.items():
        e = _entries()[sid]
        (op,) = e["spec"]["operations"]
        params = op["params"]
        assert (params["server"], params["tool"]) == ("${server}", "${tool}")  # bound, R-6
        # the list covers exactly the role's tools of every chain's server (R-7 for errors)
        assert {(x["server"], x["tool"]) for x in params["allowed_targets"]} == _served(kind,
                                                                                      picks)
        assert params["arguments"] == {a: "${" + a + "}" for a in args}
        assert params["on_tool_error"] == "degrade" and "mcp_server" not in e  # several servers
        assert (e["status"], e["credential"], e["delegation_level"]) == (
            "published", "required", "L0")
    assert list(_tools()) == [*TOOLS, *(n.replace("search", "profile", 1) for n in TOOLS),
                              *(n.replace("search", "summarize", 1).replace("Logs", "Views")
                                for n in TOOLS), PPC]
    libraries = json.loads(MANIFEST.read_text(encoding="utf-8"))["libraries"]
    assert libraries.count(PACK_ID) == 1 and "library-ict-log" not in libraries


def test_the_fixture_is_an_aegis_wire_server():
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert doc["server_key"] == SERVER
    assert doc["wire"] == {"mcp_path": f"/mcp/{SERVER}", "annotations": False,
                           "output_schema": False, "structured_content": False}


@pytest.mark.parametrize("tool", list(TOOLS))
def test_the_definition_is_one_aegis_read_with_the_platform_labels(tool):
    e, t = _entries()["mcp_log_search"], _tools()[tool]
    assert tool in e["tools"]
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    spec = e["spec"]
    assert spec["skill_id"] == "mcp_log_search" and spec["skill_type"] == "fetch"
    assert [(i["name"], i["required"]) for i in spec["inputs"]] == [
        ("server", True), ("tool", True), ("phrase", True), ("from", True), ("to", True),
        ("size", True), ("scope", True)]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["idempotency"]) == (
        "fetch", "mcp", "none")
    assert op["params"]["arguments"] == {a: "${" + a + "}" for a in ARGS}
    schema = t["input_schema"]
    assert list(schema["properties"]) == ARGS and schema["required"] == ARGS[:3]
    props = t["output_schema"]["properties"]
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == OUTPUTS
    assert [(k, next(x for x in p["type"] if x != "null")) for k, p in props.items()
            if k != "partial"] == OUTPUTS  # partial: optional, read by the pack (AD-15)


@pytest.mark.parametrize("tool", list(TOOLS))
def test_the_input_contract_is_the_fixed_shape_aegis_does_not_check(tool):
    """T-0: aegis checks name/type/required only ⇒ the value shape lives in the contract."""
    schema = _tools()[tool]["input_schema"]
    assert schema["additionalProperties"] is False
    phrase, size = schema["properties"]["phrase"], schema["properties"]["size"]
    assert (phrase["pattern"], phrase["maxLength"]) == ("^[A-Za-z0-9_-]{4,40}$", 40)
    assert (size["type"], size["minimum"], size["maximum"]) == ("integer", 1, 500)
    assert all(schema["properties"][k]["format"] == "date-time" for k in ("from", "to"))
    ok = {"phrase": O1, "from": "2026-11-03T00:00:00Z", "to": "2026-11-04T00:00:00Z",
          "size": 500}
    jsonschema.validate(ok, schema)
    for bad in ({"phrase": "abc"}, {"phrase": "x" * 41}, {"phrase": "a OR b"},
                {"phrase": "*:*"}, {"size": 0}, {"size": 501}, {"index": "logs-*"},
                {"query": "status:500"}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**ok, **bad}, schema)


@pytest.mark.parametrize("tool", list(TOOLS))
def test_the_output_is_the_allowlist_and_nothing_personal(tool):
    schema = _tools()[tool]["output_schema"]
    hit = schema["properties"]["hits"]["items"]
    assert list(hit["properties"]) == HIT_FIELDS
    for obj in (schema, hit):
        assert obj["additionalProperties"] is False
        assert all("null" in p["type"] for p in obj["properties"].values())

    def names(node: dict):
        for key, prop in (node.get("properties") or {}).items():
            yield key
            yield from names(prop)
        if isinstance(node.get("items"), dict):
            yield from names(node["items"])

    assert [n for n in names(schema) if any(f in n.casefold() for f in FORBIDDEN)] == []


def test_no_canned_answer_carries_a_forbidden_key():
    def keys(value):
        if isinstance(value, dict):
            for k, v in value.items():
                yield k
                yield from keys(v)
        elif isinstance(value, list):
            for v in value:
                yield from keys(v)

    for t in _tools().values():
        answers = [t["fixtures"]["default"], *t["fixture_overrides"].values()]
        assert [k for k in keys(answers) if any(f in k.casefold() for f in FORBIDDEN)] == []


@pytest.mark.parametrize("role", list(ROLES))
def test_definition_contract_on_the_mock(mock, role):
    """The trial runs the bound definition on EVERY listed pair (stage 2a contract_trial)."""
    assert trial(mock, _entries()[role])


#: #2987: skill_ids the RETIRED library ``library-ict-log`` 1.0.0 installed on CI on 05/11 (read
#: from ``skill_versions`` 10/12) — still installed there with their old definitions, so a pack that
#: ships one of them again is refused by the pack sync («already installed with a DIFFERENT
#: definition») and holds every pack that needs this library (W2 / W3 / ams-log-trace).
RETIRED_IDS = frozenset({
    "mcp_ict_log_read_search_einvoice_error_logs", "mcp_ict_log_read_search_einvoice_logs",
    "mcp_ict_log_read_search_payment_gateway_error_logs",
    "mcp_ict_log_read_search_payment_gateway_logs", "mcp_ict_log_read_search_rsa_ecom_error_logs",
    "mcp_ict_log_read_search_rsa_ecom_logs", "mcp_ict_log_read_search_rsa_order_error_logs",
    "mcp_ict_log_read_search_rsa_order_logs"})


def test_no_definition_reuses_an_id_of_the_retired_library():
    assert not RETIRED_IDS & set(_entries())


def test_the_fixed_rsa_order_log_read_is_the_role_read_with_server_and_tool_fixed(mock):
    """#2912 AD-17: the one-tool definition is mcp_log_search minus server / tool — same
    arguments (1:1), same outputs, read L0, credential required, on_tool_error degrade — and it
    passes the contract trial on the mock."""
    one, role = _entries()[ROD_DEF], _entries()["mcp_log_search"]
    (op,) = one["spec"]["operations"]
    params = op["params"]
    assert (one["mcp_server"], one["tools"]) == (SERVER, ["searchRsaOrderLogs"])
    assert (params["server"], params["tool"], params["on_tool_error"]) == (
        SERVER, "searchRsaOrderLogs", "degrade")
    assert "allowed_targets" not in params
    assert params["arguments"] == {a: "${" + a + "}" for a in ARGS}
    assert one["spec"]["outputs"] == role["spec"]["outputs"]
    assert [i["name"] for i in one["spec"]["inputs"]] == ARGS
    assert (one["status"], one["credential"], one["delegation_level"]) == (
        "published", "required", "L0")
    assert trial(mock, one)


def test_an_output_outside_the_allowlist_fails_the_trial(mock):
    """A definition promising a field aegis cuts (the request body) is refused."""
    broken = copy.deepcopy(_entries()["mcp_log_search"])
    broken["spec"]["outputs"].append({"name": "body", "type": "string"})
    with pytest.raises(ContractTrialError, match="body"):
        trial(mock, broken)


def _hits(mock, tool: str, phrase: str) -> list[dict]:
    out = mock.resolve_output(SERVER, tool, {"phrase": phrase, "from": "2026-11-03T00:00:00Z",
                                             "to": "2026-11-04T00:00:00Z"})
    jsonschema.validate(out, _tools()[tool]["output_schema"])
    assert out["total"] == len(out["hits"]) and out["truncated"] is False
    return out["hits"]


def test_the_synthetic_records(mock):
    steps = sorted((h["ts"], h["method"], h["path"], h["status"])
                   for tool in TOOLS for h in _hits(mock, tool, O1))
    # concrete instances of the pack's Action Catalog templates (ams-log-trace)
    assert [(m, p, s) for _ts, m, p, s in steps] == [
        ("POST", "/api/v1/order", 200),
        ("POST", "/api/v1/cart/selected-promotion", 200),
        ("POST", "/api/PaymentGateway/core/payment-request", 200),
        ("PUT", f"/api/v1/order/finish-order/{O1}", 200),
        ("DELETE", f"/api/v1/order/{O1}/promotion", 200),
        ("POST", "/api/fis/e-invoice/VAT/create", 200),
    ]
    # O2: finish-order fails, then one endpoint deliberately NOT in the catalog
    assert [(h["path"].rsplit("/", 1)[-1], h["status"])
            for h in _hits(mock, "searchRsaOrderLogs", O2)] == [
        ("order", 200), (O2, 500), ("reprint-receipt", 200)]
    assert all(_hits(mock, tool, O3) == [] for tool in TOOLS)
    assert [h["path"] for h in _hits(mock, "searchRsaEcomLogs", O4)] == [
        "/api/v1/order", f"/api/v1/order/finish-order/{O4}"]
    assert all(_hits(mock, tool, "X-MOCK-1") == [] for tool in TOOLS)  # default
    ids = [h["id"] for tool in TOOLS for code in (O1, O2, O4) for h in _hits(mock, tool, code)]
    assert len(ids) == len(set(ids))
    real = _hits(mock, "searchRsaOrderLogs", O5)
    assert sum(h["path"].startswith("http://") for h in real) == 4
    assert [h["kind"] for h in real if h["method"] is None] == ["InternalException"]
    assert {h.get("kind") for h in real if h["path"].startswith("/")} == {"NestLogger"}
    assert all("employee_code" not in h for h in real if not h["path"].startswith("/"))
    (ecom,) = _hits(mock, "searchRsaEcomLogs", O5)
    assert "employee_code" not in ecom and ecom["trace_id"] == real[0]["trace_id"]


@pytest.mark.parametrize("tool", list(TOOLS))
def test_a_multi_valued_trace_or_request_id_passes_the_runtime_check(tool):
    """#1876: real .NET Serilog lines carry ``fields.TraceId`` (and RequestId) as an array of
    strings; the hub's output check (``mcp_arg_validate.validate_schema``, the one that failed
    the CI run at ``hits/45/trace_id``) accepts string | array of strings | null — and still
    refuses an array of anything else."""
    from services.runtime.tools.mcp_arg_validate import validate_schema

    schema = _tools()[tool]["output_schema"]
    hit = {"id": "x", "trace_id": ["c09abaca6095c1ddfe17388388b4ae6c"], "request_id": ["r-1"]}
    validate_schema({"hits": [hit], "total": 1, "truncated": False}, schema,
                    what="Kết quả trả về")
    for field in ("trace_id", "request_id"):
        for bad in ([1], [{"a": "b"}], 5):
            with pytest.raises(Exception, match=field):
                validate_schema({"hits": [{field: bad}]}, schema, what="Kết quả trả về")


def test_the_payment_gateway_mock_carries_the_array_shape(mock):
    """The mock now answers the real .NET shape (#1876) — ``_hits`` validates it against the
    contract, so reverting the contract turns this red."""
    (hit,) = _hits(mock, "searchPaymentGatewayLogs", O1)
    assert hit["trace_id"] == ["trace-mock-0001"] and hit["request_id"] == ["req-mock-0008"]
