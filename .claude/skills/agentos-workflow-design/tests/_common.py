"""Shared paths and the script runner of the repo-mode tests of agentos-workflow-design."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
REPO = SKILL.parent.parent.parent
SCRIPTS = SKILL / "scripts"
BRIEF = SKILL / "tests" / "fixtures" / "brief-sr-22-3.json"
READINESS = SKILL / "tests" / "fixtures" / "readiness-sr-22-3.json"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def run(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPTS / script), *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)
