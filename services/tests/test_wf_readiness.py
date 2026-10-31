"""``scripts/wf_readiness.py`` (spec wf-readiness T-4: R-1, R-2, R-3, R-4, R-6, R-8).

Offline (no DB, no network) except the ``--db`` parity test, which needs ``pg_store``.
Fixtures (synthetic, PII-clean): ``services/tests/fixtures/wf_readiness/`` — a v2 worker
pack that is FULLY ready (``worker-ready.json`` + ``library-ready.json``, golden with its
``_broken`` sibling, a mock fixture whose tools carry ``verified_against``, env.ci diff
files, an e2e lane naming the workflow, a registry export with ``verified`` endpoints).
Each "break one layer" test copies the ready state and breaks ONE thing, then expects the
open gaps to be exactly that layer with that owner (R-2, template ``test_dwf_pack_lint``).

The tool reads the mock fixtures from the module constant ``FIXTURE_DIR`` and the CLI's
``build_sources()`` reads env.ci diffs / e2e lanes from the repo — tests build ``Sources``
by hand from the fixture dir and monkeypatch the constant (see the handoff for the
``fixture_dir`` override ask).
"""
from __future__ import annotations

import copy
import importlib
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
FIX = ROOT / "services" / "tests" / "fixtures" / "wf_readiness"
sys.path.insert(0, str(SCRIPTS))

import wf_readiness  # noqa: E402
from _pack_lint_context import build_context  # noqa: E402
from _wf_readiness_layers import LAYER_CHECKS  # noqa: E402
from _wf_readiness_report import LAYERS, OWNERS, STATUSES, Gap, report_markdown  # noqa: E402
from _wf_readiness_sources import (  # noqa: E402
    ENV_KEYS_ALWAYS, ENV_KEYS_BY_TRANSPORT, TEMPLATE_BUILDER, SourceError, Sources,
    find_workflow, read_e2e_texts, read_env_ci_diffs, shipped_pack_paths, sources_from_db,
    sources_from_export, sources_from_file, worker_packs,
)

from services.runtime.workforce_seed import pack_v2  # noqa: E402

WF = "wf_readiness_sample"
SK = "jira-confluence"
TENANTS = ("fptshop", "long_chau")
AEGIS_KEY = "AGENTOS_MCP_AEGIS_BASE_URL"
HR12 = "wf_hr_bhxh_decrease"  # HR-12 (báo giảm BHXH do nghỉ việc), pack hr-bhxh-decrease
HR12_SERVER = "lc-inside-hr"  # its one MCP server, aegis (spec hr-12-bhxh-decrease-resigned R-14)


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, doc) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


# ── fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def ctx():
    return build_context(library_paths=[FIX / "library-ready.json", FIX / "worker-ready.json"],
                         rai_checklist=_load(FIX / "rai-checklist.json"))


@pytest.fixture(scope="module")
def shipped_ctx():
    """The CLI's own context (every shipped library pack, signed RAI records)."""
    return build_context()


@pytest.fixture()
def worker() -> dict:
    return _load(FIX / "worker-ready.json")


@pytest.fixture()
def mock_fixtures(monkeypatch):
    """Point the tool's mock-fixture lookup at the fixture dir (``verified_against`` set).
    Returns a function that re-points it at another directory (per-test variants)."""
    import _wf_readiness_sources as mod

    def use(directory: Path) -> Path:
        monkeypatch.setattr(mod, "FIXTURE_DIR", Path(directory))
        return Path(directory)

    use(FIX / "mcp_fixtures")
    return use


def _repo_sources(registry: Sources) -> Sources:
    """``registry`` completed with the fixture dir's env.ci diffs and e2e lane."""
    registry.env_ci = read_env_ci_diffs(FIX / "env_ci")
    registry.e2e_texts = read_e2e_texts(FIX / "e2e", FIX / "e2e" / "fixtures")
    return registry


@pytest.fixture()
def sources() -> Sources:
    return _repo_sources(sources_from_file(FIX / "export-verified.json"))


def _wf(worker: dict) -> dict:
    return worker["workflows"][0]


def _steps(worker: dict) -> list[dict]:
    return _wf(worker)["definition"]["steps"]


def _assess(worker: dict, ctx, sources: Sources) -> dict:
    return wf_readiness.assess(worker, _wf(worker), ctx, sources)


def _opened(doc: dict) -> set[tuple[str, str, str, str]]:
    """``(layer, owner, status, subject)`` of every non-ok gap (steps collapsed)."""
    return {(g["layer"], g["owner"], g["status"], g["subject"]) for g in doc["gaps"]
            if g["status"] != "ok"}


