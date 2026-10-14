"""Postgres contract tests for Phase 4A.

Gated on AGENTOPS_TEST_DB_URL env var. Skip entire module if absent.
"""
import os
import pytest

if not os.environ.get("AGENTOPS_TEST_DB_URL"):
    pytest.skip(
        "AGENTOPS_TEST_DB_URL not set — skipping Postgres contract tests",
        allow_module_level=True,
    )
