"""MCP endpoint requirements for the external teams (``docs/integrations/_tools/
build_mcp_requirements.py``): every tool a library definition calls is asked for (or is a
recorded deferral), nothing deferred is asked for, the "Môi trường" sheet round-trips
through ``scripts/import_mcp_endpoints.py``'s parse path + the registry's ONE row rule,
and the builder is deterministic. Pure: no database, no network."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "docs" / "integrations" / "_tools"
sys.path.insert(0, str(TOOLS))
import build_mcp_requirements as builder  # noqa: E402
import mcp_endpoint_sheet as sheet  # noqa: E402

from services.runtime.tools import mcp_endpoints as reg  # noqa: E402

PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"


def _importer():
    spec = importlib.util.spec_from_file_location(
        "import_mcp_endpoints", ROOT / "scripts" / "import_mcp_endpoints.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # @dataclass resolves its module by name
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("mcpreq")
    assert builder.main(["--out-dir", str(out)]) == 0
    return out


def _sheet(path: Path, name: str) -> list[tuple]:
    return list(load_workbook(path, read_only=True)[name].iter_rows(values_only=True))


def _pairs(rows: list[tuple]) -> set[tuple[str, str]]:
    return {(r[0], r[1]) for r in rows[1:] if r[0]}


def _library_tools() -> set[tuple[str, str]]:
    out = set()
    for path in sorted(PACKS.glob("library-*.json")):
        for skill in json.loads(path.read_text(encoding="utf-8"))["skills"]:
            if skill.get("mcp_server"):
                out |= {(skill["mcp_server"], t) for t in skill["tools"]}
    return out


def test_every_library_tool_is_asked_for_or_recorded_as_deferred(built):
    xlsx = built / builder.XLSX_NAME
    asked, deferred = _pairs(_sheet(xlsx, "Tools")), _pairs(_sheet(xlsx, "Không làm đợt này"))
    alias = builder.aliases()
    lib = _library_tools()
    assert lib, "no library definition calls an MCP tool — wrong pack dir?"
    # an alias (dispatch router) is served by every one of its targets
    needed = {(target, t) for s, t in lib for target in alias.get(s, [s])}
    external_pairs = _pairs(_sheet(xlsx, "Hệ thống ngoài"))
    assert sorted(f"{s}.{t}" for s, t in needed
                  if (s, t) not in asked | deferred | external_pairs) == []
    # a library tool is deferred only by a recorded decision (AgentOS-provided system)
    assert {(s, t) for s, t in needed if (s, t) in deferred} == {
        (s, t) for s, t in needed if s in builder.cat.PROVIDERS}
    # S3i-gen: an external-zone tool is listed apart (external MCP gateway), never asked
    external = _pairs(_sheet(xlsx, "Hệ thống ngoài"))
    assert {(s, t) for s, t in needed if builder.cat.ZONE.get(s) == "external"} == external
    assert external and external.isdisjoint(asked)


def test_no_deferred_tool_is_asked_for(built):
    xlsx = built / builder.XLSX_NAME
    asked, deferred = _pairs(_sheet(xlsx, "Tools")), _pairs(_sheet(xlsx, "Không làm đợt này"))
    assert asked and asked.isdisjoint(deferred)
    assert ("survey-tool", "list_responses") in deferred          # B 2026-10-25
    assert {s for s, _ in asked}.isdisjoint(builder.cat.PROVIDERS)
    assert {s for s, _ in asked}.isdisjoint(builder.aliases())    # alias has no endpoint
    human = {(s[0], t[0]) for s in builder.cat.SERVERS for t in s[4] if t[2].startswith("L4")}
    assert human and human <= deferred and human.isdisjoint(asked)
    external = {r[0] for r in _sheet(xlsx, "Không làm đợt này")[1:]}
    assert "carrier-portals" in external                           # no API: device replay
    # S3i-gen (B 2026-10-25): FPTShop Web/App is FRT's own system — asked of its team
    # (planned); Facebook is behind the external MCP gateway — its own sheet, not an ask
    assert "fptshop-web" in {s for s, _ in asked} and "facebook" not in external
    assert {s for s, _ in _pairs(_sheet(xlsx, "Hệ thống ngoài"))} == {"facebook"}
    # no endpoint in what is asked: a URL with a host. #1888 (ca9bc9b8): jira_add_attachment's
    # contract names the platform's file reference «minio://…» (a scheme, no host) — not one
    assert not [c for r in _sheet(xlsx, "Tools") for c in r
                if re.search(r"[A-Za-z][A-Za-z0-9+.-]*://[A-Za-z0-9\[]", str(c))]


def test_write_tools_carry_idempotency_and_contract_schema(built):
    rows = _sheet(built / builder.XLSX_NAME, "Tools")
    head = rows[0]
    col = {h: head.index(h) for h in head}
    for r in rows[1:]:
        srv, tool = r[0], r[1]
        contract = next(t for t in json.loads((FIXTURES / f"{srv}.json").read_text(
            encoding="utf-8"))["tools"] if t["name"] == tool)
        is_write = contract["effects"] == "write"
        assert (r[col["Đọc / Ghi"]] == "Ghi") is is_write
        assert ("Idempotency-Key" in r[col["Chống ghi trùng"]]) is is_write
        call = json.loads(r[col["Ví dụ lời gọi (dữ liệu giả)"]])
        assert call["name"] == tool
        assert set(contract["input_schema"].get("required", [])) <= set(call["arguments"])
    scoped = [r for r in rows[1:] if r[col["Đối số phạm vi đơn vị"]] != "—"]
    assert [(r[0], r[1]) for r in scoped] == [("ssc", "search_tickets")]
    assert "company_code" in scoped[0][col["Đối số phạm vi đơn vị"]]


def test_environment_sheet_round_trips_through_the_importer(built, tmp_path):
    src = built / builder.XLSX_NAME
    imp = _importer()
    systems = {r[0] for r in _sheet(src, "Hệ thống")[1:]}
    blank = imp.read_sheet(src)                     # as shipped: identity cells only
    assert {(r.server_key, r.environment) for r in blank} == {
        (s, e) for s in systems for e in sheet.ENVIRONMENTS}
    assert all(not any(r.fields.values()) for r in blank)
    known = {p.stem for p in FIXTURES.glob("*.json")}
    assert systems <= known                         # importer's known_server_keys ⊇ these

    wb = load_workbook(src)
    ws = wb[sheet.SHEET_NAME]
    head = [c.value for c in ws[1]]
    assert tuple(head) == sheet.COLUMNS and ws.cell(2, 1).value == sheet.HELP["server_key"]
    filled = {}
    for row in ws.iter_rows(min_row=3):
        cell = {h: c for h, c in zip(head, row)}
        srv, env = cell["server_key"].value, cell["environment"].value
        if env == "uat":
            cell["base_url"].value = f"https://{srv}-uat.example.com/api"
            cell["auth_method"].value = "pat"
            cell["credential_headers"].value = "X-System-Token"
            cell["test_account"].value = "svc.agentos"
            cell["rate_limit"].value = "60/phút"
        elif env == "ci":
            cell["cross_env_of"].value = "uat"
            cell["notes"].value = "chưa có môi trường ci, dùng uat"
        filled[(srv, env)] = env
    path = tmp_path / "filled.xlsx"
    wb.save(path)

    rows = imp.read_sheet(path)
    assert {(r.server_key, r.environment) for r in rows} == set(filled)
    for r in rows:                                  # the registry's ONE row rule
        clean = reg.normalize(r.fields, server_key=r.server_key, environment=r.environment)
        if r.environment == "uat":
            assert clean["base_url"].startswith("https://") and clean["auth_method"] == "pat"
            assert clean["credential_headers"] == ["X-System-Token"]
        if r.environment == "ci":
            assert clean["cross_env_of"] == "uat" and not clean.get("base_url")


def test_builder_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    assert builder.main(["--out-dir", str(a)]) == 0
    assert builder.main(["--out-dir", str(b)]) == 0
    for name in (builder.XLSX_NAME, builder.HTML_NAME):
        assert (a / name).read_bytes() == (b / name).read_bytes(), name


def test_implicit_download_does_not_hide_a_direct_workflow_use(monkeypatch):
    original = builder._workflow_use

    def workflow_use(lib):
        uses = original(lib)
        uses[("inside", "download_file")].add("wf_direct_download")
        return uses

    monkeypatch.setattr(builder, "_workflow_use", workflow_use)
    system = next(row for row in builder.build_model().systems if row.key == "inside")
    tool = next(row for row in system.tools if row.name == "download_file")
    assert "wf_direct_download" in tool.workflows
    assert not tool.implicit_of


def test_real_log_servers_are_not_treated_as_dispatch_aliases():
    aliases = builder.aliases()
    assert sorted(aliases["rsa-by-project"]) == ["rsa-ecom", "rsa-ict", "rsa-pharmacy", "rsa-vaccine"]
    assert "vac-log-read" not in aliases and "vac-log-errors" not in aliases


def test_html_is_self_contained_and_matches_the_workbook(built):
    page = (built / builder.HTML_NAME).read_text(encoding="utf-8")
    assert "prefers-color-scheme:dark" in page and "<script" not in page
    assert "http://" not in page and "https://" not in page   # no external dependency
    for srv, tool in _pairs(_sheet(built / builder.XLSX_NAME, "Tools")):
        assert f"<code>{tool}</code>" in page, f"{srv}.{tool}"


def test_a_download_tool_named_by_an_asked_tool_is_asked(built):
    xlsx = built / builder.XLSX_NAME
    asked, deferred = _pairs(_sheet(xlsx, "Tools")), _pairs(_sheet(xlsx, "Không làm đợt này"))
    contracts = builder._contracts()
    named = {(srv, dl) for srv, tool in asked
             for dl in builder.download_tools((contracts.get((srv, tool)) or {})
                                              .get("output_schema") or {})
             if (srv, dl) in contracts}
    assert ("inside", "download_file") in named
    assert sorted(named - asked) == []
    assert named & deferred == set()
    assert ("survey-tool", "download_file") in deferred   # nothing asked names it


def test_download_tools_walks_nested_schemas():
    schema = dict(properties=dict(
        rows=dict(items=dict(properties=dict(file={"x-agentos-download-tool": "download_file"}))),
        att=dict(anyOf=[{"x-agentos-download-tool": "fetch_attachment"}])))
    assert builder.download_tools(schema) == {"download_file", "fetch_attachment"}
    assert builder.download_tools(dict(properties=dict(a=dict(type="string")))) == set()
