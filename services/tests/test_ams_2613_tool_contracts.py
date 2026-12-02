"""Title lookups of W7 «Xuất dữ liệu» (spec ams-sr-data-export R-6, T-1, #2613).

W7 asks BOTH Inside for the reporter's job title in parallel and takes whichever has a row
(AD-11 when both do). The two servers are one contract:
  * ``ict-employee-title.getEmployeeTitle`` — aegis!460, measured on CI 2026-12-01;
  * ``lc-employee-title.getEmployeeTitle`` — not on aegis yet (aegis#483), mock only, the
    same tool / argument / answer shape assumed (``verified_against`` stays absent).
One argument ``employeeCode``; aegis answers the OBJECT ``{"items": [...]}`` (0 or 1 row); a
code Inside does not know answers ``{"items": []}`` with status 200 — NOT an error, so a
lookup that finds nobody at one Inside never fails the run. 403 keeps its credential reason.
Each server has a library fetch skill (L0) in ``library-inside``, a catalog row
(``dwf_catalog``) and its own mock pod + Service (``infra/eks/mcp-mocks.yaml``).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "infra" / "eks" / "mcp-mocks.yaml"
TOOL = "getEmployeeTitle"
ICT, LC = "ict-employee-title", "lc-employee-title"
SERVERS = (ICT, LC)
SKILLS = {ICT: "mcp_ict_employee_title_get_employee_title",
          LC: "mcp_lc_employee_title_get_employee_title"}
#: The fields aegis's select keeps (requirements §9, CI 2026-12-01); LC adds account + department.
ICT_FIELDS = ("employeeCode", "employeeName", "jobTitleCode", "jobTitleName",
              "warehouseCode", "warehouseName")
LC_FIELDS = ("employeeCode", "employeeName", "accountName", "jobTitleCode", "jobTitleName",
             "warehouseCode", "warehouseName", "organName")
#: The synthetic golden rows T-6 relies on: code → jobTitleName (None = Inside sends no title).
ICT_ROWS = {"NV-MOCK-2601": "Trưởng phòng Kế toán", "NV-MOCK-2602": "Phó phòng Tài chính",
            "NV-MOCK-2603": "Nhân viên Kế toán", "NV-MOCK-2604": "Kế toán trưởng",
            "NV-MOCK-2605": "Trưởng nhóm Dữ liệu", "NV-MOCK-2606": "Trưởng bộ phận Vận hành",
            "NV-MOCK-2607": "Chuyên viên Phân tích", "NV-MOCK-2608": None,
            "NV-MOCK-2650": "Phó phòng Kinh doanh"}
LC_ROWS = {"NV-MOCK-2611": "Nhân viên Dược", "NV-MOCK-2612": "Trưởng phòng Vận hành",
           "NV-MOCK-2613": "Phó phòng Kế toán", "NV-MOCK-2614": "Trưởng ban Tài chính",
           "NV-MOCK-2615": "Trưởng nhóm Báo cáo", "NV-MOCK-2616": "Nhân viên Báo cáo",
           "NV-MOCK-2650": "Nhân viên Kinh doanh"}
ROWS = {ICT: ICT_ROWS, LC: LC_ROWS}
FIELDS = {ICT: ICT_FIELDS, LC: LC_FIELDS}
NOBODY = "NV-MOCK-2699"  # at neither Inside (R-6: «không lấy được chức danh»)


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _tool(mock, server: str) -> dict:
    [tool] = [t for t in mock.load_fixture(server)["tools"] if t["name"] == TOOL]
    return tool


def _hub_view(tool: dict, answer):
    """The answer as the hub reads it (``hub_view`` + ``contract_view``), checked against the
    stored output contract (the hub's gate)."""
    import jsonschema

    from services.runtime.tools.mcp_wire import contract_view, hub_view

    view = contract_view(hub_view(answer), tool["output_schema"])
    jsonschema.validate(view, tool["output_schema"])
    return view


def _skill(server: str) -> dict:
    from services.runtime.workforce_seed import load_pack

    [entry] = [e for e in load_pack("library-inside")["skills"]
               if (e["skill_id"], e["version"]) == (SKILLS[server], "1.0.0")]
    return entry


@pytest.mark.parametrize("server", SERVERS)
def test_the_fixture_passes_the_mock_contract_on_the_aegis_wire(mock, server):
    from tools.mcp_mock.contract import tool_verified_against, validate_fixture

    data = mock.load_fixture(server)
    validate_fixture(data, expected_key=server)
    mock.validate_server(server)
    assert mock.wire_config(server) == {"mcp_path": f"/mcp/{server}", "annotations": False,
                                        "output_schema": False, "structured_content": False}
    tool = _tool(mock, server)
    assert (tool["effects"], tool["delegation_level"], tool["idempotency"]) == (
        "read", "L0", "none")
    # ICT was measured on CI; LC is not on aegis yet (aegis#483) — never claim it was.
    assert tool_verified_against(tool) == ("2026-12-01" if server == ICT else None)


def test_both_inside_take_the_same_one_code_argument(mock):
    """R-6: the two lookups run with the same input; a drift would make one branch unbindable."""
    ict, lc = _tool(mock, ICT), _tool(mock, LC)
    def strip(schema: dict) -> dict:
        props = {k: {f: v for f, v in p.items() if f != "description"}
                 for k, p in schema["properties"].items()}
        return {**schema, "properties": props}

    assert strip(ict["input_schema"]) == strip(lc["input_schema"]) == {
        "type": "object", "required": ["employeeCode"], "additionalProperties": False,
        "properties": {"employeeCode": {"type": "string", "minLength": 1, "maxLength": 64}}}
    assert ict["fixture_by_argument"] == lc["fixture_by_argument"] == "employeeCode"


@pytest.mark.parametrize("server", SERVERS)
def test_the_answer_is_items_of_the_selected_fields(mock, server):
    out = _tool(mock, server)["output_schema"]
    assert (out["required"], out["additionalProperties"], list(out["properties"])) == (
        ["items"], False, ["items"])
    row = out["properties"]["items"]["items"]
    assert (row["required"], row["additionalProperties"]) == (["employeeCode"], False)
    assert tuple(row["properties"]) == FIELDS[server]
    assert {k: v["type"] for k, v in row["properties"].items() if k != "employeeCode"} == {
        k: ["string", "null"] for k in FIELDS[server][1:]}
    assert set(ICT_FIELDS) <= set(LC_FIELDS)  # W7 reads the common fields from either side


@pytest.mark.parametrize("server", SERVERS)
def test_an_unknown_code_answers_empty_items_not_an_error(mock, server):
    """items [] (HTTP 200) is «not at this Inside»: the hub keeps it as is, no tool error, so
    the other branch decides. Red when the default answer stops being the empty list."""
    from services.runtime.tools.mcp_aegis_result import tool_error_hook
    from services.runtime.tools.mcp_wire import tool_output

    tool = _tool(mock, server)
    answer = mock.resolve_output(server, TOOL, {"employeeCode": NOBODY})
    assert answer == {"items": []}
    assert _hub_view(tool, answer) == {"items": []}
    result = {"isError": False, "content": [{"type": "text", "text": json.dumps(answer)}]}
    hook = tool_error_hook(qualified=f"{server}.{TOOL}", output_schema=tool["output_schema"],
                           is_write=False)
    assert tool_output(result, qualified=f"{server}.{TOOL}", tool_error=hook) == answer


@pytest.mark.parametrize("server", SERVERS)
def test_the_golden_rows_answer_one_row_each_through_the_hub_gate(mock, server):
    tool = _tool(mock, server)
    assert set(tool["fixture_overrides"]) == set(ROWS[server])
    for code, title in ROWS[server].items():
        answer = mock.resolve_output(server, TOOL, {"employeeCode": code})
        [row] = _hub_view(tool, answer)["items"]
        assert (row["employeeCode"], row["jobTitleName"]) == (code, title)
        assert tuple(row) == FIELDS[server]


def test_the_golden_rows_cover_every_branch_of_the_title_lookup(mock):
    """R-6 / R-7 / AD-11: a code only at ICT, only at LC, at both (different titles), at
    neither, and every title class of the requirements' table §4.1 incl. the «unknown» ones."""
    ict, lc = set(ICT_ROWS), set(LC_ROWS)
    assert ict - lc and lc - ict and ict & lc == {"NV-MOCK-2650"}
    assert ICT_ROWS["NV-MOCK-2650"] != LC_ROWS["NV-MOCK-2650"]
    assert NOBODY not in ict | lc
    titles = [t for t in (*ICT_ROWS.values(), *LC_ROWS.values()) if t]
    for word in ("Trưởng phòng", "Phó phòng", "Kế toán trưởng", "Trưởng ban", "Trưởng bộ phận",
                 "Trưởng nhóm", "Nhân viên", "Chuyên viên"):
        assert any(t.startswith(word) for t in titles), word
    assert None in ICT_ROWS.values()  # a row with no title is «không lấy được chức danh»


@pytest.mark.parametrize("server", SERVERS)
def test_the_forbidden_mode_is_the_403_credential_refusal(mock, server):
    from services.runtime.tools.mcp_aegis_result import tool_error_hook
    from services.runtime.tools.mcp_client_hub import McpCallError

    tool = _tool(mock, server)
    forbidden = mock.resolve_output(server, TOOL, {"employeeCode": "NV-MOCK-2601"},
                                    mode="__forbidden__")
    text = mock.tool_error_text(forbidden)
    assert "status: 403" in text
    hook = tool_error_hook(qualified=f"{server}.{TOOL}", output_schema=tool["output_schema"],
                           is_write=False)
    with pytest.raises(McpCallError) as denied:
        hook({"isError": True, "content": [{"type": "text", "text": text}]})
    assert denied.value.reason == "not_permitted"


@pytest.mark.parametrize("arguments", [
    {}, {"employeeCode": ""}, {"employeeCode": ["NV-MOCK-2601"]},
    {"employee_code": "NV-MOCK-2601"}, {"employeeCode": "x" * 65},
])
@pytest.mark.parametrize("server", SERVERS)
def test_the_mock_refuses_a_missing_empty_or_misnamed_code(mock, server, arguments):
    import jsonschema

    with pytest.raises(jsonschema.ValidationError):
        mock.validate_arguments(server, TOOL, arguments)


@pytest.mark.parametrize("server", SERVERS)
def test_the_library_skill_wraps_exactly_this_tool(mock, server):
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature

    entry = _skill(server)
    assert (entry["status"], entry["mcp_server"], entry["tools"], entry["credential"],
            entry["delegation_level"]) == ("published", server, [TOOL], "required", "L0")
    assert [(p["name"], p["required"]) for p in entry["parameters"]] == [("employee_code", True)]
    spec = entry["spec"]
    assert (spec["skill_id"], spec["skill_type"]) == (SKILLS[server], "fetch")
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        ("employee_code", "string", True)]
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == [("items", "array")]
    [op] = spec["operations"]
    assert (op["id"], op["kind"]) == ("call_get_employee_title", "fetch")
    assert op["params"] == {"source": "mcp", "server": server, "tool": TOOL,
                            "idempotency": "none", "arguments": {"employeeCode": "${employee_code}"}}
    assert spec["provenance"]["library_key"] == f"mcp:{server}.{TOOL}"
    assert trial(mock, entry) == gate_signature(spec)


