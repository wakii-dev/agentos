"""Display name of the account that decided an approval.

The name is frozen into the decider's signature at signing time
(``store.compute_decision``), so a later rename never rewrites who signed.
"""
from __future__ import annotations


def signature(approver: str, name: str | None, decision: str, at: str,
              comment: str | None) -> dict:
    """One quorum signature; the display name is frozen here at signing time
    (audit: a later rename never rewrites who signed)."""
    return {"approver": approver, "name": (name or "").strip() or None,
            "decision": decision, "at": at, "comment": comment}


def decider_name(signatures: list[dict] | None, decided_by: str | None) -> str | None:
    """Name from ``decided_by``'s latest signature; None for legacy rows signed
    before names were recorded (callers fall back to the account)."""
    if not decided_by:
        return None
    for sig in reversed(signatures or []):
        if isinstance(sig, dict) and sig.get("approver") == decided_by:
            name = sig.get("name")
            return name.strip() if isinstance(name, str) and name.strip() else None
    return None
