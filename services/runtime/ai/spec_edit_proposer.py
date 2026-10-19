"""LLM skill-edit via whole-spec re-proposal (spec: llm-skill-edit-spec-reproposal R-01/R-03/R-05).

Replaces the brittle "NL → narrow update_config ops" path for editing a skill_spec.
Instead, the model is given the CURRENT spec + the user's instruction and returns a
COMPLETE revised skill_spec (forced tool_use, ``strict: true``), or — when the request
needs a capability the spec model can't express (e.g. looping over a list of entities,
or splitting into multiple skills) — it signals ``not_applicable`` with a reason and a
representable suggestion, so the UI never shows a silent "ℹ️ no-op that reads as done".

Authoritative gate is ALWAYS the server-side ``validate_skill_spec`` (fail-closed) —
``strict`` only steers the model; we never trust it alone (defense-in-depth).
"""
from __future__ import annotations

import copy
import logging
from typing import Any

from services.runtime.specs.validator import validate_skill_spec

from .llm_service import LLMService, LLMUnavailableError

logger = logging.getLogger(__name__)

# ── Tool schema — model returns a revised spec OR an honest not-applicable signal ──
# NOTE: we deliberately do NOT set strict:true. Anthropic strict mode requires EVERY
# object in the schema (incl. the intentionally-loose `revised_spec: {type:object}`) to
# set additionalProperties:false — incompatible with a loose payload. Forced tool_choice
# still guarantees the tool is called; validate_skill_spec() is the authoritative gate.
SPEC_EDIT_TOOL: dict[str, Any] = {
    "name": "submit_spec_edit",
    "description": "Return the revised skill spec, or honestly signal the edit cannot be represented.",
    "input_schema": {
        "type": "object",
        "required": ["status", "change_summary"],
        "additionalProperties": False,
        "properties": {
            "status": {
                "type": "string",
                "enum": ["proposed", "decompose", "not_applicable", "needs_clarification"],
                "description": "proposed = revised_spec present; decompose = split into one skill "
                "PER entity (set `entities`); not_applicable = unsupported; needs_clarification = missing info.",
            },
            "entities": {
                "type": "array",
                "items": {"type": "string"},
                "description": "For status=decompose: the entities to split into (e.g. [\"HCM\",\"HNI\",\"DAG\"]). "
                "The server builds one skill per entity from the current spec.",
            },
            "change_summary": {
                "type": "string",
                "description": "1–2 sentences in the user's language: what changed (proposed) or why not.",
            },
            "revised_spec": {
                "type": "object",
                "description": "The COMPLETE revised skill_spec (ALL fields, not a delta). Present "
                "ONLY when status=proposed. Keep skill_id unchanged.",
            },
            "not_applicable_reason": {"type": "string"},
            "suggestion": {
                "type": "string",
                "description": "When not_applicable, the closest representable approach "
                "(e.g. 'split into one fetch skill per entity').",
            },
            "clarification_question": {"type": "string"},
        },
    },
}

_EDIT_SYSTEM_PROMPT = (
    "You are an automation architect EDITING one existing skill specification. You receive "
    "the CURRENT skill_spec and a natural-language instruction. Return the COMPLETE revised "
    "skill_spec via the submit_spec_edit tool — all fields, not a diff.\n\n"
    "HARD RULES:\n"
    "- Preserve skill_id exactly. Keep the spec valid against the skill_spec schema.\n"
    "- Operation vocabulary is ONLY {merge, transform, reconcile, detect, report, fetch, aggregate, "
    "llm_generate}, each with explicit params. Predicates/formulas are 'expr: <expression>' strings. "
    "Use `llm_generate` {prompt, system?, output_var, output_schema?, tier?} ONLY for a genuine "
    "natural-language task (summarise free text, extract fields from prose, classify into a fixed "
    "label set) — NOT for tabular/numeric work.\n"
    "- Capture detail as PARAMETERS, never as a vague label.\n"
    "- ITERATION (Wave 2) IS supported: to run this skill once per item in a list (e.g. per "
    "entity HCM/HNI/DAG, each with its own captured session), add an `iteration` block: "
    "{\"over\": [\"HCM\",\"HNI\",\"DAG\"] (or an input name), \"as\": \"entity\", "
    "\"bind_session_by\": \"entity\"}. Outputs fan out as <output>__<item> automatically — do "
    "NOT duplicate the operations or outputs.\n"
    "- DECOMPOSE (Wave 3) IS supported: to split this skill into MULTIPLE SEPARATE skills "
    "(one independent skill per entity — use this when each entity needs different logic, not "
    "just the same ops repeated), set status='decompose' and list the `entities`. The server "
    "builds one skill per entity from the current spec; do NOT author the copies yourself.\n"
    "- Choose ITERATION when the SAME ops just repeat per entity; choose DECOMPOSE when the user "
    "explicitly wants separate/independent skills.\n"
    "- STRICT SHAPE: every operation `params`, and every input/output object, accepts ONLY its "
    "documented keys (additionalProperties:false). Do NOT add extra keys such as 'description', "
    "'entity', 'file_count', 'note' — the schema REJECTS them. Express per-entity looping via the "
    "`iteration` block, not via op params.\n"
    "- If you cannot tell what to change, set status='needs_clarification' with a question.\n"
    "- Only status='proposed' carries revised_spec."
)

