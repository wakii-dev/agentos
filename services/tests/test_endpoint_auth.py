"""Endpoint auth retrofit tests (Stream W1-A).

Covers the 9 endpoints flagged by ``scripts/.be-checks-allowlist.json`` /
ADR-0006 §Identified Gaps that previously lacked an auth dependency.
For each endpoint we assert:

* 401 when no Bearer token is supplied
* 403 when the wrong role is supplied (for ``require_role``-gated ones)
* 200 (or ≠ 401/403) when the correct role/principal is supplied

The 2 internal callbacks (``verify_internal_token``) instead use the
``BROWSER_WORKER_INTERNAL_TOKEN`` env var rather than a JWT.

Plan reference: docs/plans/rbac-sse-gap-closure-plan.html §2.1 + §2.2.
"""
from __future__ import annotations

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def client() -> TestClient:
    # raise_server_exceptions=False lets us assert on 500s from downstream DB
    # paths instead of having pytest surface the raw exception — we only care
    # whether auth passed, so 500 ≠ 401/403 still proves the dep gate worked.
    return TestClient(app, raise_server_exceptions=False)


def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# ── Helpers ─────────────────────────────────────────────────────────────────


def _assert_authed(status: int) -> None:
    """Successful auth: status MUST NOT be 401/403. Missing data → 404 is fine."""
    assert status not in (401, 403), (
        f"expected auth pass, got HTTP {status}"
    )


# ── §2.1 — 4 require_role-gated endpoints ──────────────────────────────────


class TestRunContributions:
    PATH = f"/runs/run_{uuid4().hex[:8]}/contributions"

    def test_401_without_token(self, client: TestClient):
        assert client.get(self.PATH).status_code == 401

    def test_200_for_finance_tax_lead(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("finance.lead")).status_code)

    def test_200_for_finance_approver(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("finance.approver")).status_code)

    def test_200_for_finance_auditor(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("finance.auditor")).status_code)

    def test_200_for_platform_admin(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("admin.platform")).status_code)


class TestRunWorkerWork:
    PATH = f"/runs/run_{uuid4().hex[:8]}/skill-work"

    def test_401_without_token(self, client: TestClient):
        assert client.get(self.PATH).status_code == 401

    def test_200_for_finance_tax_lead(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("finance.lead")).status_code)

    def test_200_for_finance_approver(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("finance.approver")).status_code)

    def test_200_for_finance_auditor(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("finance.auditor")).status_code)

    def test_200_for_platform_admin(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("admin.platform")).status_code)


class TestInbox:
    PATH = "/inbox"

    def test_401_without_token(self, client: TestClient):
        assert client.get(self.PATH).status_code == 401

    def test_200_for_finance_approver(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("finance.approver")).status_code)

    def test_200_for_finance_tax_lead(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("finance.lead")).status_code)

    def test_200_for_platform_admin(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("admin.platform")).status_code)

    def test_403_for_finance_auditor(self, client: TestClient):
        # auditor is NOT in the allow set for inbox per plan §2.1
        assert client.get(self.PATH, headers=_bearer("finance.auditor")).status_code == 403


class TestRunAudit:
    PATH = f"/runs/run_{uuid4().hex[:8]}/audit"

    def test_401_without_token(self, client: TestClient):
        assert client.get(self.PATH).status_code == 401

    def test_200_for_finance_auditor(self, client: TestClient):
        # Missing run → 404 is acceptable; what matters is no 403.
        _assert_authed(client.get(self.PATH, headers=_bearer("finance.auditor")).status_code)

    def test_200_for_platform_admin(self, client: TestClient):
        _assert_authed(client.get(self.PATH, headers=_bearer("admin.platform")).status_code)

    def test_403_for_finance_tax_lead(self, client: TestClient):
        assert client.get(self.PATH, headers=_bearer("finance.lead")).status_code == 403

    def test_403_for_finance_approver(self, client: TestClient):
        assert client.get(self.PATH, headers=_bearer("finance.approver")).status_code == 403


