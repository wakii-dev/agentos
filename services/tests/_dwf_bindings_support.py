"""Frozen reviewed bindings for the PURE-builder unit tests (no tests here).

``_pack_from_template_build`` binds a row to its MCP tools through the reviewed catalog
(``dwf_catalog.bind`` → ``dwf-tool-bindings.json``). That file is live DATA: a worker's
author re-binds rows when its systems move (e.g. WF-W1-01 to the aegis servers, spec
ams-w1-01-aegis R-1). A unit test that builds from a synthetic library but reads the live
bindings breaks on every such data change (#1605) without the builder having changed.

:func:`frozen_bindings` swaps the catalog's binding table for :data:`ROWS` (synthetic, one
server, fixed key order) so these tests pin the builder's RULES only. The real bindings are
judged where they belong: the drafts ``--check`` and the per-worker pack tests.
"""
from __future__ import annotations

import pytest

JIRA = "jira-confluence"

#: ``"<wf>#<tt>"`` → reviewed row (the shape of ``dwf-tool-bindings.json`` ``rows``).
ROWS: dict[str, dict] = {
    "WF-W1-01#1": {"skill": "Đọc ticket (tiêu đề, mô tả, đính kèm) — mẫu thử",
                   "tools": {JIRA: ["jira_get_issue", "jira_get_attachment", "jira_search"]}},
    "WF-W1-01#4": {"skill": "Người duyệt xác nhận — mẫu thử", "tools": {}},
    "WF-W1-01#5": {"skill": "Hỏi lại người yêu cầu — mẫu thử",
                   "tools": {JIRA: ["jira_add_comment"]}},
    "SR-01.1#1": {"skill": "Tra khách hàng trên RSA Vaccine — mẫu thử",
                  "tools": {"rsa-vaccine": ["get_customer"]}},
}


def skill(key: str) -> str:
    """The row text a template row must carry to bind to ``ROWS[key]``."""
    return ROWS[key]["skill"]


@pytest.fixture
def frozen_bindings(monkeypatch):
    """The builder binds rows against :data:`ROWS` for this test (not the live file)."""
    from _pack_from_template_source import CATALOG

    monkeypatch.setattr(CATALOG, "_rows", lambda: ROWS)
    return ROWS
