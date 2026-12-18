"""Follow-up check of ``scripts/pack_lint.py`` (factory Stage 3, H2).

A library definition may DECLARE, as data in ``spec.provenance.follow_up``, that every
usage of it must be followed by other definitions (``_pack_from_template_library``: e.g. a
scorer of people → a disparity check on a group column the scorer never sees). The
generator inserts the follow-ups; lint refuses a usage where they are missing, unwired or
guarded off — an author deleting or skipping the check must never lint green.

The declaration of a skill applies to EVERY version of that skill (the newest declaring
version is read): an older version cannot be used to slip past it. Wiring is exact: each
follow-up step is a usage of the declared definition whose declared inputs are bound — in
``step.inputs`` or ``step.params`` (an MCP definition takes its values as parameters) — to
``${<the step before>.<output>[.<path>]}`` / ``${<the declaring step>.<output>[.<path>]}``,
or, for ``${@self.params.<name>}``, to the very value the declaring step has as its own
parameter ``<name>`` (a write tool that answers nothing: the follow-up names the same ticket
the declaring step did — spec jira-transition-start-date D-4). A follow-up step whose
declared inputs read nothing of the cluster (only author inputs) must ``depends_on`` the
step before it. Guard: none — or exactly the declaring step's own guard (it is then
skipped exactly when the declaring step is, never on its own: a branch-only read keeps its
follow-up on the same branch, spec mcp-aegis-jira-confluence R-4); a follow-up DECLARING a
``guard`` (a condition on the cluster, e.g. "there is something to write") must carry
exactly ``(<declaring guard>) and (<that condition>)``, compared by conjuncts
(``guard_algebra``, the reading ``mcp_gate._enforces`` uses — AD-2). ``inherit_for_each``:
the follow-up's ``for_each`` equals the declaring step's (same items, same actor — AD-3).
Knows no skill id (R-3) — the rule is the library's data.
"""
from __future__ import annotations

from _pack_lint_checks import Finding, workflow_steps

CHECK = "follow_up"
#: ``${@self.params.<name>}`` — the declaring step's own parameter (``_pack_from_template_library``)
SELF_PARAMS = "${@self.params."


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


_MISSING = object()


def expected(ref: str, own_step: dict, prev: str):
    """The value a follow-up input must have: ``ref`` with ``@self`` / ``@prev`` named, or —
    ``${@self.params.<name>}`` — the declaring step's own parameter value (``_MISSING`` when
    the declaring step has none: nothing to be bound to)."""
    if ref.startswith(SELF_PARAMS) and ref.endswith("}"):
        value = (own_step.get("params") or {}).get(ref[len(SELF_PARAMS):-1])
        return _MISSING if value is None or value == "" else value
    return ref.replace("@self", str(own_step.get("id"))).replace("@prev", prev)


def _given(step: dict, name: str) -> list:
    """Every value the step gives ``name`` — in ``inputs`` and/or ``params``."""
    return [block[name] for block in (step.get("inputs"), step.get("params"))
            if isinstance(block, dict) and name in block]


def _bound(step: dict, spec: dict, own_step: dict, prev: str) -> bool:
    for name, ref in (spec.get("inputs") or {}).items():
        want, given = expected(ref, own_step, prev), _given(step, name)
        if want is _MISSING or not given or any(v != want for v in given):
            return False
    return all(any(_given(step, name)) for name in spec.get("author_inputs") or [])


def _chained(spec: dict) -> bool:
    """Does a declared input read the cluster (``@self`` / ``@prev`` OUTPUT, not a copied
    parameter)? A step without one is tied to the cluster by ``depends_on`` instead."""
    return any(not str(ref).startswith(SELF_PARAMS) for ref in (spec.get("inputs") or {}).values())


def _candidate(step: dict, spec: dict, own_step: dict, prev: str) -> bool:
    return ((step.get("skill_ref") or {}).get("skill_id") == spec.get("definition")
            and _bound(step, spec, own_step, prev)
            and (_chained(spec) or prev in (step.get("depends_on") or [])))


def _guard_ok(found: dict, spec: dict, own_step: dict, prev: str) -> bool:
    """No guard / the declaring step's own guard — or, with a declared ``guard`` (AD-2),
    exactly the declaring guard AND that condition (compared by conjuncts, never by text)."""
    from services.runtime.specs.guard_algebra import guard_conjuncts

    own = str(own_step.get("guard") or "").strip()
    got = str(found.get("guard") or "").strip()
    if not spec.get("guard"):
        return got in ("", own)
    cond = str(spec["guard"]).replace("@self", str(own_step.get("id"))).replace("@prev", prev)
    want = guard_conjuncts(f"({own}) and ({cond})" if own else cond)
    return want is not None and guard_conjuncts(got) == want


def _why(found: dict | None, spec: dict, own_step: dict, prev: str) -> str | None:
    if found is None:
        return "is missing or not wired"
    if not _guard_ok(found, spec, own_step, prev):
        return ("is not guarded by the declaring step's guard and its declared condition"
                if spec.get("guard") else "is guarded (may be skipped)")
    if spec.get("inherit_for_each") and found.get("for_each") != own_step.get("for_each"):
        return "does not run per item like the declaring step (for_each differs)"
    return None


def check_follow_ups(workflow: dict, ctx, where: str) -> list[Finding]:
    """A finding per usage of a declaring definition whose follow-ups are not all there."""
    decls = declarations(getattr(ctx, "library", None) or {})
    steps = [s for s in workflow_steps(workflow) if isinstance(s, dict)]
    out = []
    for i, step in enumerate(steps):
        decl = decls.get(str((step.get("skill_ref") or {}).get("skill_id")))
        if decl is None:
            continue
        prev = str(step.get("id"))
        for spec in decl.get("steps") or []:
            found = next((s for s in steps if _candidate(s, spec, step, prev)), None)
            why = _why(found, spec, step, prev)
            if why is not None:
                out.append(Finding(CHECK, f"{where}.steps[{i}]",
                                   f"{step.get('id')!r} must be followed by "
                                   f"{spec.get('definition')} ({spec.get('title')}) reading "
                                   f"${{{prev}.…}}; it {why} — [{decl.get('id')}] "
                                   f"{decl.get('reason')}"))
                break
            prev = str(found.get("id"))
    return out


__all__ = ["CHECK", "check_follow_ups", "declarations"]