_REPAIR_SYSTEM_PROMPT = (
    "The skill_spec you produced FAILED schema validation. You are given the invalid spec and "
    "the exact validator errors. Return a CORRECTED, COMPLETE skill_spec via submit_spec_edit "
    "(status='proposed', revised_spec=<full spec>). Fix ONLY what the errors require — most often "
    "REMOVE keys that aren't allowed (operation params / inputs / outputs are additionalProperties:"
    "false, so drop extras like 'description', 'entity', 'file_count'). Preserve skill_id and the "
    "intent of the edit. Do NOT introduce unrelated changes."
)

# Mock-mode keyword fallbacks (deterministic). Wave 2: looping ONE skill over a list
# (per-entity) IS supported → propose an `iteration` block. Splitting into MULTIPLE
# separate skills is still Wave 3 → honest not_applicable.
_ITERATION_HINTS = (
    "lặp", "vòng lặp", "loop", "foreach", "for each", "iterate", "iteration",
    "mỗi entity", "từng entity", "per entity", "each entity", "per-entity",
    "mỗi chi nhánh", "từng chi nhánh", "entity", "3 lần", "n lần",
)
# Wave 3: splitting into MULTIPLE separate per-entity skills (decompose) IS now
# supported — these hints trigger a team-level decompose proposal.
_DECOMPOSE_HINTS = (
    "nhiều kỹ năng", "multiple skill", "tách kỹ năng", "tách thành", "split into",
    "separate skill", "kỹ năng riêng", "decompose", "kỹ năng độc lập",
)
_ALL_ENTITIES = ("HCM", "HNI", "DAG")


def _mentions(low: str, hints) -> bool:
    return any(h in low for h in hints)


def _mock_propose(current_spec: dict, instruction: str) -> dict:
    """Deterministic mock: multi-skill split → decompose (Wave 3); per-entity loop →
    iteration (Wave 2); otherwise a representable mission edit."""
    low = (instruction or "").lower()
    if _mentions(low, _DECOMPOSE_HINTS):
        entities = [e for e in _ALL_ENTITIES if e.lower() in low] or list(_ALL_ENTITIES)
        return {
            "status": "decompose",
            "entities": entities,
            "change_summary": f"Tách {current_spec.get('name', 'kỹ năng')} thành {len(entities)} "
            f"kỹ năng riêng cho {', '.join(entities)} (mỗi kỹ năng một session/entity).",
        }
    if _mentions(low, _ITERATION_HINTS):
        entities = [e for e in _ALL_ENTITIES if e.lower() in low] or list(_ALL_ENTITIES)
        revised = copy.deepcopy(current_spec)
        revised["iteration"] = {"over": entities, "as": "entity", "bind_session_by": "entity"}
        return {
            "status": "proposed",
            "change_summary": f"Lặp kỹ năng qua {len(entities)} entity ({', '.join(entities)}), "
            "mỗi entity một session — outputs tách theo entity.",
            "revised_spec": revised,
        }
    revised = copy.deepcopy(current_spec)
    base_mission = (revised.get("mission") or "").rstrip()
    revised["mission"] = (f"{base_mission}\n[chỉnh qua chat] {instruction}").strip()
    return {
        "status": "proposed",
        "change_summary": f"Cập nhật nhiệm vụ theo chỉ thị: {instruction}",
        "revised_spec": revised,
    }


