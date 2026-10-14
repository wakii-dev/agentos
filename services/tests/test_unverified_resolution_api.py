from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

from services.api import routes_runs_questions as routes
from services.api.auth import Principal
from services.api.middleware.rate_limiter import RateLimitResult
from services.api.unverified_resolution_models import AnswersRequest
from services.api.unverified_resolution_service import UnverifiedResolutionService


def _principal(admin: bool = False) -> Principal:
    role = "platform.admin" if admin else "finance.approver"
    return Principal("alice@example.test", "alice@example.test", "Alice", [role], [],
                     tenant_id=None if admin else "tenant-a")


class _Store:
    def __init__(self, run=None):
        self.run = run if run is not None else {
            "id": "run-1", "tenant_id": "tenant-a", "initiator": "alice@example.test",
            "inputs": {"_execution_options": {
                "unverified_resolution": True, "reconciliation_projection": True,
            }},
        }
        self.audits = []

    def get_run(self, run_id):
        return self.run if run_id == "run-1" else None

    def audit(self, **kwargs):
        self.audits.append(kwargs)


class _Repository:
    def __init__(self):
        self.accepted = []

    def list_questions(self, *args, **kwargs):
        return []

    def count_questions(self, tenant_id, run_id):
        return {}

    def accept_batch(self, *args, **kwargs):
        # Contract twin: a successful return represents resolution + durable outbox
        # committed in one repository transaction.
        self.accepted.append(kwargs)
        return {"resolution_id": "res-1", "status": "queued"}


class _Limiter:
    available = True

    def __init__(self, allowed=True):
        self.allowed = allowed

    def check(self, **kwargs):
        return RateLimitResult(self.allowed, 0, 9_999_999_999)


def _service(store, repository):
    vault = type("Vault", (), {"encrypt_bytes": lambda self, value: b"ciphertext"})()
    return UnverifiedResolutionService(repository, vault=vault, audit_store=store,
                                       audit_secret=b"secret")


def test_routes_have_permission_and_run_access_dependencies():
    api_routes = [r for r in routes.router.routes if isinstance(r, APIRoute)]
    assert {r.path for r in api_routes} == {"/runs/{run_id}/questions", "/runs/{run_id}/answers"}
    for route in api_routes:
        labels = {getattr(dep.call, "__name__", "") for dep in route.dependant.dependencies}
        assert "dep" in labels
        assert "require_run_access" in labels


def test_get_uses_authoritative_tenant(monkeypatch):
    store, repo = _Store(), _Repository()
    monkeypatch.setattr(routes, "_get_store", lambda: store)
    monkeypatch.setattr(routes, "_get_resolution_service", lambda: _service(store, repo))
    result = asyncio.run(routes.get_run_questions(
        "run-1", status=None, kind=None, cursor=None, page_size=50,
        principal=_principal(), _access="run-1",
    ))
    assert result.status == "available"


def test_admin_missing_run_gets_404(monkeypatch):
    monkeypatch.setattr(routes, "_get_store", lambda: _Store(run={}))
    with pytest.raises(HTTPException) as caught:
        asyncio.run(routes.get_run_questions(
            "missing", status=None, kind=None, cursor=None, page_size=50,
            principal=_principal(admin=True), _access="missing",
        ))
    assert caught.value.status_code == 404


def test_get_is_default_off(monkeypatch):
    store = _Store(run={"id": "run-1", "tenant_id": "tenant-a", "inputs": {
        "_execution_options": {"reconciliation_projection": True}
    }})
    monkeypatch.setattr(routes, "_get_store", lambda: store)
    result = asyncio.run(routes.get_run_questions(
        "run-1", status=None, kind=None, cursor=None, page_size=50,
        principal=_principal(), _access="run-1",
    ))
    assert result.status == "not_available"
    assert result.reason == "not_requested"


def test_post_is_202_shape_and_audit_sse_payload_is_sanitized(monkeypatch):
    store, repo = _Store(), _Repository()
    monkeypatch.setattr(routes, "_get_store", lambda: store)
    monkeypatch.setattr(routes, "_get_limiter", lambda: _Limiter())
    monkeypatch.setattr(routes, "_get_resolution_service", lambda: _service(store, repo))
    body = AnswersRequest.model_validate({
        "idempotency_key": "opaque-key-123",
        "answers": [{"question_id": "q1", "question_version": 1,
                     "action": "provide_value", "value": "RAW SECRET"}],
    })
    result = asyncio.run(routes.answer_run_questions(
        "run-1", body, principal=_principal(), _access="run-1",
    ))
    assert result.resolution_id == "res-1"
    audit = store.audits[0]
    assert audit["actor"] is None
    serialized = str(audit)
    assert "RAW SECRET" not in serialized
    assert "alice@example.test" not in serialized
    assert audit["payload"]["question_count"] == 1
    assert len(repo.accepted) == 1


def test_post_fails_closed_when_rate_limiter_unavailable(monkeypatch):
    store = _Store()
    limiter = _Limiter()
    limiter.available = False
    monkeypatch.setattr(routes, "_get_store", lambda: store)
    monkeypatch.setattr(routes, "_get_limiter", lambda: limiter)
    body = AnswersRequest.model_validate({
        "idempotency_key": "opaque-key-123",
        "answers": [{"question_id": "q1", "question_version": 1, "action": "defer"}],
    })
    with pytest.raises(HTTPException) as caught:
        asyncio.run(routes.answer_run_questions(
            "run-1", body, principal=_principal(), _access="run-1",
        ))
    assert caught.value.status_code == 503


def test_post_rate_denial_has_retry_after(monkeypatch):
    store = _Store()
    monkeypatch.setattr(routes, "_get_store", lambda: store)
    monkeypatch.setattr(routes, "_get_limiter", lambda: _Limiter(allowed=False))
    body = AnswersRequest.model_validate({
        "idempotency_key": "opaque-key-123",
        "answers": [{"question_id": "q1", "question_version": 1, "action": "defer"}],
    })
    with pytest.raises(HTTPException) as caught:
        asyncio.run(routes.answer_run_questions(
            "run-1", body, principal=_principal(), _access="run-1",
        ))
    assert caught.value.status_code == 429
    assert int(caught.value.headers["Retry-After"]) >= 1
