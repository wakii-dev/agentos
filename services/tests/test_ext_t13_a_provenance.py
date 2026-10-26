"""mcp-external-gateway T-13 A9 — provenance lineage sees every ref; a flat ref near
external data is refused.

* every step-qualified ref of a ``${a || read.x}`` expression counts (not only the first);
* a WRITE on an external server, or any write downstream of an external read, that uses a
  flat (non step-qualified) ``${field}`` ref is a finding when external data exists — the
  flat ref reads the blackboard, whose source cannot be proven.

Red when reverted:
  * ``_heads`` (all alternatives) → ``test_fallback_alternative_is_in_the_lineage``
  * the ``ERR_UNTRUSTED_FLAT_REF`` branch → ``test_flat_ref_on_an_exposed_write_is_refused``
"""
from __future__ import annotations

from services.runtime.tools.mcp_provenance import (
    ERR_UNTRUSTED_FLAT_REF, ERR_UNTRUSTED_WRITE, untrusted_lineage, untrusted_write_findings,
)

ZONES = {"vendor": "external", "erp": "internal"}


def zone_of(server: str):
    return ZONES.get(server)


def _mcp(step_id: str, server: str, effects: str, arguments=None, **extra) -> dict:
    return {"id": step_id, "type": "activity", "activity": "mcp_call",
            "inputs": {"step_id": step_id, "server": server, "tool": "t",
                       "compiled_effects": effects, "arguments": arguments or {}},
            "mcp_for": {"op_kind": "tool_call" if effects == "write" else "fetch"}, **extra}


def _approval(step_id: str, *parents: str) -> dict:
    return {"id": step_id, "type": "approval", "depends_on": list(parents)}


def test_fallback_alternative_is_in_the_lineage():
    definition = {"steps": [
        _mcp("read", "vendor", "read"),
        _mcp("local", "erp", "read"),
        _mcp("write", "erp", "write", {"note": "${local.x || read.comments.0.text}"}),
    ]}
    assert untrusted_lineage(definition, "write", zone_of) == ("read",)
    literal = {"steps": [_mcp("read", "vendor", "read"),
                         _mcp("write", "erp", "write", {"n": "${read.x || 'mặc định'}"})]}
    assert untrusted_lineage(literal, "write", zone_of) == ("read",)


def test_flat_ref_on_an_exposed_write_is_refused():
    # downstream of an external read, approved after it — but the value is a flat ref
    downstream = {"steps": [
        _mcp("read", "vendor", "read"),
        _approval("ok", "read"),
        _mcp("write", "erp", "write", {"note": "${text}"}, depends_on=["ok"]),
    ]}
    [finding] = untrusted_write_findings(downstream, zone_of)
    assert finding.code == ERR_UNTRUSTED_FLAT_REF and finding.sources == ("read",)
    assert ERR_UNTRUSTED_FLAT_REF in finding.message

    # a write ON the external server, not in the read's lineage (parallel branch)
    parallel = {"steps": [
        _mcp("read", "vendor", "read"),
        _approval("ok"),
        _mcp("post", "vendor", "write", {"text": "${comments}"}, depends_on=["ok"]),
    ]}
    codes = [f.code for f in untrusted_write_findings(parallel, zone_of)]
    assert codes == [ERR_UNTRUSTED_FLAT_REF]


def test_step_qualified_refs_and_unexposed_flat_refs_pass():
    qualified = {"steps": [
        _mcp("read", "vendor", "read"),
        _approval("ok", "read"),
        _mcp("write", "vendor", "write", {"text": "${read.text}"}, depends_on=["ok"]),
    ]}
    assert untrusted_write_findings(qualified, zone_of) == []
    internal_only = {"steps": [
        _mcp("read", "erp", "read"),
        _mcp("write", "erp", "write", {"note": "${text}"}, depends_on=["read"]),
    ]}
    assert untrusted_write_findings(internal_only, zone_of) == []
    lone_external_write = {"steps": [
        _approval("ok"),
        _mcp("post", "vendor", "write", {"text": "${draft}"}, depends_on=["ok"]),
    ]}
    assert untrusted_write_findings(lone_external_write, zone_of) == []


def test_the_approval_finding_is_unchanged():
    no_gate = {"steps": [
        _mcp("read", "vendor", "read"),
        _mcp("write", "erp", "write", {"note": "${read.x}"}, depends_on=["read"]),
    ]}
    [finding] = untrusted_write_findings(no_gate, zone_of)
    assert finding.code == ERR_UNTRUSTED_WRITE