def _llm_propose(current_spec: dict, instruction: str, tenant_id: str, locale: str,
                 llm: LLMService | None) -> dict:
    from .gateway import call_tool, capture_spec_policy

    # The gateway redacts (tenant-scoped), forces the tool, and unredacts the WHOLE
    # output — so change_summary / not_applicable_reason / suggestion can't leak a
    # masked sentinel the way they did when only revised_spec was restored.
    outcome = call_tool(
        llm or LLMService(), feature="edit_skill_spec", system_prompt=_EDIT_SYSTEM_PROMPT,
        payload={"current_spec": current_spec, "instruction": instruction},
        tool=SPEC_EDIT_TOOL, policy=capture_spec_policy(), tenant_id=tenant_id, locale=locale,
    )
    # Fail-closed on a sentinel the model PARAPHRASED (unredact couldn't resolve it):
    # a leftover «TYPE_N» must never persist into a live spec or reach the user.
    leftover = outcome.leftover_tokens()
    if leftover:
        return {
            "status": "error",
            "change_summary": "Không thể khôi phục an toàn dữ liệu đã ẩn danh trong "
                              "kết quả của AI — vui lòng diễn đạt lại chỉ thị.",
            "validation_errors": [f"unrestored redaction token: {t}" for t in sorted(set(leftover))],
        }
    return outcome.data or {
        "status": "not_applicable",
        "change_summary": "Mô hình không trả về kết quả chỉnh sửa.",
        "not_applicable_reason": "LLM_EMPTY_TOOL_INPUT",
    }


def _llm_repair(invalid_spec: dict, errors: list[str], tenant_id: str, locale: str,
                llm: LLMService | None) -> dict | None:
    """One repair pass: hand the model its invalid spec + the validator errors and take
    back a corrected full spec. Returns the corrected spec dict, or None if the model
    didn't return one."""
    from .gateway import call_tool, capture_spec_policy

    outcome = call_tool(
        llm or LLMService(), feature="repair_skill_spec", system_prompt=_REPAIR_SYSTEM_PROMPT,
        payload={"invalid_spec": invalid_spec, "validator_errors": errors},
        tool=SPEC_EDIT_TOOL, policy=capture_spec_policy(), tenant_id=tenant_id,
    )
    return (outcome.data or {}).get("revised_spec")  # already unredacted


# Open-Q1: re-synthesise this skill's operations (rebuild the detailed chain).
_RESYNTH_HINTS = (
    "sinh lại", "sinh chi tiết", "chi tiết hóa", "chi tiết hoá", "làm chi tiết",
    "chi tiết operations", "operations chi tiết", "chi tiết thao tác", "thao tác chi tiết",
    "re-synth", "resynth", "regenerate operations", "re-generate operations",
)


def _is_resynth(instruction: str) -> bool:
    return any(h in (instruction or "").lower() for h in _RESYNTH_HINTS)


def _resynthesize(current_spec: dict, analysis: dict | None, tenant_id: str, locale: str,
                  llm: LLMService | None, use_mock: bool, skill_mission: str | None = None) -> dict:
    """Rebuild this skill's operations from its mission + the team's BRs/data-sources,
    then propose the revised spec (identity/provenance preserved). Lets an already-built
    team whose ops are thin pick up the detailed chain without re-creating it. Also
    corrects spec.mission to the skill's OWN role (from the proposal card) when the stored
    mission is the team summary — both the synthesis input and the spec field."""
    from .operation_synthesizer import synthesize_operations

    a = analysis or {}
    mission = (skill_mission or "").strip() or current_spec.get("mission", "")
    brs = a.get("business_rules") or [
        {"id": b} for ac in (current_spec.get("acceptance_criteria") or [])
        for b in (ac.get("source_br") or [])
    ]
    ops = synthesize_operations(
        current_spec.get("name", ""), mission, brs,
        a.get("data_sources") or [], current_spec.get("inputs") or [],
        current_spec.get("outputs") or [], skill_type=current_spec.get("skill_type"),
        skill_id=current_spec.get("skill_id"),
        tenant_id=tenant_id, locale=locale, llm=llm, mock=use_mock,
    )
    revised = _finalize({**current_spec, "mission": mission, "operations": ops}, current_spec)
    vr = validate_skill_spec(revised)
    if not vr.ok:
        return _result("error", change_summary="Không sinh lại được thao tác hợp lệ.",
                       validation_errors=[str(e) for e in vr.errors])
    return _result("proposed", proposed_spec=revised,
                   change_summary=f"Sinh lại chi tiết thao tác ({len(ops)} bước) + cập nhật nhiệm vụ riêng.")


