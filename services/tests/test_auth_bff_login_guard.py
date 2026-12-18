"""TD-0801 — the BFF's password login is throttled and audited by CORE.

Since fix/v3-login-single-client the BFF runs the ROPC grant itself, so core
``/auth/login`` no longer sees password logins. ``/internal/bff/login/{check,audit}``
give the authority back to core, reusing ``routes_auth.throttle_login`` /
``record_login`` (one bucket, one audit writer for both doors). Each test is red when
the corresponding piece is reverted:

* the door accepts ONLY ``AGENTOS_BFF_INTERNAL_TOKEN`` and fails closed when unset;
* ``check`` shares the per-username bucket with core ``/auth/login`` → 429 + Retry-After;
* ``audit`` writes ``login`` / ``login_failed`` with ip, User-Agent header, reason CLASS only;
* a store fault on ``audit`` is a 500 (the BFF then refuses the login), never swallowed.
"""
from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import auth as auth_mod
from services.api import routes_auth, routes_auth_internal
from services.api.rate_limit_redis import QuotaLimiter

TOKEN = "bff-guard-test-token"
H = {"Authorization": f"Bearer {TOKEN}"}


class _Rejected:
    status_code = 401

    def json(self) -> dict:
        return {"error": "invalid_grant"}


class _SpyStore:
    def __init__(self, fail: bool = False) -> None:
        self.rows: list[dict] = []
        self.fail = fail

    def audit(self, **kw) -> None:
        if self.fail:
            raise RuntimeError("db down")
        self.rows.append(kw)


@pytest.fixture
def store(monkeypatch) -> _SpyStore:
    spy = _SpyStore()
    monkeypatch.setattr(routes_auth, "_get_store", lambda: spy)
    return spy


@pytest.fixture
def client(monkeypatch, store):
    monkeypatch.setenv("AGENTOS_BFF_INTERNAL_TOKEN", TOKEN)
    monkeypatch.setenv("AGENTOS_EDGE_INTERNAL_TOKEN", "edge-token")
    monkeypatch.setattr(auth_mod, "DEV_AUTH", False)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Rejected())
    fresh = QuotaLimiter(redis_client=None)
    monkeypatch.setattr(routes_auth, "limiter", lambda: fresh)
    app = FastAPI()
    app.include_router(routes_auth.router)
    app.include_router(routes_auth_internal.router)
    return TestClient(app, raise_server_exceptions=False)


CHECK = "/internal/bff/login/check"
AUDIT = "/internal/bff/login/audit"


@pytest.mark.parametrize("path,body", [
    (CHECK, {"username": "finance.lead"}),
    (AUDIT, {"username": "finance.lead", "outcome": "success"}),
])
def test_door_accepts_only_the_bff_token(client, monkeypatch, path, body):
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json=body, headers={"Authorization": "Bearer nope"}).status_code == 401
    # Another internal caller's secret does not open this door (TD-0521 pattern).
    assert client.post(path, json=body,
                       headers={"Authorization": "Bearer edge-token"}).status_code == 401
    assert client.post(path, json=body, headers=H).status_code == 200
    monkeypatch.setenv("AGENTOS_BFF_INTERNAL_TOKEN", "")
    assert client.post(path, json=body, headers=H).status_code == 401  # fail closed


def test_check_throttles_per_username_with_retry_after(client):
    for _ in range(routes_auth._LOGIN_PER_USERNAME_RPM):
        ok = client.post(CHECK, json={"username": "finance.lead"}, headers=H)
        assert ok.status_code == 200 and ok.json() == {"allowed": True}
    blocked = client.post(CHECK, json={"username": " Finance.Lead "}, headers=H)
    assert blocked.status_code == 429, blocked.text
    assert int(blocked.headers["Retry-After"]) >= 1
    assert client.post(CHECK, json={"username": "admin.platform"}, headers=H).status_code == 200