def test_the_two_skills_differ_only_by_server_and_chain_wording():
    """One contract, two Inside: W7's two parallel steps bind the same input and output."""
    ict, lc = _skill(ICT)["spec"], _skill(LC)["spec"]
    def shape(spec: dict) -> tuple:
        params = {k: v for k, v in spec["operations"][0]["params"].items() if k != "server"}
        return [(i["name"], i["type"]) for i in spec["inputs"]], spec["outputs"], params

    assert shape(ict) == shape(lc)


def test_the_library_pack_version_moved_with_the_new_skills():
    from services.runtime.workforce_seed import load_pack

    assert load_pack("library-inside")["pack_version"] == "1.6.0"


def test_the_catalog_rows_are_l0_reads_on_the_internal_zone():
    import importlib.util

    path = ROOT / "docs" / "specs" / "_tools" / "dwf_catalog.py"
    spec = importlib.util.spec_from_file_location("dwf_catalog_2613", path)
    catalog = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(catalog)
    for server in SERVERS:
        [(name, effect, level, _inputs, _outputs)] = catalog.SERVER_INDEX[server][4]
        assert (name, effect, level[:2]) == (TOOL, "read", "L0")
        assert catalog.zone_of(server) == "internal" and server not in catalog.PLANNED
        assert catalog.gate_level(server, TOOL) == "L0"
        assert catalog.gated_writes({server: [TOOL]}, personal=True) == []


