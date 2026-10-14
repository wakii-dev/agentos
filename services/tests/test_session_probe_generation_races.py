"""Credential-generation race regressions for session liveness (MR !405 follow-up).

Harness components: Validation + Context. A browser or metadata verdict is evidence
about the exact credential generation read at probe start; replacing that credential
must make stale ALIVE/DEAD write-backs no-ops. PostgreSQL is required because the
contract is an atomic SQL CAS/upsert, not behavior a SQLite substitute can prove.
"""
from __future__ import annotations

import asyncio
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row

from services.runtime.session_outcome import (
    probe_session_outcome_for_key,
    probe_session_outcomes,
)
from services.runtime.session_probe_types import ProbeReason, ProbeStatus
from services.tests._probe_fakes import FakeProbeClock, Phase, ScriptedBrowser, ScriptedPage
from services.tests._vault_real import real_vault

try:
    from cryptography.fernet import Fernet

    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover - cryptography is a hard dependency in the repo
    _HAS_CRYPTO = False

pytestmark = pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography (Fernet) not available")

_TENANT = "fptshop"
_OWNER = "finance.lead"
_SOURCE = "generation_race_portal"
_TARGET = "https://portal.example.test/dashboard"
_BLOB = b'{"cookies": [{"name": "sid", "value": "synthetic"}], "origins": []}'


@pytest.fixture
def vault(pg_store, monkeypatch):
    return real_vault(
        dsn=pg_store.dsn,
        key=Fernet.generate_key().decode(),
        monkeypatch=monkeypatch,
    )


def _capture(vault: Any, key: str, *, ttl_seconds: int = 3600,
             success_pattern: str | None = "dashboard") -> None:
    """Write one complete captured credential through the real put + metadata paths."""
    vault.put(
        key,
        _BLOB,
        actor=_OWNER,
        ttl_seconds=ttl_seconds,
        source_system=_SOURCE,
        tenant_id=_TENANT,
    )
    vault._write_meta(
        key,
        {
            "name": "Generation race fixture",
            "target_url": _TARGET,
            "success_pattern": success_pattern,
            "status": "captured",
            "source_system": _SOURCE,
            "target_source": "explicit",
        },
        tenant_id=_TENANT,
    )


def _row(pg_store, key: str) -> dict:
    with psycopg.connect(pg_store.dsn, row_factory=dict_row) as conn:
        row = conn.execute(
            "SELECT status, revoked, credential_generation, last_probe_alive_at, "
            "observed_auth_gate, observed_auth_gate_target "
            "FROM sessions WHERE key=%s AND tenant_id=%s",
            (key, _TENANT),
        ).fetchone()
    assert row is not None
    return dict(row)


def _login_browser() -> tuple[FakeProbeClock, ScriptedBrowser]:
    clock = FakeProbeClock()
    page = ScriptedPage(
        clock,
        [Phase(0, "https://identity.example.test/Account/Login", has_password=True)],
    )
    return clock, ScriptedBrowser(page, clock=clock)


class _RecaptureBeforeExpiredWrite:
    """Delegate every vault operation except the final expired write.

    At that seam a real re-capture commits generation N+1, then the stale writer tries
    its generation-N CAS. This deterministically models the production interleaving
    without sleeps or thread scheduling.
    """

    def __init__(self, vault: Any) -> None:
        self._vault = vault
        self.expected_generations: list[int | None] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._vault, name)

    def mark_expired(self, key: str, *, tenant_id: str | None = None,
                     expected_generation: int | None = None) -> bool:
        self.expected_generations.append(expected_generation)
        _capture(self._vault, key)
        return self._vault.mark_expired(
            key,
            tenant_id=tenant_id,
            expected_generation=expected_generation,
        )


def test_stale_browser_dead_after_recapture_cannot_expire_replacement(pg_store, vault):
    """Browser generation N convicts, but recapture N+1 wins before write-back."""
    key = "race_browser_dead"
    _capture(vault, key)
    racing_vault = _RecaptureBeforeExpiredWrite(vault)
    clock, browser = _login_browser()

    outcome = asyncio.run(
        probe_session_outcome_for_key(
            racing_vault,
            key,
            tenant_id=_TENANT,
            browser=browser,
            clock=clock,
        )
    )

    assert (outcome.status, outcome.reason) == (ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED)
    assert racing_vault.expected_generations == [0]
    row = _row(pg_store, key)
    assert row["credential_generation"] == 1
    assert row["status"] == "captured"
    assert row["revoked"] is False


def test_stale_metadata_dead_after_recapture_cannot_expire_replacement(pg_store, vault):
    """The batch metadata lane must carry generation N into the shared DEAD CAS."""
    key = "race_metadata_dead"
    _capture(vault, key, ttl_seconds=-60)
    racing_vault = _RecaptureBeforeExpiredWrite(vault)

    outcomes = asyncio.run(
        probe_session_outcomes(racing_vault, [key], tenant_id=_TENANT)
    )

    assert outcomes[key].reason is ProbeReason.EXPIRED
    assert racing_vault.expected_generations == [0]
    row = _row(pg_store, key)
    assert row["credential_generation"] == 1
    assert row["status"] == "captured"
    assert row["revoked"] is False


def test_current_generation_browser_dead_still_expires(pg_store, vault):
    """The CAS rejects only stale evidence; current DEAD convergence is unchanged."""
    key = "race_current_dead"
    _capture(vault, key)
    clock, browser = _login_browser()

    outcome = asyncio.run(
        probe_session_outcome_for_key(
            vault,
            key,
            tenant_id=_TENANT,
            browser=browser,
            clock=clock,
        )
    )

    assert (outcome.status, outcome.reason) == (ProbeStatus.DEAD, ProbeReason.AUTH_REQUIRED)
    row = _row(pg_store, key)
    assert row["credential_generation"] == 0
    assert row["status"] == "expired"


def test_mark_expired_generation_mismatch_is_false_noop(pg_store, vault):
    key = "race_direct_mismatch"
    _capture(vault, key)
    _capture(vault, key)  # real replacement: generation 0 → 1

    changed = vault.mark_expired(
        key,
        tenant_id=_TENANT,
        expected_generation=0,
    )

    assert changed is False
    row = _row(pg_store, key)
    assert row["credential_generation"] == 1
    assert row["status"] == "captured"


def test_real_put_atomically_bumps_generation_and_clears_alive_proof(pg_store, vault):
    """No later _write_meta call is allowed to be necessary for proof invalidation."""
    key = "race_put_atomic_clear"
    _capture(vault, key, success_pattern=None)
    vault.mark_probe_alive(key, tenant_id=_TENANT, expected_generation=0)
    vault.record_auth_gate(key, "auth", _TARGET, tenant_id=_TENANT)
    before = _row(pg_store, key)
    assert before["credential_generation"] == 0
    assert before["last_probe_alive_at"] is not None

    # Deliberately call ONLY the real credential upsert. This is the crash/read window
    # 405-F2 closes; _write_meta remains a later idempotent defence, not correctness.
    vault.put(
        key,
        b'{"cookies": [{"name": "sid", "value": "replacement"}], "origins": []}',
        actor=_OWNER,
        ttl_seconds=3600,
        source_system=_SOURCE,
        tenant_id=_TENANT,
    )

    after = _row(pg_store, key)
    assert after["credential_generation"] == 1
    assert after["last_probe_alive_at"] is None
    assert after["status"] == "active"
    # Auth-gate evidence is target-bound, not credential-bound, so replacement keeps it.
    assert after["observed_auth_gate"] == "auth"
    assert after["observed_auth_gate_target"] == _TARGET
