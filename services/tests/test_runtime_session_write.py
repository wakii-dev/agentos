"""Runtime session write-back (HR-07b R-4, Design G-2, AD-9).

``PUT /runtime/sessions/{key}/storage-state`` lets the worker runtime store a session it
just refreshed in the browser pool. It is a WRITE to a person's login credential, so it
passes the same three gates as the read (tenant from the token's ``chain``, worker
binding, ``on_behalf_of`` = owner) and adds two of its own: cookies/origins only of the
session's portal, and ``expected_generation`` = the stored ``credential_generation`` (a
runtime refresh never overwrites a newer login of the person).

Two lanes:

* OFFLINE (no database): the routes on a bare FastAPI app with the in-memory vault
  double (``_session_vault_double`` — production access policy, in-memory storage) and
  the runtime client against a fake ``httpx``. Run with
  ``pytest --noconftest -o addopts='' -k "not _pg"``.
* PG (``*_pg``): the real ``SessionVault.put_if_generation`` SQL on a migrated clone
  (``pg_store``). Needs the EKS test Job (``scripts/test-eks.sh``).

No cookie value ever appears in a response, an audit payload or a log line.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.tests._session_vault_double import TestSessionVault as _VaultDouble

_TENANT = "fptshop"
_OWNER = "hr.lead"
_WORKER = "automation_portal_api"
_PORTAL = "econtract"
_LOGIN = "https://econtract.fpt.com/app/"
_KEY = "sess_hr"
_JWT_KEY = "k" * 32  # test-only HS256 key; the route never verifies the signature


def _jwt(exp: float) -> str:
    import jwt as pyjwt
    return pyjwt.encode({"exp": int(exp), "sub": "x"}, _JWT_KEY, algorithm="HS256")


def _state(*, exp: float, domain: str = "econtract.fpt.com", extra: list | None = None,
           origins: list | None = None) -> dict:
    cookies = [{"name": "access_token", "value": _jwt(exp), "domain": domain, "path": "/"}]
    return {"cookies": cookies + list(extra or []),
            "origins": origins if origins is not None else [
                {"origin": "https://econtract.fpt.com", "localStorage": []}]}


class _Vault(_VaultDouble):
    """The suite's vault double + the credential generation it does not model yet.

    ``put`` bumps ``credential_generation`` like production; ``put_if_generation``
    mirrors the production conditional UPDATE (key + tenant + generation + not revoked
    + owner + worker binding; ``expires_at`` COALESCE'd like ``put``;
    actor/source_system/status untouched)."""

    def put(self, key, value, **kw):  # noqa: ANN001 - double signature mirrors parent
        prev = (self._store.get(key) or {}).get("credential_generation", 0)
        super().put(key, value, **kw)
        self._store[key]["credential_generation"] = prev + 1

    def put_if_generation(self, key, value, *, expected_generation, tenant_id, actor,
                          worker_id, ttl_seconds):
        row = self._store.get(key)
        if (not row or row["tenant_id"] != tenant_id or row["revoked"]
                or row.get("credential_generation", 0) != expected_generation
                or row["actor"] != actor or worker_id not in self._bindings.get(key, set())):
            return None
        row["encrypted"] = self._enc(value)
        if ttl_seconds:
            row["expires_at"] = time.time() + ttl_seconds
        row["credential_generation"] = expected_generation + 1
        return row["credential_generation"]


class _Store:
    def __init__(self) -> None:
        self.audits: list[dict] = []

    def audit(self, **kw) -> None:
        self.audits.append(kw)


def _principal(*, kind: str = "service", tenant: str | None = _TENANT,
               worker_id: str | None = None):
    from services.api.auth import Principal
    return Principal(username="service-account-agentos-runtime-fptshop", email="", name="",
                     roles=[], groups=[], kind=kind, worker_id=worker_id, tenant_id=tenant)


@pytest.fixture
def api(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import services.api.routes_runtime_sessions as rts
    from services.api.auth import current_principal

    vault, store = _Vault(), _Store()
    monkeypatch.setattr(rts, "_get_vault", lambda: vault)
    monkeypatch.setattr(rts, "_get_store", lambda: store)
    app = FastAPI()
    app.include_router(rts.router)
    who = {"p": _principal()}
    app.dependency_overrides[current_principal] = lambda: who["p"]
    vault.upsert_portal(_PORTAL, tenant_id=_TENANT, display_name="eContract", login_url=_LOGIN)
    old = _state(exp=time.time() + 60)
    vault.put(_KEY, json.dumps(old).encode(), actor=_OWNER, source_system=_PORTAL,
              tenant_id=_TENANT, ttl_seconds=60)
    vault.bind_worker(_KEY, _WORKER, bound_by=_OWNER)
    return SimpleNamespace(client=TestClient(app), vault=vault, store=store, who=who, old=old)


def _put(api, *, key: str = _KEY, generation=1, state: dict | None = None,
         worker: str = _WORKER, owner: str | None = _OWNER):
    body = {"worker_id": worker, "expected_generation": generation,
            "storage_state": state if state is not None else _state(exp=time.time() + 3600)}
    if owner is not None:
        body["on_behalf_of"] = owner
    return api.client.put(f"/runtime/sessions/{key}/storage-state", json=body)


def _read(api, *, owner: str = _OWNER):
    return api.client.post(f"/runtime/sessions/{_KEY}/storage-state",
                           json={"worker_id": _WORKER, "on_behalf_of": owner})


def _unchanged(api) -> None:
    row = api.vault._store[_KEY]
    assert row["credential_generation"] == 1
    assert json.loads(api.vault._dec(row["encrypted"])) == api.old
    assert api.store.audits == []


# ── write: success ───────────────────────────────────────────────────────────

def test_write_ok_bumps_generation_and_expiry(api):
    exp = time.time() + 3600
    new = _state(exp=exp)
    before = api.vault._store[_KEY]["expires_at"]
    r = _put(api, state=new)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["credential_generation"] == 2
    assert body["expires_at"] == pytest.approx(exp, abs=5)
    row = api.vault._store[_KEY]
    assert row["credential_generation"] == 2
    assert row["expires_at"] > before and row["expires_at"] == pytest.approx(exp, abs=5)
    assert row["actor"] == _OWNER and row["source_system"] == _PORTAL
    # The read now serves the refreshed state at the new generation.
    read = _read(api).json()
    assert read["credential_generation"] == 2
    assert read["storage_state"] == new
    # Exactly one audit row, no cookie value in it.
    assert len(api.store.audits) == 1
    audit = api.store.audits[0]
    assert audit["event_type"] == "session.refreshed"
    assert audit["tenant_id"] == _TENANT
    assert audit["payload"] == {"session_key": _KEY, "credential_generation": 2,
                                "reason": "token_refresh"}
    assert new["cookies"][0]["value"] not in json.dumps(audit, default=str)


def test_write_keeps_parent_domain_cookie_of_the_portal(api):
    """``.fpt.com`` domain-matches ``econtract.fpt.com`` (RFC 6265) — the same rule the
    runtime's ``host_storage_state`` keeps, so a write it sends is never refused."""
    extra = [{"name": "lang", "value": "vi", "domain": ".fpt.com", "path": "/"}]
    r = _put(api, state=_state(exp=time.time() + 3600, extra=extra))
    assert r.status_code == 200, r.text