# ── §2.2 — 3 current_principal-gated catalog endpoints ─────────────────────


class TestWorkersCatalog:
    PATH = "/workers"

    def test_401_without_token(self, client: TestClient):
        assert client.get(self.PATH).status_code == 401

    def test_200_for_any_authenticated(self, client: TestClient):
        for user in ("finance.lead", "finance.approver", "finance.auditor", "admin.platform"):
            r = client.get(self.PATH, headers=_bearer(user))
            assert r.status_code == 200, f"{user} → {r.status_code}: {r.text[:200]}"


class TestSingleWorkerCatalog:
    PATH = f"/workers/worker_{uuid4().hex[:8]}"

    def test_401_without_token(self, client: TestClient):
        assert client.get(self.PATH).status_code == 401

    def test_200_or_404_for_any_authenticated(self, client: TestClient):
        for user in ("finance.lead", "finance.approver", "finance.auditor", "admin.platform"):
            r = client.get(self.PATH, headers=_bearer(user))
            # Missing worker → 404 is acceptable; what matters: not 401/403.
            assert r.status_code in (200, 404), f"{user} → {r.status_code}"


class TestCapabilitiesCatalog:
    PATH = "/capabilities"

    def test_401_without_token(self, client: TestClient):
        assert client.get(self.PATH).status_code == 401

    def test_200_for_any_authenticated(self, client: TestClient):
        for user in ("finance.lead", "finance.approver", "finance.auditor", "admin.platform"):
            r = client.get(self.PATH, headers=_bearer(user))
            assert r.status_code == 200, f"{user} → {r.status_code}"


# ── §2.2 — 2 verify_internal_token-gated callbacks ─────────────────────────


@pytest.fixture
def internal_token() -> str:
    token = f"internal-test-{uuid4().hex[:12]}"
    os.environ["BROWSER_WORKER_INTERNAL_TOKEN"] = token
    yield token
    os.environ.pop("BROWSER_WORKER_INTERNAL_TOKEN", None)


class TestInvocationProgress:
    @property
    def path(self) -> str:
        return f"/internal/worker-invocations/inv_{uuid4().hex[:8]}/progress"

    BODY = {"progress_pct": 50, "message": "halfway", "correlation_id": "c1"}

    def test_401_without_token(self, client: TestClient, internal_token: str):
        assert client.post(self.path, json=self.BODY).status_code == 401

    def test_401_with_bad_token(self, client: TestClient, internal_token: str):
        r = client.post(self.path, json=self.BODY, headers={"Authorization": "Bearer wrong"})
        assert r.status_code == 401

    def test_200_with_correct_token(self, client: TestClient, internal_token: str):
        r = client.post(
            self.path, json=self.BODY,
            headers={"Authorization": f"Bearer {internal_token}"},
        )
        assert r.status_code == 200, r.text

    def test_401_when_user_jwt_used_instead_of_internal(
        self, client: TestClient, internal_token: str,
    ):
        # Even an admin user's JWT must NOT be accepted on internal endpoints.
        r = client.post(self.path, json=self.BODY, headers=_bearer("admin.platform"))
        assert r.status_code == 401


class TestInvocationFinish:
    @property
    def path(self) -> str:
        return f"/internal/worker-invocations/inv_{uuid4().hex[:8]}/finish"

    BODY = {"output": {}, "evidence_refs": [], "correlation_id": "c1"}

    def test_401_without_token(self, client: TestClient, internal_token: str):
        assert client.post(self.path, json=self.BODY).status_code == 401

    def test_401_with_bad_token(self, client: TestClient, internal_token: str):
        r = client.post(self.path, json=self.BODY, headers={"Authorization": "Bearer wrong"})
        assert r.status_code == 401

    def test_200_with_correct_token(self, client: TestClient, internal_token: str):
        r = client.post(
            self.path, json=self.BODY,
            headers={"Authorization": f"Bearer {internal_token}"},
        )
        assert r.status_code == 200, r.text

    def test_401_when_user_jwt_used_instead_of_internal(
        self, client: TestClient, internal_token: str,
    ):
        r = client.post(self.path, json=self.BODY, headers=_bearer("admin.platform"))
        assert r.status_code == 401


