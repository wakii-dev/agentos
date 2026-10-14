"""Agent org-chart — ``GET /org-chart``.

Assembles the 3-level agent organisation **Phòng → Tổ → Nhân viên**
(Category → Archetype → Persona) by JOINING the existing registries — it owns no
new source of truth:

* **Phòng** = archetype CATEGORY (``category_labels.list_category_labels``).
* **Tổ**    = ARCHETYPE (``agent_types.list_archetypes``), each with its canonical
             ROLE persona (``persona_registry.resolve_persona``) as the "trưởng tổ".
* **Nhân viên** = the role persona PLUS the real registered agent instances whose
             ``archetype`` == this archetype (``agent_registry.list_all``) — the
             "An X" roster (An Quang / An Lan / …).

Read-only, auth-required (deny-by-default). FAIL-SAFE end to end: a missing label
falls back to its id, a persona gap to ``DEFAULT_PERSONA``, and one bad archetype
is skipped (logged) rather than crashing the whole tree — so the page never
white-screens (spec ``agent-org-chart`` R-1/R-2/R-7).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from .auth import Principal, current_principal

logger = logging.getLogger("agentops.api.routes_org_chart")

router = APIRouter(tags=["org-chart"])


@router.get("/org-chart")
async def get_org_chart(_p: Principal = Depends(current_principal)) -> list[dict]:
    """Return the agent organisation as a Phòng → Tổ → Nhân viên tree.

    Shape (per department):
    ``{category_id, label, label_en, team_count, member_count, teams: [
        {archetype, display_name, role_persona, execution_mode, member_count,
         members: [{persona, kind: 'role'|'agent', agent_id?, status?, capabilities?}]}
    ]}``
    """
    from ..runtime.agent_types import list_archetypes
    from ..runtime.agent_types.category_labels import list_category_labels, get_category_label
    from ..runtime.ai.persona_registry import resolve_persona
    from ..runtime.agents.registry import agent_registry

    # ── 1. Real agent instances grouped by their archetype (the "An X" roster). ──
    agents_by_archetype: dict[str, list] = {}
    try:
        for spec in agent_registry.list_all():
            agents_by_archetype.setdefault(spec.archetype or "", []).append(spec)
    except Exception:  # noqa: BLE001 — registry read is best-effort; an empty roster
        logger.warning("org-chart: agent_registry.list_all() failed; roster omitted", exc_info=True)

    # ── 2. Archetypes (Tổ) grouped by category (Phòng). ──────────────────────────
    archetypes_by_category: dict[str, list[dict]] = {}
    for arch in list_archetypes():
        cat = str(arch.get("category") or "")
        archetypes_by_category.setdefault(cat, []).append(arch)

    # ── 3. Department order = the labelled category SoT, plus any stray category an
    #       archetype declares that isn't labelled (never silently drop a Tổ). ─────
    labelled = list_category_labels()  # [{id, label_vi, label_en}, …]
    category_ids = [c["id"] for c in labelled]
    for cat in archetypes_by_category:
        if cat and cat not in category_ids:
            category_ids.append(cat)

    out: list[dict] = []
    for cat_id in category_ids:
        teams: list[dict] = []
        for arch in archetypes_by_category.get(cat_id, []):
            try:
                arch_id = str(arch.get("type_id") or "")
                members: list[dict] = []
                # Role persona (★ trưởng tổ) — always present, even with no instances.
                role_persona = resolve_persona(archetype=arch_id) or arch_id
                members.append({"persona": role_persona, "kind": "role"})
                # Real instances of this Tổ.
                for spec in agents_by_archetype.get(arch_id, []):
                    members.append({
                        "persona": spec.display_name or spec.agent_id,
                        "kind": "agent",
                        "agent_id": spec.agent_id,
                        "status": spec.status,
                        "capabilities": [c.name for c in (spec.capabilities or [])],
                    })
                teams.append({
                    "archetype": arch_id,
                    "display_name": arch.get("display_name") or arch_id,
                    "role_persona": role_persona,
                    "execution_mode": arch.get("execution_mode"),
                    "member_count": len(members),
                    "members": members,
                })
            except Exception:  # noqa: BLE001 — one bad archetype must not sink the tree.
                logger.warning("org-chart: skipped archetype %r", arch.get("type_id"), exc_info=True)
                continue
        out.append({
            "category_id": cat_id,
            "label": get_category_label(cat_id, locale="vi"),
            "label_en": get_category_label(cat_id, locale="en"),
            "team_count": len(teams),
            "member_count": sum(t["member_count"] for t in teams),
            "teams": teams,
        })
    return out
