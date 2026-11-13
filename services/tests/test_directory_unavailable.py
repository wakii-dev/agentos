"""A user directory that cannot answer is a deployment fault, never "user unknown".

Found by the CI factory smoke (``docs/_handoff/digital-worker-factory-ci-seed.md`` pass 4,
group 1): the worker had no ``AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET``, the notify owner
lookup swallowed the ``RuntimeError`` into ``None`` and the step failed as
``NOTIFY_NO_RECIPIENT`` ("owner address unknown"). The same lookup feeds the scheduled
``datasets.raw_read`` gate (a misconfigured directory read as "lacks authorization") and
the credential-expiry job (read as ``no_address``). Each test is red when the
distinction is removed again.
"""
from __future__ import annotations

import httpx
import pytest

from services.runtime import keycloak_client as kc
from services.runtime.activities.notify_send import _keycloak_email as _REAL_KEYCLOAK_EMAIL
from services.tests.test_teach_rec_notify import (  # noqa: F401 (fixture)
    OWNER, _audits, _metric, _run, _seed, fptchat,
)


class _Directory:
    """Stub realm-admin client: ``users`` it lists, or ``error`` it raises."""

    def __init__(self, users: list[dict] | None = None, error: Exception | None = None):
        self.users = users or []
        self.error = error

    def list_users(self, search=None, **_):
        if self.error:
            raise self.error
        return list(self.users)

    def get_user_realm_roles(self, _uid):
        if self.error:
            raise self.error
        return [{"name": "finance.auditor"}]


@pytest.fixture
def unconfigured(monkeypatch):
    """The worker as found on CI: no admin client secret."""
    monkeypatch.setattr(kc, "_admin_client", None)
    monkeypatch.setattr("services.api.config.get_keycloak_admin_client_secret", lambda: None)


@pytest.fixture
def real_lookup(monkeypatch, fptchat):  # noqa: F811
    """``fptchat`` stubs the owner lookup to ``None``; restore the real one."""
    from services.runtime.activities import notify_send as ns

    monkeypatch.setattr(ns, "_keycloak_email", _REAL_KEYCLOAK_EMAIL)
    monkeypatch.setattr(ns, "PREPARE_BASE_DELAY_S", 0.0)
    return fptchat


# ── the shared lookup ────────────────────────────────────────────────────────

def test_missing_admin_secret_is_a_permanent_directory_error_naming_the_key(unconfigured):
    with pytest.raises(kc.DirectoryUnavailableError) as exc:
        kc.find_enabled_user(OWNER)
    assert exc.value.permanent and exc.value.config_key == kc.ADMIN_SECRET_KEY
    assert isinstance(exc.value, RuntimeError)  # admin routes still map it to 503


def test_unreachable_directory_is_a_transient_directory_error(monkeypatch):
    monkeypatch.setattr(kc, "get_keycloak_admin_client",
                        lambda: _Directory(error=httpx.ConnectError("refused")))
    with pytest.raises(kc.DirectoryUnavailableError) as exc:
        kc.find_enabled_user(OWNER)
    assert not exc.value.permanent and exc.value.config_key is None


def test_a_user_the_directory_does_not_hold_is_none(monkeypatch):
    monkeypatch.setattr(kc, "get_keycloak_admin_client",
                        lambda: _Directory(users=[{"username": "someone.else", "enabled": True}]))
    assert kc.find_enabled_user(OWNER) is None


# ── notify_send ──────────────────────────────────────────────────────────────

def test_unconfigured_directory_fails_notify_loud_with_its_own_code(
        pg_store, real_lookup, unconfigured):
    sent, _ = real_lookup
    run_id = _seed(pg_store, owner_email=None)
    before = _metric("agentos_notify_send_total", channel="fptchat",
                     outcome="directory_unavailable")
    with pytest.raises(RuntimeError, match="NOTIFY_DIRECTORY_UNAVAILABLE") as exc:
        _run(pg_store, run_id)
    assert kc.ADMIN_SECRET_KEY in str(exc.value)
    assert "NOTIFY_NO_RECIPIENT" not in str(exc.value)
    assert sent == []
    assert _metric("agentos_notify_send_total", channel="fptchat",
                   outcome="directory_unavailable") == before + 1
    audits = _audits(pg_store, run_id, "notify.send.failed")
    assert len(audits) == 1 and "directory_unavailable" in str(audits[0]["payload_json"])
    with pg_store._conn() as c:  # nothing claimed: a re-run after the fix may send
        assert pg_store._fetchone(c, "SELECT 1 FROM notify_sends WHERE run_id=%s",
                                  (run_id,)) is None


