"""``secret_patterns`` mirrors the commit gate's strong class byte-for-byte (no drift),
and the sheet contract is the one the importer reads (no DB)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from services.runtime.tools.secret_patterns import STRONG_PATTERNS, secret_pattern_name

ROOT = Path(__file__).resolve().parents[2]


def _shell_patterns() -> tuple[dict[str, str], list[str]]:
    text = (ROOT / "scripts" / "secret-scan.sh").read_text()
    defs = dict(re.findall(r"^(RE_[A-Z_]+)='([^']*)'$", text, flags=re.M))
    strong = re.search(r'^RE_STRONG="([^"]+)"$', text, flags=re.M).group(1)
    return defs, [m[2:-1] if m.startswith("${") else m[1:] for m in strong.split("|")]


def test_strong_class_matches_secret_scan_sh():
    defs, members = _shell_patterns()
    assert list(STRONG_PATTERNS) == members
    for name in members:
        assert STRONG_PATTERNS[name] == defs[name], name


@pytest.mark.parametrize("value", ["svc.agentos", "agentos@frt.vn", "60/phút",
                                   "Hệ thống chưa có CI, dùng UAT", "https://jira.example.com"])
def test_ordinary_values_pass(value):
    assert secret_pattern_name(value) is None


def test_credential_shapes_are_named_not_echoed():
    value = "AK" + "IA" + "ABCDEFGHIJKLMNOP"
    assert secret_pattern_name(value) == "RE_AWS"
    assert secret_pattern_name("pass" + "word=abc") == "password_cue"


def test_sheet_contract_is_shared_with_the_registry():
    import sys
    sys.path.insert(0, str(ROOT / "docs" / "integrations" / "_tools"))
    import mcp_endpoint_sheet as sheet

    from services.runtime.tools import mcp_endpoints as reg
    assert sheet.SHEET_NAME == "Môi trường"
    assert sheet.COLUMNS[:2] == ("server_key", "environment")
    assert set(sheet.FIELD_COLUMNS) <= set(reg.EDITABLE)
    assert sheet.ENVIRONMENTS == reg.ENVIRONMENTS and sheet.AUTH_METHODS == reg.AUTH_METHODS
    assert set(sheet.HELP) == set(sheet.COLUMNS)
