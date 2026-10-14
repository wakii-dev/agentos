#!/usr/bin/env python3
"""Out-of-band guard for the tracked TLS-trust evidence template.

Real digests, object ids and runtime identities are out-of-band by contract: a populated
copy is filled in the evidence root, never in the repository. This module is the only
part of the contract that reads a file, and it reads exactly the one path it is given.

The heuristic covers the shapes an accidental population actually takes — lowercase and
uppercase hex, full and abbreviated git object ids, md5-length digests, and
algorithm-prefixed base64 — while a hex run must be a whole token, so placeholder prose
cannot trip it.
"""
from __future__ import annotations

import re
from pathlib import Path

from tls_trust_fields import TlsTrustError

TEMPLATE_PATH = "docs/evidence/tls-trust/2026-07-27/evidence-template.json"

_ALGO = r"(?:sha256|sha512|sha1|md5|blake2b)"
_HEX_RUN = re.compile(rf"(?<![0-9A-Za-z])(?:{_ALGO}:)?([0-9A-Fa-f]{{7,64}})(?![0-9A-Za-z])")
# A digest-length hex run is caught even when it is glued to other characters, so
# concatenating a prefix does not smuggle one past the token boundary above.
_LONG_HEX = re.compile(r"[0-9A-Fa-f]{32,64}")
_ALGO_PREFIXED = re.compile(rf"{_ALGO}:([A-Za-z0-9+/=_-]{{16,}})", re.IGNORECASE)
_HEX_LETTER = re.compile(r"[A-Fa-f]")
_DIGEST_LENGTH = 32


def looks_populated(text: str) -> list[str]:
    """Return the values in ``text`` that look like real digests or object ids."""
    hits = {
        run
        for run in _HEX_RUN.findall(text)
        # A hex letter or digest length distinguishes an object id from a plain count,
        # so a seven-digit decimal number is not mistaken for a hash.
        if _HEX_LETTER.search(run) or len(run) >= _DIGEST_LENGTH
    }
    hits.update(_LONG_HEX.findall(text))
    hits.update(_ALGO_PREFIXED.findall(text))
    return sorted(hits)


def assert_template_unpopulated(path: str | Path) -> None:
    """Refuse a tracked template that carries real runtime values."""
    hits = looks_populated(Path(path).read_text(encoding="utf-8"))
    if hits:
        raise TlsTrustError(
            f"{path}: contains {len(hits)} value(s) that look like real digests/object ids "
            f"{hits[:3]} — runtime values stay out-of-band"
        )


def assert_evidence_directory_unpopulated(root: str | Path = "docs/evidence") -> list[str]:
    """Sweep EVERY tracked template under ``root``, not just the one we were told about.

    The single-path check protected the file it was pointed at and nothing else, so a
    populated sibling in the same directory was checked by nothing. Returns the list of
    files it cleared, so a caller can assert the sweep was not vacuous.
    """
    base = Path(root)
    if not base.exists():
        raise TlsTrustError(f"{root}: evidence root does not exist")
    checked: list[str] = []
    for candidate in sorted(base.rglob("*.json")):
        assert_template_unpopulated(candidate)
        checked.append(candidate.as_posix())
    if not checked:
        raise TlsTrustError(f"{root}: no evidence templates found — the sweep would be vacuous")
    return checked
