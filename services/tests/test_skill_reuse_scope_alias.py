"""TD-0393 — ``skill_reuse_scope`` reads the canonical ``AGENTOS_SKILL_REUSE_SCOPE`` and
still accepts the v2 name ``AGENTOS_WORKER_REUSE_SCOPE`` as a deprecated alias (until
env.ci is renamed). When both are set, the canonical name wins. Pinned for the pydantic
``Settings`` AND the pydantic-absent ``_Fallback`` mirror, which must agree.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from services.api.config import Settings

NEW = "AGENTOS_SKILL_REUSE_SCOPE"
OLD = "AGENTOS_WORKER_REUSE_SCOPE"  # naming-ignore - the deprecated alias under test
_REPO_ROOT = Path(__file__).resolve().parents[2]

CASES = [
    ({}, "tenant"),
    ({NEW: "user"}, "user"),
    ({OLD: "platform"}, "platform"),
    ({NEW: "user", OLD: "platform"}, "user"),
]


@pytest.mark.parametrize("env,expected", CASES)
def test_settings_reads_new_name_first_with_old_as_alias(monkeypatch, env, expected):
    monkeypatch.delenv(NEW, raising=False)
    monkeypatch.delenv(OLD, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert Settings().skill_reuse_scope == expected


@pytest.mark.parametrize("env,expected", CASES)
def test_fallback_mirror_agrees(env, expected):
    """``_Fallback`` reads at class-definition time, so it is checked in a fresh
    interpreter with exactly this environment."""
    child_env = {k: v for k, v in os.environ.items() if k not in (NEW, OLD)}
    child_env.update(env)
    proc = subprocess.run(
        [sys.executable, "-c",
         "from services.api.config.fallback import _Fallback;"
         "print(_Fallback.skill_reuse_scope)"],
        cwd=_REPO_ROOT, env=child_env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr[-800:]
    assert proc.stdout.strip() == expected
