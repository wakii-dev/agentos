"""S4 — compile a label into a typed ``JobPlan`` (SDD ch.3.4).

The plan is the ONLY output of the gateway that can lead to an effect, and it is
built by CODE: the model contributes a label (and, where configured, raw values
for a schema field) — never the target, never the delegation level, never the
gate. ``kind`` is drawn from :data:`services.runtime.intent.labels.KINDS`, which
has no ``agentic`` member: a turn that cannot be compiled becomes a clarify
question, never a free-running loop (spec fact-fix #14).

``plan_hash`` is the identity of "this exact work". It binds a later
confirmation to what was previewed (ch.7 B-P0-4) and is the idempotency key for
the dispatched effect, so it must be computed over a CANONICAL serialisation —
sorted keys, no whitespace variance — or the same plan would hash differently on
two machines.

Parameter FILLING happens before this module (:mod:`.slots`, T-11): caller values,
then values PROVEN from the turn by code, then — only with the tenant switch on — the
schema-checked, grounded light-tier proposal (IR-7, :mod:`.slot_model`). Here every
value is filtered to schema-known keys again, and a required field still absent
becomes a ``missing`` entry: the turn elicits it instead of guessing a value. So does an
optional field the turn states an ambiguous value for (``ask``, :attr:`.slots.SlotFill.ask`,
#2076): it is asked once instead of being dropped in silence.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass, field, replace
from typing import Any, Mapping

from .labels import KINDS, ref_of, split

#: ``effects`` vocabulary. ``irreversible_external`` is called out separately
#: because the work-mode ceiling (R-34) may never auto-run it — an email or an
#: external ticket cannot be undone by a timer (SDD 3.6).
EFFECT_READ = "read"
EFFECT_WRITE = "write"
EFFECT_IRREVERSIBLE = "irreversible_external"

#: ``gate`` vocabulary (S5, first-match deny → ask → allow).
GATE_DENY = "deny"
GATE_ASK = "ask"
GATE_ALLOW = "allow"


class PlanError(ValueError):
    """A plan that cannot be compiled (unknown kind, missing target row)."""


@dataclass(frozen=True)
class TargetSchema:
    """What the target needs before it can run."""

    required: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()
    #: ``workflow`` | ``tool`` | ``skill_type`` | ``none`` — where it came from,
    #: so the audit row can say which contract was read.
    source: str = "none"
    title: str = ""
    #: Typed inputs (:class:`.slots.SlotSpec`) — what S4 slot filling reads (T-11).
    fields: tuple[Any, ...] = ()


@dataclass(frozen=True)
class JobPlan:
    """The typed plan. Frozen: a plan is evidence, and evidence is not edited."""

    plan_id: str
    turn_id: str
    kind: str
    target: str
    label_source: str
    confidence: float
    params: dict[str, Any] = field(default_factory=dict)
    missing: tuple[str, ...] = ()
    effects: str = EFFECT_READ
    delegation_level: int = 0
    gate: str = GATE_ASK
    #: Effective work mode of the turn (R-34). Not resolved in this slice — the
    #: ``work_mode_pref`` / ``work_mode_policy`` tables belong to T-34; the field
    #: exists so the contract does not change shape when it lands.
    work_mode: str | None = None
    context_refs: dict[str, Any] = field(default_factory=dict)
    plan_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id, "turn_id": self.turn_id, "kind": self.kind,
            "target": self.target, "label_source": self.label_source,
            "confidence": round(float(self.confidence), 6),
            "params": dict(self.params), "missing": list(self.missing),
            "effects": self.effects, "delegation_level": self.delegation_level,
            "gate": self.gate, "work_mode": self.work_mode,
            "context_refs": dict(self.context_refs), "plan_hash": self.plan_hash,
        }


def canonical_params(params: Mapping[str, Any] | None) -> str:
    """Canonical JSON of the parameters (sorted keys, compact separators)."""
    return json.dumps(dict(params or {}), sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=str)


def plan_hash(kind: str, target: str, params: Mapping[str, Any] | None) -> str:
    """``sha256:…`` over ``(kind, target, canonical params)`` (SDD 3.4)."""
    payload = "\n".join([kind, target, canonical_params(params)])
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _workflow_schema(conn: Any, workflow_id: str, tenant_id: str) -> TargetSchema:
    """Required inputs of a workflow, read from ``definition_json.inputs``.

    An input is REQUIRED unless it says otherwise — fail-closed: a definition
    that forgot the flag elicits one extra field rather than starting a run with
    a hole in it.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT name, definition_json FROM workflows "
            "WHERE id = %s AND tenant_id = %s", (workflow_id, tenant_id))
        row = cur.fetchone()
    if row is None:
        raise PlanError(f"workflow {workflow_id!r} not visible in this tenant")
    name, definition = row["name"], row["definition_json"] or {}
    inputs = definition.get("inputs") if isinstance(definition, dict) else None
    specs = _workflow_slot_specs(conn, inputs, workflow_id=workflow_id, tenant_id=tenant_id)
    required = [s.name for s in specs if s.required]
    optional = [s.name for s in specs if not s.required]
    return TargetSchema(tuple(required), tuple(optional), "workflow",
                        str(name or workflow_id), tuple(specs))