def _one_layer(doc: dict, layer: str, owner: str, status: str, *subjects: str) -> None:
    """R-2: breaking one thing opens gaps of exactly ``layer``/``owner``/``status`` and
    exactly the named subjects (a subject is one check; a check asked per step or per
    tenant repeats the subject, never adds another)."""
    opened = _opened(doc)
    assert {o[:3] for o in opened} == {(layer, owner, status)}, opened
    assert {o[3] for o in opened} == set(subjects), opened


# ── R-1: the ready pack ───────────────────────────────────────────────────────


def test_ready_pack_with_verified_export_is_exit_0_every_gap_ok(ctx, worker, sources,
                                                                mock_fixtures):
    doc = _assess(worker, ctx, sources)
    assert doc["summary"]["exit"] == 0
    assert {g["status"] for g in doc["gaps"]} == {"ok"}
    assert doc["workflow"] == WF and doc["pack"] == "readiness-sample-worker"
    assert doc["sources"] == {"endpoints": "file", "environment": "ci", "env_ci_diffs": True,
                              "env_ci_files": ["agentos-api.env.ci.add.yaml",
                                               "agentos-worker.env.ci.add.yaml"],
                              "e2e_files": 2}
    # every layer was judged (the report shows what was checked, not only what failed)
    assert {g["layer"] for g in doc["gaps"]} == set(LAYERS)
    assert len(LAYER_CHECKS) == len(LAYERS) == 8


def test_json_is_deterministic_modulo_generated_at(ctx, worker, sources, mock_fixtures):
    a, b = _assess(worker, ctx, sources), _assess(worker, ctx, sources)
    a.pop("generated_at"), b.pop("generated_at")
    assert a == b
    assert set(a) == {"workflow", "pack", "pack_version", "sources", "gaps", "summary"}
    assert set(a["summary"]) == {"by_layer", "by_owner", "by_status", "exit"}
    assert set(a["summary"]["by_layer"]) == set(LAYERS)
    assert set(a["summary"]["by_owner"]) == set(OWNERS)
    assert all(set(v) == set(STATUSES) for v in a["summary"]["by_layer"].values())
    gaps = a["gaps"]
    assert gaps == sorted(gaps, key=lambda g: (LAYERS.index(g["layer"]), g["step"] or "",
                                               g["subject"], g["status"]))


# ── R-2: break one layer ⇒ one gap of that layer, with its owner ───────────────
# tool (mcp_team)


def test_tool_planned_endpoint_is_missing(ctx, worker, mock_fixtures):
    sources = _repo_sources(sources_from_file(FIX / "export-planned.json"))
    doc = _assess(worker, ctx, sources)
    _one_layer(doc, "tool", "mcp_team", "missing", f"mcp_endpoints[{SK},ci]")
    assert doc["summary"]["exit"] == 1
    (evidence,) = {g["evidence"] for g in doc["gaps"] if g["status"] == "missing"}
    assert evidence == "status=planned, base_url_set=False"


def test_tool_endpoint_row_absent_is_missing(ctx, worker, sources, mock_fixtures):
    sources.endpoints = {}
    _one_layer(_assess(worker, ctx, sources), "tool", "mcp_team", "missing",
               f"mcp_endpoints[{SK},ci]")


def test_tool_unknown_catalog_tool_is_missing(ctx, worker, sources, mock_fixtures):
    blind = copy.copy(ctx)
    blind.catalog_tool = lambda server, tool: (None if tool == "jira_get_issue"
                                               else ctx.catalog_tool(server, tool))
    opened = _opened(_assess(worker, blind, sources))
    assert ("tool", "mcp_team", "missing", f"{SK}.jira_get_issue") in opened
    assert {o[3] for o in opened if o[0] == "tool"} == {f"{SK}.jira_get_issue"}
    # an unknown tool is fail-safe for pack_lint's approval rule too (treated as a gated
    # write with no catalog level) — the only other thing that opens
    assert {o[:3] for o in opened} <= {("tool", "mcp_team", "missing"),
                                       ("governance", "builder", "missing")}


@pytest.mark.parametrize("breakage, status", [("null", "missing"), ("absent", "unknown")])
def test_tool_verified_against(ctx, worker, sources, mock_fixtures, tmp_path, breakage, status):
    fixture = _load(FIX / "mcp_fixtures" / f"{SK}.json")
    tool = next(t for t in fixture["tools"] if t["name"] == "jira_update_issue")
    if breakage == "null":
        tool["verified_against"] = None
    else:
        del tool["verified_against"]
    mock_fixtures(tmp_path / "fx")
    _write(tmp_path / "fx" / f"{SK}.json", fixture)
    _one_layer(_assess(worker, ctx, sources), "tool", "mcp_team", status,
               f"{SK}.jira_update_issue verified_against")


