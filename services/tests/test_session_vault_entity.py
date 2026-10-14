"""Unit tests for ``SessionVault.find_session_by_entity`` (Wave 2 foreach).

This resolves the most recent ACTIVE (not revoked, not expired) captured session
bound to an ``entity`` (e.g. HCM/HNI/DAG), optionally scoped to a portal
(``source_system``) and ``tenant_id``. It is the per-entity session binding the
``foreach`` iteration relies on.

No PostgreSQL is required: we load the REAL ``SessionVault`` class in isolation
(the package conftest monkeypatches ``services.runtime.session_vault.SessionVault``
to an in-memory stub that lacks this method) and monkeypatch the instance's
``_conn`` to return a fake connection whose ``.execute(...).fetchone()`` returns a
canned row. We assert the row is returned (and None when ``fetchone()`` is None),
and that the SQL is parameterized with the expected predicates.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover - crypto is a hard dep in this repo
    _HAS_CRYPTO = False

pytestmark = pytest.mark.skipif(
    not _HAS_CRYPTO, reason="cryptography (Fernet) not available"
)

_VAULT_SRC = (
    Path(__file__).resolve().parents[1] / "runtime" / "session_vault.py"
)


def _load_real_vault_class():
    """Load the unmonkeypatched ``SessionVault`` from source, in isolation.

    The package conftest rebinds ``session_vault.SessionVault`` to an in-memory
    ``TestSessionVault`` (no DB) for route tests. We need the real method here, so
    we exec the module under a private name without touching the shared module
    object other tests rely on.
    """
    spec = importlib.util.spec_from_file_location("_real_session_vault", _VAULT_SRC)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.SessionVault


@pytest.fixture
def vault(monkeypatch):
    # __init__ requires a PG DSN + vault key but connects only lazily in _conn,
    # which we replace — so no real database is touched.
    monkeypatch.setenv("AGENTOPS_DB_URL", "postgresql://u:p@localhost:5432/db")
    monkeypatch.setenv("AGENTOPS_VAULT_KEY", Fernet.generate_key().decode())
    cls = _load_real_vault_class()
    return cls()


class _FakeCursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _FakeConn:
    """Records every execute() and returns a canned single row."""

    def __init__(self, row):
        self._row = row
        self.calls: list[tuple[str, tuple]] = []
        self.closed = False

    def execute(self, sql, params=()):
        self.calls.append((sql, tuple(params)))
        return _FakeCursor(self._row)

    def close(self):
        self.closed = True


def _patch_conn(vault, row):
    fake = _FakeConn(row)
    vault._conn = lambda: fake  # type: ignore[method-assign]
    return fake


def test_returns_canned_row(vault):
    row = {
        "key": "sess_hcm",
        "actor": "finance.lead",
        "source_system": "report_frt",
        "entity": "HCM",
        "tenant_id": "fptshop",
        "expires_at": 1234567890.0,
    }
    fake = _patch_conn(vault, row)

    out = vault.find_session_by_entity(
        "HCM", source_system="report_frt", tenant_id="fptshop"
    )

    assert out is not None
    assert out["key"] == "sess_hcm"
    assert out["entity"] == "HCM"
    # extract(epoch ...) is coerced to float.
    assert out["expires_at"] == 1234567890.0
    assert isinstance(out["expires_at"], float)
    assert fake.closed is True

    # SQL is parameterized: the entity + optional scopes go in as params, not
    # interpolated into the statement.
    sql, params = fake.calls[0]
    assert "%s" in sql
    assert params == ("HCM", "report_frt", "fptshop")
    # Active-only predicates present.
    assert "revoked = FALSE" in sql
    assert "expires_at IS NULL OR expires_at > NOW()" in sql
    assert "entity=%s" in sql
    assert "source_system=%s" in sql
    assert "tenant_id=%s" in sql
    # Most-recent-first, single row.
    assert "ORDER BY created_at DESC" in sql
    assert "LIMIT 1" in sql


def test_returns_none_when_no_row(vault):
    fake = _patch_conn(vault, None)
    out = vault.find_session_by_entity("ZZZ")
    assert out is None
    assert fake.closed is True


def test_optional_scopes_omitted_from_query(vault):
    row = {
        "key": "sess_hni",
        "actor": "a",
        "source_system": "report_frt",
        "entity": "HNI",
        "tenant_id": "fptshop",
        "expires_at": None,
    }
    fake = _patch_conn(vault, row)

    out = vault.find_session_by_entity("HNI")  # no source_system / tenant

    assert out is not None
    assert out["entity"] == "HNI"
    # None expires_at stays None (no float coercion).
    assert out["expires_at"] is None

    sql, params = fake.calls[0]
    assert params == ("HNI",)  # only the entity is bound
    assert "source_system=%s" not in sql
    assert "tenant_id=%s" not in sql
    assert "entity=%s" in sql


def test_source_system_scope_only(vault):
    row = {
        "key": "sess_dag", "actor": "a", "source_system": "alepay",
        "entity": "DAG", "tenant_id": "long_chau", "expires_at": 42.0,
    }
    fake = _patch_conn(vault, row)

    out = vault.find_session_by_entity("DAG", source_system="alepay")

    assert out is not None
    sql, params = fake.calls[0]
    assert params == ("DAG", "alepay")
    assert "source_system=%s" in sql
    assert "tenant_id=%s" not in sql


class _RecordingConn:
    """Records execute() SQL+params; supports commit()/close() (which the entity
    file's ``_FakeConn`` lacks) so it can drive the write path of ``_write_meta``."""

    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []

    def execute(self, sql, params=()):
        self.calls.append((sql, tuple(params)))
        return _FakeCursor(None)

    def commit(self):
        pass

    def close(self):
        pass


class TestWriteMetaSourceSystem:
    """B2 (MR!386 review): ``_write_meta`` must bind ``source_system`` into the UPDATE.

    The column was missing from the UPDATE, so ``routes_recording`` setting
    ``_meta['source_system']`` was a silent no-op → recording-captured sessions kept
    ``source_system=NULL`` and the Sessions tile rendered "Unknown" (R-04 regression).
    These pin the REAL SQL (recording fake conn) so a future drop of the column, or of
    the COALESCE guard, fails loudly. Param order (tenant branch): entity, name,
    target_url, success_pattern, status, source_system(#5), expires_at, key, tenant_id.
    """

    def test_source_system_bound_into_update(self, vault):
        conn = _RecordingConn()
        vault._conn = lambda: conn  # type: ignore[method-assign]
        vault._write_meta(
            "sess_cap", {"source_system": "report", "name": "n"}, tenant_id="fptshop"
        )
        assert conn.calls, "no SQL executed"
        sql, params = conn.calls[0]
        assert "source_system=COALESCE(%s, source_system)" in sql
        assert params[5] == "report", "source_system value not bound (B2 no-op regression)"

    def test_absent_source_system_preserved_by_coalesce(self, vault):
        conn = _RecordingConn()
        vault._conn = lambda: conn  # type: ignore[method-assign]
        vault._write_meta("sess_ren", {"name": "renamed"}, tenant_id="fptshop")
        sql, params = conn.calls[0]
        assert "source_system=COALESCE(%s, source_system)" in sql
        # A caller (e.g. rename) that doesn't resolve a portal must bind None so
        # COALESCE keeps the existing value rather than blanking it.
        assert params[5] is None

    def test_unscoped_branch_also_binds_source_system(self, vault):
        conn = _RecordingConn()
        vault._conn = lambda: conn  # type: ignore[method-assign]
        vault._write_meta("sess_cap2", {"source_system": "cqt_portal", "name": "n"})
        sql, params = conn.calls[0]
        assert "source_system=COALESCE(%s, source_system)" in sql
        assert "tenant_id=%s" not in sql
        assert params[5] == "cqt_portal"
