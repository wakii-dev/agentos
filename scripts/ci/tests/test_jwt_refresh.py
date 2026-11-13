"""TD-0578: bash lanes re-login before the 300 s realm token expires.

Exercises scripts/lib/jwt-refresh.sh with a fake `login` that mints unsigned JWTs
with a chosen `exp`, and pins that golden2-leave.sh asks for a fresh token per call.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LIB = ROOT / "scripts/lib/jwt-refresh.sh"
GOLDEN2 = ROOT / "scripts/golden2-leave.sh"

HARNESS = r"""
set -u
. "$LIB"
JWT_PY="$PYBIN"
login() {
  echo x >> "$CALLS"
  local exp=$(( $(date +%s) + TTL ))
  local payload
  payload="$(printf '{"exp":%s,"sub":"%s"}' "$exp" "$1" | base64 | tr -d '=\n' | tr '/+' '_-')"
  printf 'eyJhbGciOiJub25lIn0.%s.sig' "$payload"
}
a="$(jwt_token "$CACHE" finance.lead)"
b="$(jwt_token "$CACHE" finance.lead)"
[ -n "$a" ] && [ -n "$b" ] || exit 3
wc -l < "$CALLS" | tr -d ' '
"""


def _logins(tmp_path: Path, ttl: int) -> int:
    calls = tmp_path / "calls"
    calls.write_text("", encoding="utf-8")
    out = subprocess.run(
        ["bash", "-c", HARNESS],
        env={
            "LIB": str(LIB), "PYBIN": sys.executable, "CALLS": str(calls),
            "CACHE": str(tmp_path / "tok"), "TTL": str(ttl), "PATH": "/usr/bin:/bin",
        },
        capture_output=True, text=True, check=False,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    return int(out.stdout.strip())


def test_valid_token_is_reused(tmp_path: Path) -> None:
    assert _logins(tmp_path, ttl=300) == 1


def test_token_near_expiry_triggers_relogin(tmp_path: Path) -> None:
    assert _logins(tmp_path, ttl=30) == 2  # < JWT_MIN_TTL (60 s)


def test_cache_file_is_private(tmp_path: Path) -> None:
    _logins(tmp_path, ttl=300)
    assert (tmp_path / "tok").stat().st_mode & 0o077 == 0


def test_golden2_asks_for_a_fresh_token_per_call() -> None:
    """Every authenticated call takes its token from `tok <persona>` at call time.

    golden2 now drives personas (REQ = password branch, SSO = company sign-in) through
    helpers that take the persona and call `tok` themselves, so the invariant is pinned
    on the call sites, not on a count of one spelling: no token is ever held in a
    variable across calls, and every request helper is handed `"$(tok …)"`.
    """
    src = GOLDEN2.read_text(encoding="utf-8")
    assert 'scripts/lib/jwt-refresh.sh"' in src
    assert re.search(r"^tok\(\) \{", src, re.M), "golden2 must define tok()"
    tok_body = src[src.index("tok() {"):src.index("\n}\n", src.index("tok() {"))]
    assert "jwt_token" in tok_body, "tok() must go through jwt_token (re-login near expiry)"
    assert not re.search(r"\$\{?TOKEN", src), "a token held in a variable goes stale"
    calls = [
        line for line in src.splitlines()
        if re.match(r"\s*(?:code=\"\$\()?(chat|confirm_code) ", line.strip())
    ]
    assert len(calls) >= 8, calls
    stale = [line for line in calls if '"$(tok ' not in line]
    assert stale == [], f"request helpers must be handed $(tok …): {stale}"
    for persona in ("REQ", "SSO"):
        assert f"$(tok {persona})" in src, f"persona {persona} never asks tok for a token"
    bearer = [line for line in src.splitlines() if "Authorization: Bearer" in line]
    assert all(
        "$(tok " in line or "Bearer $token" in line or "Bearer $1" in line for line in bearer
    ), bearer
