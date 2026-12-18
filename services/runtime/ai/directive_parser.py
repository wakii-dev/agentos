"""AI Directive Parser (G5) — parse natural-language directives into graph operations.

Mock mode: LLM_MOCK=1 env var bypasses real LLM with deterministic heuristic.
Two-phase: parse_directive() only previews. Approval finalizes via DirectiveHistory.
"""
from __future__ import annotations

import logging
import re
import uuid
from typing import Any

from services.runtime.ai.directive_engine import compute_preview
from services.runtime.ai.injection_defense import defended_prompt
from services.runtime.ai.llm_service import LLMService
from services.runtime.ai.redactor import (
    PolicyRegistry,
    RedactionPolicy,
    Redactor,
)

logger = logging.getLogger("agentos.ai.directive_parser")

# ── Identity redaction policy (G2) ──────────────────────────────────────────
# Mask identity (tên KH/MST/CCCD/số HĐ) before the directive text + graph ever
# reach the LLM. Amounts are NOT identity once de-identified, so we preserve
# them. Restored via Redactor.unredact_obj on the model's echoed output.
_DIRECTIVE_POLICY = RedactionPolicy(
    domain="directive",
    feature="parse_directive",
    mask_identity=True,
    preserve_deidentified_amounts=True,
)


def _directive_policy() -> RedactionPolicy:
    """Return the directive redaction policy, registering it if missing."""
    reg = PolicyRegistry.get_instance()
    try:
        return reg.get("directive", "parse_directive")
    except Exception:  # noqa: BLE001 — register-if-missing, fail-open on lookup only
        reg.register(_DIRECTIVE_POLICY)
        return _DIRECTIVE_POLICY

# ── Cron validation ─────────────────────────────────────────────────────────

_CRON_RE = re.compile(r"^[0-9*/,\-]+\s+[0-9*/,\-]+\s+[0-9*/,\-]+\s+[0-9*/,\-]+\s+[0-9*/,\-]+$")

# ── Tool schema (per PRD §3) ───────────────────────────────────────────────

_SUBMIT_CHANGES_TOOL = {
    "name": "submit_changes",
    "description": "Submit structured operations to modify the workflow graph.",
    "input_schema": {
        "type": "object",
        "required": ["operations", "interpretation"],
        "properties": {
            "operations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["type"],
                    "properties": {
                        "type": {"type": "string", "enum": ["reorder", "add_skill", "remove_skill", "update_config", "add_branch", "update_schedule"]},
                        "skill_id": {"type": "string"},
                        "new_position_after": {"type": "string"},
                        "skill": {
                            "type": "object",
                            "required": ["name", "skill_type"],
                            "properties": {
                                "name": {"type": "string", "description": "Vietnamese name for the skill (e.g. An Kiểm)"},
                                "skill_type": {"type": "string"},
                                "mission": {"type": "string"},
                                "config": {"type": "object"},
                            },
                        },
                        "insert_after": {"type": "string"},
                        "reconnect": {"type": "boolean"},
                        "path": {"type": "string"},
                        "value": {},
                        "from_skill_id": {"type": "string"},
                        "condition": {"type": "string"},
                        "true_target": {"type": "string"},
                        "false_target": {"type": "string"},
                        "cron": {"type": "string"},
                    },
                },
            },
            "interpretation": {"type": "string"},
            "clarification_needed": {"type": ["string", "null"]},
        },
    },
}

# ── Mock-mode parsing + shared helpers live in directive_parser_mock ───────
from services.runtime.ai.directive_parser_mock import (  # noqa: E402
    _finalize_spec_result,
    _generate_suggestions,
    _mock_parse,
    _mock_parse_spec,
)


# ── LLM path ───────────────────────────────────────────────────────────────