def test_check_shares_the_bucket_with_core_auth_login(client):
    """One authority: guesses through core /auth/login and through the BFF add up."""
    for _ in range(routes_auth._LOGIN_PER_USERNAME_RPM):
        assert client.post("/auth/login",
                           json={"username": "finance.lead", "password": "g"}).status_code == 401
    assert client.post(CHECK, json={"username": "finance.lead"}, headers=H).status_code == 429


def test_audit_success_and_failure_rows(client, store):
    ok = client.post(AUDIT, headers=H, json={
        "username": "finance.lead", "outcome": "success",
        "client_ip": "10.1.2.3", "user_agent": "Mozilla/5.0"})
    assert ok.status_code == 200, ok.text
    bad = client.post(AUDIT, headers=H, json={
        "username": "finance.lead", "outcome": "failure", "reason": "invalid_credentials",
        "client_ip": "10.1.2.3", "user_agent": "Mozilla/5.0", "password": "must-not-land"})
    assert bad.status_code == 200, bad.text
    assert store.rows == [
        {"actor": "finance.lead", "event_type": "login",
         "payload": {"client_ip": "10.1.2.3", "user_agent": "Mozilla/5.0"}},
        {"actor": "finance.lead", "event_type": "login_failed",
         "payload": {"client_ip": "10.1.2.3", "user_agent": "Mozilla/5.0",
                     "reason": "invalid_credentials"}},
    ]
    assert "must-not-land" not in repr(store.rows)


@pytest.mark.parametrize("body", [
    {"username": "u", "outcome": "failure"},                                   # no reason
    {"username": "u", "outcome": "failure", "reason": "Invalid user credentials"},  # free text
    {"username": "u", "outcome": "maybe"},
    {"username": "u" * 300, "outcome": "success"},
])
def test_audit_rejects_unbounded_or_free_text(client, store, body):
    assert client.post(AUDIT, headers=H, json=body).status_code == 422
    assert store.rows == []


def test_audit_store_fault_is_not_swallowed(client, store):
    store.fail = True
    resp = client.post(AUDIT, headers=H, json={"username": "u", "outcome": "success"})
    assert resp.status_code == 500


# ── #2207: POST /internal/bff/session/refresh-token ───────────────────────────────────────

HANDOFF = "/internal/bff/session/refresh-token"
#: Synthetic test-only stand-ins (the decoder below is stubbed; nothing is a credential).
SSO_AT, PW_AT, SVC_AT, BAD_AT = "at-sso-test", "at-password-test", "at-service-test", "at-bad"
RT = "rt-test-value"
_CLAIMS = {
    SSO_AT: {"preferred_username": "monitor.sub", "groups": ["/chains/fptshop"],
             "identity_provider": "frt-identity", "azp": "agentos-bff"},
    PW_AT: {"preferred_username": "finance.lead", "groups": ["/chains/fptshop"],
            "azp": "agentos-bff"},
    SVC_AT: {"preferred_username": "service-account-agentos-runtime-fptshop",
             "azp": "agentos-runtime-fptshop", "chain": "fptshop",
             "identity_provider": "frt-identity"},
}


@pytest.fixture
def kept(monkeypatch) -> list[dict]:
    """Stub the canonical decoder + the refresh-token store; record what would be kept."""
    import jwt

    from services.runtime import directory_subject
    from services.runtime.tools import mcp_actor_token_refresh

    from services.api import routes_sessions

    def decode(token: str) -> dict:
        if token not in _CLAIMS:
            raise jwt.InvalidTokenError("bad signature")
        return dict(_CLAIMS[token])

    rows: list[dict] = []
    monkeypatch.setattr(auth_mod, "_decode_keycloak", decode)
    monkeypatch.setattr(directory_subject, "subject_of", lambda ref: f"sub:{ref}")
    monkeypatch.setattr(routes_sessions, "_get_vault", lambda: "the-vault")
    monkeypatch.setattr(mcp_actor_token_refresh, "store_refresh_token",
                        lambda vault, **kw: rows.append({"vault": vault, **kw}) or True)
    return rows


