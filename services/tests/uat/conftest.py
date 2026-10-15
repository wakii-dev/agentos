"""UAT conftest — shared fixtures for Sprint 09 Finance E2E scenarios."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, _store
from services.api.auth import make_dev_token
from services.api.config import TEMPLATE_DIR

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
UAT_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = UAT_DIR / "fixtures" / "uat-sample-data"
SAMPLE_DATA_DIR = Path(__file__).resolve().parents[3] / "sample_data"


# ---------------------------------------------------------------------------
# Auth tokens for each UAT role
# ---------------------------------------------------------------------------
@pytest.fixture()
def token_finance_lead() -> str:
    return make_dev_token("finance.lead")


@pytest.fixture()
def token_finance_approver() -> str:
    return make_dev_token("finance.approver")


@pytest.fixture()
def token_finance_auditor() -> str:
    return make_dev_token("finance.auditor")


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def headers_lead(token_finance_lead) -> dict[str, str]:
    return _auth(token_finance_lead)


@pytest.fixture()
def headers_approver(token_finance_approver) -> dict[str, str]:
    return _auth(token_finance_approver)


@pytest.fixture()
def headers_auditor(token_finance_auditor) -> dict[str, str]:
    return _auth(token_finance_auditor)


# ---------------------------------------------------------------------------
# HTTP client wired to TestClient (no live server needed)
# ---------------------------------------------------------------------------
@pytest.fixture()
def client(_seed_uat_workflows) -> TestClient:
    # Re-import in case `services.api.app` was reloaded by a prior test
    # module (e.g. test_phase3_crud); we want the *current* app.
    from services.api.app import app as current_app
    return TestClient(current_app)


@pytest.fixture(autouse=True, scope="function")
def _seed_uat_workflows():
    """Seed workflow templates into DB for UAT tests.

    Function-scoped (was session) — necessary because other test modules
    (e.g. test_phase3_crud) reload `services.api.app` which resets `_store`
    to a fresh DB. The seed must run before each UAT test to guarantee
    `finance.tax_reconciliation.v1` and other templates exist in the
    currently-active `_store`. INSERT OR IGNORE keeps this cheap +
    idempotent.
    """
    # Re-import to get the *current* (possibly reloaded) module references.
    from services.api.app import _store as current_store
    for path in sorted(TEMPLATE_DIR.glob("*.json")):
        if path.name.startswith("_"):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        wf_id = data.get("id", path.stem)
        with current_store._conn() as c:
            # Stamp the UAT tenant (fptshop) so the seeded templates are visible
            # / runnable under the strict tenant filter — the UAT roles
            # (finance.*) all live in the fptshop chain. Without this the
            # tenant-scoped /workflows list + /runs lookup would (correctly) hide
            # an untagged template.
            current_store._exec(c,
                "INSERT INTO workflows (id, name, description, version, domain, "
                "owner_role, definition_json, status, created_by, tenant_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'published', 'seed', ?) "
                "ON CONFLICT (id) DO NOTHING",
                (wf_id, data.get("name", ""), data.get("description", ""),
                 data.get("version", "1.0.0"), data.get("domain", ""),
                 data.get("owner_role", ""), json.dumps(data), "fptshop"))


# ---------------------------------------------------------------------------
# Sample data file paths
# ---------------------------------------------------------------------------
@pytest.fixture()
def cqt_hddt_file() -> Path:
    """CQT HDDT sample file (masked UAT fixture or fallback to sample_data)."""
    uat = FIXTURES_DIR / "CQT_HDDT_uat.xlsx"
    if uat.exists():
        return uat
    return SAMPLE_DATA_DIR / "CQT_File1_HDDT.xlsx"


@pytest.fixture()
def cqt_mtt_file() -> Path:
    """CQT MTT sample file."""
    uat = FIXTURES_DIR / "CQT_MTT_uat.xlsx"
    if uat.exists():
        return uat
    return SAMPLE_DATA_DIR / "CQT_File2_MTT.xlsx"


@pytest.fixture()
def bi_fptshop_file() -> Path:
    """BI FPTShop CSV sample file."""
    uat = FIXTURES_DIR / "BI_FPTShop_uat.csv"
    if uat.exists():
        return uat
    return SAMPLE_DATA_DIR / "BI_FPTShop.csv"