def test_each_server_has_its_own_mock_pod_and_service():
    """Pack base_url ``http://mcp-mock-<key>…/mcp/<key>`` must resolve on dev EKS: one
    single-server Deployment (aegis egress label on the aegis one) and its ClusterIP Service per
    key, no Ingress."""
    import yaml

    docs = [d for d in yaml.safe_load_all(MANIFEST.read_text(encoding="utf-8")) if d]
    assert not [d for d in docs if d["kind"] == "Ingress"]
    for server in SERVERS:
        name = f"mcp-mock-{server}"
        [deploy] = [d for d in docs if d["kind"] == "Deployment" and d["metadata"]["name"] == name]
        [service] = [d for d in docs if d["kind"] == "Service" and d["metadata"]["name"] == name]
        args = deploy["spec"]["template"]["spec"]["containers"][0]["args"]
        assert args[args.index("--server") + 1] == server and deploy["spec"]["replicas"] == 1
        labels = deploy["spec"]["template"]["metadata"]["labels"]
        # review P1-5: only the ICT server is aegis; the LC one waits for aegis#483 and is
        # dialled through the platform's own MCP path, so its pod is no aegis egress target
        assert labels.get("mcp-transport") == ("aegis" if server == "ict-employee-title" else None)
        assert labels["role"] == "mock-only"
        assert service["spec"]["type"] == "ClusterIP"
        assert service["spec"]["ports"] == [{"name": "http", "port": 8000, "targetPort": 8000}]
        assert all(labels.get(k) == v for k, v in service["spec"]["selector"].items())


