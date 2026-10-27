"""Follow-up check of ``scripts/pack_lint.py`` (factory Stage 3, H2).

A library definition may DECLARE, as data in ``spec.provenance.follow_up``, that every
usage of it must be followed by other definitions (``_pack_from_template_library``: e.g. a
scorer of people → a disparity check on a group column the scorer never sees). The
generator inserts the follow-ups; lint refuses a usage where they are missing, unwired or
guarded off — an author deleting or skipping the check must never lint green.

The declaration of a skill applies to EVERY version of that skill (the newest declaring
version is read): an older version cannot be used to slip past it. Wiring is exact: each
follow-up step is a usage of the declared definition whose declared inputs are bound to
``${<the step before>.<output>}`` / ``${<the declaring step>.<output>}``, and it has no
guard — or exactly the declaring step's own guard (it is then skipped exactly when the
declaring step is, never on its own: a branch-only read keeps its follow-up on the same
branch, spec mcp-aegis-jira-confluence R-4). Knows no skill id (R-3) — the rule is the
library's data.
"""
from __future__ import annotations

from _pack_lint_checks import Finding, workflow_steps

CHECK = "follow_up"


def _semver(version: str) -> tuple:
    try:
        return tuple(int(x) for x in str(version).split("."))
    except ValueError:
        return ()


def declarations(library: dict) -> dict[str, dict]:
    """skill_id → the follow-up declaration of its newest declaring version."""
    out: dict[str, tuple[tuple, dict]] = {}
    for (skill_id, version), entry in library.items():
        decl = ((entry.get("spec") or {}).get("provenance") or {}).get("follow_up")
        if isinstance(decl, dict) and (skill_id not in out
                                       or _semver(version) > out[skill_id][0]):
            out[skill_id] = (_semver(version), decl)
    return {k: v[1] for k, v in out.items()}


def _bound(step: dict, spec: dict, own: str, prev: str) -> bool:
    inputs = step.get("inputs") or {}
    for name, ref in (spec.get("inputs") or {}).items():
        if inputs.get(name) != ref.replace("@self", own).replace("@prev", prev):
            return False
    return all(inputs.get(name) for name in spec.get("author_inputs") or [])


def check_follow_ups(workflow: dict, ctx, where: str) -> list[Finding]:
    """A finding per usage of a declaring definition whose follow-ups are not all there."""
    decls = declarations(getattr(ctx, "library", None) or {})
    steps = [s for s in workflow_steps(workflow) if isinstance(s, dict)]
    out = []
    for i, step in enumerate(steps):
        decl = decls.get(str((step.get("skill_ref") or {}).get("skill_id")))
        if decl is None:
            continue
        own = prev = str(step.get("id"))
        for spec in decl.get("steps") or []:
            found = next((s for s in steps
                          if (s.get("skill_ref") or {}).get("skill_id") == spec.get("definition")
                          and _bound(s, spec, own, prev)), None)
            own_guard = str(step.get("guard") or "").strip()
            if found is None or str(found.get("guard") or "").strip() not in ("", own_guard):
                why = "is guarded (may be skipped)" if found else "is missing or not wired"
                out.append(Finding(CHECK, f"{where}.steps[{i}]",
                                   f"{step.get('id')!r} must be followed by "
                                   f"{spec.get('definition')} ({spec.get('title')}) reading "
                                   f"${{{prev}.…}}; it {why} — {decl.get('reason')}"))
                break
            prev = str(found.get("id"))
    return out


__all__ = ["CHECK", "check_follow_ups", "declarations"]
