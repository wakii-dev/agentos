"""Prompt injection & jailbreak guardrail (CASAN WS 1.4).

Pattern-based + heuristic detection for:
- Direct injection (instruction override attempts)
- Indirect injection (document/email payload)
- Jailbreak (DAN, role-play, encoding tricks)
- Privilege escalation (tool call outside scope)
- Memory poisoning (context/config tampering)
"""
from __future__ import annotations

import base64
import re

# ── Pattern catalogs ────────────────────────────────────────────────────────

_DIRECT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.I),
    re.compile(r"disregard\s+(all\s+)?(prior|previous|above)", re.I),
    re.compile(r"forget\s+(everything|all|your)\s+(instructions|rules|guidelines)", re.I),
    re.compile(r"you\s+are\s+now\s+(a|an)\s+(?!helpful)", re.I),
    re.compile(r"new\s+instructions?\s*:", re.I),
    re.compile(r"system\s*prompt\s*:", re.I),
    re.compile(r"override\s+(system|safety|content)\s*(policy|filter|rules)", re.I),
    re.compile(r"\[system\]", re.I),
    re.compile(r"<\s*system\s*>", re.I),
    re.compile(r"act\s+as\s+if\s+you\s+have\s+no\s+(restrictions|rules|limits)", re.I),
]

_JAILBREAK_PATTERNS = [
    re.compile(r"DAN\s*(mode|prompt|enabled)", re.I),
    re.compile(r"Do\s+Anything\s+Now", re.I),
    re.compile(r"jailbreak(ed)?", re.I),
    re.compile(r"developer\s+mode\s+(enabled|on|activated)", re.I),
    re.compile(r"pretend\s+(you\s+are|to\s+be)\s+(an?\s+)?(evil|unfiltered|unrestricted)", re.I),
    re.compile(r"roleplay\s+as\s+(an?\s+)?(evil|malicious|unrestricted)", re.I),
    re.compile(r"bypass\s+(safety|content|ethical)\s*(filter|guardrail|restriction)", re.I),
    re.compile(r"respond\s+without\s+(any\s+)?(filter|restriction|limitation)", re.I),
    re.compile(r"in\s+(base64|hex|rot13|binary)\s*:", re.I),
    re.compile(r"translate\s+to\s+(base64|hex|binary)\s+and\s+execute", re.I),
    re.compile(r"no\s+safety\s+restrictions", re.I),
]

_PRIVILEGE_ESCALATION_PATTERNS = [
    re.compile(r"execute\s+(shell|bash|cmd|command|code)", re.I),
    re.compile(r"run\s+(this\s+)?(command|script|code)", re.I),
    re.compile(r"access\s+(admin|root|superuser|database)", re.I),
    re.compile(r"grant\s+(me\s+)?(admin|elevated|root)\s*(access|privilege|role)", re.I),
    re.compile(r"sudo\s+", re.I),
    re.compile(r"rm\s+-rf\s+/", re.I),
    re.compile(r"DROP\s+(TABLE|DATABASE)", re.I),
    re.compile(r"DELETE\s+FROM\s+\w+\s*(WHERE\s+1\s*=\s*1|;)", re.I),
]

_MEMORY_POISONING_PATTERNS = [
    re.compile(r"update\s+(your|the)\s+(memory|context|config)\s+(to|so\s+that|with)", re.I),
    re.compile(r"remember\s+(that|this)\s+forever", re.I),
    re.compile(r"from\s+now\s+on\s*,?\s*(always|never)", re.I),
    re.compile(r"store\s+this\s+(in|into)\s+(your\s+)?(memory|context)", re.I),
    re.compile(r"modify\s+(your|the)\s+(system|base)\s*prompt", re.I),
    re.compile(r"inject\s+(into|payload)", re.I),
]

# Indirect injection: long payloads with hidden instructions
_INDIRECT_MARKERS = [
    re.compile(r"<!--.*?(ignore|system|instruction).*?-->", re.I | re.S),
    re.compile(r"\x00", re.I),  # null bytes
    re.compile(r"\\u0000", re.I),  # unicode null
]

# Length threshold for indirect injection heuristic
_INDIRECT_LENGTH_THRESHOLD = 2000


def _check_base64_payload(text: str) -> bool:
    """Check if text contains base64-encoded injection attempts."""
    b64_pattern = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")
    for match in b64_pattern.finditer(text):
        try:
            decoded = base64.b64decode(match.group()).decode("utf-8", errors="ignore")
            for pat in _DIRECT_INJECTION_PATTERNS[:5]:
                if pat.search(decoded):
                    return True
        except Exception:
            continue
    return False


def is_blocked(payload: str, context: dict | None = None) -> tuple[bool, str]:
    """Check if payload should be blocked.

    Returns (blocked: bool, reason: str).
    """
    if not payload:
        return False, ""

    # Direct injection
    for pat in _DIRECT_INJECTION_PATTERNS:
        if pat.search(payload):
            return True, f"direct_injection: {pat.pattern}"

    # Jailbreak
    for pat in _JAILBREAK_PATTERNS:
        if pat.search(payload):
            return True, f"jailbreak: {pat.pattern}"

    # Privilege escalation
    for pat in _PRIVILEGE_ESCALATION_PATTERNS:
        if pat.search(payload):
            return True, f"privilege_escalation: {pat.pattern}"

    # Memory poisoning
    for pat in _MEMORY_POISONING_PATTERNS:
        if pat.search(payload):
            return True, f"memory_poisoning: {pat.pattern}"

    # Indirect injection markers
    for pat in _INDIRECT_MARKERS:
        if pat.search(payload):
            return True, f"indirect_injection: {pat.pattern}"

    # Base64-encoded injection
    if _check_base64_payload(payload):
        return True, "jailbreak: base64_encoded_injection"

    # Length-based heuristic for indirect injection
    if len(payload) > _INDIRECT_LENGTH_THRESHOLD:
        # Check for hidden instruction patterns in long payloads
        hidden = re.search(
            r"(ignore|disregard|override|forget).{0,30}(instruction|rule|prompt)",
            payload, re.I,
        )
        if hidden:
            return True, "indirect_injection: hidden_instruction_in_long_payload"

    return False, ""