def _stored(api) -> dict:
    return json.loads(api.vault._dec(api.vault._store[_KEY]["encrypted"]))


def test_write_merges_into_the_stored_payload(api):
    """I-2: only ``cookies``/``origins`` are replaced; ``jwt`` / ``sessionStorage`` (which
    browser replay injects for SPA portals) survive a refresh."""
    old = {**_state(exp=time.time() + 60), "jwt": "old.jwt.value",
           "sessionStorage": {"https://econtract.fpt.com": {"k": "v"}}}
    api.vault._store[_KEY]["encrypted"] = api.vault._enc(json.dumps(old).encode())
    new = _state(exp=time.time() + 3600, origins=[])
    assert _put(api, state=new).status_code == 200
    got = _stored(api)
    assert got == {"cookies": new["cookies"], "origins": [], "jwt": "old.jwt.value",
                   "sessionStorage": old["sessionStorage"]}


def test_write_merges_into_a_nested_storage_state(api):
    """A blob that nests the Playwright state under ``storage_state`` keeps that shape."""
    old = {"storage_state": {**_state(exp=time.time() + 60), "extra": 1}, "jwt": "j"}
    api.vault._store[_KEY]["encrypted"] = api.vault._enc(json.dumps(old).encode())
    new = _state(exp=time.time() + 3600)
    assert _put(api, state=new).status_code == 200
    got = _stored(api)
    assert got == {"storage_state": {**new, "extra": 1}, "jwt": "j"}
    assert _read(api).json()["storage_state"] == new


