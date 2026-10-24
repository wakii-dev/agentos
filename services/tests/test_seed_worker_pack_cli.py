"""The seed CLI (`scripts/seed_worker_pack.py`) installs every pack the loader accepts.

Found on the kind E2E (digital-worker-factory E2E-1): the CLI read `pack["workflow"]`
and `pack["tenant_id"]` directly, so a v2 LIBRARY pack (`deployment` + `skills`, no
worker/workflow) could not be installed through the canonical seed path at all, and
the loader's `owner_sub` / `maintainer_sub` had no flag. Dry-run only: no DB is opened.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_CLI = Path(__file__).resolve().parents[2] / "scripts" / "seed_worker_pack.py"


@pytest.fixture(scope="module")
def cli():
    spec = importlib.util.spec_from_file_location("seed_worker_pack_cli", _CLI)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main


def test_a_library_pack_plans_into_every_deployment_tenant(cli, capsys):
    assert cli(["--pack", "library-jira-confluence", "--dry-run", "--owner-sub", "u-1"]) == 0
    out = capsys.readouterr().out
    assert "kind=library" in out
    assert "tenants   : fptshop, long_chau" in out
    assert "skill     : mcp_jira_confluence_jira_get_issue@1.0.0 [jira-confluence]" in out


def test_a_library_pack_without_an_owner_is_refused_before_any_write(cli, capsys):
    assert cli(["--pack", "library-jira-confluence", "--dry-run"]) == 2
    assert "--owner-sub" in capsys.readouterr().err


def test_a_tenant_outside_a_shared_deployment_is_refused(cli, capsys):
    assert cli(["--pack", "library-mail", "--dry-run", "--owner-sub", "u-1",
                "--tenant", "not-a-tenant"]) == 2
    assert "deployment.tenants" in capsys.readouterr().err


def test_a_v1_worker_pack_still_plans(cli, capsys):
    assert cli(["--pack", "hr-leave-request", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "kind=worker" in out and "workflow  : wf_leave_request" in out
