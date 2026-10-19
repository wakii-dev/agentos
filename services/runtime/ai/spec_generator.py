"""Spec generator (skill-fidelity spec, R-02) — Capture.

Turns a requirement ``analysis`` (from ``job_analyzer``, now carrying
``detailed_operations[]``) + a ``team_proposal`` into validated ``skill_spec``
objects that the interpreter (P1) can execute and the contract trial (P3) can
verify. This is the CAPTURE end of capture→execute→verify.

Pipeline: REDACT → LLM tool_use (or deterministic mock) → ASSEMBLE → VALIDATE
(``validate_skill_spec``, fail-closed) → enforce BR coverage. A spec that does not
validate is rejected with structured errors — never emitted half-formed.

Determinism: the mock path (``LLM_MOCK=1``) assembles specs directly from
``analysis.detailed_operations`` so tests are reproducible without a live model.
The assembler derives machine-checkable acceptance criteria from the operation
params themselves (e.g. a ``merge`` with ``dedupe_key=[k]`` yields
``nulls(k)==0`` + ``max_count(k)==1``), so the captured contract is assertable,
not decorative.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from services.runtime.specs.validator import validate_skill_spec
from .llm_service import LLMService, LLMUnavailableError

logger = logging.getLogger(__name__)

_SKILL_TYPES = {"transform", "fetch", "reconcile", "detect", "report", "approval", "notify", "orchestrate"}


# ── LLM tool schema (submit_skill_specs) ────────────────────────────────────
# Loose by design — the authoritative gate is validate_skill_spec(); the tool
# only steers the model toward the right shape + the 7-kind vocabulary.
SPEC_TOOL_SCHEMA: dict[str, Any] = {
    "name": "submit_skill_specs",
    "description": "Submit detailed, executable skill specifications for the team.",
    # NOTE: no strict:true — the loose nested `skill_specs` items are not closed objects,
    # and Anthropic strict mode requires additionalProperties:false on every object.
    # tool_choice forces the call; validate_skill_spec() is the authoritative gate.
    "input_schema": {
        "type": "object",
        "required": ["skill_specs"],
        "properties": {
            "skill_specs": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["skill_id", "name", "skill_type", "inputs", "outputs", "operations"],
                    "properties": {
                        "skill_id": {"type": "string"},
                        "name": {"type": "string"},
                        "skill_type": {"type": "string", "enum": sorted(_SKILL_TYPES)},
                        "mission": {"type": "string"},
                        "inputs": {"type": "array"},
                        "outputs": {"type": "array"},
                        "operations": {
                            "type": "array",
                            "description": "Ordered, parameterized ops. kind ∈ "
                            "{merge,transform,reconcile,detect,report,fetch,aggregate,llm_generate}. "
                            "NEVER use a vague label like 'normalize' — spell out params (rename/cast/"
                            "drop rules, merge expected_parts/dedupe_key, aggregate group_by/"
                            "aggregations, etc.). Use `llm_generate` ONLY for a genuine "
                            "natural-language task (summarise free text, extract fields from prose, "
                            "classify into a fixed label set) — NOT for tabular/numeric work. EACH op "
                            "carries `description` (1 human-readable line, in the user's language) + "
                            "`source_br` (BR ids it implements). A multi-file (file[]) input MUST start "
                            "with a `merge`.",
                        },
                        "acceptance_criteria": {"type": "array"},
                        "provenance": {"type": "object"},
                    },
                },
            }
        },
    },
}

_SYSTEM_PROMPT = (
    "You are an automation architect. Convert the business analysis into DETAILED, "
    "EXECUTABLE skill specifications. Each skill is a JSON object with typed inputs/outputs, "
    "an ORDERED list of parameterized operations, and acceptance_criteria that trace back to "
    "the business rules (BR-*).\n\n"
    "Operation vocabulary — use ONLY these kinds, always with explicit params:\n"
    "- merge: {mode:concat|join, expected_parts, on_missing_part, dedupe_key, dedupe_strategy}\n"
    "- transform: {rules:[{type:drop_rows|keep_rows|rename|cast|derive|fill|dedupe, ...}]}\n"
    "- reconcile: {left_ref, right_ref, key, compare_fields, tolerance}\n"
    "- detect: {checks:[{id, predicate, severity}]}\n"
    "- report: {format, columns, filename}\n"
    "- fetch: {source:recording|live|upload|api, ...}\n"
    "- aggregate: {group_by:[col], aggregations:[{field, func:sum|count|mean|min|max|nunique|first|last, as}]}\n"
    "- llm_generate: {prompt, system?, output_var, output_schema?, tier?} — a single LLM call. Use "
    "ONLY for a genuine natural-language task no deterministic op can do (summarise free text, "
    "extract structured fields from prose, classify a row into a fixed label set). `prompt`/`system` "
    "may reference upstream data via ${ref}. Prefer the deterministic ops for anything tabular.\n\n"
    "Rules:\n"
    "- Capture requirement detail as PARAMETERS, never as a vague label.\n"
    "- EACH operation carries `description` (1 human-readable line tracing what it does) + "
    "`source_br` (the BR ids it implements) so a reviewer can verify it against the requirement.\n"
    "- A multi-file input (type file[]) MUST begin with a `merge` (expected_parts + on_missing_part:fail).\n"
    "- Predicates/formulas are 'expr: <expression>' strings.\n"
    "- Every BR a skill implements MUST have a covering acceptance_criterion "
    "(acceptance_criteria[].source_br includes that BR id).\n"
    "- input_ref resolves to an input name, an operation id, or '<op_id>.output'.\n"
)


# ── Deterministic content hash (reproducibility) ─────────────────────────────

def compute_spec_hash(spec: dict[str, Any]) -> str:
    """Deterministic content hash of ``spec``, EXCLUDING its own ``code_hash``.

    Canonicalisation: drop ``code_hash``, dump as JSON with ``sort_keys=True`` +
    stable separators + ``ensure_ascii=False``, encode utf-8, sha256. Reused for
    both stamping (generate) and verification (recompute on the emitted spec must
    reproduce the stored value). No wall-clock, no randomness — same input ⇒ same
    hash, byte-for-byte.
    """
    payload = {k: v for k, v in spec.items() if k != "code_hash"}
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def _stamp_spec_hash(spec: dict[str, Any]) -> dict[str, Any]:
    """Set ``spec['code_hash']`` to the deterministic hash of the rest of the spec."""
    spec["code_hash"] = compute_spec_hash(spec)
    return spec


# ── Deterministic assembler (mock + post-LLM normalisation) ──────────────────

from services.runtime.specs.ids import slug_skill_id as _slug  # noqa: E402  (late import: assembler-section deps grouped near use)
from .spec_inference import (  # noqa: E402  (late import: assembler-section deps grouped near use)
    acceptance_from_operations as _acceptance_from_operations,
    infer_output_schema as _infer_output_schema,
)
from .spec_inputs import (  # noqa: E402  (late import: assembler-section deps grouped near use)
    correct_recording_fetch_spec as _correct_recording_fetch_spec,
    inputs_from_source_list as _inputs_from_source_list,
    operation_from_detailed as _operation_from_detailed,
    source_part_count as _source_part_count,
    sources_for_skill as _sources_for_skill,
    # Output-deliverable exclusion lives in spec_inputs (file-size guardrail); aliased
    # back to the historical private name so callers/tests keep importing it from here.
    strip_output_deliverable_inputs as _strip_output_deliverable_inputs,
)


#: SkillTypes that do NOT map to a data operation (no spec generated for them).
_NON_OP_SKILL_TYPES = frozenset({"human", "approval", "notify", "orchestrate", "governance_gate"})


def _assemble_spec_from_analysis(
    analysis: dict, skill: dict | None = None, *, tenant_id: str = ""
) -> dict:
    """Build ONE skill_spec from analysis.detailed_operations (deterministic)."""
    from .operation_synthesizer import synthesize_operations
    from .spec_fidelity import carry_detailed_fidelity

    detailed = analysis.get("detailed_operations") or []
    name = (skill or {}).get("name") or "Kỹ năng xử lý dữ liệu"
    skill_id = _slug((skill or {}).get("id") or name, "skill")
    # R-03: the skill's mission is its OWN role (from the proposal card), not the
    # team-wide analysis summary. Fall back to the summary only if the card has none.
    mission = ((skill or {}).get("mission") or analysis.get("summary", ""))[:300]

    skill_type_raw = (skill or {}).get("skill_type") or ""
    role = skill_type_raw.lower()

    # Scope inputs to the source(s) THIS skill actually operates on (an upload/transform
    # skill → its one source; a reconcile skill → the two it compares) instead of every
    # source in the analysis. Generated outputs are excluded. This is the fix for "every
    # skill got all N inputs and merged them into one nonsensical table".
    sources = _sources_for_skill(analysis, skill or {}, role)
    inputs = _inputs_from_source_list(sources)

    # part count for a single multi-file source (e.g. "6 file CQT") so the merge op
    # carries a real expected_parts instead of a misleading "Gộp 1 file".
    merge_parts = (
        _source_part_count(sources[0])
        if (len(inputs) == 1 and inputs[0]["type"].startswith("file") and sources)
        else None
    )

    # Route by the skill's ROLE. Every SCOPED data-processing skill_type gets a clean,
    # skill_type-appropriate chain from the synthesizer (canonical operation_kinds params,
    # scoped to THIS skill's source). The raw analysis ``detailed_operations`` is the
    # WHOLE-team pipeline carrying the analyzer's free-form ``params_sketch`` (source=
    # "Cổng BI…", merge key as a string, report format "Excel (.xlsx)", cast rules sans
    # ``to_type``, detect checks as ``expr/name``) — assigning that whole chain to a
    # single scoped skill both MIS-SCOPES it and FAILS operation_kinds schema validation,
    # which is exactly why transform/form_upload skills were rejected (no spec generated,
    # "Tạo lại đặc tả" a silent no-op). Only a genuinely unknown role with a detailed
    # chain still falls through to the (best-effort) detailed path.
    _SYNTHESIZED_ROLES = {
        "reconcile", "detect", "report", "fetch", "aggregate",
        "transform", "form_upload", "upload", "ingest", "mapping",
    }
    use_detailed = bool(detailed) and role not in _SYNTHESIZED_ROLES

    operations: list[dict] = []
    if use_detailed:
        prev_ref = inputs[0]["name"]
        for i, dop in enumerate(detailed):
            op = _operation_from_detailed(i, dop, prev_ref, inputs, merge_parts)
            operations.append(op)
            prev_ref = f"{op['id']}.output"
    else:
        # R-01/R-06: SYNTHESISE a real ordered chain that respects the skill_type
        # (reconcile → two-source reconcile; multi-file → leading merge; …), each op
        # carrying a description — NOT a lone dedupe skeleton.
        operations = synthesize_operations(
            name, mission, analysis.get("business_rules") or [],
            sources, inputs,
            [{"name": f"{skill_id}_out", "type": "table"}],
            skill_type=skill_type_raw or None, tenant_id=tenant_id, skill_id=skill_id,
            mock=True,
        )
        # PROD FIX (golden_e2e silent-green): a SYNTHESISED-role skill that ALSO has
        # detailed ops scoped to it (a transform/upload/mapping skill carrying its own
        # merge dedupe_key/expected_parts + transform drop-row/cast fidelity) must keep
        # that fidelity — the generic synth chain alone drops it and silent-greens dirty
        # input. Overlay the canonical fidelity onto the SCOPED synth chain (validated;
        # falls back to the synth chain on a non-canonical/whole-team sketch so the
        # scoped-skill specs 8d89a19 fixed never regress). See carry_detailed_fidelity.
        if detailed:
            operations = carry_detailed_fidelity(
                operations, detailed, inputs, [{"name": f"{skill_id}_out", "type": "table"}]
            )

    # BUG-v2: a browser-recording FETCH skill must NOT mint a user-upload input named
    # after the source description and use it as the recording op's input_ref — the
    # recording DOWNLOAD is the data source, not a user upload. Drop that spurious input
    # (and the op's input_ref), and surface from_Date/to_Date when the mission describes a
    # date-range report. Surgical: a NON-recording fetch / upload skill is unchanged.
    inputs, operations = _correct_recording_fetch_spec(inputs, operations, mission)

    # R-05: claim the BRs the operations actually implement (from their source_br),
    # falling back to the analysis BRs — honest coverage, not a generic BR-01.
    op_brs = [b for op in operations for b in (op.get("source_br") or [])]
    brs = [b.get("id") for b in (analysis.get("business_rules") or []) if b.get("id")]
    claimed_brs = sorted(set(op_brs)) or (brs[:1] if brs else [])

    skill_type = (skill or {}).get("skill_type")
    if skill_type not in _SKILL_TYPES:
        skill_type = operations[-1]["kind"] if operations else "transform"
        if skill_type not in _SKILL_TYPES:
            skill_type = "transform"

    # Conservatively infer the primary output schema from the operations so the
    # always-present AC-schema criterion is a real (subset) check, not advisory.
    output: dict[str, Any] = {"name": f"{skill_id}_out", "type": "table"}
    inferred_schema = _infer_output_schema(operations)
    if inferred_schema:
        output["schema"] = inferred_schema

    spec = {
        "skill_id": skill_id,
        "name": name,
        "skill_type": skill_type,
        "mission": mission,
        "inputs": inputs,
        "outputs": [output],
        "operations": operations,
        "acceptance_criteria": _acceptance_from_operations(operations, claimed_brs),
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {
            "source_br": claimed_brs,
            "generated_by": "spec_generator_mock",
            "confidence": 0.7,
            # Stamp the tenant into provenance on every emitted spec (empty string
            # if none) so a captured spec always carries its tenant of origin.
            "tenant": tenant_id or "",
        },
        "version": 1,
    }
    return _stamp_spec_hash(spec)


# ── Public API ───────────────────────────────────────────────────────────────

def generate_skill_specs(
    analysis: dict,
    team_proposal: dict | None = None,
    *,
    tenant_id: str = "",
    session_id: str = "",
    llm: LLMService | None = None,
    mock: bool | None = None,
    locale: str = "vi",
) -> dict[str, Any]:
    """Generate validated skill_specs from a requirement analysis.

    Returns: {ok, data:{skill_specs:[...]}, errors:[...], rejected:[...],
              security_events:[...]}
    """
    # Redaction policy is registered lazily by the gateway (capture_spec_policy)
    # only on the LLM path; the mock assembler runs in-process and never redacts.
    from services.api.config import llm_mock_enabled

    use_mock = llm_mock_enabled(mock)
    security_events: list[str] = []

    if use_mock:
        raw_specs = _assemble_specs_mock(analysis, team_proposal, tenant_id=tenant_id)
    else:
        if llm is None:
            llm = LLMService()
        try:
            raw_specs = _generate_specs_llm(llm, analysis, tenant_id, locale, security_events)
        except LLMUnavailableError:
            return {"ok": False, "error": "SPEC_GEN_TIMEOUT", "security_events": security_events}
        if raw_specs is None:
            # Fail-soft to the deterministic assembler so a transient model issue
            # doesn't strand the user without specs (still validated below).
            logger.warning("spec_generator LLM returned no specs; using assembler")
            raw_specs = _assemble_specs_mock(analysis, team_proposal, tenant_id=tenant_id)

    # Cross-path safety net (both mock + LLM): never let an OUTPUT deliverable be
    # declared as a run-time input (the LLM path did this for wf_e5277286c1a2).
    raw_specs = _strip_output_deliverable_inputs(raw_specs, analysis)

    valid: list[dict] = []
    rejected: list[dict] = []
    for spec in raw_specs:
        # A skill the sanitizer reduced to zero operations (it only ever consumed an
        # output deliverable) is surfaced to the caller as REJECTED — not silently
        # dropped into a hidden noop graph node (senior-review P2 observability).
        excluded = spec.pop("_excluded_reason", None)
        if excluded:
            rejected.append({"skill_id": spec.get("skill_id"), "errors": [excluded]})
            continue
        # Stamp the tenant of origin into provenance on EVERY emitted spec (mock +
        # LLM), then a real deterministic content hash. The LLM path may omit
        # provenance/echo a placeholder hash — normalising here guarantees both
        # provenance.tenant and code_hash == compute_spec_hash(spec) for what we
        # emit. Order matters: stamp tenant BEFORE the hash so the hash covers it.
        prov = spec.get("provenance")
        if not isinstance(prov, dict):
            prov = {}
            spec["provenance"] = prov
        prov["tenant"] = tenant_id or ""
        _stamp_spec_hash(spec)
        result = validate_skill_spec(spec)
        if result.ok:
            valid.append(spec)
        else:
            rejected.append({"skill_id": spec.get("skill_id"),
                             "errors": [str(e) for e in result.errors]})

    return {
        "ok": bool(valid),
        "data": {"skill_specs": valid},
        "rejected": rejected,
        "security_events": security_events,
    }


def _assemble_specs_mock(
    analysis: dict, team_proposal: dict | None, *, tenant_id: str = ""
) -> list[dict]:
    skills = (team_proposal or {}).get("skills") or []
    # A spec per data-processing skill (skip human/approval/notify/orchestrate).
    # The skill_type enum the spec uses is normalised inside _assemble_spec_from_analysis,
    # so proposal-specific skill_types like form_upload/mapping are handled.
    processing = [a for a in skills if (a.get("skill_type") or "").lower() not in _NON_OP_SKILL_TYPES]
    if processing:
        return [_assemble_spec_from_analysis(analysis, a, tenant_id=tenant_id) for a in processing]
    return [_assemble_spec_from_analysis(analysis, tenant_id=tenant_id)]


def _generate_specs_llm(
    llm: LLMService, analysis: dict, tenant_id: str, locale: str, security_events: list[str]
) -> list[dict] | None:
    from .gateway import call_tool, capture_spec_policy

    outcome = call_tool(
        llm, feature="generate_skill_specs", system_prompt=_SYSTEM_PROMPT,
        payload=analysis, tool=SPEC_TOOL_SCHEMA, policy=capture_spec_policy(),
        tenant_id=tenant_id, locale=locale,
    )
    security_events.extend(outcome.security_events)
    if not outcome.data:
        return None
    # Already unredacted by the gateway — masked sentinels («NAME_1») can't reach
    # the persisted spec / the user.
    return outcome.data.get("skill_specs") or []


__all__ = ["generate_skill_specs", "compute_spec_hash", "SPEC_TOOL_SCHEMA"]
