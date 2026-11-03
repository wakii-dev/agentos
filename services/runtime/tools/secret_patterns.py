"""Credential-shaped text detector for operator-entered DATA (spec mcp-enabler R-12).

Harness component (rules.md §0): **Security**. Some admin/import doors take free text
that must never hold a secret — the endpoint registry's test-account NAME, notes, rate
limit (``tools/mcp_endpoints``). This module refuses a value that looks like one.

ONE pattern set with the commit gate: :data:`STRONG_PATTERNS` is the Python copy of the
``RE_STRONG`` class of ``scripts/secret-scan.sh`` (POSIX ERE strings that are also
valid Python ``re``), byte-for-byte; ``services/tests/test_env_secret_patterns.py``
parses the shell script and fails when the two drift. The shell script is not shipped
in the service images, which is why the runtime cannot read it directly.

On top of the scanner's strong class this door is STRICTER than the commit gate (a
stored value is shown in the Portal and copied around, so "ambiguous" means "refuse"):
the scanner's generic ``key = value`` assignment (a WARN there), an ``Authorization``
scheme with a token, and a password cue (``password:`` / ``mật khẩu =`` …).
"""
from __future__ import annotations

import re

#: ``scripts/secret-scan.sh`` ``RE_STRONG`` members, in the script's order (name → ERE).
STRONG_PATTERNS: dict[str, str] = {
    # Split literals: the CI light check (lint-guardrails.sh) greps the bare prefixes.
    "RE_ANTHROPIC": r"sk-" r"ant-[A-Za-z0-9_-]{30,}",
    "RE_OPENAI_PROJ": r"sk-" r"proj-[A-Za-z0-9_-]{40,}",
    "RE_OPENAI": r"sk-[A-Za-z0-9]{40,}",
    "RE_GOOGLE": r"AIza[0-9A-Za-z_-]{35}",
    "RE_GH_TOK": r"gh[oprs]_[A-Za-z0-9]{36}",
    "RE_GH_PAT": r"github_pat_[A-Za-z0-9_]{82}",
    "RE_GITLAB": r"glpat-[A-Za-z0-9_-]{20,}",
    "RE_AWS": r"(AKIA|ASIA)[0-9A-Z]{16}",
    "RE_SLACK_TOK": r"xox[baprs]-[0-9A-Za-z-]{10,}",
    "RE_SLACK_HOOK": r"hooks\.slack\.com/services/[A-Za-z0-9/+_-]{20,}",
    "RE_STRIPE_SK": r"(sk|rk)_(live|test)_[A-Za-z0-9]{24,}",
    "RE_STRIPE_WH": r"whsec_[A-Za-z0-9]{32,}",
    "RE_SENDGRID": r"SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}",
    "RE_TWILIO": r"AC[a-z0-9]{32}",
    "RE_TELEGRAM": r"[0-9]{8,11}:[A-Za-z0-9_-]{30,40}",
    "RE_PRIVKEY": r"-----BEGIN ([A-Z ]*)PRIVATE KEY-----",
    "RE_DBURL": r"(postgres(ql)?|mysql|mongodb(\+srv)?|redis)://[^:@/]+:[^@/]+@",
    "RE_JWT": r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+",
}

#: Stricter-than-the-commit-gate cues (see the module docstring).
EXTRA_PATTERNS: dict[str, str] = {
    # The scanner's RE_GENERIC with ``[[:space:]]`` → ``\s`` (a WARN there, refused here).
    "generic_assignment": (
        r"(?i)(api[_-]?key|secret|token|passwd|password|credential|access[_-]?key|"
        r"private[_-]?key|client[_-]?secret)\s*[:=]\s*[\"']?[A-Za-z0-9_/+=.-]{20,}"),
    "authorization_scheme": r"(?i)\b(bearer|basic|token)\s+[A-Za-z0-9._~+/=-]{16,}",
    "password_cue": r"(?i)(password|passwd|pwd|pass|mật\s*khẩu|mat\s*khau)\s*[:=]",
}

_COMPILED: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(rx)) for name, rx in {**STRONG_PATTERNS, **EXTRA_PATTERNS}.items())


def secret_pattern_name(text: object) -> str | None:
    """The first pattern ``text`` matches (its name only — never echo the value), or
    ``None`` when it does not look like a credential."""
    if not isinstance(text, str) or not text:
        return None
    for name, rx in _COMPILED:
        if rx.search(text):
            return name
    return None


def mask_secret_patterns(text: str, mask: str) -> str:
    """``text`` with every credential-shaped span (the same pattern set) replaced by
    ``mask`` — for free text from OUTSIDE (e.g. a gateway's refusal reason) that is
    shown to a user, where refusing the whole text would lose the useful part."""
    for _name, rx in _COMPILED:
        text = rx.sub(mask, text)
    return text


__all__ = ["EXTRA_PATTERNS", "STRONG_PATTERNS", "mask_secret_patterns", "secret_pattern_name"]