@pytest.fixture
def resumes(monkeypatch) -> list[dict]:
    """#3070: record the company-sign-in resume the handoff asks for (the resume itself is
    exercised for real in the ``sso`` tests below)."""
    from services.api import routes_sessions_resume

    calls: list[dict] = []

    async def resume(store, **kw):
        calls.append(kw)
        return []

    monkeypatch.setattr(routes_sessions_resume, "resume_company_sign_in_waits", resume)
    return calls


def _handoff(client, access=SSO_AT, refresh=RT, headers=H):
    return client.post(HANDOFF, headers=headers,
                       json={"access_token": access, "refresh_token": refresh})


def test_handoff_accepts_only_the_bff_token(client, kept):
    assert _handoff(client, headers={}).status_code == 401
    assert _handoff(client, headers={"Authorization": "Bearer edge-token"}).status_code == 401
    assert kept == []


def test_handoff_keeps_an_sso_sign_in_per_tenant_and_person(client, kept, resumes):
    resp = _handoff(client)
    assert resp.status_code == 204, resp.text
    assert kept == [{"vault": "the-vault", "tenant_id": "fptshop",
                     "person": "sub:monitor.sub", "refresh_token": RT}]
    # #3070: the stored sign-in resumes THAT person's company-sign-in waits (same key)
    assert resumes == [{"tenant_id": "fptshop", "actor": "sub:monitor.sub",
                        "token": SSO_AT, "refresh_token": RT}]


@pytest.mark.parametrize("access", [PW_AT, SVC_AT])
def test_handoff_keeps_nothing_for_a_password_or_service_token(client, kept, resumes, access):
    assert _handoff(client, access=access).status_code == 204
    assert kept == [] and resumes == []  # #3070: nothing stored ⇒ nothing resumed


def test_handoff_stands_when_the_resume_fails(client, kept, monkeypatch):
    """#3070: the resume is best-effort — the sign-in and the stored token stand."""
    from services.api import routes_sessions_resume

    async def broken(store, **kw):
        raise RuntimeError("temporal down")

    monkeypatch.setattr(routes_sessions_resume, "resume_company_sign_in_waits", broken)
    assert _handoff(client).status_code == 204 and len(kept) == 1


def test_handoff_rejects_an_unverifiable_access_token(client, kept):
    assert _handoff(client, access=BAD_AT).status_code == 401
    assert kept == []


@pytest.mark.parametrize("body", [
    {"access_token": SSO_AT},
    {"access_token": SSO_AT, "refresh_token": ""},
    {"access_token": "a" * 20000, "refresh_token": RT},
    {"access_token": SSO_AT, "refresh_token": "r" * 20000},
])
def test_handoff_rejects_missing_or_unbounded_tokens(client, kept, body):
    assert client.post(HANDOFF, headers=H, json=body).status_code == 422
    assert kept == []


# ── #3070: a NEW company sign-in (and only that) resumes a ``broker_token`` wait ──────────

HOME, TARGET = "fptshop", "long_chau"
SSO_PERSON = "sub:monitor.sub"          # ``actor_subject`` of SSO_AT's username (``kept``)
RUN_OF = {HOME: "run_home_1", TARGET: "run_target_1"}
OLD_RT, OLD_AT = "rt-old-session", "at-old-session"   # synthetic, of the ended SSO session


def _expired_jwt() -> str:
    """A synthetic, unsigned JWT-shaped string whose ``exp`` is past (not a credential)."""
    import base64
    import json
    import time

    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    return f"{part({'alg': 'none'})}.{part({'exp': int(time.time()) - 60})}.sig"


class _ConnStore(_SpyStore):
    def _conn(self):
        class _C:
            def __enter__(self):
                return object()

            def __exit__(self, *a):
                return False
        return _C()


