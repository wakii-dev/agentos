"""Pytest configuration for services/* tests.

Ensures the repo root is importable when running
``pytest services/`` from the repo root or from this directory.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def _reset_migration_apply_cache():
    """Forget the once-per-process-per-DSN schema-apply cache around every test.

    ``PgStore.__init__`` migrates at most once per process per DSN
    (``services/runtime/migrations/_apply_guard.py``). Per-test DB clones already
    get distinct DSNs, but the flip lane reuses ONE per-worker DSN across tests and
    a handful of tests drop tables on their DB out of band — so clearing the cache
    keeps each test's first ``Store()`` behaving exactly as it did before the guard
    (one idempotent apply), with no cross-test skip.

    Lives in THIS ancestor conftest rather than ``services/tests/conftest.py``
    because that file sits exactly on its legacy LOC ceiling."""
    from services.runtime.migrations import reset_applied_cache

    reset_applied_cache()
    yield
    reset_applied_cache()
