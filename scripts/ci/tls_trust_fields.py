#!/usr/bin/env python3
"""Field-level assertions shared by the TLS-trust evidence contract.

Split out of ``tls_trust_contract`` so neither file approaches the repository's
500-LOC budget for new production files. Every helper takes the record and the
``where`` breadcrumb so a refusal names the exact field that failed; none of them
touches the network, the filesystem or a subprocess.
"""
from __future__ import annotations

import re
from typing import Any

_OCTAL_MODE = re.compile(r"[0-7]{3,4}")


class TlsTrustError(ValueError):
    """The evidence does not satisfy the TLS-trust contract."""


def mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TlsTrustError(f"{where}: expected an object, got {type(value).__name__}")
    return value


def exact_keys(rec: dict[str, Any], keys: tuple[str, ...], where: str) -> None:
    """Exact key set: a missing field is unproven, an extra field is unreviewed."""
    got, want = set(rec), set(keys)
    missing, extra = sorted(want - got), sorted(got - want)
    if missing:
        raise TlsTrustError(f"{where}: missing required field(s) {missing}")
    if extra:
        raise TlsTrustError(f"{where}: unknown field(s) {extra} — extend the contract first")


def boolean(rec: dict[str, Any], key: str, expected: bool, where: str) -> None:
    value = rec[key]
    if not isinstance(value, bool):
        raise TlsTrustError(f"{where}.{key}: expected a boolean, got {type(value).__name__}")
    if value is not expected:
        raise TlsTrustError(f"{where}.{key}: must be {expected}, got {value}")


def nonempty_str(rec: dict[str, Any], key: str, where: str) -> str:
    value = rec[key]
    if not isinstance(value, str) or not value.strip():
        raise TlsTrustError(f"{where}.{key}: expected a non-empty string")
    return value


def absolute_path(rec: dict[str, Any], key: str, where: str) -> str:
    value = nonempty_str(rec, key, where)
    if not value.startswith("/"):
        raise TlsTrustError(f"{where}.{key}: expected an absolute path, got {value!r}")
    return value


def int_at_least(rec: dict[str, Any], key: str, minimum: int, where: str) -> int:
    value = rec[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise TlsTrustError(f"{where}.{key}: expected an integer")
    if value < minimum:
        raise TlsTrustError(f"{where}.{key}: must be >= {minimum}, got {value}")
    return value


def exact_int(rec: dict[str, Any], key: str, expected: int, where: str) -> None:
    value = rec[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise TlsTrustError(f"{where}.{key}: expected an integer")
    if value != expected:
        raise TlsTrustError(f"{where}.{key}: must be exactly {expected}, got {value}")


def exact_str(rec: dict[str, Any], key: str, expected: str, where: str, reason: str = "") -> None:
    """A frozen literal: anything else — including a case or whitespace variant — is refused."""
    value = rec[key]
    if value != expected:
        raise TlsTrustError(f"{where}.{key}: must be {expected!r}, got {value!r}{reason}")


def empty_list(rec: dict[str, Any], key: str, where: str) -> None:
    value = rec[key]
    if not isinstance(value, list):
        raise TlsTrustError(f"{where}.{key}: expected a list")
    if value:
        raise TlsTrustError(f"{where}.{key}: must be empty, found {len(value)} entr(ies): {value}")


def nonempty_str_list(rec: dict[str, Any], key: str, where: str) -> list[str]:
    """A non-empty list whose every entry is a non-empty string.

    Without the per-entry check a list is a hole: ``[""]``, ``[null]`` or
    ``[{"job_id": 1}]`` would satisfy "a non-empty list".
    """
    value = rec[key]
    if not isinstance(value, list) or not value:
        raise TlsTrustError(f"{where}.{key}: expected a non-empty list")
    for index, entry in enumerate(value):
        if not isinstance(entry, str) or not entry.strip():
            raise TlsTrustError(f"{where}.{key}[{index}]: expected a non-empty string")
    return value


def octal_mode(rec: dict[str, Any], key: str, where: str) -> str:
    """A 3- or 4-digit octal mode that is not writable by other.

    Four digits are legitimate (setuid/setgid/sticky), so refusing them would refuse a
    real profile or cache directory. What is never legitimate for a private profile or
    cache path is world-writability, so that is refused rather than merely recorded.
    """
    mode = nonempty_str(rec, key, where)
    if not _OCTAL_MODE.fullmatch(mode):
        raise TlsTrustError(f"{where}.{key}: expected a 3- or 4-digit octal mode, got {mode!r}")
    if int(mode[-1], 8) & 0o2:
        raise TlsTrustError(
            f"{where}.{key}: mode {mode!r} is writable by other — a profile or cache path "
            "must not be world-writable"
        )
    return mode