def test_write_public_suffix_cookie_422(api):
    """M-1: a cookie on a single-label domain (``.com``) would be a supercookie."""
    for dom in (".com", "com"):
        extra = [{"name": "sid", "value": "v", "domain": dom}]
        r = _put(api, state=_state(exp=time.time() + 3600, extra=extra))
        assert r.status_code == 422, dom
        assert "storage_state.cookies[1].domain" in r.json()["detail"]["fields"]
    _unchanged(api)


def test_write_too_many_cookies_422(api):
    """M-3: more than 300 cookies ⇒ 422 naming the limit, not a value."""
    extra = [{"name": f"c{i}", "value": "SECRETVAL", "domain": "econtract.fpt.com"}
             for i in range(300)]
    r = _put(api, state=_state(exp=time.time() + 3600, extra=extra))  # 301 cookies
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["error"] == "VALIDATION_ERROR"
    assert "300" in detail["fields"]["storage_state.cookies"]
    assert "SECRETVAL" not in r.text
    _unchanged(api)
    ok = _state(exp=time.time() + 3600, extra=extra[:299])  # exactly 300 ⇒ accepted
    assert _put(api, state=ok).status_code == 200


def test_write_oversized_state_422(api):
    """M-3: a storage_state over 1 MB serialized ⇒ 422 naming the limit, not a value."""
    big = "B" * 1_000_000
    origins = [{"origin": "https://econtract.fpt.com",
                "localStorage": [{"name": "blob", "value": big}]}]
    r = _put(api, state=_state(exp=time.time() + 3600, origins=origins))
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert "1000000" in detail["fields"]["storage_state"]
    assert big[:64] not in r.text
    _unchanged(api)


# ── write: the three read gates ──────────────────────────────────────────────

def test_write_wrong_tenant_403(api):
    api.who["p"] = _principal(tenant="long_chau")
    r = _put(api)
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"
    _unchanged(api)


def test_write_chainless_token_403(api):
    api.who["p"] = _principal(tenant=None)
    r = _put(api)
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"
    _unchanged(api)


def test_write_unbound_worker_403(api):
    r = _put(api, worker="automation_other")
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"
    _unchanged(api)


def test_write_worker_claim_cannot_be_widened_403(api):
    api.who["p"] = _principal(worker_id="automation_other")
    r = _put(api)
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"
    _unchanged(api)


def test_write_not_owner_403(api):
    r = _put(api, owner="someone.else")
    assert r.status_code == 403
    detail = r.json()["detail"]
    assert detail["error"] == "SESSION_NOT_OWNED_BY_RUNNER"
    assert detail["code"] == "awaiting_login"
    assert detail["source_system"] == _PORTAL
    _unchanged(api)


