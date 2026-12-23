"""The ONE way this skill talks to AgentOS: the ``agentos-api`` skill's script, installed next to
this skill (spec agentos-process-design-skill R-15). No second HTTP client, no token handling
here: the script signs in with the user's own profile, applies its allowlist, and refuses a
write without ``--write``; its safety rules apply to every call made from here.

Where the script is looked for, first hit wins:
``AGENTOS_API_SCRIPT`` (a path) · ``<skills dir>/agentos-api/scripts/agentos_api.py`` (the two
skills side by side, e.g. ``~/.claude/skills/``) · ``./.claude/skills/agentos-api/...`` (a
checkout of the AgentOS repo). Stdlib only.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parent.parent
#: big enough for a catalog or a long workflow source; a cut answer is refused below
MAX_BYTES = "50000000"


class ApiError(RuntimeError):
    """``status``: the HTTP status when the API answered. ``exit``: the agentos-api script's
    exit code (1 the API answered an error · 2 a gate refused, nothing was sent · 3 sign-in
    failed); ``None`` when the script could not be run or its answer was not JSON."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        body: str = "",
        exit: int | None = None,  # noqa: A002 - the script's exit code
    ) -> None:
        super().__init__(message)
        self.status, self.body, self.exit = status, body, exit


def script() -> Path:
    candidates = [
        os.environ.get("AGENTOS_API_SCRIPT") or "",  # guardrail-ignore: portable skill (R-15)
        str(SKILL_DIR.parent / "agentos-api" / "scripts" / "agentos_api.py"),
        str(Path.cwd() / ".claude" / "skills" / "agentos-api" / "scripts" / "agentos_api.py"),
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return Path(c)
    raise ApiError(
        "the agentos-api skill is not installed next to this skill (put both "
        "folders side by side, e.g. ~/.claude/skills/, or set AGENTOS_API_SCRIPT)"
    )


def call(
    method: str,
    path: str,
    *,
    query: dict[str, Any] | None = None,
    body: dict | None = None,
    write: bool = False,
    profile: str | None = None,
) -> Any:
    """One API call through the agentos-api script; the JSON answer, or ``ApiError``.
    ``write`` passes ``--write``: only for a dry run here, or after the user's yes."""
    argv = [sys.executable, str(script())]
    if profile:
        argv += ["--profile", profile]
    argv += [method, path, "--max-bytes", MAX_BYTES]
    for k, v in (query or {}).items():
        argv += ["--query", f"{k}={v}"]
    if write:
        argv.append("--write")
    if body is not None:
        argv += ["--data", "-"]
    done = subprocess.run(
        argv,
        input=json.dumps(body, ensure_ascii=False) if body is not None else None,
        capture_output=True,
        text=True,
        encoding="utf-8",  # both ends UTF-8: a Windows pipe defaults to the ANSI code page
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        timeout=300,
    )
    if done.returncode != 0:
        view: dict = {}
        if done.returncode == 1:  # the API answered an error: stdout is its error view
            try:
                view = json.loads(done.stdout)
            except ValueError:
                view = {}
        detail = view.get("detail") or view.get("title") or (done.stderr or done.stdout).strip()
        raise ApiError(
            f"{method} {path} failed (exit {done.returncode}"
            f"{', HTTP ' + str(view['http_status']) if view.get('http_status') else ''}"
            f"): {str(detail)[:600]}",
            status=view.get("http_status"),
            body=done.stdout,
            exit=done.returncode,
        )
    try:
        return json.loads(done.stdout)
    except ValueError as exc:  # cut at --max-bytes, or not JSON: never read as data
        raise ApiError(f"{method} {path}: answer is not complete JSON ({exc})") from exc


def account(profile: str | None = None) -> dict:
    """Who the profile signs in as, without keeping who: ``{tenant, id}`` where ``id`` is a
    short hash of the account name (``GET /auth/me``). ``collect.py`` saves it; the scripts
    that check or run a draft compare it, so a work folder read by one account is never
    checked or run by another (review #3320 P2-13)."""
    me = call("GET", "/auth/me", profile=profile)
    name = str(me.get("username") or me.get("sub") or me.get("email") or "")
    if not name:
        raise ApiError("GET /auth/me: the answer names no account")
    return {
        "tenant": me.get("tenant_id"),
        "id": hashlib.sha256(name.encode("utf-8")).hexdigest()[:12],
    }


def same_account(saved: dict | None, profile: str | None = None) -> None:
    """``ApiError`` when the profile is not the account that filled the work folder. A
    folder collected before the account was saved is not checked."""
    if not saved:
        return
    now = account(profile)
    if now != saved:
        what = "tenant" if now.get("tenant") != saved.get("tenant") else "account"
        raise ApiError(
            f"the work folder was collected by another {what} "
            f"(tenant {saved.get('tenant')}); this profile signs in to tenant "
            f"{now.get('tenant')}. Use the same profile, or run collect.py again"
        )


__all__ = ["ApiError", "MAX_BYTES", "account", "call", "same_account", "script"]