def _slot(vault, variant: str, tenant: str = HOME) -> str | None:
    from services.runtime.tools import mcp_actor_token_refresh as refresh

    return refresh._load(vault, tenant_id=tenant, person=SSO_PERSON,  # noqa: SLF001
                         variant=variant)


@pytest.fixture
def sso(monkeypatch, client):
    """The REAL handoff → store → resume chain on the in-memory vault double. Stubbed only at
    the seams the code reads them through: the token decoder, the waits (one ``broker_token``
    wait per tenant, both on the person's actor slot), the grant table and the signal — which
    records, AT SIGNAL TIME, the refresh + cached-access slot the resumed step would read."""
    import jwt

    from services.api import routes_sessions, routes_sessions_resume
    from services.runtime import directory_subject, session_resume
    from services.runtime.tools import mcp_actor_token_refresh as refresh
    from services.runtime.tools.mcp_person_session import BROKER_TOKEN_CAUSE, wait_source
    from services.runtime.workers import cross_tenant_staff as xts
    from services.tests._session_vault_double import TestSessionVault

    def decode(token: str) -> dict:
        if token not in _CLAIMS:
            raise jwt.InvalidTokenError("bad signature")
        return dict(_CLAIMS[token])

    vault = TestSessionVault()
    source = wait_source(item_actor=SSO_PERSON)
    state = {"vault": vault, "grants": {}, "signalled": [], "listed": None,
             "waits": {t: [{"id": f"t_{t}", "run_id": RUN_OF[t], "step_id": "s_read",
                            "worker_id": "wk_x", "assignee": SSO_PERSON,
                            "source_system": source, "wait_cause": BROKER_TOKEN_CAUSE}]
                       for t in (HOME, TARGET)}}
    # the ENDED session's tokens are still in the vault, the access token still cached
    for tenant in (HOME, TARGET):
        refresh.store_refresh_token(vault, tenant_id=tenant, person=SSO_PERSON,
                                    refresh_token=OLD_RT)
        refresh._put(vault, tenant_id=tenant, person=SSO_PERSON, token=OLD_AT,  # noqa: SLF001
                     ttl=300, variant=refresh.ACCESS_VARIANT)

    def pending(store, *, tenant_id, assignee, source_system=None):
        return [dict(w) for w in state["waits"].get(tenant_id, []) if w["assignee"] == assignee
                and (source_system is None or w["source_system"] == source_system)]

    async def resolve(store, task_id, *, run_id, resolved_by, session_key=None):
        for rows in state["waits"].values():  # like ``complete_task``: only once
            for row in list(rows):
                if row["id"] == task_id:
                    rows.remove(row)
                    return True
        return False

    async def signal(run_id, *, payload):
        tenant = next(t for t, r in RUN_OF.items() if r == run_id)
        state["signalled"].append({
            "run": run_id, "refresh": _slot(vault, refresh.REFRESH_VARIANT, tenant),
            "cached_access": _slot(vault, refresh.ACCESS_VARIANT, tenant)})

    monkeypatch.setattr(auth_mod, "_decode_keycloak", decode)
    monkeypatch.setattr(directory_subject, "subject_of", lambda ref: f"sub:{ref}")
    monkeypatch.setattr(routes_auth, "_get_store", lambda: _ConnStore())
    monkeypatch.setattr(routes_sessions, "_get_vault", lambda: vault)
    monkeypatch.setattr(session_resume, "pending_login_waits", pending)
    monkeypatch.setattr(session_resume, "resolve_login_wait", resolve)
    monkeypatch.setattr(routes_sessions_resume, "_signal_run_login_ready", signal)
    monkeypatch.setattr(xts, "target_tenants", lambda conn, *, person_sub: (
        state["listed"] if state["listed"] is not None else sorted(
            t for (p, t), a in state["grants"].items() if p == person_sub and a.active)))
    monkeypatch.setattr(xts, "access", lambda conn, *, person_sub, target_tenant: state[
        "grants"].get((person_sub, target_tenant), xts.Access("none")))
    return state


