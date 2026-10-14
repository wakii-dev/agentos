"""Marketplace versioning + auto-update — WS 4.2. Semver-aware."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class SemVer:
    major: int
    minor: int
    patch: int

    @classmethod
    def parse(cls, version: str) -> "SemVer":
        m = re.match(r"^(\d+)\.(\d+)\.(\d+)", version)
        if not m:
            raise ValueError(f"Invalid semver: {version}")
        return cls(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


def is_auto_updatable(current: str, target: str, allow_major: bool = False) -> bool:
    """Minor + patch auto-update by default; major requires explicit accept."""
    cur = SemVer.parse(current)
    tgt = SemVer.parse(target)
    if tgt.major > cur.major:
        return allow_major
    if tgt.major < cur.major:
        return False
    return (tgt.minor, tgt.patch) >= (cur.minor, cur.patch)


def should_update(install: dict[str, Any], available_version: str) -> bool:
    """Determine if an install should auto-update."""
    if not install.get("auto_update", True):
        return False
    current = install.get("version", "0.0.0")
    return is_auto_updatable(current, available_version) and available_version != current


def get_update_candidates(installs: list[dict[str, Any]], listing_versions: dict[str, str]) -> list[dict[str, Any]]:
    """Return installs that should be updated."""
    candidates = []
    for inst in installs:
        listing_id = inst.get("listing_id", "")
        available = listing_versions.get(listing_id)
        if available and should_update(inst, available):
            candidates.append({**inst, "target_version": available})
    return candidates