# ── verify_internal_token unit coverage ────────────────────────────────────


def test_verify_internal_token_raises_when_env_unset():
    """When BROWSER_WORKER_INTERNAL_TOKEN is not set, no caller is accepted."""
    from fastapi import HTTPException
    from services.api.auth import verify_internal_token

    os.environ.pop("BROWSER_WORKER_INTERNAL_TOKEN", None)
    with pytest.raises(HTTPException) as exc:
        verify_internal_token(creds=None)
    assert exc.value.status_code == 401


def test_verify_internal_token_accepts_matching_bearer(monkeypatch):
    from fastapi.security import HTTPAuthorizationCredentials
    from services.api.auth import verify_internal_token

    monkeypatch.setenv("BROWSER_WORKER_INTERNAL_TOKEN", "secret-xyz")
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="secret-xyz")
    result = verify_internal_token(creds=creds)
    assert result == {"worker": "internal"}


def test_verify_internal_token_rejects_wrong_scheme(monkeypatch):
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials
    from services.api.auth import verify_internal_token

    monkeypatch.setenv("BROWSER_WORKER_INTERNAL_TOKEN", "secret-xyz")
    creds = HTTPAuthorizationCredentials(scheme="Basic", credentials="secret-xyz")
    with pytest.raises(HTTPException) as exc:
        verify_internal_token(creds=creds)
    assert exc.value.status_code == 401


# ── Wave 3 (Stream C) — VALID_ROLES closed-set smoke ───────────────────────
#
# Per ``docs/plans/rbac-sse-gap-closure-plan.html`` §2.4 + §3 Stream C
# (Option C2): 3 new roles MUST be present in the closed-set ``VALID_ROLES``
# enum AND in the dev ``SEED_USERS`` catalog. These tests guard against
# accidental removal and double as live documentation of the closure.


class TestWave3RoleExpansion:
    """Closed-set + seed-catalog smoke for the 3 roles added in Wave 3."""

    NEW_ROLES = ("workflow.publish", "builder.finance", "builder.tax")

    def test_new_roles_in_valid_roles(self):
        from services.api.auth import VALID_ROLES

        for role in self.NEW_ROLES:
            assert role in VALID_ROLES, (
                f"{role!r} missing from VALID_ROLES — Wave 3 Stream C "
                f"(Option C2) regression. See ADR-0006."
            )

    def test_new_roles_have_seed_users(self):
        from services.api.auth import SEED_USERS

        seeded = {role for user in SEED_USERS.values() for role in user["roles"]}
        for role in self.NEW_ROLES:
            assert role in seeded, (
                f"{role!r} missing from SEED_USERS — every closed-set role "
                f"MUST have at least one dev seed for local + UAT testing."
            )

    def test_require_role_rejects_unknown_role(self):
        from services.api.auth import require_role

        with pytest.raises(ValueError, match=r"unknown role"):
            require_role("not.a.real.role")

    def test_require_role_accepts_new_roles(self):
        # Must not raise — proves the closed-set validation accepts the
        # 3 new role strings exactly as written.
        from services.api.auth import require_role

        dep = require_role(*self.NEW_ROLES)
        assert callable(dep)

    def test_new_roles_login_yields_correct_claims(self):
        from services.api.auth import login

        for username in ("workflow.publisher", "builder.finance", "builder.tax"):
            result = login(username, "demo")
            assert "access_token" in result
            assert result["user"]["username"] == username
            # Each user carries at least one of the 3 new roles.
            assert any(r in result["user"]["roles"] for r in self.NEW_ROLES), (
                f"login for {username!r} did not return any Wave-3 role: "
                f"{result['user']['roles']}"
            )