def test_tool_fixture_without_the_tool_is_missing(ctx, worker, sources, mock_fixtures, tmp_path):
    fixture = _load(FIX / "mcp_fixtures" / f"{SK}.json")
    fixture["tools"] = [t for t in fixture["tools"] if t["name"] != "jira_update_issue"]
    mock_fixtures(tmp_path / "fx")
    _write(tmp_path / "fx" / f"{SK}.json", fixture)
    _one_layer(_assess(worker, ctx, sources), "tool", "mcp_team", "missing",
               f"{SK}.jira_update_issue")


def test_tool_server_disabled_for_one_tenant_is_missing(ctx, worker, sources, mock_fixtures):
    sources.servers[("long_chau", SK)] = {**sources.servers[("long_chau", SK)], "enabled": False}
    _one_layer(_assess(worker, ctx, sources), "tool", "mcp_team", "missing",
               f"mcp_servers[long_chau,{SK}]")


# skill (agentos)


def test_skill_unknown_version_is_missing(ctx, worker, sources, mock_fixtures):
    _steps(worker)[0]["skill_ref"]["version"] = "9.9.9"
    doc = _assess(worker, ctx, sources)
    opened = _opened(doc)
    assert {o[:3] for o in opened} == {("skill", "agentos", "missing")}, opened
    assert ("skill", "agentos", "missing", "sk_issue_read@9.9.9") in opened


def test_skill_declared_capability_gap_is_missing(ctx, worker, sources, mock_fixtures):
    _wf(worker)["declared_gaps"] = [{"kind": "capability", "owner": "agentos",
                                     "text": "thiếu kỹ năng gộp ghi chú theo khoá dòng"}]
    doc = _assess(worker, ctx, sources)
    _one_layer(doc, "skill", "agentos", "missing", "declared_gaps[0]")
    (g,) = [g for g in doc["gaps"] if g["subject"] == "declared_gaps[0]"]
    assert g["evidence"] == "thiếu kỹ năng gộp ghi chú theo khoá dòng"
    assert "authoring/readiness-sample-worker.json" in g["fix_hint"]


# table (data_owner)


def test_table_synthetic_is_missing(ctx, worker, sources, mock_fixtures):
    worker["tables"][0]["provenance"] = "synthetic"
    _one_layer(_assess(worker, ctx, sources), "table", "data_owner", "missing", "title_rules")


def test_table_without_provenance_is_unknown_not_guessed(ctx, worker, sources, mock_fixtures):
    del worker["tables"][0]["provenance"]
    doc = _assess(worker, ctx, sources)
    _one_layer(doc, "table", "data_owner", "unknown", "title_rules")
    assert doc["summary"]["exit"] == 2


def test_table_provenance_outside_the_enum_is_unknown_never_ok(ctx, worker, sources,
                                                               mock_fixtures):
    """G0 fail-loud at the boundary: a value the schema refuses (``--pack`` skips the schema)
    must not read as ``ok``."""
    worker["tables"][0]["provenance"] = "reall"
    doc = _assess(worker, ctx, sources)
    _one_layer(doc, "table", "data_owner", "unknown", "title_rules")
    (g,) = [g for g in doc["gaps"] if g["subject"] == "title_rules"]
    assert "'reall'" in g["evidence"] and "synthetic|real" in g["fix_hint"]


def test_table_referenced_but_undeclared_is_missing(ctx, worker, sources, mock_fixtures):
    worker["tables"] = []
    _one_layer(_assess(worker, ctx, sources), "table", "data_owner", "missing", "title_rules")


def test_table_declared_data_gap_keeps_its_owner(ctx, worker, sources, mock_fixtures):
    _wf(worker)["declared_gaps"] = [{"kind": "data", "owner": "data_owner",
                                     "text": "bảng mã vùng hiện synthetic", "ref": "docs/x.html"}]
    doc = _assess(worker, ctx, sources)
    _one_layer(doc, "table", "data_owner", "missing", "declared_gaps[0]")
    (g,) = [g for g in doc["gaps"] if g["subject"] == "declared_gaps[0]"]
    assert g["fix_hint"] == "docs/x.html"  # ref wins over the generic hint


# file (business)


def test_file_synthetic_is_missing(ctx, worker, sources, mock_fixtures):
    inputs = _wf(worker)["definition"]["inputs"]
    next(i for i in inputs if i["type"] == "file")["provenance"] = "synthetic"
    _one_layer(_assess(worker, ctx, sources), "file", "business", "missing", "title_template")


