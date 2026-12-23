"""#1578 — every test leaves the PROCESS environment exactly as it found it.

A raw ``os.environ[...] = …`` in a test or helper (``test_dag_validator._mock_spec`` set
``LLM_MOCK=1``) is never undone, so every LATER test on that xdist worker ran with it.
With ``LLM_MOCK=1`` the builder chat turn silently takes the mock path
(``config.llm_mock_enabled``), so ``test_process_ir_clarify`` failed whenever xdist put it
on the same worker after the polluter. That only happened in the full run. ``monkeypatch`` cleans up only
what it set itself, and a per-module ``_no_ambient_mock`` fixture fixes one module at a
time. The harness owns this instead: it snapshots the env before each test's setup and
restores it after that test's teardown, so env pollution cannot cross a test boundary.

Wired into ``services/tests/conftest.py`` by importing the hook there. A non-root conftest
may not use ``pytest_plugins``, and a hook is found by its name in the conftest
namespace. Module/session fixtures in this suite do not keep env changes across tests;
``_restore_db_url_env`` re-pins ``AGENTOS_DB_URL`` before each test.
"""

from __future__ import annotations

import os

import pytest


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_protocol(item, nextitem):
    before = dict(os.environ)
    yield
    if dict(os.environ) != before:
        os.environ.clear()
        os.environ.update(before)