def _pending_ids(state) -> list[str]:
    return sorted(w["id"] for rows in state["waits"].values() for w in rows)


def test_new_company_sign_in_resumes_the_wait_once_after_the_token_is_stored(client, sso):
    """Red when the resume runs before ``store_refresh_token`` (the ``/auth/me`` ordering gap
    of #3070), when the cached access token of the ended session survives, or when the
    handoff resumes nothing: the step would read the OLD session again and burn a wait."""
    from services.runtime.tools import mcp_actor_token_refresh as refresh
    from services.runtime.tools.mcp_user_token import load_actor_token

    assert _handoff(client).status_code == 204
    assert sso["signalled"] == [  # exactly once, home tenant only (no grant elsewhere)
        {"run": RUN_OF[HOME], "refresh": RT, "cached_access": None}]
    assert _pending_ids(sso) == [f"t_{TARGET}"]
    # the per-run slot the step falls back to carries THIS sign-in's bearer too
    assert load_actor_token(sso["vault"], tenant_id=HOME, run_id=RUN_OF[HOME],
                            person=SSO_PERSON, worker_id="wk_x") == SSO_AT
    assert _handoff(client).status_code == 204  # a second sign-in finds no wait
    assert len(sso["signalled"]) == 1
    assert _slot(sso["vault"], refresh.REFRESH_VARIANT, TARGET) == OLD_RT  # ungranted tenant


def test_resumed_step_mints_from_the_new_sign_in(client, sso, monkeypatch):
    """Through ``actor_access_token`` (what the resumed step calls). Keycloak is faked behind
    the ONE outbound door as it behaves for an ended session: ``invalid_grant`` for every
    refresh token but the new sign-in's."""
    import json

    from services.api import routes_sessions_resume
    from services.runtime.tools import http_gateway
    from services.runtime.tools import mcp_actor_token_refresh as refresh
    from services.runtime.tools.http_gateway import HttpFetchResult

    monkeypatch.setenv("AGENTOS_KEYCLOAK_INTERNAL_URL", "http://kc.test/realms/ain-dev")
    monkeypatch.setenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID", "agentos-bff")
    monkeypatch.setenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_SECRET", "test-secret-not-real")
    presented: list[str] = []

    async def keycloak(client_, method, url, *, data=None, **_kw):
        presented.append(str((data or {}).get("refresh_token")))
        if presented[-1] != RT:
            return HttpFetchResult(status_code=400,
                                   body=json.dumps({"error": "invalid_grant"}).encode())
        return HttpFetchResult(status_code=200, body=json.dumps(
            {"access_token": "at-new-session", "expires_in": 300}).encode())

    monkeypatch.setattr(http_gateway, "fetch", keycloak)
    minted: list[str | None] = []

    async def signal(run_id, *, payload):
        minted.append(refresh.actor_access_token(sso["vault"], tenant_id=HOME,
                                                 person=SSO_PERSON))

    monkeypatch.setattr(routes_sessions_resume, "_signal_run_login_ready", signal)
    assert _handoff(client).status_code == 204
    assert minted == ["at-new-session"] and presented == [RT]


def _active_grant():
    from services.runtime.workers.cross_tenant_staff import Access

    return Access("active", None)


def test_sign_in_at_home_replaces_the_slot_and_resumes_in_a_granted_tenant(client, sso):
    """Red when the handoff stores under the HOME tenant only: the step of a cross-tenant
    actor reads the RUN tenant's slot (``policy.tenant_id``), which no sign-in replaced."""
    sso["grants"][(SSO_PERSON, TARGET)] = _active_grant()
    assert _handoff(client).status_code == 204
    assert sorted(sso["signalled"], key=lambda s: s["run"]) == [
        {"run": RUN_OF[HOME], "refresh": RT, "cached_access": None},
        {"run": RUN_OF[TARGET], "refresh": RT, "cached_access": None}]
    assert _pending_ids(sso) == []


