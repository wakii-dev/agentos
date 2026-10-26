"""mcp-external-gateway T-9 — zone in the factory catalog + pack_lint (R-8).

Offline (no DB): ``dwf_catalog.ZONE`` / ``zone_of`` / ``gate_level``; an external-zone
WRITE is gated at L3 whatever its catalog level (template rows AND pack steps — one rule,
``gated_writes``); a workflow calling an external-zone tool must declare ``data_purpose``
+ ``data_classes``; catalog zone and contract zone must agree; the INTERNAL gateway values
may register no external-zone server (``pack_lint --gateway-values``).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from _pack_lint_context import build_context  # noqa: E402
from _pack_lint_workflow import check_approvals  # noqa: E402
from _pack_lint_zone import check_internal_gateway, check_zone, zone_of  # noqa: E402

EXT = "meta-pages"          # an external-zone contract (tools/mcp_mock/fixtures, zone external)
GATEWAY_LOCAL = ROOT / "infra" / "helm" / "agentos-mcp-gateway" / "values-local.yaml"


@pytest.fixture(scope="module")
def ctx():
    return build_context()


@pytest.fixture
def ext_catalog(ctx, monkeypatch):
    """The catalog with ``meta-pages`` added the way a factory row adds a server: read +
    an L2 write (deliberately below L3, to prove the zone floor) and ZONE external."""
    cat = ctx.catalog
    monkeypatch.setitem(cat.ZONE, EXT, "external")
    for tool, effect, level in (("list_comments", cat.R, "L0"), ("reply_comment", cat.W, "L2")):
        monkeypatch.setitem(cat.TOOL_EFFECT, (EXT, tool), effect)
        monkeypatch.setitem(cat.TOOL_LEVEL, (EXT, tool), level)
    return cat


def _step(sid, server, tool, depends_on=(), type_="skill"):
    return {"id": sid, "type": type_, "activity": "mcp_call", "depends_on": list(depends_on),
            "inputs": {"server": server, "tool": tool}}


def _definition(*steps):
    return {"steps": list(steps)}


WF_OK = {"data_purpose": "Trả lời bình luận công khai trên Page", "data_classes":
         ["marketing_public"]}


# ── catalog ────────────────────────────────────────────────────────────────────


def test_catalog_zone_defaults_internal(ctx):
    cat = ctx.catalog
    assert isinstance(cat.ZONE, dict)
    assert all(z in ("internal", "external") for z in cat.ZONE.values())
    assert cat.zone_of("jira-confluence") == "internal"
    assert cat.zone_of("no-such-server") == "internal"


def test_external_write_is_floored_at_l3(ext_catalog):
    assert ext_catalog.gate_level(EXT, "reply_comment") == "L3"
    assert ext_catalog.gate_level(EXT, "list_comments") == "L0"       # reads keep theirs
    assert ext_catalog.gated_writes({EXT: ["reply_comment", "list_comments"]}) == [
        f"{EXT}.reply_comment"]
    # an internal L2 write is NOT gated (unchanged behaviour)
    assert ext_catalog.gated_writes({"mail": ["send_mail"]}) == []


def test_template_row_external_write_without_approval_is_refused(ext_catalog, monkeypatch):
    """The generator's own gate (``dwf_catalog.check_approvals``) uses the same rule."""
    row = {"wf": "WF-X", "tt": "1", "type": "action", "who": "worker", "skill": "s",
           "system": "—"}
    monkeypatch.setattr(ext_catalog, "bind", lambda s: {EXT: ["reply_comment"]})
    with pytest.raises(SystemExit) as exc:
        ext_catalog.check_approvals([row])
    assert "meta-pages.reply_comment" in str(exc.value)
    ext_catalog.check_approvals([{**row, "tt": "0", "type": "approval"}, row])  # gated: ok


# ── pack_lint: approval + data classes + zone agreement ────────────────────────


def test_lint_refuses_external_write_without_approval(ctx, ext_catalog):
    found = check_approvals(_definition(_step("s1", EXT, "reply_comment")), ctx, "$.wf")
    assert [f.check for f in found] == ["approval"]
    assert "L3" in found[0].message


