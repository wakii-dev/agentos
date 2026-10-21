"""TD-0609: a malformed AGENTOS_* value must stop boot and name the field.

Before the fix ``services/api/config.py`` wrapped ``Settings()`` in
``except Exception`` and silently fell back to ``_Fallback``; on CI a stray quote
(``AGENTOS_EXTRACT_MAX_OUTPUT_TOKENS="4096'"``) then surfaced as an unrelated
``AttributeError`` in a route module. Run in a subprocess so the module-level
``settings`` of this test process is never rebuilt from a bad environment.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]


def _import_config(extra_env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **extra_env}
    return subprocess.run(
        [sys.executable, "-c",
         "import services.api.config as c; print(type(c.settings).__name__)"],
        cwd=_REPO, env=env, capture_output=True, text=True, timeout=120,
    )


def test_malformed_integer_env_stops_boot_and_names_the_field():
    proc = _import_config({"AGENTOS_EXTRACT_MAX_OUTPUT_TOKENS": "4096'"})
    assert proc.returncode != 0, proc.stdout
    assert "ValidationError" in proc.stderr
    assert "EXTRACT_MAX_OUTPUT_TOKENS" in proc.stderr.upper()
    assert "_Fallback" not in proc.stdout


def test_valid_env_builds_the_real_settings():
    proc = _import_config({"AGENTOS_EXTRACT_MAX_OUTPUT_TOKENS": "4096"})
    assert proc.returncode == 0, proc.stderr[-500:]
    assert proc.stdout.strip() == "Settings"
