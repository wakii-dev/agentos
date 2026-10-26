"""mcp-external-gateway T-13 finding E1 — pack_lint knows external-zone contract tools.

Offline (no DB). An external-zone server whose tool contract (``tools/mcp_mock/fixtures``,
``"zone": "external"``) has no hand-written ``dwf_catalog`` row is resolved from the
contract: effect from ``readOnlyHint`` (``mcp_catalog_levels.label_from_annotations``),
level from ``derived_level``, zone external ⇒ an external WRITE is floored at L3 by
``gate_level`` and needs an approval ancestor. Catalog rows stay authoritative; a server
known to neither source is still "not in the MCP catalog".
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from _pack_lint_context import build_context  # noqa: E402
from _pack_lint_workflow import check_approvals, effective_level  # noqa: E402

EXT = "zalo-oa"   # an external-zone contract with no dwf_catalog row
EXTERNAL_PACK = ROOT / "scripts" / "e2e" / "fixtures" / "external"


@pytest.fixture(scope="module")
def ctx():
    return build_context()


def _step(sid, server, tool, depends_on=()):
    return {"id": sid, "type": "skill", "activity": "mcp_call", "depends_on": list(depends_on),
            "inputs": {"server": server, "tool": tool}}


def test_external_contract_tool_without_catalog_row_resolves(ctx):
    cat = ctx.catalog
    assert (EXT, "send_cs_message") not in cat.TOOL_EFFECT      # no hand-written row
    assert cat.tool_row(EXT, "send_cs_message") == ("write", "L3")
    assert cat.tool_row(EXT, "list_followers") == ("read", "L0")
    assert cat.gate_level(EXT, "send_cs_message") == "L3"
    assert cat.gated_writes({EXT: ["send_cs_message", "list_followers"]}) == [
        f"{EXT}.send_cs_message"]


def test_unknown_server_or_tool_resolves_to_nothing(ctx):
    assert ctx.catalog.tool_row("no-such-server", "x") is None
    assert ctx.catalog.tool_row(EXT, "no_such_tool") is None
    # an INTERNAL contract never stands in for a catalog row (catalog is the authority there)
    assert ctx.catalog.tool_row("pos", "no_such_tool") is None


def test_external_contract_write_is_floored_at_l3(ctx, monkeypatch):
    """A contract write declared below L3 (non-destructive notice) is still gated at L3."""
    monkeypatch.setattr(ctx.catalog, "contract_row", lambda s, t: ("write", "L2"))
    assert ctx.catalog.gate_level(EXT, "send_cs_message") == "L3"


def test_catalog_row_stays_authoritative(ctx, monkeypatch):
    cat = ctx.catalog
    monkeypatch.setitem(cat.TOOL_EFFECT, (EXT, "send_cs_message"), cat.W)
    monkeypatch.setitem(cat.TOOL_LEVEL, (EXT, "send_cs_message"), "L4")
    assert cat.tool_row(EXT, "send_cs_message") == ("write", "L4")
    assert cat.gate_level(EXT, "send_cs_message") == "L4"


def test_lint_refuses_external_contract_write_without_approval(ctx):
    found = check_approvals({"steps": [_step("s1", EXT, "send_cs_message")]}, ctx, "$.wf")
    assert [f.check for f in found] == ["approval"]
    assert "not in the MCP catalog" not in found[0].message
    assert "L3" in found[0].message


def test_lint_accepts_external_contract_write_after_approval(ctx):
    d = {"steps": [{"id": "ok", "type": "approval"},
                   _step("s1", EXT, "send_cs_message", depends_on=["ok"])]}
    assert check_approvals(d, ctx, "$.wf") == []


def test_lint_still_reports_unknown_server(ctx):
    found = check_approvals({"steps": [_step("s1", "no-such-server", "x")]}, ctx, "$.wf")
    assert len(found) == 1 and "not in the MCP catalog" in found[0].message


def test_external_contract_write_raises_effective_level(ctx):
    pack = {"worker": {"delegation_level": 1}}
    assert effective_level(pack, [{"steps": [_step("s1", EXT, "send_cs_message")]}], ctx) == 3


def test_external_e2e_pack_has_no_unknown_tool_findings():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "pack_lint.py"),
         str(EXTERNAL_PACK / "pack.json"), "--library", str(EXTERNAL_PACK / "library.json")],
        cwd=ROOT, capture_output=True, text=True, check=False)
    assert "not in the MCP catalog" not in proc.stdout, proc.stdout