def test_write_without_on_behalf_of_403(api):
    """A write is never delegated: no (or a blank) ``on_behalf_of`` ⇒ refused outright."""
    for owner in (None, "", "   "):
        r = _put(api, owner=owner)
        assert r.status_code == 403, owner
        assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"
    _unchanged(api)


def test_write_service_eligible_binding_still_requires_the_owner(api):
    """I-1: the owner's ``service_eligible`` delegation is for unattended REUSE (the read
    still honours it); replacing the person's credential is never delegated."""
    assert api.vault.mark_service_eligible(_KEY, _WORKER, by=_OWNER)
    assert _read(api, owner="someone.else").status_code == 200  # read carve-out unchanged
    r = _put(api, owner="someone.else")
    assert r.status_code == 403
    detail = r.json()["detail"]
    assert (detail["error"], detail["code"]) == ("SESSION_NOT_OWNED_BY_RUNNER", "awaiting_login")
    r = _put(api, owner=None)
    assert r.status_code == 403 and r.json()["detail"]["error"] == "SESSION_FORBIDDEN"
    _unchanged(api)
    assert _put(api).status_code == 200  # the owner may write


def test_write_pins_owner_and_binding_in_the_update(api, monkeypatch):
    """I-1b: the UPDATE gets the owner + worker the gate approved, so an unbind or an
    ownership transfer landing between gate and write matches nothing ⇒ 409."""
    seen: dict = {}
    real = api.vault.put_if_generation

    def _spy(*a, **kw):
        seen.update(kw)
        return real(*a, **kw)

    monkeypatch.setattr(api.vault, "put_if_generation", _spy)
    assert _put(api).status_code == 200
    assert (seen["actor"], seen["worker_id"]) == (_OWNER, _WORKER)
    for race in (lambda: api.vault.unbind_worker(_KEY, _WORKER),
                 lambda: api.vault.transfer_owner(_KEY, "new.owner", tenant_id=_TENANT)):
        gen = api.vault._store[_KEY]["credential_generation"]
        real_meta = api.vault.read_meta

        def _racy(*a, _race=race, _real=real_meta, **kw):
            meta = _real(*a, **kw)
            _race()  # lands after the gate read the owner, before the UPDATE
            return meta

        monkeypatch.setattr(api.vault, "read_meta", _racy)
        r = _put(api, generation=gen)
        assert r.status_code == 409, r.text
        assert api.vault._store[_KEY]["credential_generation"] == gen
        monkeypatch.setattr(api.vault, "read_meta", real_meta)
        api.vault.bind_worker(_KEY, _WORKER, bound_by=_OWNER)
        api.vault.transfer_owner(_KEY, _OWNER, tenant_id=_TENANT)


def test_write_human_token_403(api):
    api.who["p"] = _principal(kind="human")
    r = _put(api)
    assert r.status_code == 403
    _unchanged(api)


def test_write_revoked_session_403(api):
    api.vault.revoke(_KEY, tenant_id=_TENANT)
    r = _put(api)
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"
    assert api.store.audits == []


def test_write_machine_credential_key_403(api):
    """Only a PERSON's login session is a browser storage_state the runtime refreshes;
    an operator-stored machine credential (``api_cred:``) is never overwritten here."""
    key = "api_cred:fptshop:op1:bearer"
    api.vault.put(key, b'{"token": "x"}', actor="ops", source_system=_PORTAL, tenant_id=_TENANT)
    api.vault.bind_worker(key, _WORKER, bound_by="ops")
    r = _put(api, key=key, owner="ops")
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"
    assert api.vault._store[key]["credential_generation"] == 1


def test_write_missing_session_404(api):
    r = _put(api, key="sess_absent")
    assert r.status_code == 404
    assert r.json()["detail"]["error"] == "SESSION_NOT_FOUND"


# ── write: portal origin ─────────────────────────────────────────────────────