def test_lint_accepts_external_write_after_approval(ctx, ext_catalog):
    d = _definition({"id": "ok", "type": "approval"},
                    _step("s1", EXT, "reply_comment", depends_on=["ok"]))
    assert check_approvals(d, ctx, "$.wf") == []
    assert check_zone(WF_OK, d, ctx, "$.wf") == []


@pytest.mark.parametrize("missing", ["data_purpose", "data_classes"])
def test_lint_refuses_external_workflow_without_classification(ctx, ext_catalog, missing):
    wf = {**WF_OK, missing: [] if missing == "data_classes" else ""}
    found = check_zone(wf, _definition(_step("s1", EXT, "list_comments")), ctx, "$.wf")
    assert [(f.check, f.where) for f in found] == [("zone", f"$.wf.{missing}")]


def test_lint_internal_workflow_needs_no_classification(ctx):
    assert check_zone({}, _definition(_step("s1", "jira-confluence", "jira_search")),
                      ctx, "$.wf") == []


def test_contract_only_external_server_counts_as_external(ctx):
    """Fail-safe: even with no catalog ZONE entry, the contract's zone wins."""
    assert ctx.catalog.zone_of(EXT) == "internal"
    assert zone_of(EXT, ctx.catalog) == "external"
    found = check_zone({}, _definition(_step("s1", EXT, "list_comments")), ctx, "$.wf")
    assert {f.where for f in found} == {"$.wf.data_purpose", "$.wf.data_classes"}


def test_lint_refuses_catalog_contract_zone_disagreement(ctx, ext_catalog, monkeypatch):
    monkeypatch.setitem(ext_catalog.ZONE, EXT, "internal")
    found = check_zone(WF_OK, _definition(_step("s1", EXT, "list_comments")), ctx, "$.wf")
    assert any("one zone per server" in f.message for f in found)


# ── pack_lint: internal gateway values ─────────────────────────────────────────


def _with_target(name: str) -> dict:
    values = yaml.safe_load(GATEWAY_LOCAL.read_text(encoding="utf-8"))
    targets = values["agentgateway-standalone"]["config"]["mcp"]["targets"]
    targets.append({"name": name, "mcp": {"host": f"http://x/{name}/mcp"}})
    return values


def test_internal_gateway_values_refuse_external_target(ctx):
    found = check_internal_gateway(_with_target(EXT), ctx.catalog)
    assert [f.check for f in found] == ["zone"] and EXT in found[0].where
    assert check_internal_gateway(_with_target("mail"), ctx.catalog) == []


def test_cli_gateway_values_exit_code(tmp_path):
    bad = tmp_path / "values.yaml"
    bad.write_text(yaml.safe_dump(_with_target(EXT)), encoding="utf-8")
    pack = ROOT / "services" / "runtime" / "workforce_seed" / "packs" / "hr-leave-request.json"
    run = [sys.executable, str(ROOT / "scripts" / "pack_lint.py"), str(pack), "--json"]
    clean = subprocess.run(run + ["--gateway-values", str(GATEWAY_LOCAL)],
                           capture_output=True, text=True, cwd=ROOT, check=False)
    dirty = subprocess.run(run + ["--gateway-values", str(bad)],
                           capture_output=True, text=True, cwd=ROOT, check=False)
    assert '"check": "zone"' not in clean.stdout
    assert dirty.returncode == 1 and '"check": "zone"' in dirty.stdout


def test_lint_pack_runs_the_zone_check_on_every_compiled_workflow(ctx, monkeypatch):
    """Wiring: ``pack_lint.lint_pack`` hands each compiled definition to ``check_zone``."""
    import json

    import pack_lint

    seen: list[str] = []
    monkeypatch.setattr(pack_lint, "check_zone",
                        lambda wf, d, c, where: seen.append(str(wf.get("id"))) or [])
    pack = json.loads((ROOT / "services" / "runtime" / "workforce_seed" / "packs" /
                       "hr-leave-request.json").read_text(encoding="utf-8"))
    pack_lint.lint_pack(pack, ctx)
    from services.runtime.workforce_seed import pack_v2

    assert seen and set(seen) <= {str(w.get("id")) for w in pack_v2.pack_workflows(pack)}