def test_file_declared_gap_is_missing(ctx, worker, sources, mock_fixtures):
    _wf(worker)["declared_gaps"] = [{"kind": "file", "owner": "business",
                                     "text": "file mẫu thật của chủ quy trình"}]
    _one_layer(_assess(worker, ctx, sources), "file", "business", "missing", "declared_gaps[0]")


# structure (builder)


def test_structure_declared_gap_is_missing(ctx, worker, sources, mock_fixtures):
    _wf(worker)["declared_gaps"] = [{"kind": "structure", "owner": "builder",
                                     "text": "cấu trúc 9 bước chờ xlsx"}]
    _one_layer(_assess(worker, ctx, sources), "structure", "builder", "missing",
               "declared_gaps[0]")


def test_structure_template_built_pack_without_draft_is_unknown(ctx, worker, sources,
                                                                mock_fixtures):
    worker["built_by"] = TEMPLATE_BUILDER  # no drafts/readiness-sample-worker.json exists
    doc = _assess(worker, ctx, sources)
    _one_layer(doc, "structure", "builder", "unknown", "draft")
    assert doc["summary"]["exit"] == 2


def test_structure_kind_other_lists_with_the_pack_structure(ctx, worker, sources, mock_fixtures):
    _wf(worker)["declared_gaps"] = [{"kind": "other", "owner": "devops", "text": "ngoài 4 loại"}]
    _one_layer(_assess(worker, ctx, sources), "structure", "devops", "missing",
               "declared_gaps[0]")


# env (devops)


def test_env_key_absent_from_one_diff_file_is_missing(ctx, worker, sources, mock_fixtures,
                                                      tmp_path):
    env_dir = tmp_path / "env_ci"
    shutil.copytree(FIX / "env_ci", env_dir)
    api = env_dir / "agentos-api.env.ci.add.yaml"
    api.write_text("AGENTOS_PLATFORM_ENVIRONMENT: 'ci'\n", encoding="utf-8")
    sources.env_ci = read_env_ci_diffs(env_dir)
    doc = _assess(worker, ctx, sources)
    _one_layer(doc, "env", "devops", "missing", AEGIS_KEY)
    (g,) = [g for g in doc["gaps"] if g["subject"] == AEGIS_KEY]
    assert "agentos-api.env.ci.add.yaml" in g["evidence"]  # names the service that lacks it
    assert "agentos-worker" not in g["evidence"]


def test_env_no_credential_is_missing_per_tenant(ctx, worker, sources, mock_fixtures):
    sources.credentials = frozenset()
    _one_layer(_assess(worker, ctx, sources), "env", "devops", "missing",
               *(f"mcp_credentials[{t},{SK}]" for t in TENANTS))


def test_env_without_diff_files_is_unknown(ctx, worker, sources, mock_fixtures):
    sources.env_ci = None
    _one_layer(_assess(worker, ctx, sources), "env", "devops", "unknown", AEGIS_KEY,
               *ENV_KEYS_ALWAYS)


def test_env_diff_file_that_is_not_a_flat_mapping_fails_loud(tmp_path):
    (tmp_path / "x.env.ci.add.yaml").write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(SourceError, match="flat KEY: value mapping"):
        read_env_ci_diffs(tmp_path)
    assert read_env_ci_diffs(tmp_path / "nowhere") is None


def test_env_key_names_are_the_ones_config_integrations_reads():
    """OQ-2: the transport key table names the constants the API settings module reads."""
    text = (ROOT / "services" / "api" / "config_integrations.py").read_text(encoding="utf-8")
    for key in (*ENV_KEYS_ALWAYS, *ENV_KEYS_BY_TRANSPORT["aegis"]):
        assert key in text, key


# test (agentos)


def test_test_golden_missing(ctx, worker, sources, mock_fixtures):
    _wf(worker)["golden"] = "services/tests/fixtures/wf_readiness/golden/nope.jsonl"
    _one_layer(_assess(worker, ctx, sources), "test", "agentos", "missing", "golden")


def test_test_golden_without_broken_sibling(ctx, worker, sources, mock_fixtures):
    _wf(worker)["golden"] = "services/tests/fixtures/wf_readiness/golden/no-sibling.jsonl"
    doc = _assess(worker, ctx, sources)
    _one_layer(doc, "test", "agentos", "missing", "golden_broken")
    (g,) = [g for g in doc["gaps"] if g["subject"] == "golden_broken"]
    assert "golden/no-sibling_broken.jsonl" in g["evidence"]