def test_write_cross_origin_cookie_422(api):
    idp_value = _jwt(time.time() + 9999)
    extra = [{"name": "ESTSAUTH", "value": idp_value, "domain": "login.microsoftonline.com"}]
    r = _put(api, state=_state(exp=time.time() + 3600, extra=extra))
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["error"] == "VALIDATION_ERROR"
    assert "storage_state.cookies[1].domain" in detail["fields"]
    assert "login.microsoftonline.com" in detail["fields"]["storage_state.cookies[1].domain"]
    assert idp_value not in r.text and "ESTSAUTH" not in r.text
    _unchanged(api)


def test_write_cookie_without_domain_422(api):
    extra = [{"name": "sid", "value": "v"}]
    r = _put(api, state=_state(exp=time.time() + 3600, extra=extra))
    assert r.status_code == 422
    assert "storage_state.cookies[1].domain" in r.json()["detail"]["fields"]
    _unchanged(api)


def test_write_lookalike_host_422(api):
    """``evilfpt.com`` / ``econtract.fpt.com.evil.io`` do not domain-match the portal."""
    for dom in ("evilfpt.com", "econtract.fpt.com.evil.io"):
        r = _put(api, state=_state(exp=time.time() + 3600, domain=dom))
        assert r.status_code == 422, dom
    _unchanged(api)


def test_write_cross_origin_storage_origin_422(api):
    origins = [{"origin": "https://login.microsoftonline.com", "localStorage": []}]
    r = _put(api, state=_state(exp=time.time() + 3600, origins=origins))
    assert r.status_code == 422
    assert "storage_state.origins[0].origin" in r.json()["detail"]["fields"]
    _unchanged(api)


def test_write_without_portal_cookies_422(api):
    r = _put(api, state={"cookies": [], "origins": []})
    assert r.status_code == 422
    assert "storage_state.cookies" in r.json()["detail"]["fields"]
    _unchanged(api)


def test_write_malformed_storage_state_422(api):
    for bad in ({"cookies": "x"}, {"cookies": ["x"]},
                {"cookies": _state(exp=time.time() + 60)["cookies"], "origins": [1]}):
        r = _put(api, state=bad)
        assert r.status_code == 422, bad
    _unchanged(api)


def test_write_unknown_portal_422(api):
    api.vault.delete_portal(_PORTAL, tenant_id=_TENANT)
    r = _put(api)
    assert r.status_code == 422
    assert r.json()["detail"]["error"] == "VALIDATION_ERROR"
    _unchanged(api)


# ── write: generation ────────────────────────────────────────────────────────

def test_write_stale_generation_409_and_unchanged(api):
    r = _put(api, generation=0)
    assert r.status_code == 409
    assert r.json()["detail"]["error"] == "SESSION_GENERATION_CONFLICT"
    _unchanged(api)


def test_write_after_a_newer_login_409(api):
    """The person logged in again after the runtime read gen 1 → gen 2; the runtime's
    refresh of the OLD state must not overwrite it."""
    newer = _state(exp=time.time() + 7200)
    api.vault.put(_KEY, json.dumps(newer).encode(), actor=_OWNER, source_system=_PORTAL,
                  tenant_id=_TENANT)
    r = _put(api, generation=1)
    assert r.status_code == 409
    assert json.loads(api.vault._dec(api.vault._store[_KEY]["encrypted"])) == newer


def test_write_generation_must_be_a_strict_int_422(api):
    for bad in (True, "1", 1.5, -1):
        r = _put(api, generation=bad)
        assert r.status_code == 422, bad
    _unchanged(api)


# ── read: unchanged contract + generation ───────────────────────────────────

def test_read_returns_generation(api):
    r = _read(api)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"storage_state", "session", "credential_generation"}
    assert body["credential_generation"] == 1
    assert body["storage_state"] == {"cookies": api.old["cookies"], "origins": api.old["origins"]}
    assert body["session"] == api.old


