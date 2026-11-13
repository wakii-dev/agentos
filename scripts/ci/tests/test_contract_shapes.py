#!/usr/bin/env python3
"""Contract ↔ route shape pins for ``contracts/`` (TD-0522 · TD-0548 · TD-0458 · TD-0406 ·
TD-0393 · TD-0412).

``make contracts-check`` only proves the generated clients match the contract. It cannot
see a contract that disagrees with the ROUTE it describes — the boundary those debt lines
were about. Each test here reads both sides (the OpenAPI file and the route source, by
AST/regex, without importing the app) so it goes red when either side moves alone.

Pure-python: no Postgres, no app import. Run:
    .venv/bin/python -m pytest scripts/ci/tests/test_contract_shapes.py -q -n 0 -p no:cacheprovider
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "contracts" / "openapi" / "agentos-core.yaml"
NAMING_MAP = ROOT / "contracts" / "naming-map.json"
ROUTES_WORKFLOWS = ROOT / "services" / "api" / "routes_workflows.py"
ROUTES_LIFECYCLE = ROOT / "services" / "api" / "_workflows_lifecycle_routes.py"
# TD-0555 moved PUT /workflows/{wf_id} out of routes_workflows.py (which only re-exports it).
ROUTES_UPDATE = ROOT / "services" / "api" / "_workflows_update.py"
ROUTES_WORKERS = ROOT / "services" / "api" / "routes_workers.py"
DEVICE_SHAPES = ROOT / "services" / "api" / "_devices_shapes.py"
SKILL_TYPES = ROOT / "services" / "runtime" / "skill_types" / "__init__.py"


@pytest.fixture(scope="module")
def spec() -> dict:
    return yaml.safe_load(CORE.read_text(encoding="utf-8"))


def _schema(spec: dict, name: str) -> dict:
    return spec["components"]["schemas"][name]


def _ok_schema(spec: dict, path: str, verb: str) -> dict:
    return spec["paths"][path][verb]["responses"]["200"]["content"]["application/json"]["schema"]


def _func(tree: ast.Module, name: str) -> ast.AsyncFunctionDef | ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{name} not found")


def _returned_dict_keys(fn: ast.AST) -> set[str]:
    """Keys of every ``return {...}`` literal in ``fn`` (union)."""
    keys: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict):
            keys |= {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
    return keys


# ── TD-0522: DevicePatch.status only accepts `revoked` ──────────────────────────────────

def test_device_patch_status_is_revoked_only_on_both_sides(spec):
    status = _schema(spec, "DevicePatch")["properties"]["status"]
    assert status == {"type": "string", "enum": ["revoked"]}
    # The server side of the same boundary: the pydantic body pins the same single value.
    assert 'pattern="^(revoked)$"' in DEVICE_SHAPES.read_text(encoding="utf-8")


def test_device_patch_description_does_not_promise_return_to_pending(spec):
    desc = spec["paths"]["/devices/{device_id}"]["patch"]["description"]
    assert "pending" not in desc


# ── TD-0548: GET /workflows declares exactly the query params the handler reads ─────────

def test_list_workflows_params_match_handler(spec):
    declared = {p["name"] for p in spec["paths"]["/workflows"]["get"]["parameters"]}
    fn = _func(ast.parse(ROUTES_WORKFLOWS.read_text(encoding="utf-8")), "list_workflows")
    handler = {a.arg for a in fn.args.args + fn.args.kwonlyargs} - {"p"}
    assert handler == {"page", "page_size", "q", "domains", "created_after", "trigger", "sort"}
    assert declared == handler


# ── TD-0458: the /workflows reads carry real schemas ────────────────────────────────────

def test_workflow_list_is_closed_and_matches_selected_columns(spec):
    page = _ok_schema(spec, "/workflows", "get")
    assert page == {"$ref": "#/components/schemas/WorkflowListPage"}
    assert _schema(spec, "WorkflowListPage")["additionalProperties"] is False
    summary = _schema(spec, "WorkflowSummary")
    assert summary["additionalProperties"] is False
    src = ROUTES_WORKFLOWS.read_text(encoding="utf-8")
    fn_src = ast.get_source_segment(src, _func(ast.parse(src), "list_workflows")) or ""
    m = re.search(r'select_cols="([^"]+)"\s*"([^"]+)"\s*"([^"]+)"', fn_src)
    assert m, "list_workflows select_cols literal moved — re-derive WorkflowSummary"
    cols = {c.strip() for c in "".join(m.groups()).split(",") if c.strip()}
    assert "tenant_id" not in cols
    assert set(summary["properties"]) == cols | {"is_scheduled"}
    assert set(summary["required"]) == set(summary["properties"])


@pytest.mark.parametrize("schema_name, path, verb, func_name, source", [
    ("WorkflowUpdated", "/workflows/{wf_id}", "put", "update_workflow", ROUTES_UPDATE),
    ("WorkflowDeleted", "/workflows/{wf_id}", "delete", "delete_workflow", ROUTES_LIFECYCLE),
])
def test_workflow_acks_are_closed_and_match_return(spec, schema_name, path, verb, func_name,
                                                   source):
    assert _ok_schema(spec, path, verb) == {"$ref": f"#/components/schemas/{schema_name}"}
    schema = _schema(spec, schema_name)
    assert schema["additionalProperties"] is False
    fn = _func(ast.parse(source.read_text(encoding="utf-8")), func_name)
    assert set(schema["properties"]) == _returned_dict_keys(fn)


def test_workflow_versions_list_is_an_array(spec):
    # The handler returns a bare list (``-> list[dict]``); the contract used to say object.
    schema = _ok_schema(spec, "/workflows/{wf_id}/versions", "get")
    assert schema["type"] == "array"
    assert schema["items"] == {"$ref": "#/components/schemas/WorkflowVersion"}
    fn = _func(ast.parse(ROUTES_LIFECYCLE.read_text(encoding="utf-8")), "list_workflow_versions")
    assert ast.unparse(fn.returns) == "list[dict]"


@pytest.mark.parametrize("name", ["WorkflowDetail", "WorkflowVersion"])
def test_open_workflow_reads_are_typed_and_say_why(spec, name):
    """Still open on purpose (``SELECT *`` — TD-0450). Pin that the reason is written
    down and the always-present keys are required, so 'open' never means 'untyped'."""
    schema = _schema(spec, name)
    assert schema["additionalProperties"] is True
    assert "SELECT *" in schema["description"]
    assert schema["required"] and set(schema["required"]) <= set(schema["properties"])
    assert "tenant_id" not in schema["properties"]


def test_no_workflow_read_is_an_untyped_object(spec):
    for path, verb in [("/workflows", "get"), ("/workflows/{wf_id}", "get"),
                       ("/workflows/{wf_id}", "put"), ("/workflows/{wf_id}", "delete"),
                       ("/workflows/{wf_id}/versions", "get"),
                       ("/workflows/{wf_id}/versions/{version_ref}", "get")]:
        schema = _ok_schema(spec, path, verb)
        assert schema != {"type": "object", "additionalProperties": True}, (path, verb)


# ── TD-0406: /skill-types is in the contract and matches the registry entry ─────────────

def test_skill_types_paths_exist_and_match_routes(spec):
    routes = ROUTES_WORKERS.read_text(encoding="utf-8")
    for path in ("/skill-types", "/skill-types/{type_id}/config-schema"):
        assert f'@router.get("{path}")' in routes
        assert "get" in spec["paths"][path]
    assert _ok_schema(spec, "/skill-types", "get")["type"] == "array"


def test_skill_type_schema_matches_registry_entry(spec):
    tree = ast.parse(SKILL_TYPES.read_text(encoding="utf-8"))
    fn = _func(tree, "register_skill_type")
    entry: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            entry = {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
    assert entry, "register_skill_type no longer builds a dict literal"
    schema = _schema(spec, "SkillType")
    assert schema["additionalProperties"] is False
    # The route adds the two category labels on top of the registry entry.
    assert set(schema["properties"]) == entry | {"category_label", "category_label_en"}
    consts = {t.id: ast.literal_eval(n.value) for n in tree.body
              if isinstance(n, ast.AnnAssign) and isinstance((t := n.target), ast.Name)
              and t.id in ("EXECUTION_MODES", "CATEGORIES")}
    assert schema["properties"]["execution_mode"]["enum"] == list(consts["EXECUTION_MODES"])
    assert schema["properties"]["category"]["enum"] == list(consts["CATEGORIES"])


def test_upgrade_proposals_not_declared_without_a_route(spec):
    assert "/upgrade-proposals" not in spec["paths"]


# ── TD-0393 / TD-0412: naming map ───────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def nmap() -> dict:
    return json.loads(NAMING_MAP.read_text(encoding="utf-8"))


def test_reuse_scope_has_one_canonical_name(nmap):
    hits = [i for i in nmap["identifiers"] if i["old"] == "AGENTOS_WORKER_REUSE_SCOPE"]
    assert len(hits) == 1
    assert hits[0]["new"] == "AGENTOS_SKILL_REUSE_SCOPE"
    assert hits[0]["match"] == "snake" and hits[0]["scope"] == "all"


def _is_gitignored(path: Path) -> bool:
    rel = path.relative_to(ROOT).as_posix()
    return subprocess.run(
        ["git", "check-ignore", "--no-index", "-q", rel + "/"], cwd=ROOT, check=False
    ).returncode == 0


def _dead_excludes(globs: list[str]) -> list[str]:
    """A glob is dead when the tree its fixed prefix names cannot exist. A gitignored local
    tree (a tool-created virtualenv, say) is legitimately absent on a clean checkout, so it
    is anchored on its nearest tracked ancestor instead of on itself (#1589)."""
    dead = []
    for glob in globs:
        prefix = re.split(r"[*?\[]", glob)[0]
        if not prefix:
            continue
        target = ROOT / prefix
        anchor = target if prefix.endswith("/") or target.exists() else target.parent
        while anchor != ROOT and not anchor.exists() and _is_gitignored(anchor):
            anchor = anchor.parent
        if not anchor.exists():
            dead.append(glob)
    return dead


def test_every_exclude_path_points_at_a_real_tree(nmap):
    """A glob whose fixed prefix names a tree that no longer exists is dead config
    (TD-0412: `services/ui/**` outlived the deleted v1 FE)."""
    globs = [e["glob"] if isinstance(e, dict) else e for e in nmap["exclude_paths"]]
    assert _dead_excludes(globs) == []


def test_dead_exclude_detection_ignores_only_gitignored_local_trees():
    assert _dead_excludes(["services/ui/**"]) == ["services/ui/**"]
    assert _dead_excludes(["scripts/no-such-tree/.venv/**"]) == ["scripts/no-such-tree/.venv/**"]
    assert _dead_excludes(["scripts/contracts/.venv-never-created/**"]) == [
        "scripts/contracts/.venv-never-created/**"
    ]
    assert _dead_excludes(["scripts/contracts/.venv/**"]) == []