def _build_system_prompt(scope: str, locale: str) -> str:
    """System prompt; spec scope explains the skill_spec path grammar."""
    from ..skill_types import list_skill_types
    available_types = ", ".join(t["type_id"] for t in list_skill_types())

    if scope == "spec":
        spec_rules = (
            "You are a skill-spec editor. Given the current skill_spec (JSON) and a user directive, "
            "emit update_config operations that set a value at a JSON path inside the spec, using the "
            "submit_changes tool.\n\n"
            "Each operation: {type:'update_config', path:'<spec path>', value:<new value>}.\n"
            "Path grammar — address list items by numeric index OR by id:\n"
            "  operations[op_merge].params.dedupe_key   (operation by id)\n"
            "  operations[1].params.rules[0].predicate  (by index)\n"
            "  acceptance_criteria[AC-3].expect         (criterion by id)\n"
            "  inputs[0].constraint                     (input by index)\n\n"
            "Rules:\n"
            "- Only target paths that already exist in the given spec. Do not invent ids.\n"
            "- Keep changes minimal — smallest diff that satisfies the directive.\n"
            "- If the directive is ambiguous, set clarification_needed to a question.\n"
            "- interpretation field: describe EXACTLY what will change in user's language.\n"
        )
        base = spec_rules
    else:
        base = (
            "You are a workflow editor. Given the current workflow graph (JSON) and a user directive "
            "in natural language, output the changes needed as structured operations using the submit_changes tool.\n\n"
            "Operation types: reorder, add_skill, remove_skill, update_config, add_branch, update_schedule.\n\n"
            f"Available skill types on this platform: {available_types}\n\n"
            "Rules:\n"
            "- Output ONLY valid operations. Do not invent skill IDs not in the graph (except for add_skill).\n"
            "- For add_skill: the 'skill_type' MUST be one of the available skill types listed above.\n"
            "- If the directive asks for something OUTSIDE platform capabilities (e.g. custom UI, external integrations "
            "not covered by existing types, code changes), set clarification_needed to explain what the platform CAN do "
            "and suggest the closest achievable alternative.\n"
            "- If directive is ambiguous, set clarification_needed to a question.\n"
            "- Keep changes minimal — smallest diff that satisfies the directive.\n"
            "- interpretation field: describe EXACTLY what will change (which skills, what config) in user's language.\n"
        )

    return base + (
        "\n\nIMPORTANT: The user's language is Vietnamese. The 'interpretation' and "
        "'clarification_needed' fields MUST be written in Vietnamese (tiếng Việt)."
        if locale.startswith("vi") else
        "\n\nThe 'interpretation' and 'clarification_needed' fields must be written in the user's language."
    )


def _llm_parse(
    directive: str,
    current_graph: dict,
    scope: str,
    skill_id: str | None,
    llm: LLMService,
    tenant_id: str,
    session_id: str,
    locale: str = "vi",
    current_spec: dict | None = None,
) -> dict:
    """Use LLM to parse directive into operations.

    Identity in the directive text + the graph/spec context is redacted BEFORE
    the LLM call (G2). The model's echoed interpretation/clarification is restored
    via the same token map so masked sentinels never reach the user.
    """
    import json

    system = _build_system_prompt(scope, locale)

    is_spec = scope == "spec" and current_spec is not None
    context_obj = current_spec if is_spec else current_graph
    context_label = "Current skill_spec" if is_spec else "Current graph"

    # ── G2 redaction: mask identity before anything leaves the process ──
    # Redact the directive text AND the graph/spec context through a SINGLE
    # token map. If they were redacted separately, each map would restart token
    # numbering (both would mint «NAME_1», «TAXID_1», …) into DISJOINT meanings —
    # so a token the model echoes back could be restored to the wrong identity
    # (e.g. the skill name "An Khoa" becoming the directive's "Nguyễn Văn Bình").
    # Combining into one payload guarantees a globally-unique token namespace and
    # an unambiguous restore.
    redactor = Redactor()
    policy = _directive_policy()
    redacted_combined, token_map = redactor.redact(
        {"directive": directive, "context": context_obj}, policy, tenant_id=tenant_id
    )
    redacted_directive = redacted_combined["directive"]
    redacted_context = redacted_combined["context"]

    user = (
        f"{context_label}:\n{json.dumps(redacted_context, ensure_ascii=False)}\n\n"
        f"Directive: {redacted_directive}"
    )
    if scope in ("skill", "spec") and skill_id:
        user += f"\nScope: {scope} {skill_id}"

    final_system, wrapped_user, sec_events = defended_prompt(system, user, surface="builder")

    resp = llm.complete_with_tool(
        feature="parse_directive",
        system_prompt=final_system,
        user_prompt=wrapped_user,
        tools=[_SUBMIT_CHANGES_TOOL],
        tool_choice={"type": "tool", "name": "submit_changes"},
        metadata={"tenant_id": tenant_id, "session_id": session_id, "dataset_kind": "synthetic"},
    )

    if not resp.tool_input:
        return {"ok": False, "error": "INVALID_DIRECTIVE", "security_events": sec_events}

    # Restore any identity tokens the model echoed back through the single shared
    # token map (covers both directive-text and context tokens). Operation
    # values/ids may reference either, and they get applied to the REAL spec, so
    # masked sentinels (e.g. «NAME_1») must never survive into a persisted spec.
    def _restore(obj: Any) -> Any:
        return redactor.unredact_obj(obj, token_map)

    raw_operations = _restore(resp.tool_input.get("operations", []) or [])
    # Trust boundary: the operations array is untrusted model output. Keep only
    # well-formed dict operations that carry a "type" so no downstream consumer
    # (compute_preview, cron check, suggestions, spec edit) can crash on a bare
    # string/number entry or a typeless op (which no applier could match anyway).
    operations = (
        [op for op in raw_operations if isinstance(op, dict) and op.get("type")]
        if isinstance(raw_operations, list) else []
    )
    interpretation = _restore(resp.tool_input.get("interpretation", "") or "")
    clarification = resp.tool_input.get("clarification_needed")
    if clarification:
        clarification = _restore(clarification)

    if clarification:
        return {
            "ok": True,
            "data": {
                "directive_id": str(uuid.uuid4()),
                "interpretation": interpretation,
                "operations": [],
                "changes": [],
                "preview_graph": current_graph,
                "validation_errors": [],
                "clarification_needed": clarification,
                "suggestions": _generate_suggestions([], current_graph),
            },
            "security_events": sec_events,
        }

    if is_spec:
        return _finalize_spec_result(operations, interpretation, current_spec, sec_events)

    preview = compute_preview(current_graph, operations)
    validation_errors = list(preview["validation_errors"])
    for op in operations:
        # Use .get(): a malformed model operation may omit "type"; never let an
        # untrusted tool payload crash the parser with KeyError (→ unhandled 500).
        if isinstance(op, dict) and op.get("type") == "update_schedule":
            if not _CRON_RE.match(op.get("cron", "")):
                validation_errors.append(f"Invalid cron expression: {op.get('cron')}")

    return {
        "ok": True,
        "data": {
            "directive_id": str(uuid.uuid4()),
            "interpretation": interpretation,
            "operations": operations,
            "changes": preview["changes"],
            "preview_graph": preview["preview_graph"],
            "validation_errors": validation_errors,
            "clarification_needed": None,
            "suggestions": _generate_suggestions(operations, current_graph),
        },
        "security_events": sec_events,
    }


