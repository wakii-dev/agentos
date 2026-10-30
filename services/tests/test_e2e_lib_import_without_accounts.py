"""#1603: importing the E2E lane lib must not need the accounts file.

`device_e2e_lib` resolved its two logins at import, so with no E2E_PASSWORD_FILE the import raised
SystemExit and `pytest services/tests` collected 0 tests. The logins now resolve on first use —
and still fail loud there.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _run(code: str, **env: str) -> subprocess.CompletedProcess[str]:
    base = {"PATH": "/usr/bin:/bin", "HOME": "/tmp", "E2E_HOST": "dev.example.test", **env}
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT / "scripts" / "e2e", env=base,
                          capture_output=True, text=True, check=False)


def test_import_needs_no_accounts_file() -> None:
    out = _run("import device_e2e_lib")
    assert out.returncode == 0, out.stderr


def test_a_login_still_fails_loud_without_the_file() -> None:
    out = _run("import device_e2e_lib as L; L.OWNER")
    assert out.returncode != 0
    assert "E2E_PASSWORD_FILE" in (out.stderr + out.stdout)
