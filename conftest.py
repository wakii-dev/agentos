"""Workspace-level pytest glue."""
from __future__ import annotations

import os
# Disable OTel SDK during tests to prevent exporter hang on process exit.
# Must be set before any import of services.api.app triggers _init_otel().
os.environ["OTEL_SDK_DISABLED"] = "true"
os.environ["OTEL_TRACES_EXPORTER"] = "none"

import asyncio
import importlib
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent
# Only add the repo root to sys.path; domain code lives in services/domain/
for rel in (".",):
    path = str(ROOT / rel)
    if path not in sys.path:
        sys.path.insert(0, path)


@pytest.fixture(autouse=True)
def _event_loop_for_legacy_sync_tests():
    """Some legacy sync tests call asyncio.get_event_loop() directly."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
    yield


def pytest_runtest_setup(item):
    # Ensure chain configs are registered before any test runs.
    try:
        from services.domain.tax_reconciliation.core import ChainRegistry
    except Exception:
        return
    if ChainRegistry.list_ids():
        return
    try:
        import services.domain.tax_reconciliation.chains  # noqa: F401
    except Exception:
        pass