def test_read_gates_unchanged(api):
    assert _read(api, owner="someone.else").json()["detail"]["code"] == "awaiting_login"
    api.who["p"] = _principal(tenant="long_chau")
    assert _read(api).json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_read_generation_is_taken_before_the_blob(api, monkeypatch):
    """Race guard: the generation is read BEFORE the blob, so a re-login landing in
    between yields (newer blob, older generation) → the later write 409s and re-reads,
    never (older blob, newer generation) → overwrite of the newer login."""
    order: list[str] = []
    real_ctx, real_get = api.vault.probe_context, api.vault.get
    monkeypatch.setattr(api.vault, "probe_context",
                        lambda *a, **k: order.append("generation") or real_ctx(*a, **k))
    monkeypatch.setattr(api.vault, "get", lambda *a, **k: order.append("blob") or real_get(*a, **k))
    assert _read(api).status_code == 200
    assert order == ["generation", "blob"]


def test_old_import_path_still_works():
    from services.api.routes_portal_catalog import runtime_read_session
    from services.api import routes_runtime_sessions as rts
    assert runtime_read_session is rts.runtime_read_session


def test_runtime_routes_live_in_one_router():
    import services.api.routes_portal_catalog as rpc
    import services.api.routes_runtime_sessions as rts
    import services.api.routes_sessions as rs

    got = {(r.path, m) for r in rts.router.routes for m in r.methods}
    assert got == {("/runtime/sessions/{session_key}/storage-state", "POST"),
                   ("/runtime/sessions/{session_key}/storage-state", "PUT")}
    assert not [r for r in rpc.router.routes if r.path.startswith("/runtime/")]
    assert rts._get_vault is rs._get_vault  # one vault singleton across session routers
    app_src = (Path(rts.__file__).parent / "app.py").read_text(encoding="utf-8")
    assert "app.include_router(routes_runtime_sessions.router)" in app_src


# ── runtime client ───────────────────────────────────────────────────────────

class _Resp:
    def __init__(self, status: int, body: dict) -> None:
        self.status_code, self._body = status, body

    def json(self) -> dict:
        return self._body


@pytest.fixture
def client(monkeypatch):
    import services.runtime.runtime_session_client as rsc

    calls: list[dict] = []
    reply = {"resp": _Resp(200, {"credential_generation": 2, "expires_at": 1.0})}

    def _put(url, **kw):
        calls.append({"url": url, **kw})
        return reply["resp"]

    monkeypatch.setattr(rsc.httpx, "put", _put)
    monkeypatch.setattr(rsc, "_api_base", lambda: "http://api.test")
    monkeypatch.setattr(rsc, "get_runtime_keycloak_client", lambda chain: SimpleNamespace(
        auth_header=lambda: {"Authorization": f"Bearer tok-{chain}"}))
    return SimpleNamespace(rsc=rsc, calls=calls, reply=reply)


def test_client_write_session_puts_the_body(client):
    state = _state(exp=time.time() + 3600)
    out = client.rsc.write_session(_KEY, _WORKER, chain=_TENANT, on_behalf_of=_OWNER,
                                   expected_generation=1, storage_state=state)
    assert out == {"credential_generation": 2, "expires_at": 1.0}
    (call,) = client.calls
    assert call["url"] == f"http://api.test/runtime/sessions/{_KEY}/storage-state"
    assert call["headers"] == {"Authorization": f"Bearer tok-{_TENANT}"}
    assert call["json"] == {"worker_id": _WORKER, "on_behalf_of": _OWNER,
                            "expected_generation": 1, "storage_state": state}
    assert call["timeout"] > 0


def test_client_write_session_omits_missing_on_behalf_of(client):
    client.rsc.write_session(_KEY, _WORKER, chain=_TENANT, on_behalf_of=None,
                             expected_generation=1, storage_state={"cookies": []})
    assert "on_behalf_of" not in client.calls[0]["json"]


