"""Per-system MCP tool contract spec (``docs/integrations/_tools/build_mcp_tool_contracts.py``):
every tool an AMS/HR worker pack calls is specified, every input field of its contract fixture
is in its input table, every output field a later step reads is marked "AgentOS dùng", and the
build is deterministic + the committed HTML is current.

The expectations are recomputed here from the packs and fixtures with a deliberately simple
reader (not the builder's own walk). Pure: no database, no network."""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "docs" / "integrations" / "_tools"
sys.path.insert(0, str(TOOLS))
import build_mcp_tool_contracts as builder  # noqa: E402
import dwf_catalog  # noqa: E402  (on sys.path via the builder)

PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
HTML = ROOT / "docs" / "integrations" / "mcp-tool-contracts.html"


class _Sections(HTMLParser):
    """section[data-tool] → {"via", "inputs": set, "fields": {name: used}}; plus all text."""

    def __init__(self) -> None:
        super().__init__()
        self.sections: dict[str, dict] = {}
        self.cur: dict | None = None
        self.text: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "section" and "data-tool" in a:
            self.cur = {"via": a.get("data-via") or "", "inputs": set(), "fields": {}}
            self.sections[a["data-tool"]] = self.cur
        elif tag == "tr" and self.cur is not None:
            if "data-input" in a:
                self.cur["inputs"].add(a["data-input"])
            if "data-field" in a:
                self.cur["fields"][a["data-field"]] = a.get("data-used") == "1"

    def handle_endtag(self, tag):
        if tag == "section":
            self.cur = None

    def handle_data(self, data):
        self.text.append(data)


@pytest.fixture(scope="module")
def rendered() -> str:
    text, _totals = builder.render()
    return text


@pytest.fixture(scope="module")
def doc(rendered) -> _Sections:
    parser = _Sections()
    parser.feed(rendered)
    return parser


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _fixtures() -> dict[tuple[str, str], dict]:
    out = {}
    for path in sorted(FIXTURES.glob("*.json")):
        d = _load(path)
        out.update({(d["server_key"], t["name"]): t for t in d["tools"]})
    return out


def _library() -> dict[str, dict]:
    return {s["skill_id"]: s for p in sorted(PACKS.glob("library-*.json"))
            for s in _load(p)["skills"]}


def _worker_packs() -> list[dict]:
    return [_load(p) for p in sorted(PACKS.glob("ams-*.json")) + sorted(PACKS.glob("hr-*.json"))]


def _step_tools(step: dict, lib: dict) -> set[tuple[str, str]]:
    skill = lib.get((step.get("skill_ref") or {}).get("skill_id"))
    if skill and skill.get("mcp_server"):
        return {(skill["mcp_server"], t) for t in skill["tools"]}
    ops = ((step.get("config") or {}).get("skill_spec") or {}).get("operations", [])
    return {(o["params"]["server"], o["params"]["tool"]) for o in ops
            if (o.get("params") or {}).get("source") == "mcp"}


def _flows(pack: dict) -> list[dict]:
    return pack.get("workflows") or [pack["workflow"]]


def _used_tools() -> set[tuple[str, str]]:
    lib, out = _library(), set()
    for pack in _worker_packs():
        for flow in _flows(pack):
            for step in flow["definition"]["steps"]:
                out |= _step_tools(step, lib)
        for srv in pack.get("mcp_servers", []):
            out |= {(srv["server_key"], t) for t in srv.get("allow_tools", [])}
    return out


def _sections_for(doc: _Sections, server: str, tool: str) -> list[dict]:
    return [s for key, s in doc.sections.items()
            if key == f"{server}.{tool}" or (s["via"] == server and key.endswith(f".{tool}"))]


def test_every_pack_tool_is_specified(doc):
    text = " ".join(doc.text)
    missing = []
    for server, tool in sorted(_used_tools()):
        if _sections_for(doc, server, tool):
            continue
        # external SaaS / already-on-aegis servers are listed (not specified) in Phụ lục C
        if not (server in text and tool in text):
            missing.append(f"{server}.{tool}")
    assert not missing, missing
    assert len(doc.sections) >= 90


def test_every_fixture_input_field_is_in_the_input_table(doc):
    fixtures, gaps = _fixtures(), []
    for key, section in doc.sections.items():
        server, tool = key.split(".", 1)
        contract = fixtures.get((server, tool)) or fixtures[(section["via"], tool)]
        props = (contract.get("input_schema") or {}).get("properties") or {}
        gaps += [f"{key}.{n}" for n in props if n not in section["inputs"]]
    assert not gaps, gaps


def _aegis_delivered() -> set[str]:
    """Servers aegis ALREADY serves: their mock is aegis-shaped (the wire publishes no
    annotations — Higress), so they are dialled direct and are no contract to request."""
    from tools import mcp_mock

    return {k for k in mcp_mock.server_keys()
            if not mcp_mock.wire_of(mcp_mock.load_fixture(k))["annotations"]}


def test_every_downstream_read_field_is_marked_used(doc):
    lib, fixtures = _library(), _fixtures()
    expected: dict[tuple[str, str], set[str]] = defaultdict(set)
    for pack in _worker_packs():
        for flow in _flows(pack):
            steps = flow["definition"]["steps"]
            for step in steps:
                for server, tool in _step_tools(step, lib):
                    props = set((fixtures[(server, tool)].get("output_schema") or {})
                                .get("properties") or {})
                    others = json.dumps([s for s in steps if s["id"] != step["id"]],
                                        ensure_ascii=False)
                    refs = set(re.findall(rf"\b{re.escape(step['id'])}\.(\w+)", others))
                    expected[(server, tool)] |= refs & props
    assert sum(len(v) for v in expected.values()) > 50   # the packs really read outputs
    wrong = []
    for (server, tool), fields in sorted(expected.items()):
        if dwf_catalog.ZONE.get(server) == "external":   # external gateway, not an aegis ask
            continue
        if server in _aegis_delivered():   # aegis already serves it (lc-leave…), not an ask
            continue
        sections = _sections_for(doc, server, tool)
        assert sections, f"{server}.{tool} has no section"
        for section in sections:
            wrong += [f"{server}.{tool}.{f}" for f in sorted(fields)
                      if not section["fields"].get(f)]
    assert not wrong, wrong


def test_direct_transport_shows_fixture_evidence_without_claiming_deployment(rendered):
    appendix = rendered.split('id="out"', 1)[1]
    assert "Đã có trên aegis CI" not in appendix
    assert "Chưa ghi nhận ngày đối chiếu hợp đồng" in appendix


def test_build_is_deterministic_and_committed_file_is_current(rendered, tmp_path):
    out = tmp_path / "a.html"
    assert builder.main(["--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == rendered
    assert HTML.read_text(encoding="utf-8") == rendered, (
        "docs/integrations/mcp-tool-contracts.html is stale — rerun the builder")
