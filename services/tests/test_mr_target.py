"""MR target per repo tests (tk_00ce88a6da) — fixtures dùng lại từ test_harness."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import orgs
from services.tests.test_harness import _login, client, org_setup  # noqa: F401 (pytest fixtures)


def test_mr_target_repo_và_endpoint(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """(tk_00ce88a6da) mr_target_branch per repo: endpoint owner-only + spec mr chứa MR_TARGET."""
    _login(client, monkeypatch, "root@x.local", "admin")
    r = client.post(f"/orgs/{org_setup}/repos/r1/mr-target",
                    json={"branch": "wakii-dev"})
    assert r.status_code == 200, r.text
    rows = orgs._rows("SELECT mr_target_branch FROM repos WHERE id='r1'")
    assert rows[0]["mr_target_branch"] == "wakii-dev"

    _login(client, monkeypatch, "thuong@x.local", "member")
    r = client.post(f"/orgs/{org_setup}/repos/r1/mr-target",
                    json={"branch": "x"})
    assert r.status_code == 403, r.text

    # helper spec line: repo có target → MR_TARGET wakii-dev; reset → default
    from services.api.orgs import mr_spec_line
    assert mr_spec_line("agentos") == "MR_TARGET: wakii-dev\n"
    orgs._exec("UPDATE repos SET mr_target_branch='' WHERE id='r1'")
    assert mr_spec_line("agentos") == "MR_TARGET: default branch của remote\n"