@pytest.mark.parametrize("server", SERVERS)
def test_no_fixture_value_looks_like_personal_data(mock, server):
    blob = (mock.FIXTURE_DIR / f"{server}.json").read_text(encoding="utf-8")
    assert not re.search(r"(?<![0-9])[0-9]{9,}(?![0-9])", blob)
    assert not re.search(r"(?:\+?84|0)[35789][0-9]{8}", blob)
    assert "@" not in blob


def test_the_platform_gateway_serves_the_lc_lookup_with_the_user_token(mock):
    """review P1-5: LC is not aegis (aegis#483), so its pack row dials the platform MCP gateway;
    without a target there every LC lookup on dev EKS fails. The target is the LC pod at the
    path the pod serves (fixture ``wire.mcp_path``), BYOT passthrough, and exactly one RBAC rule
    names it — allowing the one read tool and not the service identity. Red when the target,
    the passthrough or the per-tool rule goes, or the rule widens to the whole target."""
    import yaml

    values = yaml.safe_load((ROOT / "infra" / "helm" / "agentos-mcp-gateway"
                             / "values-local.yaml").read_text(encoding="utf-8"))
    mcp = values["agentgateway-standalone"]["config"]["mcp"]
    [target] = [t for t in mcp["targets"] if t["name"] == LC]
    assert target["mcp"]["host"] == (f"http://mcp-mock-{LC}.agentos.svc.cluster.local:8000"
                                     f"{mock.wire_config(LC)['mcp_path']}")
    assert target["policies"]["backendAuth"] == {"passthrough": {}}
    rules = [r for r in mcp["policies"]["mcpAuthorization"]["rules"] if f'"{LC}"' in r]
    # review pass 2 (N3): a POSITIVE user-token clause — azp = the BFF client that issues and
    # refreshes the person's SSO session — so the platform service identity is refused
    assert rules == [f'mcp.tool.target == "{LC}" && mcp.tool.name == "{TOOL}"'
                     ' && jwt.azp == "agentos-bff"']
    bff = yaml.safe_load((ROOT / "infra" / "helm" / "agentos-bff" / "values-local.yaml")
                         .read_text(encoding="utf-8"))
    assert bff["env"]["AGENTOS_BFF_OIDC_CLIENT_ID"] == "agentos-bff"
    assert "agentos-runtime" not in rules[0]


def test_dev_eks_swaps_the_ci_realms_bff_client_into_the_lc_rule(tmp_path):
    """N3 on dev EKS: the rule is derived from values-local.yaml with the CI realm's BFF client
    id swapped in (beside the role claim path); a stale local id would deny every LC lookup."""
    import os
    import shutil
    import subprocess

    import yaml

    bash = shutil.which("bash")
    assert bash, "bash is required to render the dev EKS gateway values"
    client = tmp_path / "oidc-bff-client.json"
    client.write_text(json.dumps({"client_id": "agentos-bff-ci", "client_secret": "change-me"}))
    client.chmod(0o600)
    out = tmp_path / "gw.yaml"
    env = {**os.environ, "DEV_EKS_OIDC_CLIENT_FILE": str(client),
           "DEV_EKS_HOST": "agentos.example.com",
           "DEV_EKS_OIDC_ISSUER": "https://sso.example.com/realms/ci"}
    subprocess.run([bash, "-c", '. scripts/lib/dev-eks.sh && dev_eks_host_values mcp-gateway "$1"',
                    "_", str(out)], cwd=ROOT, env=env, check=True, timeout=60)
    rules = yaml.safe_load(out.read_text("utf-8"))["agentgateway-standalone"]["config"]["mcp"][
        "policies"]["mcpAuthorization"]["rules"]
    [lc] = [r for r in rules if f'"{LC}"' in r]
    assert lc.endswith(' && jwt.azp == "agentos-bff-ci"')
    assert not [r for r in rules if "realm_access" in r or '"agentos-bff"' in r]
