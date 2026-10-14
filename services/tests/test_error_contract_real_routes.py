"""Real-route regression for the canonical error contract (MR-384 P0 + P2 gap).

Unlike ``test_error_contract_routes_departments.py`` (which mounts SYNTHETIC stub
routes that call ``workflow_problem`` with a full arg set), these tests drive the
ACTUAL route handlers via the real app. That is the gap that let the S6 defect
ship green: 15 real call sites passed only ``detail`` to a factory that then
required 12 kwargs → ``TypeError`` → the ``Exception`` handler returned 500 where
the route intended a 4xx. A synthetic stub can never catch that; a real-route hit
does.

Includes an AST guard so any future ``workflow_problem`` call that omits the
required (code, detail, scope) trio fails the suite immediately.
"""
from __future__ import annotations

import ast
import pathlib

from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token

_client = TestClient(app)
_API_DIR = pathlib.Path(__file__).resolve().parents[1] / "api"


def _headers(username: str = "admin.platform") -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# ── AST guard: the minimal canonical contract is (code, detail, scope) ───────

def test_workflow_problem_calls_declare_required_args() -> None:
    """Every ``workflow_problem(...)`` must pass detail + scope (code is the
    positional). A missing one raises TypeError at runtime → 500 instead of the
    intended 4xx. This static guard would have caught the S6 P0 (15 sites)."""
    offenders: list[str] = []
    for path in sorted(_API_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "workflow_problem"):
                if any(k.arg is None for k in node.keywords):
                    continue  # **kwargs spread — cannot verify statically
                kw = {k.arg for k in node.keywords if k.arg}
                missing = {"detail", "scope"} - kw
                if missing:
                    offenders.append(f"{path.name}:{node.lineno} missing={sorted(missing)}")
    assert offenders == [], (
        "workflow_problem calls missing required kwargs:\n" + "\n".join(offenders)
    )


# ── Real routes: error branches return canonical 4xx problem+json (not 500) ──

def test_workflow_get_not_found_returns_canonical_404() -> None:
    r = _client.get("/workflows/does-not-exist-xyz", headers=_headers())
    assert r.status_code == 404, r.text
    assert r.headers["content-type"] == "application/problem+json"
    body = r.json()
    assert body["code"] == "WORKFLOW_NOT_FOUND"
    assert body["location"]["scope"] == "workflow"
    # the MR's promise: a concrete resolution, never a generic 500
    assert body["resolution"]["detail"]


def test_department_update_empty_body_returns_canonical_422() -> None:
    r = _client.put("/admin/departments/any-slug", json={}, headers=_headers())
    assert r.status_code == 422, r.text
    assert r.headers["content-type"] == "application/problem+json"
    body = r.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["location"]["scope"] == "departments"
    assert body["resolution"]["detail"]


def test_session_get_not_found_returns_canonical_404() -> None:
    r = _client.get("/sessions/sess_does_not_exist", headers=_headers())
    assert r.status_code == 404, r.text
    assert r.headers["content-type"] == "application/problem+json"
    body = r.json()
    assert body["code"] == "SESSION_NOT_FOUND"
    assert body["location"]["scope"] == "session"
    assert body["resolution"]["detail"]


def test_run_get_not_found_returns_canonical_404() -> None:
    r = _client.get("/runs/run_does_not_exist", headers=_headers())
    assert r.status_code == 404, r.text
    assert r.headers["content-type"] == "application/problem+json"
    body = r.json()
    assert body["code"] == "RUN_NOT_FOUND"
    assert body["location"]["scope"] == "run"


def test_session_inherit_from_self_returns_canonical_422() -> None:
    # old == new is rejected before any session lookup — canonical VALIDATION_ERROR
    # (locks the P3 canonicalization of the inherit-from endpoint merged from MR-385).
    r = _client.post("/sessions/sess_x/inherit-from",
                     json={"old_session_id": "sess_x"}, headers=_headers())
    assert r.status_code == 422, r.text
    assert r.headers["content-type"] == "application/problem+json"
    body = r.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["location"]["scope"] == "session"
    assert body["location"]["field"] == "old_session_id"
