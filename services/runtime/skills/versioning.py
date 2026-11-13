"""Semver, definition hash and the trial gate signature for a skill version.

Pure functions — no DB, no I/O — so both the API (publish) and the trial/dry-run
path (T-26) compute the SAME values from the same spec and can never drift.

Three distinct hashes, on purpose:

``definition_hash(spec)``
    sha256 over the WHOLE canonical spec. Identity of a version: two captures
    with the same hash are the same version (capture is idempotent).

``gate_signature(spec)``
    sha256 over only the RUNNABLE op-chain (``operations``) — exactly what a trial
    executes. Mirrors the carried ``_intake_definition.dry_run_gate_signature``
    invariant: a cosmetic rename keeps a green verdict, a real chain edit
    invalidates it. The tested gate is therefore SELF-VERIFYING: the caller must
    hand back the signature of the chain it tested, and the server recomputes it
    (deterministic validation, not trust — rules.md §0 invariant 2).

``infer_bump(old_spec, new_spec)``
    patch / minor / major from the diff, per SDD §1.5: patch = parameters only,
    minor = compatible chain growth, major = input/output contract change.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

#: ``major.minor.patch`` — the only accepted shape (no pre-release / build metadata:
#: a skill version is a published artefact, not a staging label).
_SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")

FIRST_VERSION = "1.0.0"

BUMPS = ("patch", "minor", "major")


def canonical_json(value: Any) -> str:
    """Deterministic JSON for hashing: sorted keys, no insignificant whitespace,
    non-ASCII preserved (a Vietnamese label must not change the hash by being
    escaped differently). ``default=str`` so a stray datetime cannot raise."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str)


def definition_hash(spec: Any) -> str:
    """sha256 hex of the canonical spec — the identity of a captured version."""
    return hashlib.sha256(canonical_json(spec).encode("utf-8")).hexdigest()


def gate_signature(spec: Any) -> str | None:
    """sha256 hex over the spec's runnable op-chain, or ``None`` when the spec has
    no chain (a chain-less spec can never satisfy the tested gate).

    Only ``operations`` is signed: that is what a trial ran. ``name`` / ``mission``
    / ``description`` edits keep a green verdict; adding, removing, reordering or
    re-parameterising an operation does not.
    """
    if not isinstance(spec, dict):
        return None
    ops = spec.get("operations")
    if not isinstance(ops, list) or not ops:
        return None
    blob = canonical_json({"operations": ops})
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def parse_semver(version: str) -> tuple[int, int, int]:
    """``"1.2.3"`` → ``(1, 2, 3)``. Raises ``ValueError`` on any other shape."""
    match = _SEMVER_RE.match((version or "").strip())
    if match is None:
        raise ValueError(f"invalid semver {version!r}: expected major.minor.patch")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def is_semver(version: str) -> bool:
    """True when ``version`` is a ``major.minor.patch`` string."""
    return bool(_SEMVER_RE.match((version or "").strip()))


def bump_semver(current: str, bump: str) -> str:
    """Next version from ``current`` applying ``bump`` (patch/minor/major)."""
    if bump not in BUMPS:
        raise ValueError(f"invalid bump {bump!r}: expected one of {BUMPS}")
    major, minor, patch = parse_semver(current)
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def latest_semver(versions: list[str]) -> str | None:
    """Highest well-formed semver in ``versions`` (``None`` when there is none).

    Sorting is numeric, not lexicographic — ``"1.10.0"`` is newer than ``"1.9.0"``,
    which a string sort gets wrong and which would silently publish a LOWER version
    as "the next one".
    """
    parsed = [parse_semver(v) for v in versions if is_semver(v)]
    if not parsed:
        return None
    major, minor, patch = max(parsed)
    return f"{major}.{minor}.{patch}"


def _io_signature(spec: dict) -> str:
    """The input/output CONTRACT of a spec: the (name, type, required) of each
    declared input and the (name, type) of each output, order-insensitive.

    This is the thing a consumer binds to, so any change here is a major bump.
    """
    inputs = sorted(
        (str(i.get("name", "")), str(i.get("type", "")), bool(i.get("required", False)))
        for i in spec.get("inputs") or [] if isinstance(i, dict)
    )
    outputs = sorted(
        (str(o.get("name", "")), str(o.get("type", "")))
        for o in spec.get("outputs") or [] if isinstance(o, dict)
    )
    return canonical_json({"inputs": inputs, "outputs": outputs})


def _chain_shape(spec: dict) -> str:
    """The ordered (id, kind) of the op-chain — ignores operation PARAMETERS.

    Changing a tolerance is a patch; adding or reordering a step is not.
    """
    return canonical_json([
        [str(op.get("id", "")), str(op.get("kind", ""))]
        for op in spec.get("operations") or [] if isinstance(op, dict)
    ])


def infer_bump(old_spec: Any, new_spec: Any) -> str:
    """``"major" | "minor" | "patch"`` for the move from ``old_spec`` to ``new_spec``.

    SDD §1.5: *patch = parameter change with the same I/O; minor = a compatible
    added step/skill; major = changed input/output.* The owner may raise the bump
    at publish time (never lower it) — this function only proposes the floor.
    """
    if not isinstance(old_spec, dict) or not isinstance(new_spec, dict):
        return "patch"
    if _io_signature(old_spec) != _io_signature(new_spec):
        # An added OPTIONAL input (``required: false``) or an added output keeps every
        # existing usage valid (S1c I-1): a compatible ``minor``; anything else that
        # touches the I/O contract stays ``major``.
        return "minor" if _io_extends(old_spec, new_spec) else "major"
    if _chain_shape(old_spec) != _chain_shape(new_spec):
        return "minor"
    return "patch"


def _io_extends(old_spec: dict, new_spec: dict) -> bool:
    """``new_spec`` keeps every input (name, type, required) and output (name, type) of
    ``old_spec`` and only ADDS optional inputs / outputs."""
    def ins(spec: dict) -> dict:
        return {str(i.get("name", "")): (str(i.get("type", "")), bool(i.get("required", False)))
                for i in spec.get("inputs") or [] if isinstance(i, dict)}

    def outs(spec: dict) -> dict:
        return {str(o.get("name", "")): str(o.get("type", ""))
                for o in spec.get("outputs") or [] if isinstance(o, dict)}

    old_in, new_in, old_out, new_out = ins(old_spec), ins(new_spec), outs(old_spec), outs(new_spec)
    kept = all(new_in.get(k) == v for k, v in old_in.items()) and all(
        new_out.get(k) == v for k, v in old_out.items())
    added_required = any(req for k, (_t, req) in new_in.items() if k not in old_in)
    return kept and not added_required


def max_bump(a: str, b: str) -> str:
    """The stronger of two bumps (``major`` > ``minor`` > ``patch``)."""
    order = {"patch": 0, "minor": 1, "major": 2}
    if a not in order or b not in order:
        raise ValueError(f"invalid bump pair {a!r}/{b!r}")
    return a if order[a] >= order[b] else b


__all__ = [
    "BUMPS",
    "FIRST_VERSION",
    "bump_semver",
    "canonical_json",
    "definition_hash",
    "gate_signature",
    "infer_bump",
    "is_semver",
    "latest_semver",
    "max_bump",
    "parse_semver",
]
