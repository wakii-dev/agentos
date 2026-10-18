"""G3 — AI Team Composer (compatibility wrapper over the ONE op→skill composer).

teams-wizard-coherence **P2b** (Option A): team composition is UNIFIED onto the single
op→skill composer :func:`team_compose.compose_team_from_analysis`. ``propose_team`` is now a
THIN wrapper that delegates to it — the former LLM skill-decomposition + random "An <given
name>" naming AND the heuristic ``team_composer_mock.mock_compose`` are RETIRED (they were
the SECOND composition path). The team is now composed DETERMINISTICALLY, op-FIRST:
op-derived skills, role-named via :func:`skill_labels.resolve_persona` (the ONE naming
SoT), each transform op stamped ``provenance.{intake_idx, entry_mode:'analysis'}`` — the
SAME shape ``/propose`` returns.

No LLM is invoked here, so the former redact-before-LLM step is moot for composition
(redaction still guards ``analyze_requirement``, where customer text actually reaches a
model). ``llm`` / ``mock`` are accepted for signature back-compat but no longer steer
composition.

This module also re-exports :func:`propose_type` (the capability-request queue door
``_intake_capability_request`` imports from here).
"""
from __future__ import annotations

import logging
from typing import Any

from ..skill_types.proposals import propose_type  # noqa: F401 — re-exported (capability queue)
from .llm_service import LLMService  # noqa: F401 — kept for the back-compat ``llm`` type hint

logger = logging.getLogger(__name__)


def propose_team(
    analysis: dict,
    *,
    tenant_id: str = "",
    session_id: str = "",
    llm: LLMService | None = None,
    mock: bool | None = None,
    locale: str = "vi",
    samples: list[Any] | None = None,
) -> dict[str, Any]:
    """Propose a skill team from a job analysis — DELEGATES to the ONE op→skill composer.

    Returns the historic shape ``{ok, data: {skills, new_types_needed, orchestration},
    security_events}`` so existing callers (the conversational ``build_team`` executor,
    tests) are unchanged. ``skills`` are op-derived, role-named cards that EMBED their
    ``skill_spec`` (each transform op carries ``provenance.entry_mode='analysis'``);
    ``orchestration`` is the composer's coherent ``{edges, parallel_groups}``. On a build
    refusal (a non-runnable team) returns ``{ok: False, error: 'COMPOSER_FAILED', issues}``
    rather than shipping a broken team. ``llm``/``mock`` are no-ops (deterministic, no LLM).
    """
    from .team_compose import compose_team_from_analysis

    result = compose_team_from_analysis(
        analysis, tenant_id=tenant_id, locale=locale, samples=samples,
    )
    if not result.get("ok"):
        return {"ok": False, "error": "COMPOSER_FAILED",
                "issues": result.get("issues", []), "security_events": []}
    data = result["data"]
    graph = data["current_graph"]
    return {
        "ok": True,
        "data": {
            "skills": data["skills"],
            "new_types_needed": data["new_types_needed"],
            "orchestration": {
                "edges": graph.get("edges", []),
                "parallel_groups": graph.get("parallel_groups", []),
            },
        },
        "security_events": [],
    }


__all__ = ["propose_team", "propose_type"]