@pytest.mark.parametrize("listed", [None, [TARGET]], ids=["no-grant", "revoked-since-listed"])
def test_without_a_live_grant_the_other_tenant_is_untouched(client, sso, listed):
    """``revoked-since-listed``: the tenant is still listed but the grant read NOW is not
    active — the same re-check ``refill_waits`` applies; neither slot nor wait is touched."""
    from services.runtime.tools import mcp_actor_token_refresh as refresh
    from services.runtime.workers.cross_tenant_staff import Access

    sso["listed"] = listed
    if listed:
        sso["grants"][(SSO_PERSON, TARGET)] = Access("revoked", None)
    assert _handoff(client).status_code == 204
    assert [s["run"] for s in sso["signalled"]] == [RUN_OF[HOME]]
    assert _pending_ids(sso) == [f"t_{TARGET}"]
    assert _slot(sso["vault"], refresh.REFRESH_VARIANT, TARGET) == OLD_RT
    assert _slot(sso["vault"], refresh.ACCESS_VARIANT, TARGET) == OLD_AT


@pytest.mark.parametrize(("access", "refresh_token"), [
    (PW_AT, RT), (SVC_AT, RT), (SSO_AT, _expired_jwt())],
    ids=["password", "service", "expired-refresh-token"])
def test_a_handoff_that_stores_nothing_resumes_nothing(client, sso, access, refresh_token):
    from services.runtime.tools import mcp_actor_token_refresh as refresh

    sso["grants"][(SSO_PERSON, TARGET)] = _active_grant()
    assert _handoff(client, access=access, refresh=refresh_token).status_code == 204
    assert sso["signalled"] == [] and _pending_ids(sso) == [f"t_{HOME}", f"t_{TARGET}"]
    for tenant in (HOME, TARGET):  # the previous slots stand
        assert _slot(sso["vault"], refresh.REFRESH_VARIANT, tenant) == OLD_RT


def test_a_portal_reload_leaves_a_company_sign_in_wait_parked(sso):
    """The ``/auth/me`` path (#3070 root cause): a live bearer — possibly of the SAME SSO
    session — no longer resumes a ``broker_token`` wait: no slot written, no signal, the
    wait stays; a ``bearer`` wait on the same slot is refilled and resumed as before."""
    import asyncio

    from prometheus_client import REGISTRY

    from services.api.routes_sessions_resume import resume_session_waits
    from services.runtime.tools.mcp_user_token import load_actor_token

    def deferred() -> float:
        return REGISTRY.get_sample_value("agentos_person_session_wait_refill_total",
                                         {"cause": "broker_token", "outcome": "deferred"}) or 0

    before = deferred()
    assert asyncio.run(resume_session_waits(_ConnStore(), tenant_id=HOME, actor=SSO_PERSON,
                                            token=SSO_AT)) == []
    assert sso["signalled"] == [] and _pending_ids(sso) == [f"t_{HOME}", f"t_{TARGET}"]
    assert load_actor_token(sso["vault"], tenant_id=HOME, run_id=RUN_OF[HOME],
                            person=SSO_PERSON, worker_id="wk_x") is None
    assert deferred() == before + 1

    bearer_wait = {**sso["waits"][HOME][0], "id": "t_bearer", "run_id": "run_home_2",
                   "wait_cause": None}
    RUN_OF["bearer"] = "run_home_2"
    try:
        sso["waits"][HOME].append(bearer_wait)
        assert asyncio.run(resume_session_waits(_ConnStore(), tenant_id=HOME,
                                                actor=SSO_PERSON, token=SSO_AT)) == ["run_home_2"]
    finally:
        del RUN_OF["bearer"]
    assert _pending_ids(sso) == [f"t_{HOME}", f"t_{TARGET}"]  # only the bearer wait left
    assert load_actor_token(sso["vault"], tenant_id=HOME, run_id="run_home_2",
                            person=SSO_PERSON, worker_id="wk_x") == SSO_AT
