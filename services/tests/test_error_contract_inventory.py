from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "error_contract_inventory.py"
CONTRACT = ROOT / "docs" / "specs" / "structured-error-contract-v1.json"


def _load_inventory_module():
    spec = importlib.util.spec_from_file_location("error_contract_inventory", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


inventory = _load_inventory_module()


def test_backend_inventory_extracts_route_shape_code_and_owner(tmp_path: Path) -> None:
    api = tmp_path / "services" / "api"
    api.mkdir(parents=True)
    (api / "routes_teams_demo.py").write_text(
        """
from fastapi import APIRouter, HTTPException
router = APIRouter()

@router.post('/teach/{team_id}/trial')
def trial(team_id: str):
    raise HTTPException(status_code=422, detail={
        'error': 'TRIAL_NOT_READY',
        'message': 'safe message',
        'fields': {'source': 'required'},
    })
""",
        encoding="utf-8",
    )

    findings, files, protocol, canonical = inventory.scan_backend(api, tmp_path)

    assert files == [
        {
            "file": "services/api/routes_teams_demo.py",
            "owner": "team_creation",
            "status": "classified",
            "http_exception_count": 1,
        }
    ]
    assert len(findings) == 1
    finding = findings[0]
    assert finding.route_method == "POST"
    assert finding.route_path == "/teach/{team_id}/trial"
    assert finding.status == "422"
    assert finding.body_shape == "object"
    assert finding.code == "TRIAL_NOT_READY"
    assert finding.detail_keys == ["error", "fields", "message"]
    assert protocol == []
    assert canonical == []


def test_backend_inventory_classifies_legacy_string_and_dynamic_detail(tmp_path: Path) -> None:
    api = tmp_path / "services" / "api"
    api.mkdir(parents=True)
    (api / "routes_misc.py").write_text(
        """
from fastapi import HTTPException

def legacy(name: str):
    if name:
        raise HTTPException(404, 'not found')
    raise HTTPException(500, detail=name)
""",
        encoding="utf-8",
    )

    findings, _, _, _ = inventory.scan_backend(api, tmp_path)

    assert [(item.status, item.body_shape) for item in findings] == [
        ("404", "string"),
        ("500", "dynamic:Name"),
    ]


def test_backend_inventory_classifies_protocol_level_error_returns(tmp_path: Path) -> None:
    api = tmp_path / "services" / "api"
    api.mkdir(parents=True)
    (api / "routes_mcp.py").write_text(
        """
from fastapi import APIRouter
router = APIRouter()
def _jsonrpc_error(): return {'error': {'code': -32600}}
@router.post('/mcp')
def invoke():
    return _jsonrpc_error()
""",
        encoding="utf-8",
    )

    _, _, protocol, _ = inventory.scan_backend(api, tmp_path)

    assert len(protocol) == 1
    assert protocol[0].route_path == "/mcp"
    assert protocol[0].shape == "error_factory:_jsonrpc_error"


def test_backend_inventory_counts_canonical_app_exception(tmp_path: Path) -> None:
    api = tmp_path / "services" / "api"
    api.mkdir(parents=True)
    (api / "routes_demo.py").write_text(
        "def fail():\n    raise AppException('VALIDATION_ERROR', detail='safe')\n",
        encoding="utf-8",
    )

    _, _, _, canonical = inventory.scan_backend(api, tmp_path)

    assert len(canonical) == 1
    assert canonical[0].code == "VALIDATION_ERROR"


def test_frontend_inventory_finds_shared_and_raw_handlers(tmp_path: Path) -> None:
    ui = tmp_path / "services" / "ui-v2" / "src"
    team_creation = ui / "pages-next" / "teamCreation"
    team_creation.mkdir(parents=True)
    (team_creation / "UploadSourceConfig.tsx").write_text(
        """
toast.error(formatApiError(error, intl));
toast.error(error.message);
setSaveError(String(error));
setSaveError(error.body);
toast.error(JSON.stringify(error));
""",
        encoding="utf-8",
    )

    findings = inventory.scan_frontend(ui, tmp_path)
    categories = [item.category for item in findings]

    assert categories.count("shared_formatter") == 1
    assert categories.count("raw_error_message") == 1
    assert categories.count("stringified_error") == 2
    assert categories.count("raw_error_property") == 1
    assert categories.count("toast_surface") == 3
    assert categories.count("inline_surface") == 2
    assert all(item.owner == "team_creation" for item in findings)


def test_frozen_contract_has_complete_unique_registry_and_text_only_resolution() -> None:
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    registry = contract["registry_seed"]
    codes = [item["code"] for item in registry]
    types = [item["type"] for item in registry]

    assert len(codes) == len(set(codes))
    assert len(types) == len(set(types))
    assert set(item["category"] for item in registry) == set(contract["categories"])
    assert all(item["type"].startswith("/problems/") for item in registry)
    assert all(item["safe_title_vi"] and item["safe_title_en"] for item in registry)
    assert contract["problem_schema"]["properties"]["resolution"] == {
        "detail": "text-only explanation of what the user should inspect or correct"
    }
    forbidden = contract["problem_schema"]["forbidden_response_content"]
    assert "executable_ui_action" in forbidden
    assert "router_target" in forbidden


def test_team_creation_matrix_covers_reference_flow_and_message_contract() -> None:
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    matrix = contract["team_creation_acceptance_matrix"]
    scenarios = {item["scenario"] for item in matrix}
    phases = {phase for item in matrix for phase in item["phases"]}

    assert {
        "missing_source_or_column",
        # naming-ignore: the scenario key lives in docs/specs/structured-error-contract-v1.json,
        # and docs/** is in the map's exclude_paths (the contract doc keeps its v2 keys so
        # an older report stays readable). The test must read what the contract declares.
        "invalid_agent_spec",  # naming-ignore: key declared by the contract doc
        "invalid_graph",
        "ai_unavailable",
        "trial_not_ready",
        "activation_blocked",
        "unexpected_system_error",
        "stale_operation_context",
    } == scenarios
    assert {"recruit", "propose", "orchestrate", "trial", "activate"} <= phases
    assert all("error" in item["required_message_parts"] for item in matrix)
    assert all("resolution" in item["required_message_parts"] for item in matrix)


def test_baseline_guard_rejects_only_new_production_raw_error_risks() -> None:
    baseline = {"frontend_findings": []}
    report = {
        "frontend_findings": [
            {
                "file": "services/ui-v2/src/pages/Workflow.tsx",
                "category": "raw_error_message",
                "excerpt": "toast.error(error.message)",
            },
            {
                "file": "services/ui-v2/src/pages/Workflow.tsx",
                "category": "raw_error_property",
                "excerpt": "setError(error.body)",
            },
            {
                "file": "services/ui-v2/src/pages/Workflow.test.tsx",
                "category": "raw_error_message",
                "excerpt": "expect(error.message)",
            },
        ]
    }

    assert inventory.new_raw_ui_risks(report, baseline) == {
        ("services/ui-v2/src/pages/Workflow.tsx", "raw_error_message", "toast.error(error.message)"),
        ("services/ui-v2/src/pages/Workflow.tsx", "raw_error_property", "setError(error.body)"),
    }
