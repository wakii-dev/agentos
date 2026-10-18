"""BYOT O-5 — a run may only use the session of the person it runs for.

Spec: ``docs/specs/v3-teach-byot.html`` O-5. Runs against the REAL production
``SessionVault`` on a REAL migrated PostgreSQL clone (``pg_store``) — no SQLite, no
mocks, no in-memory double: the gate being tested IS the SQL + the ordering in
``session_vault.get``.

Every test here is RED when the fix is reverted:

  * drop the ``on_behalf_of`` comparison → ``test_runner_cannot_use_another_persons_session``
    and ``test_missing_on_behalf_of_is_refused`` go green-when-they-must-fail (they
    assert a refusal, so removing the gate breaks them).
  * widen the carve-out to every binding → ``test_non_eligible_binding_still_gated``.
  * narrow it away → ``test_owner_delegated_service_eligible_binding_allowed``.
  * classify an op credential as personal → ``test_machine_credential_namespaces_exempt``.

Secret material is only ever compared, never logged.
"""
from __future__ import annotations

import pytest

from services.runtime.session_vault import (
    RUNNER_NOT_OWNER_REASON,
    is_personal_login_session,
)
from services.tests._vault_real import real_vault

try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover - crypto is a hard dep in this repo
    _HAS_CRYPTO = False

pytestmark = pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography (Fernet) missing")

_TENANT = "fptshop"
_ALICE = "finance.lead"          # captured the portal session
_BOB = "finance.operator"        # starts the same taught process
_WORKER = "automation_bank_statement_browser"
_SECRET = b'{"cookies": [{"name": "sid", "value": "s3cr3t"}], "origins": []}'


@pytest.fixture
def vault(pg_store, monkeypatch):
    return real_vault(dsn=pg_store.dsn, key=Fernet.generate_key().decode(),
                      monkeypatch=monkeypatch)


def _alice_session(vault, key: str = "sess_alice") -> str:
    """Alice captures a portal login and binds it to the fetch worker (the normal
    teach-then-run path: ``routes_recording`` put + bind_worker)."""
    vault.put(key, _SECRET, actor=_ALICE, tenant_id=_TENANT, source_system="report_frt")
    vault.bind_worker(key, _WORKER, bound_by=_ALICE)
    return key


def _service_read(vault, key: str, *, on_behalf_of: str | None,
                  worker_id: str = _WORKER, tenant_id: str = _TENANT):
    """A worker-runtime read exactly as the API endpoint performs it."""
    return vault.get(key, actor="agentos-runtime", roles=["platform.admin"],
                     task_id=worker_id, action="read", tenant_id=tenant_id,
                     caller_kind="service", caller_worker_id=worker_id,
                     on_behalf_of=on_behalf_of)


# ── the headline outcome ─────────────────────────────────────────────────────

def test_owner_can_run_with_own_session(vault):
    """Alice runs the process she taught: her own session is readable."""
    key = _alice_session(vault)
    assert _service_read(vault, key, on_behalf_of=_ALICE) == _SECRET


def test_runner_cannot_use_another_persons_session(vault):
    """THE gap: Bob starts the same process; the binding is satisfied, the tenant
    matches, and he still must not get Alice's credential."""
    key = _alice_session(vault)
    with pytest.raises(PermissionError, match=RUNNER_NOT_OWNER_REASON):
        _service_read(vault, key, on_behalf_of=_BOB)


def test_missing_on_behalf_of_is_refused(vault):
    """A runtime that names nobody is refused — never silently granted the old
    binding-only behaviour. This is why the parameter is not an optional hint."""
    key = _alice_session(vault)
    with pytest.raises(PermissionError, match=RUNNER_NOT_OWNER_REASON):
        _service_read(vault, key, on_behalf_of=None)


def test_scheduler_sentinel_is_not_a_person(vault):
    """``initiator='scheduler'`` is a machine marker. It must not match an owner, and
    (``session_runner_gate.resolve_run_actor``) never reaches the vault as an identity."""
    from services.runtime.session_runner_gate import resolve_run_actor

    key = _alice_session(vault)
    with pytest.raises(PermissionError, match=RUNNER_NOT_OWNER_REASON):
        _service_read(vault, key, on_behalf_of="scheduler")
    assert resolve_run_actor({"inputs": {"initiator": "scheduler"}}) is None


# ── the ONE carve-out: an owner-delegated binding ────────────────────────────

