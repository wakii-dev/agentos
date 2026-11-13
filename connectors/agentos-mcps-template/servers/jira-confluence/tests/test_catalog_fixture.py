"""Contract pins (spec mcp-enabler R-9, T-3/T-8): the platform mock fixture IS this
catalog (byte-equal), and the tool set + read/write split match the spec catalog
``docs/specs/_tools/dwf_catalog.py`` SERVERS["jira-confluence"]. Both files live in the
agentos repo; once this template is its own repo (``agentos-mcps``) they are skipped."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import server as jc

AGENTOS = Path(__file__).resolve().parents[5]
FIXTURE = AGENTOS / "tools" / "mcp_mock" / "fixtures" / "jira-confluence.json"
SPEC_CATALOG = AGENTOS / "docs" / "specs" / "_tools" / "dwf_catalog.py"
IN_AGENTOS = (AGENTOS / "services").is_dir()


@pytest.mark.skipif(not IN_AGENTOS, reason="not inside the agentos repo")
def test_mock_fixture_is_byte_equal_to_the_catalog():
    assert FIXTURE.read_bytes() == jc.CATALOG_PATH.read_bytes()


def _spec_tools() -> dict[str, tuple[str, str]]:
    """name → (effects, delegation_level) from the spec catalog (level "L0 (PII)" → "L0")."""
    spec = importlib.util.spec_from_file_location("dwf_catalog", SPEC_CATALOG)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    server_key = json.loads(jc.CATALOG_PATH.read_text(encoding="utf-8"))["server_key"]
    (entry,) = [s for s in mod.SERVERS if s[0] == server_key]
    return {name: (effects, level.split()[0]) for name, effects, level, *_ in entry[4]}


@pytest.mark.skipif(not IN_AGENTOS, reason="not inside the agentos repo")
def test_tools_effects_and_levels_match_the_spec_catalog():
    """Source of truth = docs/specs/_tools/dwf_catalog.py SERVERS[<server_key>]: same tool
    names, same read/write effects, same delegation_level — any drift is red."""
    raw = json.loads(jc.CATALOG_PATH.read_text(encoding="utf-8"))
    ours = {t["name"]: (t["effects"], t["delegation_level"]) for t in raw["tools"]}
    assert ours == _spec_tools()


def test_governance_fields_present():
    """Every tool carries the fields the mock seed needs (tools/mcp_mock._POLICY_FIELDS)."""
    for t in json.loads(jc.CATALOG_PATH.read_text(encoding="utf-8"))["tools"]:
        assert t["delegation_level"] in ("L0", "L1", "L2", "L3", "L4", "L5"), t["name"]
        assert t["idempotency"] in ("none", "run_step"), t["name"]
        assert (t["effects"] == "read") == (t["delegation_level"] == "L0"), t["name"]


def test_catalog_declares_the_headers_the_server_reads():
    """``catalog.credential_headers`` (which the platform mock enforces, so the PAT
    passthrough through the gateway is provable on kind) == ``credentials.CREDENTIAL_HEADERS``."""
    import credentials

    raw = json.loads(jc.CATALOG_PATH.read_text(encoding="utf-8"))
    assert tuple(raw["credential_headers"]) == credentials.CREDENTIAL_HEADERS
