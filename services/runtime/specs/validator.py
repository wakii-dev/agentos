"""Worker-spec validator (skill-fidelity spec, R-02).

Two layers, both fail-closed:

1. **Structural** — JSON-Schema (Draft 2020-12) validation of an ``skill_spec``
   dict against ``skill_spec.schema.json`` (which ``$ref``s
   ``operation_kinds.schema.json`` for the operation vocabulary).
2. **Semantic** — checks JSON Schema can't express:
   - every ``operation.input_ref`` resolves to a declared input, an operation id,
     or ``<op_id>.output``;
   - operation ids are unique;
   - every ``expr:``-prefixed string parses cleanly through the hardened
     expression engine (``check_expr`` — parse + static-safety, no names yet);
   - **BR coverage** — every business rule the spec claims to implement
     (``provenance.source_br``) is covered by at least one acceptance criterion's
     ``source_br`` (so "the skill references BR-03" can never ship without an
     assertable acceptance criterion for BR-03).

The result is a list of structured :class:`SpecError` (code + JSON path +
message) — never an exception for "the spec is invalid"; exceptions are reserved
for "the validator itself could not run".
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from .expr_engine import ExprError, check_bool_expr, check_expr

_SCHEMA_DIR = Path(__file__).parent / "schemas"
_SKILL_SCHEMA_FILE = _SCHEMA_DIR / "skill_spec.schema.json"
_OPERATION_SCHEMA_FILE = _SCHEMA_DIR / "operation_kinds.schema.json"

_EXPR_PREFIX = "expr:"

# SkillTypes accepted in addition to the live skill-type registry. ``orchestrate``
# is a legacy/governance skill_type emitted by the spec generator but not present
# in services/runtime/skill_types; it is governed elsewhere and must not be
# rejected here. R-C1 validates `skill_type` against {registry type_ids} ∪ this set
# DYNAMICALLY (not a static schema enum) so a newly-approved type passes without a
# schema bump.
_LEGACY_SKILL_TYPES: frozenset[str] = frozenset({"orchestrate"})


@dataclass(frozen=True)
class SpecError:
    """One validation finding."""

    code: str
    path: str
    message: str

    def __str__(self) -> str:  # pragma: no cover - trivial
        loc = f" at {self.path}" if self.path else ""
        return f"[{self.code}]{loc}: {self.message}"


@dataclass
class ValidationResult:
    ok: bool
    errors: list[SpecError] = field(default_factory=list)

    def __bool__(self) -> bool:  # pragma: no cover - trivial
        return self.ok


@lru_cache(maxsize=1)
def _load_schemas() -> tuple[dict[str, Any], Registry]:
    skill_schema = json.loads(_SKILL_SCHEMA_FILE.read_text(encoding="utf-8"))
    op_schema = json.loads(_OPERATION_SCHEMA_FILE.read_text(encoding="utf-8"))
    # Register both by $id so the relative `$ref:"operation_kinds.schema.json#..."`
    # in the skill schema resolves against the skill schema's base URI.
    registry: Registry = Registry().with_resources(
        [
            (skill_schema["$id"], Resource.from_contents(skill_schema)),
            (op_schema["$id"], Resource.from_contents(op_schema)),
        ]
    )
    return skill_schema, registry


def _structural_errors(spec: dict[str, Any]) -> list[SpecError]:
    skill_schema, registry = _load_schemas()
    validator = Draft202012Validator(skill_schema, registry=registry)
    out: list[SpecError] = []
    for err in sorted(validator.iter_errors(spec), key=lambda e: list(e.absolute_path)):
        path = "/".join(str(p) for p in err.absolute_path)
        out.append(SpecError(code="schema", path=path, message=err.message))
    return out


def _iter_expr_strings(spec: dict[str, Any]) -> Iterable[tuple[str, str]]:
    """Yield ``(json_path, raw_string)`` for every ``expr:``-prefixed string."""

    def is_expr(v: Any) -> bool:
        return isinstance(v, str) and v.strip().startswith(_EXPR_PREFIX)

    for i, inp in enumerate(spec.get("inputs", []) or []):
        if is_expr(inp.get("constraint")):
            yield f"inputs/{i}/constraint", inp["constraint"]

    for i, op in enumerate(spec.get("operations", []) or []):
        params = op.get("params", {}) or {}
        base = f"operations/{i}/params"
        for j, rule in enumerate(params.get("rules", []) or []):
            for key in ("predicate", "value"):
                if is_expr(rule.get(key)):
                    yield f"{base}/rules/{j}/{key}", rule[key]
        for j, chk in enumerate(params.get("checks", []) or []):
            if is_expr(chk.get("predicate")):
                yield f"{base}/checks/{j}/predicate", chk["predicate"]
        for j, derivation in enumerate(params.get("derivations", []) or []):
            raw = derivation.get("expr") if isinstance(derivation, dict) else None
            if isinstance(raw, str):
                yield f"{base}/derivations/{j}/expr", f"expr: {raw}"
        # Legacy alias accepted by derive_column._build_plan.
        for j, derivation in enumerate(params.get("rules", []) or []):
            raw = derivation.get("expr") if isinstance(derivation, dict) else None
            if isinstance(raw, str):
                yield f"{base}/rules/{j}/expr", f"expr: {raw}"

    for i, ac in enumerate(spec.get("acceptance_criteria", []) or []):
        if is_expr(ac.get("expect")):
            yield f"acceptance_criteria/{i}/expect", ac["expect"]


def _expr_errors(spec: dict[str, Any]) -> list[SpecError]:
    out: list[SpecError] = []
    for path, raw in _iter_expr_strings(spec):
        body = raw.strip()[len(_EXPR_PREFIX):].strip()
        try:
            # A value expression (derivation / rule value) may use Excel `&`
            # concat; a predicate may not (TD-0159). Routing is by value-vs-predicate.
            is_value_expr = "/derivations/" in path or path.endswith("/expr") or path.endswith("/value")
            # strict-vocabulary scope stays EXACTLY as before TD-0159 (derivations
            # and `/expr` only). Folding `/value` into it would silently tighten
            # save-time validation for rule values — a behaviour change this batch
            # must not introduce.
            strict_vocabulary = "/derivations/" in path or path.endswith("/expr")
            checker = check_expr if is_value_expr else check_bool_expr
            checker(body, strict_vocabulary=strict_vocabulary)
        except ExprError as exc:
            out.append(SpecError(code="expr", path=path, message=str(exc)))
    return out


def validate_expression_fields(spec: dict[str, Any]) -> list[SpecError]:
    """Public activate-time gate for every expression-bearing field."""
    return _expr_errors(spec) if isinstance(spec, dict) else [
        SpecError("expr", "", "skill_spec must be an object")
    ]


def _ref_errors(spec: dict[str, Any]) -> list[SpecError]:
    out: list[SpecError] = []
    input_names = {inp.get("name") for inp in spec.get("inputs", []) or []}
    op_ids: list[str] = [op.get("id") for op in spec.get("operations", []) or []]

    # duplicate operation ids
    seen: set[str] = set()
    for i, oid in enumerate(op_ids):
        if oid in seen:
            out.append(SpecError(code="dup_op", path=f"operations/{i}/id", message=f"duplicate operation id {oid!r}"))
        seen.add(oid)

    valid_refs: set[str] = set(input_names)
    for oid in op_ids:
        if oid:
            valid_refs.add(oid)
            valid_refs.add(f"{oid}.output")

    for i, op in enumerate(spec.get("operations", []) or []):
        ref = op.get("input_ref")
        if ref is not None:
            refs = ref if isinstance(ref, list) else [ref]
            for r in refs:
                if r not in valid_refs:
                    out.append(
                        SpecError(
                            code="bad_ref",
                            path=f"operations/{i}/input_ref",
                            message=f"input_ref {r!r} does not resolve to an input, operation, or <op>.output",
                        )
                    )
        # reconcile resolves its two sides from params.left_ref / params.right_ref
        # (NOT input_ref). Validate them too, so a reconcile pointing at a missing
        # input — or both sides at the SAME ref (a source compared to itself) — is
        # caught at capture time, not at interpreter runtime.
        if op.get("kind") == "reconcile":
            params = op.get("params") or {}
            for side in ("left_ref", "right_ref"):
                r = params.get(side)
                if r is not None and r not in valid_refs:
                    out.append(
                        SpecError(
                            code="bad_ref",
                            path=f"operations/{i}/params/{side}",
                            message=f"{side} {r!r} does not resolve to an input, operation, or <op>.output",
                        )
                    )
            # A reconcile whose two sides point at the SAME ref compares a source to
            # itself — every row trivially "matches" and the skill silently reports a
            # clean reconciliation (the core multi-source bug). A reconcile MUST compare
            # two distinct streams; reject the degenerate self-compare at capture time.
            left, right = params.get("left_ref"), params.get("right_ref")
            if left is not None and left == right:
                out.append(
                    SpecError(
                        code="self_reconcile",
                        path=f"operations/{i}/params/right_ref",
                        message=(
                            f"reconcile left_ref and right_ref are the same ref {left!r} — "
                            "a source compared to itself always reconciles clean; "
                            "a reconcile needs two distinct sources"
                        ),
                    )
                )
    return out


def _skill_type_errors(spec: dict[str, Any]) -> list[SpecError]:
    """R-C1: validate ``skill_type`` against the LIVE skill-type registry
    (∪ legacy skill_types), not a frozen schema enum — so a skill type approved
    through the proposal queue is immediately a valid skill_type."""
    from ..skill_types import list_skill_types

    skill_type = spec.get("skill_type")
    if not skill_type:
        return []  # structurally required; missing is caught by the schema layer
    valid = {t["type_id"] for t in list_skill_types()} | _LEGACY_SKILL_TYPES
    if skill_type not in valid:
        return [
            SpecError(
                code="bad_skill_type",
                path="skill_type",
                message=(
                    f"skill_type {skill_type!r} is not a registered skill type; "
                    f"known: {sorted(valid)}"
                ),
            )
        ]
    return []


def _persona_errors(spec: dict[str, Any]) -> list[SpecError]:
    """I-persona (spec intake-opchain-ux R-6): a persona display_name maps to exactly
    ONE identity + skill_type — names are unique in the canonical registry.

    Fail-closed: surfaces any conflict in the canonical persona maps
    (:func:`canonical_persona_conflicts`) as a spec error, so a spec can never be
    validated against a registry where one name denotes two unrelated roles. (A SAME
    persona reused across teams is fine; this only fires on a name owned by two
    DIFFERENT roles.) Cheap, registry-wide, always-on — like I-skill_type/I-tool/I-op.
    """
    from ..ai.skill_labels import canonical_persona_conflicts

    conflicts = canonical_persona_conflicts()
    if not conflicts:
        return []
    return [
        SpecError(
            code="persona_dup",
            path="name",
            message=(
                f"persona display_name {name!r} is claimed by multiple unrelated "
                f"roles {roles!r} in the canonical registry — a persona must map to "
                "exactly one identity + skill_type (R-6)"
            ),
        )
        for name, roles in sorted(conflicts.items())
    ]


def _tool_errors(spec: dict[str, Any]) -> list[SpecError]:
    """R-A2/R-A3: the resolved tool allow-list (explicit ``allowed_tools`` or the
    skill_type's inherited ``default_tools``) must reference only registered tools,
    and each tool's delegation level must not exceed the skill_type's."""
    from ..tools.binding import (check_tool_delegation, known_tool_names,
                                 resolve_allowed_tools)

    out: list[SpecError] = []
    explicit = spec.get("allowed_tools") is not None
    path = "allowed_tools" if explicit else "skill_type"
    allowed = resolve_allowed_tools(spec)
    known = known_tool_names()
    skill_type = spec.get("skill_type") or ""
    for name in allowed:
        if name not in known:
            out.append(
                SpecError(
                    code="unknown_tool",
                    path=path,
                    message=f"allowed tool {name!r} is not a registered tool; known: {sorted(known)}",
                )
            )
            continue
        msg = check_tool_delegation(skill_type, name)
        if msg:
            out.append(SpecError(code="tool_delegation", path=path, message=msg))
    return out


def _op_family_errors(spec: dict[str, Any]) -> list[SpecError]:
    """I-op (spec persona-inherits-skill_type R-6/T-5): no ORPHAN ops.

    Every op in ``operations[]`` must belong to SOME registered skill_type's op-family
    (``skill_type_for_op(kind) is not None``). Workers are multi-role by design (a
    ``fetch`` skill commonly also cleans/merges — the capture-execute-verify model), so
    I-op does NOT require an op to match THIS skill's skill_type; it requires every op to
    be a recognized op with a faithful skill_type somewhere. An op in NO family is an
    orphan — exactly the ``agentic_enrich`` debt (task #19): ``agentic_enrich`` belongs
    to no skill_type's op-family, so a skill carrying it is rejected here.
    """
    from ..skill_types import skill_type_for_op

    out: list[SpecError] = []
    for i, op in enumerate(spec.get("operations", []) or []):
        kind = op.get("kind")
        if kind and skill_type_for_op(kind) is None:
            out.append(
                SpecError(
                    code="op_family",
                    path=f"operations/{i}/kind",
                    message=(
                        f"op {kind!r} belongs to no registered skill_type's op-family "
                        f"(orphan op — no faithful skill_type; see spec R-6 / task #19)"
                    ),
                )
            )
    return out


def _br_coverage_errors(spec: dict[str, Any]) -> list[SpecError]:
    claimed = set((spec.get("provenance", {}) or {}).get("source_br", []) or [])
    if not claimed:
        return []
    covered: set[str] = set()
    for ac in spec.get("acceptance_criteria", []) or []:
        covered.update(ac.get("source_br", []) or [])
    missing = sorted(claimed - covered)
    return [
        SpecError(
            code="br_uncovered",
            path="acceptance_criteria",
            message=f"business rule {br!r} is claimed in provenance.source_br but has no acceptance criterion",
        )
        for br in missing
    ]


def _terminal_output_errors(spec: dict[str, Any]) -> list[SpecError]:
    """Extraction ends its skill; downstream report delivery is a separate skill."""
    operations = spec.get("operations", []) or []
    return [
        SpecError(
            code="terminal_op",
            path=f"operations/{i}/kind",
            message="extract must be the final operation; connect its structured output to a report skill",
        )
        for i, op in enumerate(operations[:-1])
        if op.get("kind") == "extract"
    ]


def _recording_fetch_errors(spec: dict[str, Any]) -> list[SpecError]:
    """A recording fetch names WHERE its browser runs with a known mode, and a skill
    runs at most ONE machine job.

    The op schema keeps ``access_method`` a free string (``live`` capabilities use it
    too), so an invented recording mode ("device", "laptop") would pass the schema and
    then silently fall back to a server-side replay — or, for a device op, compile to
    nothing. Fail-loud here instead: the generated draft is rejected at the same gate
    every spec edit goes through (``prepare_spec_edit``), and the model's tool loop sees
    the error. Two device ops in one skill are refused for the reason
    ``ai.device_step.compile_device_step`` gives (one skill = one machine job).
    """
    from .fetch_sources import DEVICE_ACCESS_METHOD, RECORDING_ACCESS_METHODS

    out: list[SpecError] = []
    device_ops = 0
    for i, op in enumerate(spec.get("operations", []) or []):
        if not isinstance(op, dict) or op.get("kind") != "fetch":
            continue
        params = op.get("params") or {}
        if params.get("source") != "recording":
            continue
        method = params.get("access_method")
        if method is not None and method not in RECORDING_ACCESS_METHODS:
            out.append(SpecError(
                code="recording_access_method",
                path=f"operations/{i}/params/access_method",
                message=(f"recording fetch access_method {method!r} is not one of "
                         f"{list(RECORDING_ACCESS_METHODS)}"),
            ))
        if method == DEVICE_ACCESS_METHOD:
            device_ops += 1
            if device_ops > 1:
                out.append(SpecError(
                    code="device_fetch_count",
                    path=f"operations/{i}",
                    message=("a skill runs at most one device_recording fetch — "
                             "split each machine download into its own skill"),
                ))
    return out


def validate_skill_spec(spec: dict[str, Any]) -> ValidationResult:
    """Validate a skill spec. Returns a :class:`ValidationResult` (never raises
    for an invalid spec). Structural errors short-circuit the semantic layer,
    because semantic checks assume a structurally-sound shape."""
    if not isinstance(spec, dict):
        return ValidationResult(ok=False, errors=[SpecError("type", "", "skill_spec must be an object")])

    structural = _structural_errors(spec)
    if structural:
        return ValidationResult(ok=False, errors=structural)

    semantic: list[SpecError] = []
    semantic += _skill_type_errors(spec)   # I-skill_type (R-C1): skill_type ∈ registry
    semantic += _persona_errors(spec)     # I-persona (R-6): persona names unique in registry
    semantic += _ref_errors(spec)
    semantic += _expr_errors(spec)
    semantic += _tool_errors(spec)        # I-tool (R-A2/A3): tools ⊆ default_tools + delegation
    semantic += _op_family_errors(spec)   # I-op (R-6/T-5): ops ⊆ skill_type op-family
    semantic += _terminal_output_errors(spec)
    semantic += _recording_fetch_errors(spec)  # recording mode ∈ known modes; ≤1 device op
    semantic += _br_coverage_errors(spec)
    return ValidationResult(ok=not semantic, errors=semantic)


__all__ = ["SpecError", "ValidationResult", "validate_skill_spec", "validate_expression_fields"]