def test_unreachable_directory_is_retried_then_fails_with_its_own_code(
        pg_store, real_lookup, monkeypatch):
    calls: list[int] = []

    def directory():
        calls.append(1)
        return _Directory(error=httpx.ConnectError("refused"))

    monkeypatch.setattr(kc, "get_keycloak_admin_client", directory)
    run_id = _seed(pg_store, owner_email=None)
    with pytest.raises(RuntimeError, match="NOTIFY_DIRECTORY_UNAVAILABLE"):
        _run(pg_store, run_id)
    from services.runtime.activities.notify_send import PREPARE_ATTEMPTS
    assert len(calls) == PREPARE_ATTEMPTS


def test_owner_the_directory_does_not_hold_is_still_no_recipient(
        pg_store, real_lookup, monkeypatch):
    monkeypatch.setattr(kc, "get_keycloak_admin_client", lambda: _Directory(users=[]))
    run_id = _seed(pg_store, owner_email=None)
    with pytest.raises(ValueError, match="NOTIFY_NO_RECIPIENT"):
        _run(pg_store, run_id)


def test_owner_address_comes_from_the_directory(pg_store, real_lookup, monkeypatch):
    sent, _ = real_lookup
    monkeypatch.setattr(kc, "get_keycloak_admin_client", lambda: _Directory(
        users=[{"username": OWNER, "enabled": True, "email": "Owner@Corp.test"}]))
    run_id = _seed(pg_store, owner_email=None)
    assert _run(pg_store, run_id)["notify_receipt"]["status"] == "sent"
    assert sent[0]["body"]["userEmails"] == ["owner@corp.test"]


# ── scheduled datasets.raw_read gate (same lookup) ───────────────────────────

def _grant() -> dict:
    from services.runtime.dataset_read_access import (
        RAW_DATASET_GRANT_ISSUER, RAW_DATASET_GRANT_VERSION)

    return {"version": RAW_DATASET_GRANT_VERSION, "issuer": RAW_DATASET_GRANT_ISSUER,
            "permission": "datasets.raw_read", "actor": "auditor",
            "role": "finance.auditor", "tenant_id": "fptshop"}


def test_scheduled_gate_raises_on_unconfigured_directory_instead_of_denying(unconfigured):
    from services.runtime.dataset_read_access import scheduled_actor_has_raw_dataset_access

    with pytest.raises(kc.DirectoryUnavailableError, match=kc.ADMIN_SECRET_KEY):
        scheduled_actor_has_raw_dataset_access(grant=_grant(), tenant_id="fptshop")


def test_scheduled_gate_raises_when_the_role_lookup_cannot_answer(monkeypatch):
    from services.runtime.dataset_read_access import scheduled_actor_has_raw_dataset_access

    class _RolesDown(_Directory):
        def get_user_realm_roles(self, _uid):
            raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(kc, "get_keycloak_admin_client", lambda: _RolesDown(
        users=[{"username": "auditor", "enabled": True, "id": "u1"}]))
    with pytest.raises(kc.DirectoryUnavailableError):
        scheduled_actor_has_raw_dataset_access(grant=_grant(), tenant_id="fptshop")


def test_scheduled_gate_still_denies_an_actor_the_directory_does_not_hold(monkeypatch):
    from services.runtime.dataset_read_access import scheduled_actor_has_raw_dataset_access

    monkeypatch.setattr(kc, "get_keycloak_admin_client", lambda: _Directory(users=[]))
    assert scheduled_actor_has_raw_dataset_access(grant=_grant(), tenant_id="fptshop") is False


# ── credential-expiry job (same lookup) ──────────────────────────────────────

def test_credential_job_counts_an_unavailable_directory_apart(monkeypatch):
    from services.runtime.activities.notify_send import NotifyDirectoryUnavailable
    from services.runtime.tools import mcp_credentials_jobs as jobs

    row = {"id": "c1", "owner_sub": OWNER, "tenant_id": "fptshop"}
    monkeypatch.setattr(jobs, "mark_expired_credentials", lambda _c: [row])
    monkeypatch.setattr(jobs, "credentials_due_for_reminder", lambda _c: [])

    def email_of(_u):
        raise NotifyDirectoryUnavailable("NOTIFY_DIRECTORY_UNAVAILABLE: x", permanent=True)

    report = jobs.run_credential_expiry_job(None, send=lambda *a, **k: None, email_of=email_of)
    assert report["outcomes"] == {"directory_unavailable": 1}
