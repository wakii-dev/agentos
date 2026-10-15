"""Worker-spec read/edit helpers for routes_teams.py.

Kept out of the router module so routes_teams.py stays under the LOC guardrail.
Pure functions over the session blob + validator — no FastAPI / request state.
"""
from __future__ import annotations

from typing import Any

from services.runtime.specs.ids import slug_skill_id
from services.runtime.specs.validator import validate_skill_spec


def _id_candidates(skill_id: str) -> set[str]:
    """Both forms a spec may be keyed by: the raw proposal id and its canonical
    slug. The dual-id convention (raw on cards/graph, slugged on specs) means a
    lookup by the UI's raw id must also match the slugged spec id."""
    return {skill_id, slug_skill_id(skill_id, "skill")}


def find_skill_spec(sess: dict, skill_id: str) -> dict | None:
    """Resolve the current spec for one skill within a session.

    Source of truth is ``session.skill_specs`` (the flat list the interpreter
    runs), with a fallback to the proposal card's embedded ``skill_spec`` so a
    session that only has proposal-attached specs still resolves.

    Slug-tolerant: a spec's ``skill_id`` MUST match the schema pattern
    ``^[a-z][a-z0-9_]*$``, so the generator slugs the proposal id (an LLM composer
    may emit ``skill-01`` with a hyphen → the spec becomes ``skill_01``). The UI
    looks specs up by the RAW proposal id, so we match either the raw id or its
    slug — otherwise every skill on such a team reports "Spec not found".
    """
    candidates = _id_candidates(skill_id)
    for spec in sess.get("skill_specs") or []:
        if isinstance(spec, dict) and spec.get("skill_id") in candidates:
            return spec
    for skill in (sess.get("team_proposal") or {}).get("skills") or []:
        spec = skill.get("skill_spec")
        if isinstance(spec, dict) and spec.get("skill_id") in candidates:
            return spec
    return None


def _prior_version(prior: dict) -> int:
    """Prior persisted version, fail-closed to 1 on a missing/garbage value."""
    try:
        return int(prior.get("version") or 1)
    except (TypeError, ValueError):
        return 1


def prepare_spec_edit(sess: dict, skill_id: str, raw_spec: dict | None) -> dict[str, Any]:
    """Validate + assemble the replacement spec for one skill.

    Returns a dict describing the outcome:
      - {"status": "not_found"}                       — no existing spec to replace
      - {"status": "invalid", "errors": [...]}        — validation failed (fail-closed)
      - {"status": "ok", "spec": <new>, "version": N,
         "prior_version": M, "skill_specs": [...],
         "team_proposal": {...}}                       — ready to persist

    The caller (router) owns auth, persistence, and audit; this function never
    mutates the store, only computes the new in-memory state.
    """
    new_spec = dict(raw_spec or {})

    prior = find_skill_spec(sess, skill_id)
    if prior is None:
        return {"status": "not_found"}

    # B0: the edit surface writes ${name} into a filter/detect comparison value when the
    # user toggles "hỏi lúc chạy". Declare the matching source:"user" run-input (type
    # inferred) BEFORE validation so it persists + flows through the build rail
    # (_wire_inputs → derive_run_inputs → interpreter substitution). Adds only; honors any
    # manually-declared input. No-op when the spec references no ${param}.
    from services.runtime.ai.spec_inputs import sync_user_param_inputs
    new_spec = sync_user_param_inputs(new_spec)

    # The spec skill_id is the CANONICAL slug (schema ^[a-z][a-z0-9_]*$), not the
    # raw path id — assigning the raw "skill-01" would fail validation and, even if
    # it passed, never match the stored spec on replace. Reuse the prior spec's id
    # (already canonical); never trust a client-supplied skill_id.
    canonical_id = prior.get("skill_id") or slug_skill_id(skill_id, "skill")
    new_spec["skill_id"] = canonical_id

    prior_version = _prior_version(prior)
    new_spec["version"] = prior_version + 1

    result = validate_skill_spec(new_spec)
    if not result.ok:
        errors = [{"code": e.code, "path": e.path, "message": e.message} for e in result.errors]
        return {"status": "invalid", "errors": errors}

    # Replace in the flat skill_specs list (create the list if absent).
    specs = list(sess.get("skill_specs") or [])
    replaced = False
    for i, s in enumerate(specs):
        if isinstance(s, dict) and s.get("skill_id") == canonical_id:
            specs[i] = new_spec
            replaced = True
            break
    if not replaced:
        specs.append(new_spec)

    # Replace the proposal card's embedded spec so the Đề xuất view stays in sync.
    # Cards are keyed by the RAW proposal id (the dual-id convention), so match the
    # raw id here, not the slug.
    team_proposal = dict(sess.get("team_proposal") or {})
    skills = list(team_proposal.get("skills") or [])
    for skill in skills:
        if isinstance(skill, dict) and skill.get("id") in (skill_id, canonical_id):
            skill["skill_spec"] = new_spec
    if skills:
        team_proposal["skills"] = skills

    return {
        "status": "ok",
        "spec": new_spec,
        "version": new_spec["version"],
        "prior_version": prior_version,
        "skill_specs": specs,
        "team_proposal": team_proposal,
    }