def test_owner_delegated_service_eligible_binding_allowed(vault):
    """Alice explicitly delegates this binding for UNATTENDED reuse (board F-1,
    ``POST /sessions/{id}/service-authorize``). A scheduled run then reads it without
    a person present — the delegation is the authority, and it is recorded."""
    key = _alice_session(vault, "sess_alice_delegated")
    assert vault.mark_service_eligible(key, _WORKER, by=_ALICE) is True
    assert _service_read(vault, key, on_behalf_of=None) == _SECRET


def test_non_eligible_binding_still_gated(vault):
    """Revoking the delegation closes the gate again (the carve-out is DATA, and it
    defaults FALSE — so it cannot be the permanent hole)."""
    key = _alice_session(vault, "sess_alice_revoked_delegation")
    vault.mark_service_eligible(key, _WORKER, by=_ALICE)
    vault.mark_service_eligible(key, _WORKER, by=_ALICE, eligible=False)
    with pytest.raises(PermissionError, match=RUNNER_NOT_OWNER_REASON):
        _service_read(vault, key, on_behalf_of=None)


def test_delegation_of_one_worker_does_not_cover_another(vault):
    """Eligibility is per BINDING. Delegating worker A does not let worker B read the
    same session unattended."""
    key = _alice_session(vault, "sess_alice_two_workers")
    vault.bind_worker(key, "automation_other_browser", bound_by=_ALICE)
    vault.mark_service_eligible(key, _WORKER, by=_ALICE)
    with pytest.raises(PermissionError, match=RUNNER_NOT_OWNER_REASON):
        _service_read(vault, key, on_behalf_of=None,
                      worker_id="automation_other_browser")


# ── gate ORDER and the machine-credential exemption ──────────────────────────

def test_binding_is_checked_before_runner_ownership(vault):
    """An unbound worker learns "not bound", never the session's owner — the gate
    order must not leak who owns a session to a caller with no binding at all."""
    vault.put("sess_unbound", _SECRET, actor=_ALICE, tenant_id=_TENANT)
    with pytest.raises(PermissionError, match="not bound"):
        _service_read(vault, "sess_unbound", on_behalf_of=_BOB)


def test_tenant_gate_still_wins_over_runner_gate(vault):
    """Cross-tenant stays the FIRST refusal even when the runner matches the owner."""
    key = _alice_session(vault, "sess_alice_tenant")
    with pytest.raises(PermissionError, match="tenant mismatch"):
        _service_read(vault, key, on_behalf_of=_ALICE, tenant_id="longchau")


def test_machine_credential_namespaces_exempt(vault):
    """An op-scoped API secret has no "runner" to compare against: demanding one would
    fail every API-fetch step. Classification is by stored namespace, so a caller
    cannot talk its way into the exemption."""
    from services.runtime.api_credentials import load_api_secret, put_api_secret

    ref = put_api_secret(vault, tenant_id=_TENANT, op_ref="an_ngan.fetch_1",
                         kind="token", secret="s3cret-bearer", worker_id=_WORKER,
                         actor="platform.admin")
    assert not is_personal_login_session(ref)
    assert load_api_secret(
        vault, tenant_id=_TENANT, op_ref="an_ngan.fetch_1", kind="token",
        caller_kind="service", caller_worker_id=_WORKER) == "s3cret-bearer"


@pytest.mark.parametrize("key,personal", [
    ("sess_abc123", True),
    ("api_cred:fptshop:an_ngan.fetch_1:token", False),
    ("social_token:fptshop:facebook:page-1", False),
    ("brand_new_namespace:whatever", True),  # unknown ⇒ STRICTER gate, fail-loud
])
def test_classifier_defaults_unknown_namespace_to_personal(key, personal):
    assert is_personal_login_session(key) is personal


# ── the human path is untouched ──────────────────────────────────────────────

def test_human_owner_path_unchanged(vault):
    """``on_behalf_of`` is a SERVICE-caller concept: a human still reads only their own
    session, and an admin still reads all. No human behaviour changed."""
    key = _alice_session(vault, "sess_alice_human")
    assert vault.get(key, actor=_ALICE, roles=["finance.tax_lead"], task_id="t",
                     tenant_id=_TENANT) == _SECRET
    with pytest.raises(PermissionError, match="not session owner"):
        vault.get(key, actor=_BOB, roles=["finance.tax_lead"], task_id="t",
                  tenant_id=_TENANT)
    assert vault.get(key, actor="platform.admin", roles=["platform.admin"],
                     task_id="t", tenant_id=_TENANT, is_admin=True) == _SECRET
