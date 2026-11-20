"""The RBAC permission-gate 403 is a structured, documented problem (T-5b).

Spec v3-identity-access-layer R-5 / D-6. Before this, ``require_permission`` (and the
SSE gates) answered ``{"detail": "requires one of roles for '<perm>': [<roles>]"}``:
the only machine-readable part was a sentence, and the FE matched its text. Now the
deny path raises the canonical ``PERMISSION_DENIED`` problem with ONE extension
member, ``permission``. Pinned here:

* shape: canonical problem (``code``, ``category``, ``type``, ``trace_id``…) +
  ``permission`` = the missing key; ``detail`` stays a human string, so every
  consumer that reads ``detail`` keeps working;
* no leak: the allowed-role list is NOT in the body (neither as a field nor
  inside ``detail``);
* every gate fed by ``authorize`` uses the SAME factory (``require_permission``
  dependency + the inline SSE gate).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from contracts.generated.python.openapi_models import PermissionDeniedProblem

from services.api.app import app
from services.api.auth import make_dev_token
from services.api.error_handlers import build_problem_dict
from services.api.errors import permission_denied
from services.api.permissions import default_roles

# (username, method, path, missing permission) — each user is outside the
# permission's default role set (services/api/permissions.py).
_DENIALS = [
    ("finance.lead", "post", "/approvals/appr_missing/decide", "approvals.decide"),
    ("finance.auditor", "get", "/approvals/stream", "sse.approvals"),
]


def _headers(username: str, lang: str = "vi") -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}", "Accept-Language": lang}


def _deny(username: str, method: str, path: str, lang: str = "vi"):
    client = TestClient(app)
    kwargs = {"json": {"status": "approved", "comment": "t"}} if method == "post" else {}
    return getattr(client, method)(path, headers=_headers(username, lang), **kwargs)


def _assert_no_role_leak(body: dict, permission: str) -> None:
    assert "allowed_roles" not in body and "roles" not in body
    text = repr(body)
    for role in default_roles(permission):
        assert role not in text, f"allowed role {role!r} leaked into the 403 body"


def test_factory_builds_the_canonical_problem_with_permission_only():
    body = build_problem_dict(permission_denied("kb.admin"), trace_id="t1")
    assert body["code"] == "PERMISSION_DENIED"
    assert body["status"] == 403
    assert body["category"] == "permission"
    assert body["type"] == "/problems/permission-denied"
    assert body["permission"] == "kb.admin"
    assert isinstance(body["detail"], str) and "kb.admin" in body["detail"]
    _assert_no_role_leak(body, "kb.admin")


@pytest.mark.parametrize(("username", "method", "path", "permission"), _DENIALS)
def test_gate_denial_is_structured(username, method, path, permission):
    resp = _deny(username, method, path)
    assert resp.status_code == 403, resp.text
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.headers.get("X-Trace-Id")
    body = resp.json()
    assert body["code"] == "PERMISSION_DENIED"
    assert body["permission"] == permission
    assert body["status"] == 403 and body["category"] == "permission"
    # Backward compatible: ``detail`` is still a non-empty human string.
    assert isinstance(body["detail"], str) and body["detail"]
    assert permission in body["detail"]
    assert not body["detail"].startswith("requires one of roles")
    _assert_no_role_leak(body, permission)
    # Boundary: the live body validates against the documented contract schema
    # (contracts/openapi/agentos-core.yaml · PermissionDeniedProblem).
    PermissionDeniedProblem.model_validate(body)


def test_detail_follows_accept_language():
    vi = _deny("finance.lead", "post", "/approvals/appr_missing/decide").json()
    en = _deny("finance.lead", "post", "/approvals/appr_missing/decide", lang="en").json()
    assert en["detail"] == "requires permission 'approvals.decide'"
    assert vi["detail"] != en["detail"]
    assert vi["permission"] == en["permission"] == "approvals.decide"


def test_allowed_user_is_not_denied():
    # Control: the approver passes the gate (404 for the missing approval, not 403).
    resp = _deny("finance.approver", "post", "/approvals/appr_missing/decide")
    assert resp.status_code == 404, resp.text


def test_detail_says_permission_comes_from_roles_and_where_to_map_it():
    """#2070: admins looked for a Keycloak ROLE named after the permission. The 403 now
    says the permission comes with roles and names the screen that maps them — still
    without listing the roles (T-5b)."""
    body = build_problem_dict(permission_denied("people.cross_tenant.manage"), trace_id="t1")
    assert "vai trò" in body["detail"] and "people.cross_tenant.manage" in body["detail"]
    assert "Quyền theo vai trò" in body["resolution"]["detail"]
    _assert_no_role_leak(body, "people.cross_tenant.manage")