def propose_spec_edit(
    current_spec: dict,
    instruction: str,
    *,
    tenant_id: str = "",
    locale: str = "vi",
    llm: LLMService | None = None,
    mock: bool | None = None,
    analysis: dict | None = None,
    skill_mission: str | None = None,
) -> dict:
    """Re-propose a full skill_spec from an edit instruction.

    Returns a result dict with a ``status`` ∈
    {proposed, not_applicable, needs_clarification, error} (the UI FeedbackState):
      - proposed: ``proposed_spec`` is a validated revised spec (skill_id preserved).
      - not_applicable / needs_clarification: no spec; carries reason/suggestion/question.
      - error: server-side validation failed (fail-closed); carries ``validation_errors``.
    """
    from services.api.config import llm_mock_enabled

    use_mock = llm_mock_enabled(mock)

    # Open-Q1: "sinh lại chi tiết operations" — re-synthesise this skill's operations
    # from its mission + the team's BRs/data-sources (lets an already-generated team
    # whose ops are thin get the detailed chain without re-creating the team).
    if _is_resynth(instruction):
        return _resynthesize(current_spec, analysis, tenant_id, locale, llm, use_mock, skill_mission)

    try:
        raw = _mock_propose(current_spec, instruction) if use_mock else \
            _llm_propose(current_spec, instruction, tenant_id, locale, llm)
    except LLMUnavailableError as exc:
        logger.warning("spec edit LLM unavailable: %s", exc)
        return _result("error", change_summary="Dịch vụ AI tạm thời không khả dụng.",
                       validation_errors=["LLM_UNAVAILABLE"])

    status = raw.get("status")
    if status == "decompose":
        # Wave 3: split this skill into N per-entity skills (team-level change).
        entities = raw.get("entities") or list(_ALL_ENTITIES)
        specs, errors = _build_decomposed_specs(current_spec, entities)
        if errors:
            return _result("error", change_summary=raw.get("change_summary", ""),
                           validation_errors=errors)
        if not specs:
            # All entities were blank/duplicate → nothing to split into. Never let an
            # empty decompose through (it would remove the skill and add none).
            return _result("not_applicable", change_summary=raw.get("change_summary", ""),
                           not_applicable_reason="NO_VALID_ENTITIES",
                           suggestion="Hãy nêu rõ các entity cần tách (ví dụ: HCM, HNI, DAG).")
        return _result("decompose", proposed_specs=specs,
                       remove_skill_id=current_spec.get("skill_id"),
                       entities=entities, change_summary=raw.get("change_summary", ""))
    if status != "proposed" or not raw.get("revised_spec"):
        return _result(
            status if status in ("not_applicable", "needs_clarification") else "not_applicable",
            change_summary=raw.get("change_summary", ""),
            not_applicable_reason=raw.get("not_applicable_reason"),
            suggestion=raw.get("suggestion"),
            clarification_question=raw.get("clarification_question"),
        )

    proposed = _finalize(dict(raw["revised_spec"]), current_spec)

    # Authoritative gate (fail-closed) — never trust the model's structure alone.
    vr = validate_skill_spec(proposed)
    if not vr.ok and not use_mock:
        # The model often adds non-schema keys (description/entity/file_count on op
        # params, etc.). One repair pass: feed the exact validator errors back and ask
        # for a corrected spec, then re-validate. Still invalid → fail-closed below.
        try:
            repaired = _llm_repair(proposed, [str(e) for e in vr.errors], tenant_id, locale, llm)
        except LLMUnavailableError:
            repaired = None
        if repaired:
            cand = _finalize(repaired, current_spec)
            vr2 = validate_skill_spec(cand)
            if vr2.ok:
                proposed, vr = cand, vr2
    if not vr.ok:
        return _result("error", change_summary=raw.get("change_summary", ""),
                       validation_errors=[str(e) for e in vr.errors])

    return _result("proposed", proposed_spec=proposed,
                   change_summary=raw.get("change_summary", ""))


