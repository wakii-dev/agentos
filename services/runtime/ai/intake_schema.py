"""IntakeSchema — the canonical *structured intake* the constrained extractor fills.

Spec: ``docs/specs/teams-new-intake-mapping-layer.html`` (R-01 constrained
extraction at AUTHORING, R-02 explicit mapping + assessment).

CORE INVARIANT (R-01): at AUTHORING time the LLM may ONLY extract-into-this-fixed
-schema + propose mappings (:data:`MAPPED_PROPOSAL_SCHEMA`). It may NOT compose a
workflow graph (skills / edges / ops). The deterministic builder + the
user-confirmed mappings produce the flow. This module is the schema contract that
makes that constraint enforceable: the extractor's LLM output is a tool_use call
whose ``input_schema`` is :data:`INTAKE_TOOL_SCHEMA`, and :func:`validate_intake`
is the fail-loud gate (R-01 "validated against the schema (fail-loud on miss)").

Convention (matches ``job_analyzer.py``): this repo uses **jsonschema dict +
a ``validate_*(d) -> errors`` function**, NOT pydantic — so the extractor can
hand the same dict straight to ``LLMService.complete_with_tool(tools=[...])`` as a
tool ``input_schema`` and reuse ``injection_defense.validate_output`` for the
Layer-4 check.

This module is **deterministic and does NO I/O** — pure schema + helpers, safe to
import from the extractor lane, the mapper lane, tests, and CI alike.

Two schemas live here so the extractor and the mapper SHARE them:

* :data:`INTAKE_SCHEMA` / :data:`INTAKE_TOOL_SCHEMA` — what the extractor fills.
* :data:`MAPPED_PROPOSAL_SCHEMA` — element→primitive proposals the mapper emits
  (NOT a composed graph). ``unmapped[]`` are the map-or-refuse seeds (Phase 6
  turns these into ``propose_type`` + a dev notification, per R-07).

Primitive catalogs (:data:`KNOWN_OP_KINDS`, :data:`KNOWN_SKILL_TYPES`,
:data:`TRANSFORM_OP_TO_PRIMITIVE`) are derived from the live registries at import
time, so the mapper marks a transform the engine cannot run as ``unknown`` /
``needs_capability`` instead of silently emitting an op that will fail at run time.
(``derive`` and ``pivot`` are now BUILT — they map to the ``derive_column`` /
``pivot`` ops — so the mapper builds them; an unbuilt verb would still refuse.)

The static schema dicts + example fixtures live in the private companion
``intake_schema_defs.py`` (kept under the 500-LOC guardrail); import them from
HERE — this module is the public API.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

import jsonschema
from services.runtime.specs.expr_engine import SAFE_FUNCTION_DOCS
from services.runtime.specs.expr_engine import ExprError, check_expr

from .intake_schema_defs import (
    INTAKE_EXAMPLE as _INTAKE_EXAMPLE,
    MAPPED_PROPOSAL_EXAMPLE as _MAPPED_PROPOSAL_EXAMPLE,
    build_intake_schema,
    build_intake_tool_schema,
    build_mapped_proposal_schema,
)

# ── Primitive vocabularies (single source of truth, derived from live registries) ──
#
# The mapper maps every extracted element onto ONE of these primitive kinds. We
# read the catalogs from the actual registries (not a hand-copied list) so the
# map-or-refuse gate (R-07) is honest: if the op registry does not register a
# kind, the mapper CANNOT pretend it is buildable.


def _load_known_op_kinds() -> tuple[str, ...]:
    """The op kinds the interpreter can actually execute (registry SoT).

    Falls back to the spec's documented baseline if the registry import fails
    (e.g. a minimal test sandbox without pandas) — this keeps the schema module
    importable and deterministic, while a live process always sees the true set.
    """
    try:  # pragma: no cover - import-environment dependent
        import services.runtime.operations as _ops

        kinds = tuple(_ops.known_kinds())
        if kinds:
            return kinds
    except Exception:  # noqa: BLE001 - keep schema import side-effect-free + total
        pass
    # Documented baseline (services/runtime/operations/*): the kinds that exist
    # today, used only if the live registry import fails. Kept in lock-step with the
    # actual registry (``derive_column`` + ``pivot`` are now built — the đối-soát
    # domain's DERIVE-before-filter + cross-tab capabilities).
    return (
        "aggregate", "derive_column", "detect", "fetch", "llm_generate", "merge",
        "pivot", "reconcile", "report", "transform",
    )


def _load_known_skill_types() -> tuple[str, ...]:
    """The skill-type ids registered in the catalog (registry SoT)."""
    try:  # pragma: no cover - import-environment dependent
        import services.runtime.skill_types as _at

        ids = tuple(sorted(t["type_id"] for t in _at.list_skill_types()))
        if ids:
            return ids
    except Exception:  # noqa: BLE001
        pass
    return (
        "action", "approval", "detect", "evaluator", "fetch", "form_upload",
        "mapping", "narrative", "notify", "reconcile", "report", "sentinel", "transform",
    )


#: Op kinds the interpreter can run (registry SoT). Includes ``derive_column`` +
#: ``pivot`` (the đối-soát DERIVE-before-filter + cross-tab capabilities).
KNOWN_OP_KINDS: tuple[str, ...] = _load_known_op_kinds()

#: Skill-type ids the catalog registers (registry SoT).
KNOWN_SKILL_TYPES: tuple[str, ...] = _load_known_skill_types()

#: Source kinds an IntakeSchema source may declare (R-02 source primitives).
SOURCE_KINDS: tuple[str, ...] = ("portal", "file", "folder", "email", "api")

#: Auth modes a source may require.
SOURCE_AUTH: tuple[str, ...] = ("none", "login", "otp")

#: A source's role in the flow — input is CONSUMED, output is PRODUCED.
#: Mirrors ``job_analyzer`` data_source.role so the produced deliverable is never
#: re-requested as a run-time input.
SOURCE_ROLES: tuple[str, ...] = ("input", "output")

#: login kinds for a teach-once session (R-02 ``needs_session?`` / OTP via vault).
SESSION_LOGIN_KINDS: tuple[str, ...] = ("none", "login", "otp")

#: The transform vocabulary the EXTRACTOR may use (spec R-01 IntakeSchema). This
#: is the *intake* vocabulary — human-meaningful verbs — NOT the run-time op kind.
#: The mapper translates each to a primitive via :data:`TRANSFORM_OP_TO_PRIMITIVE`.
#: ``enrich`` was REMOVED (spec persona-inherits-skill_type T-7 / task #19): its op
#: ``agentic_enrich`` had no faithful skill_type (raw httpx + embedded LLM, claiming
#: ``fetch``). Until the architecture-correct decomposition (``fetch`` recording-replay
#: + ``llm_generate``) lands at the creds-blocked real-portal cutover, the verb is not
#: offered — so the LLM extractor cannot emit it and I-op rejects any stray instance.
TRANSFORM_OPS: tuple[str, ...] = (
    "join", "group", "filter", "derive", "pivot", "unpivot", "reconcile", "merge", "normalize", "extract",
)

#: Schedule modes.
SCHEDULE_MODES: tuple[str, ...] = ("manual", "cron")

#: Primitive kinds a mapped element resolves to (R-02).
PRIMITIVE_KINDS: tuple[str, ...] = ("source", "transform", "skill_type", "tool")

#: Reserved COMPOSER vocabulary — keys that betray graph/skill composition.
#: R-01 mechanical gate: the intake is EXTRACT-only; an intake (LLM output or any
#: caller) carrying one of these keys — top-level or inside a section item — is
#: rejected fail-loud by :func:`validate_intake`, never passed downstream. The
#: schema stays ``additionalProperties: True`` for additive evolution; these
#: specific names are forbidden because they ARE the composition vocabulary.
FORBIDDEN_COMPOSER_KEYS: frozenset[str] = frozenset({
    "skills", "edges", "nodes", "graph", "workflow", "steps", "dag",
    "team", "plan", "operations", "pipeline", "spec",
})


def _transform_op_to_primitive() -> dict[str, str | None]:
    """Map each intake transform verb → the run-time op kind that implements it.

    ``None`` value ⇒ the engine has NO buildable primitive for that verb
    (map-or-refuse: the mapper marks it ``unknown`` + seeds ``needs_capability``,
    per R-07 — it must NOT silently emit an op). The values are validated against
    :data:`KNOWN_OP_KINDS` so a verb can never claim an unbuilt op.

      join      → merge         (mode=join; the pandas VLOOKUP)
      merge     → merge         (concat / union of like-shaped parts)
      group     → aggregate     (group-by + sum/mean/count)
      filter    → transform     (drop_rows / keep_rows predicate rule)
      derive    → derive_column (add computed columns from safe exprs — the
                                 đối-soát DERIVE-before-filter, e.g. CL = Tien_x - Tien_y)
      reconcile → reconcile     (keyed-tolerant 3-bucket diff)
      pivot     → pivot         (pandas pivot_table → flattened cross-tab)
      unpivot   → unpivot       (pandas melt → wide-to-long, the inverse of pivot)

    ``derive`` / ``pivot`` / ``unpivot`` are all built now (the ``derive_column`` /
    ``pivot`` / ``unpivot`` run-time ops). The honesty gate below still maps to
    ``None`` (refuse) any verb whose target op the registry does NOT actually have,
    so this stays self-correcting if an op is ever removed.
    """
    proposed: dict[str, str | None] = {
        "join": "merge",
        "merge": "merge",
        "group": "aggregate",
        "filter": "transform",
        "normalize": "transform",  # no-expression column cleanup (date→dd/MM/yyyy, strip ')
        "derive": "derive_column",  # add computed columns (đối-soát DERIVE step)
        "reconcile": "reconcile",
        "pivot": "pivot",  # pandas pivot_table → flattened cross-tab
        "unpivot": "unpivot",  # pandas melt → wide-to-long (schedule/weekly forms)
        "extract": "extract",
        # "enrich" → "agentic_enrich" REMOVED (T-7 / #19): the op had no faithful
        # skill_type; decompose to fetch + llm_generate at the real-portal cutover.
    }
    # Honesty gate: a verb may only claim an op the registry actually has.
    return {
        verb: (op if (op is not None and op in KNOWN_OP_KINDS) else None)
        for verb, op in proposed.items()
    }


#: intake transform verb → run-time op kind (or ``None`` when unbuilt). The mapper
#: lane consults this to decide ``unknown`` / ``needs_capability``.
TRANSFORM_OP_TO_PRIMITIVE: dict[str, str | None] = _transform_op_to_primitive()


def is_buildable_transform(op: str) -> bool:
    """True iff intake transform verb ``op`` maps to a real, registered op kind.

    Used by the mapper lane to honour map-or-refuse (R-07): an unbuildable verb
    (e.g. ``pivot``) must be surfaced as ``unknown`` + ``needs_capability``, never
    emitted as a runnable op.
    """
    return TRANSFORM_OP_TO_PRIMITIVE.get(op) is not None


#: Run-time op kinds that FAN IN ≥2 input tables. ``merge`` reads an unbounded
#: ``input_ref`` list (join/concat); ``reconcile`` reads ``left_ref`` + ``right_ref``.
#: Every OTHER buildable primitive reads ONE table — so a chain of only those over ≥2
#: sources would silently drop all but one (the R-07 honesty breach the builder refuses).
#: SoT for the readiness check below + the builder's ``_FIRST_TRANSFORM_SOURCE_CAPACITY``.
FAN_IN_PRIMITIVES: frozenset[str] = frozenset({"merge", "reconcile"})

#: Source kinds that PRODUCE an input table (a fan-in candidate). ``email`` is omitted
#: (no connector); ``output``-role sources are deliverables, not inputs.
_PRODUCER_SOURCE_KINDS: frozenset[str] = frozenset({"portal", "file", "folder", "api"})


def multi_source_join_issue(
    intake: dict[str, Any], mapped: dict[str, Any]
) -> str | None:
    """SINGLE source of truth for "≥2 input sources but no step that gộp/joins them".

    The one refusal map-readiness and the deterministic builder MUST agree on (else the
    user is told "sẵn sàng" at the map stage then silently blocked at build). Counts
    CONFIRMED producer sources (``role != output``, ``kind`` in
    :data:`_PRODUCER_SOURCE_KINDS`, ``unknown == False``) and whether ANY confirmed
    buildable transform maps to a :data:`FAN_IN_PRIMITIVES` op. >1 producer + NO fan-in ⇒
    a clear, actionable VI issue; otherwise ``None``. Pure/deterministic; shared by
    ``map_intake`` (readiness) + ``build_from_mapped`` (refusal). ``mapped`` may be a full
    MappedProposal or ``{}`` (then everything is treated confirmed; the build narrows it).
    """
    if not isinstance(intake, dict):
        return None
    sources = intake.get("sources") if isinstance(intake.get("sources"), list) else []
    transforms = intake.get("transforms") if isinstance(intake.get("transforms"), list) else []

    # Refs the user CONFIRMED (empty/absent mapped ⇒ treat all confirmed; an ``unknown``
    # entry is a map-or-refuse seed → NOT confirmed).
    confirmed: set[str] | None = None
    mapped_list = mapped.get("mapped") if isinstance(mapped, dict) else None
    if isinstance(mapped_list, list):
        confirmed = {
            str(m["element_ref"]) for m in mapped_list
            if isinstance(m, dict) and m.get("element_ref") and not m.get("unknown")
        }

    def _is_confirmed(ref: str) -> bool:
        return confirmed is None or ref in confirmed

    producers = sum(
        1 for i, src in enumerate(sources)
        if isinstance(src, dict) and src.get("role") != "output"
        and src.get("kind") in _PRODUCER_SOURCE_KINDS and _is_confirmed(f"sources[{i}]")
    )
    if producers <= 1:
        return None

    has_fan_in = any(
        isinstance(tr, dict) and _is_confirmed(f"transforms[{i}]")
        and TRANSFORM_OP_TO_PRIMITIVE.get(str(tr.get("op") or "")) in FAN_IN_PRIMITIVES
        for i, tr in enumerate(transforms)
    )
    if has_fan_in:
        return None

    return (
        f"Có {producers} nguồn dữ liệu nhưng chưa có bước gộp/nối (join/merge) nào — "
        f"báo cáo chỉ dùng được một nguồn. Cần thêm 1 bước Gộp/Nối nguồn để hợp nhất "
        f"{producers} nguồn trước khi xuất kết quả."
    )


def ensure_fan_in(intake: dict[str, Any]) -> bool:
    """Generic fan-in repair (teams-unified-flow B2). If ``intake`` has ≥2 producer
    sources but NO join/merge step (i.e. :func:`multi_source_join_issue` would fire),
    PREPEND a *proposed* ``join`` transform that fans in the sources, so:

      * the report no longer silently uses ONE source (the root "còn thiếu để chạy"),
      * map-readiness's multi-source check passes (a fan-in op now exists), and
      * the op-chain editor SHOWS the step (transparency — R-05); the user, or the
        value-based :func:`_intake_join_inference.infer_join_candidates`, then confirms the
        key (left empty here because the join key is NON-OBVIOUS and must be value-inferred
        / user-confirmed, never guessed from prose).

    Mutates ``intake['transforms']`` in place; returns ``True`` iff a step was injected.
    USE-CASE AGNOSTIC — driven only by the generic producer / fan-in counts that
    :func:`multi_source_join_issue` already owns, never a specific source or use case.
    Idempotent: once a fan-in exists, a second call is a no-op.
    """
    if not isinstance(intake, dict):
        return False
    if multi_source_join_issue(intake, {}) is None:
        return False  # single producer, or a join/merge/reconcile already present
    transforms = intake.get("transforms")
    if not isinstance(transforms, list):
        transforms = []
        intake["transforms"] = transforms
    transforms.insert(0, {
        "op": "join",
        # Empty key → param-readiness flags MISSING_OP_PARAM until confirmed; the sample
        # value-based inference (infer_join_candidates) pre-fills it when samples are uploaded.
        "params": {"join_key": []},
        "auto_proposed": True,
        "description": (
            "Gộp/Nối các nguồn dữ liệu (đề xuất tự động — hãy chọn cột khóa để nối các "
            "nguồn trước khi xuất kết quả)."
        ),
    })
    return True


# ── Schemas (built from the catalogs above; static bodies in intake_schema_defs) ──

#: JSON Schema (Draft-07 compatible) for the canonical structured intake (R-01).
_EXPRESSION_GROUNDING = ", ".join(
    entry.signature for _, entry in sorted(SAFE_FUNCTION_DOCS.items())
)
INTAKE_SCHEMA: dict[str, Any] = build_intake_schema(
    source_kinds=SOURCE_KINDS,
    source_auth=SOURCE_AUTH,
    source_roles=SOURCE_ROLES,
    session_login_kinds=SESSION_LOGIN_KINDS,
    transform_ops=TRANSFORM_OPS,
    schedule_modes=SCHEDULE_MODES,
    expression_vocabulary=_EXPRESSION_GROUNDING,
)

#: Anthropic tool_use schema wrapping :data:`INTAKE_SCHEMA`, so the extractor lane
#: can call ``LLMService.complete_with_tool(tools=[INTAKE_TOOL_SCHEMA],
#: tool_choice={"type":"tool","name":"submit_intake"})`` — the same pattern
#: ``job_analyzer`` uses, but CONSTRAINED to the intake shape (R-01).
INTAKE_TOOL_SCHEMA: dict[str, Any] = build_intake_tool_schema(INTAKE_SCHEMA)

#: JSON Schema for the mapper's output. NOTE: element→primitive proposals,
#: NOT a composed graph (R-01 invariant). ``unmapped[]`` are map-or-refuse seeds.
MAPPED_PROPOSAL_SCHEMA: dict[str, Any] = build_mapped_proposal_schema(PRIMITIVE_KINDS)


# ── Validators (fail-loud, deterministic, no I/O) ───────────────────────────────


def _schema_errors(payload: Any, schema: dict[str, Any]) -> list[str]:
    """Collect ALL jsonschema violations as stable, sorted strings.

    Unlike a single ``jsonschema.validate`` (which raises on the FIRST error),
    this reports every error so the readiness checklist (R-04) can name *all* the
    missing pieces at once. Output is deterministic (sorted by json-path).
    """
    validator = jsonschema.Draft7Validator(schema)
    errors: list[str] = []
    for err in validator.iter_errors(payload):
        # jsonschema's absolute_path is a deque of keys/indices → "sources[0].kind".
        path = ""
        for part in err.absolute_path:
            if isinstance(part, int):
                path += f"[{part}]"
            else:
                path += f".{part}" if path else str(part)
        loc = path or "<root>"
        errors.append(f"{loc}: {err.message}")
    # Stable order regardless of validator iteration order.
    return sorted(set(errors))


def _composer_key_errors(d: dict[str, Any]) -> list[str]:
    """R-01 mechanical gate: name every forbidden composer key in the intake.

    The schema deliberately allows additive fields (``additionalProperties``
    True), so without THIS check an LLM that wandered into composition (an
    ``skills``/``edges``/``graph`` key) would still validate — the exact
    invariant breach this layer exists to prevent. Checks the top level and
    each item of the four section arrays.
    """
    errors: list[str] = []
    for key in sorted(set(d) & FORBIDDEN_COMPOSER_KEYS):
        errors.append(
            f"{key}: forbidden composer key — the intake is extract-only, "
            "never a graph/skills (R-01)"
        )
    for section in ("sources", "sessions", "transforms", "retentions", "output"):
        items = d.get(section)
        if not isinstance(items, list):
            continue
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            for key in sorted(set(item) & FORBIDDEN_COMPOSER_KEYS):
                errors.append(
                    f"{section}[{i}].{key}: forbidden composer key — "
                    "extract-only, never a graph/skills (R-01)"
                )
    return errors


def validate_intake(d: Any) -> list[str]:
    """Validate an IntakeSchema dict. Return a list of error strings (empty = valid).

    Fail-loud (R-01): returns EVERY violation, not just the first, so the caller
    can fail the front-door gate with a complete, named list. Beyond pure schema
    checks it adds cross-field invariants the schema alone cannot express:

      * ``schedule.mode == "cron"`` ⇒ ``schedule.cron`` MUST be a non-empty string.
      * a non-empty ``schedule.cron`` with ``mode != "cron"`` is contradictory.
      * NO :data:`FORBIDDEN_COMPOSER_KEYS` anywhere (R-01: extract-only — an
        intake that smuggles ``skills``/``edges``/``graph``/… is rejected even
        though the schema is otherwise additive-permissive).

    Deterministic, no I/O. An empty return means the intake is structurally
    valid (NOT that every mapping is buildable — that is the mapper's job).
    """
    if not isinstance(d, dict):
        return ["<root>: intake must be an object"]

    errors = _schema_errors(d, INTAKE_SCHEMA)
    errors.extend(_composer_key_errors(d))

    # Expression strings remain syntactically open inside JSON Schema, so close
    # that final hole here at the extraction boundary.  The live extractor feeds
    # these diagnostics into its one bounded repair retry; callers that do not use
    # an LLM still get the same fail-loud authority.
    transforms = d.get("transforms")
    if isinstance(transforms, list):
        for index, transform in enumerate(transforms):
            if not isinstance(transform, dict) or transform.get("op") != "derive":
                continue
            params = transform.get("params")
            if not isinstance(params, dict):
                continue
            expressions: list[tuple[str, object]] = [("expr", params.get("expr"))]
            for key in ("derivations", "rules"):
                items = params.get(key)
                if isinstance(items, list):
                    expressions.extend(
                        (f"{key}[{item_index}].expr", item.get("expr"))
                        for item_index, item in enumerate(items)
                        if isinstance(item, dict)
                    )
            for pointer, expression in expressions:
                if not isinstance(expression, str) or not expression.strip():
                    continue
                try:
                    check_expr(expression, strict_vocabulary=True)
                except ExprError as exc:
                    errors.append(
                        f"transforms[{index}].params.{pointer}: {exc} "
                        "Use only a function/signature listed in the expression vocabulary."
                    )

    # Cross-field: cron requires a cron string; a stray cron without cron-mode is a bug.
    schedule = d.get("schedule")
    if isinstance(schedule, dict):
        mode = schedule.get("mode")
        cron = schedule.get("cron")
        if mode == "cron" and not (isinstance(cron, str) and cron.strip()):
            errors.append("schedule.cron: required (non-empty) when schedule.mode == 'cron'")
        if mode == "manual" and isinstance(cron, str) and cron.strip():
            errors.append("schedule.cron: must be empty/absent when schedule.mode == 'manual'")

    return sorted(set(errors))


def validate_mapped_proposal(d: Any) -> list[str]:
    """Validate a MappedProposal dict. Return error strings (empty = valid).

    Beyond schema, enforces two map-or-refuse coherence invariants (R-07):

      * ``readiness.ok`` MUST be False when any ``unmapped[]`` seed is present
        (you cannot be ready while a requirement is unsupported).
      * a ``mapped[]`` entry with ``unknown=true`` and ``confidence > 0`` is
        contradictory (an unmapped element has no confidence in a primitive).

    Deterministic, no I/O.
    """
    if not isinstance(d, dict):
        return ["<root>: proposal must be an object"]

    errors = _schema_errors(d, MAPPED_PROPOSAL_SCHEMA)

    readiness = d.get("readiness")
    unmapped = d.get("unmapped")
    if isinstance(readiness, dict) and isinstance(unmapped, list) and unmapped:
        if readiness.get("ok") is True:
            errors.append(
                "readiness.ok: must be false while unmapped[] is non-empty (map-or-refuse)"
            )

    mapped = d.get("mapped")
    if isinstance(mapped, list):
        for i, m in enumerate(mapped):
            if not isinstance(m, dict):
                continue
            if m.get("unknown") is True and isinstance(m.get("confidence"), (int, float)):
                if m["confidence"] > 0:
                    errors.append(
                        f"mapped[{i}].confidence: must be 0 when unknown is true"
                    )

    return sorted(set(errors))


# ── Constructors / examples (deterministic, no I/O) ─────────────────────────────


def make_empty() -> dict[str, Any]:
    """A minimal, schema-VALID empty intake skeleton (manual schedule, no sources).

    Useful as the FE's blank starting point and as a deterministic test baseline.
    Returns a fresh dict each call (no shared mutable state).
    """
    return {
        "goal": "",
        "sources": [],
        "sessions": [],
        "transforms": [],
        "output": [],
        "schedule": {"mode": "manual"},
    }


def example() -> dict[str, Any]:
    """A worked, schema-valid IntakeSchema (the tax-recon pilot). Fresh copy each call."""
    return deepcopy(_INTAKE_EXAMPLE)


def example_mapped_proposal() -> dict[str, Any]:
    """A worked, schema-valid MappedProposal for :func:`example`. Fresh copy each call."""
    return deepcopy(_MAPPED_PROPOSAL_EXAMPLE)


__all__ = [
    # primitive catalogs
    "KNOWN_OP_KINDS",
    "KNOWN_SKILL_TYPES",
    "SOURCE_KINDS",
    "SOURCE_AUTH",
    "SOURCE_ROLES",
    "SESSION_LOGIN_KINDS",
    "TRANSFORM_OPS",
    "SCHEDULE_MODES",
    "PRIMITIVE_KINDS",
    "FORBIDDEN_COMPOSER_KEYS",
    "TRANSFORM_OP_TO_PRIMITIVE",
    "FAN_IN_PRIMITIVES",
    "is_buildable_transform",
    "multi_source_join_issue",
    "ensure_fan_in",
    # schemas
    "INTAKE_SCHEMA",
    "INTAKE_TOOL_SCHEMA",
    "MAPPED_PROPOSAL_SCHEMA",
    # validators
    "validate_intake",
    "validate_mapped_proposal",
    # constructors / examples
    "make_empty",
    "example",
    "example_mapped_proposal",
]
