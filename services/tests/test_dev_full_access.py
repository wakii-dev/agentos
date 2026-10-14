"""TEMPORARY dev-full-access role — gate + effective-tenant tests.

⚠️ Delete alongside services/api/_dev_full_access.py when that module is removed
before production.

Covers the three-way safe-by-default gate (kill-switch AND dedicated role) and the
per-recording effective-tenant resolver (normal caller → own chain; dev-full caller
→ the recording's OWN tenant so cross-tenant view/re-run run against the right vault).
"""
from __future__ import annotations

from contextlib import contextmanager

import pytest

import services.api._dev_full_access as dfa
from services.api._dev_full_access import (
    DEV_FULL_ACCESS_ROLE,
    effective_recording_tenant,
    is_dev_full_access,
)


class _P:
    def __init__(self, roles=None, tenant_id="longchau"):
        self.roles = roles or []
        self.tenant_id = tenant_id


class _FakeStore:
    """Minimal store: _conn() ctx + _fetchone returning a preset row."""
    def __init__(self, row):
        self._row = row

    @contextmanager
    def _conn(self):
        yield object()

    def _fetchone(self, _c, _sql, _params):
        return self._row


@pytest.fixture
def flag_on(monkeypatch):
    monkeypatch.setattr(dfa, "_dummy", None, raising=False)  # noqa: keep import live
    from services.api.config import settings
    monkeypatch.setattr(settings, "dev_full_access_enabled", True, raising=False)


@pytest.fixture
def flag_off(monkeypatch):
    from services.api.config import settings
    monkeypatch.setattr(settings, "dev_full_access_enabled", False, raising=False)


# ── is_dev_full_access — safe-by-default (flag AND role) ─────────────────────
def test_flag_off_denies_even_with_role(flag_off):
    assert is_dev_full_access(_P(roles=[DEV_FULL_ACCESS_ROLE])) is False


def test_flag_on_role_present_allows(flag_on):
    assert is_dev_full_access(_P(roles=[DEV_FULL_ACCESS_ROLE, "platform.admin"])) is True


def test_flag_on_role_absent_denies(flag_on):
    # platform.admin alone is NOT enough — the dedicated role is required.
    assert is_dev_full_access(_P(roles=["platform.admin"])) is False


def test_missing_roles_attr_fail_closed(flag_on):
    class _NoRoles:
        pass
    assert is_dev_full_access(_NoRoles()) is False


# ── effective_recording_tenant ───────────────────────────────────────────────
def test_normal_caller_gets_own_chain(flag_off):
    # Not dev-full → caller's own chain (via _vault_tenant/tenant_of → p.tenant_id).
    store = _FakeStore(row={"tenant_id": "fptshop"})  # would be ignored
    p = _P(roles=["recording.manage"], tenant_id="longchau")
    assert effective_recording_tenant(store, p, "rec_x") == "longchau"


def test_dev_full_caller_gets_recording_owning_tenant(flag_on):
    # dev-full → the recording's OWN tenant, NOT the caller's chain.
    store = _FakeStore(row={"tenant_id": "fptshop"})
    p = _P(roles=[DEV_FULL_ACCESS_ROLE], tenant_id="longchau")
    assert effective_recording_tenant(store, p, "rec_f7803987f853") == "fptshop"


def test_dev_full_missing_recording_returns_none(flag_on):
    store = _FakeStore(row=None)
    p = _P(roles=[DEV_FULL_ACCESS_ROLE], tenant_id="longchau")
    assert effective_recording_tenant(store, p, "rec_missing") is None