def test_test_no_e2e_lane_names_the_workflow(ctx, worker, sources, mock_fixtures):
    sources.e2e_texts = {"scripts/e2e/other_lane.py": "WORKFLOWS = ['wf_other']"}
    _one_layer(_assess(worker, ctx, sources), "test", "agentos", "missing", "e2e_lane")


# governance (builder)


def test_governance_status_tested_is_missing(ctx, worker, sources, mock_fixtures):
    _wf(worker)["status"] = "tested"
    _one_layer(_assess(worker, ctx, sources), "governance", "builder", "missing", "status")


def test_governance_approval_without_approver_role_is_missing(ctx, worker, sources,
                                                              mock_fixtures):
    approve = next(s for s in _steps(worker) if s["type"] == "approval")
    del approve["approver_role"]
    _one_layer(_assess(worker, ctx, sources), "governance", "builder", "missing",
               "approver_role")


def test_governance_rai_missing_at_l3(ctx, worker, sources, mock_fixtures):
    bare = copy.copy(ctx)
    bare.rai_checklist = None
    bare.rai_records = {}
    doc = _assess(worker, bare, sources)
    _one_layer(doc, "governance", "builder", "missing", "rai")
    (g,) = [g for g in doc["gaps"] if g["subject"] == "rai"]
    assert "docs/governance/rai/readiness-sample-worker.json" in g["fix_hint"]


def test_governance_rai_not_asked_below_l3(ctx, worker, sources, mock_fixtures):
    """A read-only usage of an L2 worker never needs the record (effective level < L3)."""
    _steps(worker)[:] = [s for s in _steps(worker) if s["id"] == "read_ticket"]
    bare = copy.copy(ctx)
    bare.rai_checklist = None
    bare.rai_records = {}
    (g,) = [g for g in _assess(worker, bare, sources)["gaps"] if g["subject"] == "rai"]
    assert g["status"] == "ok" and "không cần RAI" in g["evidence"]


# ── R-3: no registry ⇒ unknown, exit 2 ────────────────────────────────────────


def test_no_registry_gives_unknown_not_missing_and_exit_2(ctx, worker, mock_fixtures):
    doc = _assess(worker, ctx, _repo_sources(Sources()))
    assert doc["sources"]["endpoints"] == "none"
    assert doc["summary"]["by_status"]["missing"] == 0
    assert doc["summary"]["by_status"]["unknown"] > 0
    assert doc["summary"]["exit"] == 2
    unknown = {(g["layer"], g["subject"]) for g in doc["gaps"] if g["status"] == "unknown"}
    assert unknown == {("tool", f"mcp_endpoints[{SK},ci]"), ("env", AEGIS_KEY),
                       *((("tool", f"mcp_servers[{t},{SK}]")) for t in TENANTS),
                       *((("env", f"mcp_credentials[{t},{SK}]")) for t in TENANTS)}


def test_definition_the_loader_refuses_still_runs_every_layer(ctx, worker, sources,
                                                              mock_fixtures):
    """R-3: a pack the loader refuses is one ``skill`` gap, not a traceback."""
    _steps(worker)[:] = []  # "steps must be a non-empty array"
    doc = _assess(worker, ctx, sources)
    assert {g["layer"] for g in doc["gaps"]} == set(LAYERS)
    (g,) = [g for g in doc["gaps"] if g["subject"] == "definition"]
    assert (g["layer"], g["owner"], g["status"]) == ("skill", "agentos", "missing")
    assert "loader từ chối compile" in g["evidence"]


# ── R-1 / R-3: every shipped workflow runs without raising ────────────────────


def _shipped_workflows() -> list[tuple[str, dict, dict]]:
    out = []
    for _path, pack in worker_packs(shipped_pack_paths()):
        for workflow in pack_v2.pack_workflows(pack):
            out.append((str(workflow.get("id")), pack, workflow))
    return out


def test_every_shipped_workflow_assesses_without_raising(shipped_ctx):
    shipped = _shipped_workflows()
    assert len(shipped) >= 60
    sources = Sources()
    for wf_id, pack, workflow in shipped:
        doc = wf_readiness.assess(pack, workflow, shipped_ctx, sources)
        assert doc["workflow"] == wf_id
        assert doc["summary"]["exit"] in (0, 1, 2), wf_id
        for g in doc["gaps"]:
            Gap(**g)  # closed vocabularies hold for every shipped gap
    assert len({w[0] for w in shipped}) == len(shipped)  # ids are unique across packs


# ── R-6: HR-12 golden — every known stage-2 gap, with layer + owner ──────────