def _workflow_slot_specs(conn: Any, inputs: Any, *, workflow_id: str,
                         tenant_id: str) -> list[Any]:
    """Slot specs of a workflow's inputs. A ``"stored": true`` file input with a saved
    version in this tenant is OPTIONAL — the run falls back to that version
    (``template_store.choose_for_run``, spec hr-12-bhxh-decrease-resigned R-11 / R-20), the
    same rule as the run page; with none saved it stays as declared (issue #1628)."""
    from services.runtime.report_delivery import template_store

    from .slots import chat_required, spec_from_input

    specs = []
    for item in inputs or ():
        spec = spec_from_input(item)
        if spec is None:
            continue
        if not spec.required and chat_required(item):  # asked in chat, optional to run
            spec = replace(spec, required=True)
        if spec.required and template_store.is_stored_input(item) and \
                template_store.latest_in(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                         input_name=spec.name,
                                         role="stored") is not None:  # never a sample (R-3)
            spec = replace(spec, required=False)
        specs.append(spec)
    return specs


def _tool_schema(tool_name: str) -> TargetSchema:
    """Required fields of a tool, read from its registered JSON Schema."""
    from services.runtime.tools.registry import ToolRegistry

    descriptor = ToolRegistry.get_instance().lookup(tool_name)
    if descriptor is None:
        raise PlanError(f"tool {tool_name!r} is not registered")
    schema = descriptor.input_schema or {}
    # A property the tool binds to the person the run acts for (``x-agentos-bind``) is
    # filled by the platform, never asked for nor taken from the turn (mcp-enablement R-7).
    from services.runtime.ai.mcp_tool_choice import principal_bound

    bound = set(principal_bound(schema))
    properties = [k for k in (schema.get("properties") or {}) if k not in bound]
    required = [str(k) for k in (schema.get("required") or []) if k not in bound]
    optional = [k for k in properties if k not in required]
    return TargetSchema(tuple(required), tuple(optional), "tool",
                        str(descriptor.display_name or descriptor.name),
                        _fields(schema, properties, required))


def _skill_type_schema(type_id: str) -> TargetSchema:
    """Required config of a skill type, from the registry's config schema."""
    from services.runtime.skill_types import get_config_schema, get_skill_type_label

    try:
        schema = get_config_schema(type_id) or {}
    except KeyError as exc:
        raise PlanError(f"skill type {type_id!r} is not registered") from exc
    required = [str(k) for k in (schema.get("required") or [])]
    properties = [k for k in (schema.get("properties") or {}) if k not in required]
    return TargetSchema(tuple(required), tuple(properties), "skill_type",
                        get_skill_type_label(type_id),
                        _fields(schema, [*required, *properties], required))


def _fields(schema: Mapping[str, Any], names: Any, required: Any) -> tuple[Any, ...]:
    """JSON-Schema properties as typed slot specs (T-11)."""
    from .slots import spec_from_property

    props = schema.get("properties") or {}
    return tuple(spec_from_property(k, props.get(k), required=k in set(required))
                 for k in names)


def target_schema(conn: Any, label: str, *, tenant_id: str) -> TargetSchema:
    """What ``label``'s target requires. Reads the real contract, never guesses."""
    kind, _ = split(label)
    if kind == "run_workflow":
        return _workflow_schema(conn, ref_of(label), tenant_id)
    if kind == "action":
        return _tool_schema(ref_of(label))
    if kind == "run_skill":
        return _skill_type_schema(ref_of(label))
    if kind == "sheet_page_read":
        from .sheet_page_read import TARGET_SCHEMA

        return TARGET_SCHEMA
    return TargetSchema(source="none")


def compile_plan(
    *, label: str, turn_id: str, label_source: str, confidence: float,
    schema: TargetSchema, inputs: Mapping[str, Any] | None = None,
    effects: str = EFFECT_READ, delegation_level: int = 0,
    context_refs: Mapping[str, Any] | None = None, ask: Any = (),
) -> JobPlan:
    """Build the plan. ``gate`` stays ``ask`` until S5 decides it.

    Only schema-known keys survive from ``inputs``: an unknown key is dropped
    rather than forwarded, so a caller cannot smuggle a field into a workflow or
    a tool call through the chat surface.
    """
    kind, target = split(label)
    if kind not in KINDS:
        raise PlanError(f"unknown plan kind {kind!r} for label {label!r}")
    known = set(schema.required) | set(schema.optional)
    params = {k: v for k, v in dict(inputs or {}).items()
              if k in known and v is not None}
    missing = tuple(k for k in schema.required if k not in params)
    missing += tuple(k for k in ask if k in known and k not in params and k not in missing)
    return JobPlan(
        plan_id="plan_" + secrets.token_hex(6), turn_id=turn_id, kind=kind,
        target=target, label_source=label_source, confidence=float(confidence),
        params=params, missing=missing, effects=effects,
        delegation_level=int(delegation_level), gate=GATE_ASK,
        context_refs=dict(context_refs or {}),
        plan_hash=plan_hash(kind, target, params))


def with_gate(plan: JobPlan, gate: str) -> JobPlan:
    """Return ``plan`` with the S5 verdict attached (plans are immutable)."""
    if gate not in (GATE_ALLOW, GATE_ASK, GATE_DENY):
        raise PlanError(f"unknown gate {gate!r}")
    return JobPlan(**{**plan.__dict__, "gate": gate})


__all__ = [
    "EFFECT_IRREVERSIBLE", "EFFECT_READ", "EFFECT_WRITE", "GATE_ALLOW",
    "GATE_ASK", "GATE_DENY", "JobPlan", "PlanError", "TargetSchema",
    "canonical_params", "compile_plan", "plan_hash", "target_schema",
    "with_gate",
]