# ── Public API ──────────────────────────────────────────────────────────────


def parse_directive(
    directive: str,
    current_graph: dict,
    *,
    scope: str = "team",
    skill_id: str | None = None,
    tenant_id: str = "",
    session_id: str = "",
    locale: str = "vi",
    llm: LLMService | None = None,
    mock: bool | None = None,
    current_spec: dict | None = None,
) -> dict:
    """Parse a natural-language directive into structured operations.

    Two modes:
    * **graph** (scope team/skill) — edits the workflow graph; ``data`` carries
      ``preview_graph``.
    * **spec** (scope "spec", ``current_spec`` supplied) — edits a generated
      ``skill_spec`` via path-set update_config ops; ``data`` carries
      ``preview_spec`` and is fail-closed: an edit that breaks the spec keeps the
      original and reports ``validation_errors`` (caller must reject).

    Returns:
    {
      ok: bool,
      data: {
        directive_id, interpretation, operations, changes,
        preview_graph | preview_spec, validation_errors,
        clarification_needed, suggestions,
      },
      security_events: list[str],
      error?: str,
    }
    """
    from services.api.config import llm_mock_enabled
    use_mock = llm_mock_enabled(mock)

    if not directive or not directive.strip():
        return {"ok": False, "error": "INVALID_DIRECTIVE", "security_events": []}

    if scope == "skill" and not skill_id:
        return {"ok": False, "error": "INVALID_DIRECTIVE", "security_events": []}

    if scope == "spec":
        if not current_spec:
            return {"ok": False, "error": "INVALID_DIRECTIVE", "security_events": []}
        if use_mock:
            return _mock_parse_spec(directive, current_spec)
        if llm is None:
            llm = LLMService()
        return _llm_parse(
            directive, current_graph, scope, skill_id, llm,
            tenant_id, session_id, locale, current_spec=current_spec,
        )

    if use_mock:
        return _mock_parse(directive, current_graph, scope, skill_id)

    if llm is None:
        llm = LLMService()

    return _llm_parse(directive, current_graph, scope, skill_id, llm, tenant_id, session_id, locale)