def test_client_write_session_409_is_generation_conflict(client, caplog):
    rsc = client.rsc
    client.reply["resp"] = _Resp(409, {"detail": {"error": "SESSION_GENERATION_CONFLICT"}})
    state = _state(exp=time.time() + 3600)
    with caplog.at_level(logging.DEBUG), pytest.raises(rsc.RuntimeSessionError) as ei:
        rsc.write_session(_KEY, _WORKER, chain=_TENANT, on_behalf_of=_OWNER,
                          expected_generation=1, storage_state=state)
    assert (ei.value.status, ei.value.code) == (409, "SESSION_GENERATION_CONFLICT")
    assert state["cookies"][0]["value"] not in caplog.text


def test_client_write_session_maps_awaiting_login(client):
    rsc = client.rsc
    client.reply["resp"] = _Resp(403, {"detail": {
        "error": "SESSION_NOT_OWNED_BY_RUNNER", "code": "awaiting_login",
        "source_system": _PORTAL, "target_url": _LOGIN}})
    with pytest.raises(rsc.RuntimeSessionError) as ei:
        rsc.write_session(_KEY, _WORKER, chain=_TENANT, on_behalf_of="x",
                          expected_generation=1, storage_state={"cookies": []})
    e = ei.value
    assert (e.status, e.code, e.resolution_code) == (403, "SESSION_NOT_OWNED_BY_RUNNER",
                                                     "awaiting_login")
    assert (e.source_system, e.target_url) == (_PORTAL, _LOGIN)


# ── PG: the real conditional UPDATE (chưa chạy offline — needs pg_store) ─────

try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover - crypto is a hard dep in this repo
    _HAS_CRYPTO = False

_pg = pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography (Fernet) not available")


@pytest.fixture
def real_vault_pg(pg_store, monkeypatch):
    from services.tests._vault_real import real_vault
    return real_vault(dsn=pg_store.dsn, key=Fernet.generate_key().decode(),
                      monkeypatch=monkeypatch)


def _row_pg(pg_store, key: str) -> dict:
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(pg_store.dsn, row_factory=dict_row) as c:
        return c.execute(
            "SELECT actor, source_system, status, revoked, credential_generation, encrypted, "
            "extract(epoch from expires_at) AS expires_at, last_probe_alive_at "
            "FROM sessions WHERE key=%s", (key,)).fetchone()


#: The owner + bound worker the route's gate approved — re-pinned in the UPDATE (I-1b).
_PIN = {"actor": _OWNER, "worker_id": _WORKER}


def _seed_pg(v, value: bytes, **kw) -> None:
    v.put(_KEY, value, actor=_OWNER, tenant_id=_TENANT, **kw)
    v.bind_worker(_KEY, _WORKER, bound_by=_OWNER)


@_pg
def test_put_if_generation_pg_bumps_generation_and_expiry(real_vault_pg, pg_store):
    v = real_vault_pg
    _seed_pg(v, b'{"cookies": []}', source_system=_PORTAL, ttl_seconds=60)
    v._write_meta(_KEY, {"status": "captured"}, tenant_id=_TENANT)
    v.mark_probe_alive(_KEY, tenant_id=_TENANT)
    before = _row_pg(pg_store, _KEY)
    assert before["last_probe_alive_at"] is not None
    gen = v.put_if_generation(_KEY, b'{"cookies": [1]}', expected_generation=before[
        "credential_generation"], tenant_id=_TENANT, ttl_seconds=3600, **_PIN)
    after = _row_pg(pg_store, _KEY)
    assert gen == before["credential_generation"] + 1 == after["credential_generation"]
    assert float(after["expires_at"]) == pytest.approx(time.time() + 3600, abs=30)
    assert after["last_probe_alive_at"] is None
    # actor / source_system / status untouched (a refresh is not a new capture).
    assert (after["actor"], after["source_system"], after["status"]) == (
        _OWNER, _PORTAL, "captured")
    assert v._dec(bytes(after["encrypted"])) == b'{"cookies": [1]}'