def _hr12_sources(status: str) -> Sources:
    """``export-planned.json`` adapted to the registry rows HR-12 needs: its servers on
    its tenants (transport aegis, credential present) and ``lc-inside-hr/ci`` = ``status``."""
    found = find_workflow(HR12, shipped_pack_paths())
    assert found is not None, f"{HR12} is not in the shipped packs"
    _path, pack, workflow = found
    tenants = sorted(pack_v2.workflow_scope(pack, HR12))
    servers = sorted({str(s.get("server_key")) for s in pack.get("mcp_servers") or []})
    doc = _load(FIX / "export-planned.json")
    doc["endpoints"] = [{"server_key": s, "environment": "ci",
                         "status": status if s == HR12_SERVER else "verified",
                         "base_url_set": s != HR12_SERVER or status != "planned",
                         "cross_env_of": None} for s in servers]
    doc["servers"] = [{"tenant_id": t, "server_key": s, "transport": "aegis", "enabled": True}
                      for t in tenants for s in servers]
    doc["credentials"] = [{"tenant_id": t, "server_key": s} for t in tenants for s in servers]
    return sources_from_export(doc, origin="file")


def test_wf_hr_12_reports_every_known_stage_2_gap(shipped_ctx):
    """R-6: the HR-12 workflow reports its known gaps with layer + owner — the registry
    endpoint (lc-inside-hr/ci planned), the 3 synthetic reference tables, the synthetic D02-LT
    template input (all from ``provenance`` in the shipped pack), and no e2e lane."""
    _path, pack, workflow = find_workflow(HR12, shipped_pack_paths())
    doc = wf_readiness.assess(pack, workflow, shipped_ctx, _hr12_sources("planned"))
    opened = _opened(doc)
    # tool: lc-inside-hr/ci still planned on the registry ⇒ missing, owned by the MCP team
    assert ("tool", "mcp_team", "missing", f"mcp_endpoints[{HR12_SERVER},ci]") in opened
    assert not any(g["status"] == "ok" and g["subject"] == f"mcp_endpoints[{HR12_SERVER},ci]"
                   for g in doc["gaps"])
    tables = {o[3] for o in opened if o[:3] == ("table", "data_owner", "missing")}
    assert tables == {"hr_bhxh_insurance_rate_codes",
                      "hr_bhxh_store_region"}  # job-title + address maps are real ⇒ ok
    assert ("table", "data_owner", "ok") in {(g["layer"], g["owner"], g["status"])
                                             for g in doc["gaps"]
                                             if g["subject"] == "hr_bhxh_job_title_map"}
    assert ("file", "business", "missing", "bhxh_template") in opened
    assert ("test", "agentos", "missing", "e2e_lane") in opened
    assert doc["summary"]["exit"] == 1

def test_wf_hr_12_verified_inside_closes_only_the_endpoint_gap(shipped_ctx):
    _path, pack, workflow = find_workflow(HR12, shipped_pack_paths())
    planned = _opened(wf_readiness.assess(pack, workflow, shipped_ctx, _hr12_sources("planned")))
    verified = _opened(wf_readiness.assess(pack, workflow, shipped_ctx,
                                           _hr12_sources("verified")))
    assert planned - verified == {("tool", "mcp_team", "missing",
                                   f"mcp_endpoints[{HR12_SERVER},ci]")}
    assert verified <= planned


# ── CLI: exit codes, --md, --json ─────────────────────────────────────────────


def _cli_sources(monkeypatch, sources: Sources) -> None:
    monkeypatch.setattr(wf_readiness, "build_sources", lambda **kw: sources)


def _cli_context(monkeypatch, ctx) -> None:
    monkeypatch.setattr(wf_readiness, "build_context", lambda **kw: ctx)


