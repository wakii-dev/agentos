"""pack_lint ``display_label`` (GitLab #1661): an MCP server's ``display_name`` is the
label "Kết nối của tôi" shows, so it is a short product name with no catalog note.
Offline (no DB, no network) — the same harness as ``test_dwf_pack_lint.py``.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
FIX = ROOT / "services" / "tests" / "fixtures" / "pack_lint"
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
sys.path.insert(0, str(SCRIPTS))

import pack_lint  # noqa: E402
from _pack_lint_context import build_context  # noqa: E402
from _pack_lint_labels import MAX_LABEL_CHARS, check_display_labels, label_problem  # noqa: E402


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _tool_module(name: str):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "docs" / "specs" / "_tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("label", [
    "Jira + Confluence — server MCP của AgentOS, code port/copy từ AI Context Engine (AIN)",
    "Facebook (bài viết, comment — API chính thức qua MCP gateway ngoài, đang lên kế hoạch)",
    "Hệ thống tiền lương / C&B (tên chưa nêu)",
    "Jira (aegis, đọc)",
    "x" * (MAX_LABEL_CHARS + 1),
])
def test_internal_or_long_labels_are_flagged(label):
    assert label_problem(label)


@pytest.mark.parametrize("label", ["Jira + Confluence", "Facebook", "Inside — xem nghỉ phép", ""])
def test_product_names_pass(label):
    assert label_problem(label) is None


def test_lint_pack_reports_a_noted_label():
    pack = copy.deepcopy(_load(FIX / "worker-good.json"))
    pack.setdefault("mcp_servers", []).append(
        {"server_key": "x-sys", "display_name": "Hệ thống X (đang lên kế hoạch)"})
    found = [f for f in check_display_labels(pack, None) if f.check == "display_label"]
    assert [f.where for f in found] == [f"$.mcp_servers[{len(pack['mcp_servers']) - 1}].display_name"]
    assert "display_label" in {f.check for f in pack_lint.lint_pack(pack, build_context())}


def test_every_shipped_pack_has_end_user_labels():
    files = sorted(PACKS.rglob("*.json"))
    assert files
    bad = {str(f.relative_to(PACKS)): [x.message for x in check_display_labels(_load(f), None)]
           for f in files}
    assert {k: v for k, v in bad.items() if v} == {}


def test_catalog_labels_are_end_user_labels_and_notes_name_real_servers():
    catalog = _tool_module("dwf_catalog")
    notes = _tool_module("dwf_server_notes").SERVER_NOTES
    assert [(s[0], label_problem(s[1])) for s in catalog.SERVERS if label_problem(s[1])] == []
    assert notes and set(notes) <= set(catalog.SERVER_INDEX)