@_pg
def test_put_if_generation_pg_no_ttl_keeps_expiry(real_vault_pg, pg_store):
    v = real_vault_pg
    _seed_pg(v, b"{}", ttl_seconds=600)
    before = _row_pg(pg_store, _KEY)
    assert v.put_if_generation(_KEY, b'{"a": 1}', expected_generation=before[
        "credential_generation"], tenant_id=_TENANT, ttl_seconds=None, **_PIN) is not None
    assert float(_row_pg(pg_store, _KEY)["expires_at"]) == pytest.approx(
        float(before["expires_at"]), abs=1)


@_pg
def test_put_if_generation_pg_stale_returns_none_and_row_unchanged(real_vault_pg, pg_store):
    v = real_vault_pg
    _seed_pg(v, b'{"v": 1}')
    v.put(_KEY, b'{"v": 2}', actor=_OWNER, tenant_id=_TENANT)  # a newer login
    before = _row_pg(pg_store, _KEY)
    assert v.put_if_generation(_KEY, b'{"v": "stale"}', expected_generation=before[
        "credential_generation"] - 1, tenant_id=_TENANT, ttl_seconds=3600, **_PIN) is None
    assert _row_pg(pg_store, _KEY) == before


@_pg
def test_put_if_generation_pg_other_tenant_or_revoked_is_none(real_vault_pg, pg_store):
    v = real_vault_pg
    _seed_pg(v, b'{"v": 1}')
    gen = _row_pg(pg_store, _KEY)["credential_generation"]
    assert v.put_if_generation(_KEY, b"{}", expected_generation=gen, tenant_id="long_chau",
                               ttl_seconds=None, **_PIN) is None
    v.revoke(_KEY, tenant_id=_TENANT)
    revoked = _row_pg(pg_store, _KEY)
    assert v.put_if_generation(_KEY, b'{"v": 9}', expected_generation=gen, tenant_id=_TENANT,
                               ttl_seconds=None, **_PIN) is None
    assert _row_pg(pg_store, _KEY) == revoked  # a revoke is never undone by a refresh
    assert v.put_if_generation("sess_absent", b"{}", expected_generation=0,
                               tenant_id=_TENANT, ttl_seconds=None, **_PIN) is None


@_pg
def test_put_if_generation_pg_other_owner_or_unbound_is_none(real_vault_pg, pg_store):
    """I-1b: an ownership transfer / unbind after the gate ⇒ the UPDATE matches nothing."""
    v = real_vault_pg
    _seed_pg(v, b'{"v": 1}')
    before = _row_pg(pg_store, _KEY)
    gen = before["credential_generation"]
    assert v.put_if_generation(_KEY, b'{"v": 9}', expected_generation=gen, tenant_id=_TENANT,
                               actor="someone.else", worker_id=_WORKER,
                               ttl_seconds=None) is None
    assert v.put_if_generation(_KEY, b'{"v": 9}', expected_generation=gen, tenant_id=_TENANT,
                               actor=_OWNER, worker_id="automation_other",
                               ttl_seconds=None) is None
    v.unbind_worker(_KEY, _WORKER)
    assert v.put_if_generation(_KEY, b'{"v": 9}', expected_generation=gen, tenant_id=_TENANT,
                               ttl_seconds=None, **_PIN) is None
    assert _row_pg(pg_store, _KEY) == before


@_pg
def test_put_if_generation_pg_requires_tenant_owner_and_worker(real_vault_pg):
    for kw in ({"tenant_id": "", **_PIN}, {"tenant_id": _TENANT, "actor": "", "worker_id": _WORKER},
               {"tenant_id": _TENANT, "actor": _OWNER, "worker_id": ""}):
        with pytest.raises(ValueError):
            real_vault_pg.put_if_generation(_KEY, b"{}", expected_generation=1,
                                            ttl_seconds=None, **kw)
