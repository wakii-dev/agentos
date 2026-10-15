"""UNDECLARED_SESSION contract check (split out of ``contract_validator.py``).

Wires ``spec_workflow.derive_required_sessions`` into the front-door gate: every
recording-fetch op that needs a bound login session must have that session DECLARED /
BOUND in the team's ``required_sessions``. A PENDING (``rec_pending_*``) recording is
"needs teaching" (the teach gate owns it), not "undeclared session", so it is skipped.

Extracted to keep ``contract_validator.py`` under the <500-LOC code guardrail. Pure +
deterministic; the issue-builder + the issue code are PASSED IN (like
``intake_column_check.column_fidelity_contract_issues``) so this module imports nothing
from ``contract_validator`` — no import cycle. ``derive_required_sessions`` is imported
LAZILY (and defensively) so a transient import failure can never break the gate.
"""
from __future__ import annotations

from typing import Callable


def declared_session_keys(required_sessions: list[dict] | None) -> set[str]:
    """The set of session identities the team has DECLARED / BOUND. A session is matched
    by its ``recording_id`` (primary) or, absent one, its ``skill_id``."""
    keys: set[str] = set()
    for s in required_sessions or []:
        if not isinstance(s, dict):
            continue
        rid = s.get("recording_id")
        if rid:
            keys.add(f"rec:{rid}")
        aid = s.get("skill_id")
        if aid:
            keys.add(f"skill:{aid}")
    return keys


def session_issues(
    definition: dict,
    required_sessions: list[dict] | None,
    *,
    make_issue: Callable[..., dict],
    code: str,
) -> list[dict]:
    """UNDECLARED_SESSION — every recording-fetch op that needs a bound login session must
    have that session declared in ``required_sessions``.

    ``make_issue(code, where, message)`` builds one issue row (the caller passes
    ``contract_validator._issue`` so the friendly/dev text shape is identical to the rest
    of the gate). ``derive_required_sessions`` is imported lazily so the module stays
    import-light and free of an import cycle with ``spec_workflow``."""
    try:
        from services.runtime.ai.spec_workflow import derive_required_sessions
    except Exception:  # pragma: no cover - defensive: never let an import break the gate
        return []

    needed = derive_required_sessions(definition)
    if not needed:
        return []
    declared = declared_session_keys(required_sessions)

    issues: list[dict] = []
    for sess in needed:
        if sess.get("pending"):
            # Still a rec_pending_* sentinel — there is no session to bind yet; the teach
            # gate owns this, not the session-declaration gate.
            continue
        rid = sess.get("recording_id")
        aid = sess.get("skill_id")
        rid_key = f"rec:{rid}" if rid else None
        aid_key = f"skill:{aid}" if aid else None
        if (rid_key and rid_key in declared) or (aid_key and aid_key in declared):
            continue
        where = f"skill:{aid}" if aid else "definition"
        issues.append(make_issue(
            code, where,
            f"recording-fetch (recording_id={rid!r}) needs a bound login session, but "
            f"no matching session is declared",
        ))
    return issues


__all__ = ["declared_session_keys", "session_issues"]