def test_cli_ready_pack_exit_0_and_json(ctx, sources, mock_fixtures, monkeypatch, capsys):
    _cli_sources(monkeypatch, sources)
    _cli_context(monkeypatch, ctx)
    assert wf_readiness.main(["--pack", str(FIX / "worker-ready.json"), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["workflow"] == WF and doc["summary"]["exit"] == 0


def test_cli_workflow_not_found_is_3(capsys):
    assert wf_readiness.main(["--pack", str(FIX / "worker-ready.json"), "--workflow",
                              "nope"]) == 3
    assert "'nope' not found" in capsys.readouterr().err
    assert wf_readiness.main(["--workflow", "wf_no_such_workflow_anywhere"]) == 3


def test_cli_malformed_export_is_4(tmp_path, capsys):
    bad = _write(tmp_path / "bad.json", {"generated_at": "x", "endpoints": []})
    code = wf_readiness.main(["--pack", str(FIX / "worker-ready.json"), "--endpoints", str(bad)])
    assert code == 4
    assert "missing key(s)" in capsys.readouterr().err
    (tmp_path / "junk.json").write_text("{not json", encoding="utf-8")
    assert wf_readiness.main(["--pack", str(FIX / "worker-ready.json"), "--endpoints",
                              str(tmp_path / "junk.json")]) == 4
    assert wf_readiness.main(["--pack", str(tmp_path / "absent.json")]) == 4


@pytest.mark.parametrize("doc, match", [
    ({"generated_at": "x", "environment": "ci", "endpoints": {}, "servers": [],
      "credentials": []}, r"export\.endpoints: expected a list"),
    ({"generated_at": "x", "environment": "ci", "endpoints": [{"server_key": "a"}],
      "servers": [], "credentials": []}, r"export\.endpoints\[0\]: missing key"),
    ({"generated_at": "x", "environment": "ci", "endpoints": [], "servers": [{"x": 1}],
      "credentials": []}, r"export\.servers\[0\]"),
    ([], "expected an object"),
])
def test_export_shape_is_checked_before_any_layer_reads_it(doc, match):
    with pytest.raises(SourceError, match=match):
        sources_from_export(doc, origin="file")


@pytest.mark.parametrize("item, match", [
    ({"kind": "wish", "owner": "agentos", "text": "ngoài 5 loại"}, "kind='wish'"),
    ({"kind": "data", "owner": "someone", "text": "owner lạ"}, "owner 'someone'"),
])
def test_cli_declared_gap_outside_the_vocabulary_is_4_not_a_traceback(
        ctx, sources, mock_fixtures, monkeypatch, tmp_path, capsys, item, match):
    """A declared gap the schema would refuse never vanishes (unknown kind) nor crashes
    (unknown owner): the CLI names it and exits 4 (a source outside the contract)."""
    worker = _load(FIX / "worker-ready.json")
    _wf(worker)["declared_gaps"] = [item]
    _cli_sources(monkeypatch, sources)
    _cli_context(monkeypatch, ctx)
    assert wf_readiness.main(["--pack", str(_write(tmp_path / "w.json", worker))]) == 4
    assert match in capsys.readouterr().err


def test_cli_requires_workflow_or_pack():
    with pytest.raises(SystemExit) as exc:
        wf_readiness.main([])
    assert exc.value.code == 2


def test_cli_md_report_is_vietnamese_grouped_by_owner_then_layer(ctx, worker, mock_fixtures,
                                                                 monkeypatch, tmp_path):
    sources = _repo_sources(sources_from_file(FIX / "export-planned.json"))
    sources.credentials = frozenset()  # one devops gap too, so two owners have open work
    _cli_sources(monkeypatch, sources)
    _cli_context(monkeypatch, ctx)
    out = tmp_path / "sub" / "readiness.md"
    assert wf_readiness.main(["--pack", str(FIX / "worker-ready.json"), "--md", str(out)]) == 1
    text = out.read_text(encoding="utf-8")
    assert text.startswith(f"# Sẵn sàng E2E thật trên CI — `{WF}` (pack `readiness-sample-worker`)")
    assert "thiếu" in text and "chưa rõ" in text and "| THIẾU |" in text
    owner_headings = [ln for ln in text.splitlines() if ln.startswith("## ")]
    layer_headings = [ln for ln in text.splitlines() if ln.startswith("### ")]
    owner_labels = ["AgentOS", "Đội MCP / aegis", "Chủ dữ liệu", "Nghiệp vụ",
                    "DevOps", "B (Builder)"]
    seen = [next(i for i, lab in enumerate(owner_labels) if h.startswith(f"## {lab}"))
            for h in owner_headings]
    assert seen == sorted(seen) and len(seen) == len(set(seen)) == 6
    # one planned endpoint asked at 2 mcp steps = 2 rows; no credential × 2 tenants = 2 rows
    assert owner_headings[1].startswith("## Đội MCP / aegis — 2 việc còn mở /")
    assert owner_headings[4].startswith("## DevOps (cấu hình CI) — 2 việc còn mở /")
    assert all(h.endswith("`)") for h in layer_headings)
    layers_in = [h.rsplit("`", 2)[1] for h in layer_headings]
    assert set(layers_in) <= set(LAYERS)
    # within each owner block the layers appear in report order
    for owner_block in text.split("\n## ")[1:]:
        mine = [h.rsplit("`", 2)[1] for h in owner_block.splitlines() if h.startswith("### ")]
        assert mine == sorted(mine, key=LAYERS.index)
    # the same doc renders byte-identical
    doc = _assess(worker, ctx, sources)
    assert report_markdown(doc) == report_markdown(json.loads(json.dumps(doc)))


def test_gap_vocabulary_is_closed():
    for bad in ({"layer": "nope"}, {"owner": "nobody"}, {"status": "maybe"}, {"subject": ""}):
        fields = {"layer": "tool", "owner": "mcp_team", "status": "ok", "step": None,
                  "subject": "x", "evidence": "e", "fix_hint": "f", **bad}
        with pytest.raises(ValueError):
            Gap(**fields)


# ── R-4: --db and --endpoints give the same gaps on the same data (needs PG) ──


@pytest.fixture
def db(pg_store, monkeypatch):
    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: pg_store)
    return pg_store


def _seed_registry(store) -> None:
    """One enabled aegis ``mcp_servers`` row + one credential per tenant, and the
    ``inside``-free endpoint of the ready pack's server: ``ready`` then ``verified``."""
    from services.runtime.tools import mcp_endpoints as reg

    with store._conn() as conn:
        with conn.cursor() as cur:
            for tenant in TENANTS:
                cur.execute(
                    "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, "
                    " base_url, token_strategy, delegation_level, transport) "
                    "VALUES (%s, %s, %s, 'Jira', 'https://jira-ci.example.com', "
                    " 'skill_owner_secret', 'L0', 'aegis')", (f"mcps_rd_{tenant}", tenant, SK))
                cur.execute(
                    "INSERT INTO mcp_credentials (id, tenant_id, owner_sub, server_key, "
                    " vault_ref, expires_at, consent_at, consent_text_version, created_by) "
                    "VALUES (%s, %s, 'owner.sub', %s, 'vault-ref', NOW() + interval '1 day', "
                    " NOW(), 'consent-v1', 'owner.sub')", (f"c_rd_{tenant}", tenant, SK))
        conn.commit()
        reg.upsert_endpoint(conn, server_key=SK, environment="ci", actor="b.owner",
                            fields={"base_url": "https://jira-ci.example.com",
                                    "auth_method": "pat",
                                    "credential_headers": "X-Jira-Token, X-Confluence-Token",
                                    "test_account": "svc.agentos", "rate_limit": "60/phút"})
        reg.verify_endpoint(conn, server_key=SK, environment="ci", actor="b.owner")


def test_db_and_endpoints_export_give_the_same_gaps(db, ctx, worker, mock_fixtures, tmp_path,
                                                    monkeypatch):
    """R-4: the live snapshot (``--db``) and the file ``import_mcp_endpoints.py --export``
    writes from the SAME database are one shape ⇒ one gap set (and the ready pack is 0)."""
    _seed_registry(db)
    monkeypatch.setenv("AGENTOS_PLATFORM_ENVIRONMENT", "ci")
    importer = importlib.import_module("import_mcp_endpoints")
    export = tmp_path / "export.json"
    importer.write_export(export)
    assert "://" not in export.read_text(encoding="utf-8")
    live = _repo_sources(sources_from_db())
    file = _repo_sources(sources_from_file(export))
    assert live.endpoints_origin == "db" and file.endpoints_origin == "file"
    assert live.environment == file.environment == "ci"
    doc_db, doc_file = _assess(worker, ctx, live), _assess(worker, ctx, file)
    assert doc_db["gaps"] == doc_file["gaps"]
    assert doc_db["summary"]["exit"] == doc_file["summary"]["exit"] == 0
    assert doc_db["sources"]["endpoints"] == "db"


def test_db_without_a_postgres_url_fails_loud(monkeypatch):
    monkeypatch.setenv("AGENTOS_DB_URL", "sqlite:///never.db")
    with pytest.raises(RuntimeError, match="postgresql://"):
        sources_from_db()


def test_cli_db_that_cannot_connect_is_4_and_never_prints_the_dsn(capsys, monkeypatch):
    """``--db`` against an unreachable PostgreSQL is an unreadable source (exit 4, AD-5),
    not a traceback; the message names the error class, never the DSN/host."""
    monkeypatch.setenv("AGENTOS_DB_URL", "postgresql://u:p@127.0.0.1:1/none")
    assert wf_readiness.main(["--pack", str(FIX / "worker-ready.json"), "--db"]) == 4
    err = capsys.readouterr().err
    assert "cannot connect to AGENTOS_DB_URL (OperationalError)" in err
    assert "127.0.0.1" not in err and "u:p" not in err
