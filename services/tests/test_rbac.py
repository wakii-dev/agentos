"""Role × endpoint enforcement matrix for AgentOps API."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token


def _headers(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def test_run_creation_requires_operator_or_tax_lead():
    client = TestClient(app)
    body = {"workflow_id": "finance.tax_reconciliation.v1", "inputs": {}}
    assert client.post("/runs", json=body, headers=_headers("finance.auditor")).status_code == 403
    assert client.post("/runs", json=body, headers=_headers("finance.approver")).status_code == 403
    assert client.post("/runs", json=body, headers=_headers("finance.lead")).status_code != 403


def test_approval_decision_requires_approver():
    client = TestClient(app)
    body = {"status": "approved", "comment": "matrix"}
    assert client.post("/approvals/appr_missing/decide", json=body,
                       headers=_headers("finance.lead")).status_code == 403
    assert client.post("/approvals/appr_missing/decide", json=body,
                       headers=_headers("finance.approver")).status_code == 404


def test_read_endpoints_accept_all_seeded_roles():
    client = TestClient(app)
    for username in ("finance.lead", "finance.approver", "finance.auditor", "admin.platform"):
        assert client.get("/workflows", headers=_headers(username)).status_code == 200
        assert client.get("/runs", headers=_headers(username)).status_code == 200
        assert client.get("/approvals", headers=_headers(username)).status_code == 200


# ---------------------------------------------------------------------------
# Parametrized RBAC matrix
# Each tuple: (username, method, path, body, expected_status_family)
# status_family: "2xx", "4xx_403", "4xx_404"
# ---------------------------------------------------------------------------
RBAC_CASES = [
    # POST /runs — finance.lead (has finance.tax_lead) → allowed (2xx or 404 for wf)
    ("finance.lead",    "POST",   "/runs",
     {"workflow_id": "no_such_wf", "inputs": {}}, "4xx_404"),
    # POST /runs — finance.approver → blocked (403)
    ("finance.approver", "POST",  "/runs",
     {"workflow_id": "no_such_wf", "inputs": {}}, "4xx_403"),
    # POST /runs — finance.auditor → blocked (403)
    ("finance.auditor",  "POST",  "/runs",
     {"workflow_id": "no_such_wf", "inputs": {}}, "4xx_403"),
    # POST /runs — finance.viewer (not a real seed; should fail auth 401) — skip: not seeded
    # POST /runs — admin.platform → allowed (2xx or 4xx_404 for missing wf)
    ("admin.platform",   "POST",  "/runs",
     {"workflow_id": "no_such_wf", "inputs": {}}, "4xx_404"),

    # GET /runs — accessible to all authenticated
    ("finance.lead",     "GET",   "/runs",    None, "2xx"),
    ("finance.approver", "GET",   "/runs",    None, "2xx"),
    ("finance.auditor",  "GET",   "/runs",    None, "2xx"),
    ("admin.platform",   "GET",   "/runs",    None, "2xx"),

    # GET /runs/{id} — accessible to all authenticated; missing run → 404
    ("finance.lead",     "GET",   "/runs/run_missing", None, "4xx_404"),
    ("finance.approver", "GET",   "/runs/run_missing", None, "4xx_404"),
    ("finance.auditor",  "GET",   "/runs/run_missing", None, "4xx_404"),
    ("admin.platform",   "GET",   "/runs/run_missing", None, "4xx_404"),

    # GET /workflows (templates) — accessible to all authenticated
    ("finance.lead",     "GET",   "/workflows", None, "2xx"),
    ("finance.approver", "GET",   "/workflows", None, "2xx"),
    ("finance.auditor",  "GET",   "/workflows", None, "2xx"),
    ("admin.platform",   "GET",   "/workflows", None, "2xx"),

    # POST /approvals/{id}/decide — finance.approver allowed (404 missing)
    ("finance.approver", "POST",  "/approvals/appr_x/decide",
     {"status": "approved", "comment": "ok"}, "4xx_404"),
    # POST /approvals/{id}/decide — finance.lead blocked (403)
    ("finance.lead",     "POST",  "/approvals/appr_x/decide",
     {"status": "approved", "comment": "ok"}, "4xx_403"),
    # POST /approvals/{id}/decide — finance.auditor blocked (403)
    ("finance.auditor",  "POST",  "/approvals/appr_x/decide",
     {"status": "approved", "comment": "ok"}, "4xx_403"),
    # POST /approvals/{id}/decide — admin.platform allowed (404 missing)
    ("admin.platform",   "POST",  "/approvals/appr_x/decide",
     {"status": "approved", "comment": "ok"}, "4xx_404"),
]


def _family(status_code: int) -> str:
    if 200 <= status_code < 300:
        return "2xx"
    if status_code == 403:
        return "4xx_403"
    if status_code == 404:
        return "4xx_404"
    return f"{status_code}"


@pytest.mark.parametrize(
    "username,method,path,body,expected_family",
    RBAC_CASES,
    ids=[
        f"{c[0]}_{c[1]}_{c[2].replace('/', '_').strip('_')}"
        for c in RBAC_CASES
    ],
)
def test_rbac_matrix(username, method, path, body, expected_family):
    client = TestClient(app)
    headers = _headers(username)
    if method == "GET":
        resp = client.get(path, headers=headers)
    elif method == "POST":
        resp = client.post(path, json=body, headers=headers)
    elif method == "DELETE":
        resp = client.delete(path, headers=headers)
    else:
        pytest.fail(f"Unsupported method: {method}")

    actual_family = _family(resp.status_code)
    assert actual_family == expected_family, (
        f"{username} {method} {path} → HTTP {resp.status_code} "
        f"(family={actual_family}, expected={expected_family})\n"
        f"body: {resp.text[:300]}"
    )