def _finalize(proposed: dict, current_spec: dict) -> dict:
    """Pin server-owned fields on a model-proposed spec (R-05): identity is never
    re-keyed; provenance lineage is preserved (original base + model overlay); version
    is pinned to current (bumped only at /approve, so the diff shows no phantom bump)."""
    proposed["skill_id"] = current_spec.get("skill_id")
    cur_prov = current_spec.get("provenance")
    if cur_prov is not None:
        merged = {**cur_prov, **(proposed.get("provenance") or {})}
        proposed["provenance"] = {k: v for k, v in merged.items() if v is not None}
    proposed["version"] = current_spec.get("version", 1)
    return proposed


def _entity_token(entity: str) -> str:
    """A schema-safe skill_id fragment from an entity code (e.g. 'HCM' → 'hcm')."""
    return "".join(c if c.isalnum() else "_" for c in (entity or "").lower()) or "x"


def _build_decomposed_specs(current_spec: dict, entities: list[str]) -> tuple[list[dict], list[str]]:
    """Replicate one skill into N per-entity specs (Wave 3 decompose).

    Each copy: new skill_id `<base>_<entity>`, name `<Name> — <ENTITY>`, version reset,
    iteration dropped (each copy IS a single entity), and the entity recorded in
    ``provenance.bound_entity`` (schema-safe; the live fetch resolves that entity's
    session via session_vault.find_session_by_entity). Every copy is validated.

    skill_ids are guaranteed UNIQUE: the model (or mock) may hand us duplicate or
    near-duplicate entities ("HCM"/"HCM", or "HCM-1"/"HCM_1" which both tokenize to
    "hcm_1"). Two specs sharing an skill_id would desync from the single graph node
    that survives dedup (and from team_proposal cards), violating the
    skill_id==node.id==card.id invariant. So we drop exact-duplicate entities and
    disambiguate token collisions with a numeric suffix.
    """
    base_id = current_spec.get("skill_id", "skill")
    base_name = current_spec.get("name", base_id)
    specs: list[dict] = []
    errors: list[str] = []
    seen_entities: set[str] = set()
    used_ids: set[str] = set()
    for ent in entities:
        ent = (ent or "").strip()
        # Drop blank entities (a copy with an empty bound_entity can't resolve a
        # session and is meaningless) and exact-duplicate entities (case-insensitive)
        # — they would produce the same skill + same bound_entity, a pointless clone.
        if not ent:
            continue
        ent_key = ent.lower()
        if ent_key in seen_entities:
            continue
        seen_entities.add(ent_key)

        skill_id = f"{base_id}_{_entity_token(ent)}"
        # Disambiguate token collisions across DISTINCT entities (e.g. "HCM-1" vs
        # "HCM_1") so every copy keeps a unique, schema-valid skill_id.
        if skill_id in used_ids:
            n = 2
            while f"{skill_id}_{n}" in used_ids:
                n += 1
            skill_id = f"{skill_id}_{n}"
        used_ids.add(skill_id)

        s = copy.deepcopy(current_spec)
        s.pop("iteration", None)
        s.pop("code_hash", None)
        s["skill_id"] = skill_id
        s["name"] = f"{base_name} — {ent}"
        s["version"] = 1
        prov = {k: v for k, v in (s.get("provenance") or {}).items() if v is not None}
        prov["decomposed_from"] = base_id
        prov["bound_entity"] = ent
        s["provenance"] = prov
        vr = validate_skill_spec(s)
        if not vr.ok:
            errors.extend(f"{ent}: {e}" for e in vr.errors)
        specs.append(s)
    return specs, errors


def _result(status: str, *, proposed_spec: dict | None = None, change_summary: str = "",
            not_applicable_reason: str | None = None, suggestion: str | None = None,
            clarification_question: str | None = None,
            validation_errors: list[str] | None = None,
            proposed_specs: list[dict] | None = None, remove_skill_id: str | None = None,
            entities: list[str] | None = None) -> dict:
    return {
        "status": status,
        "proposed_spec": proposed_spec,
        "proposed_specs": proposed_specs,
        "remove_skill_id": remove_skill_id,
        "entities": entities,
        "change_summary": change_summary,
        "not_applicable_reason": not_applicable_reason,
        "suggestion": suggestion,
        "clarification_question": clarification_question,
        "validation_errors": validation_errors or [],
    }


__all__ = ["propose_spec_edit", "SPEC_EDIT_TOOL"]
