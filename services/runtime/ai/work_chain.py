"""Canonical work-chain — ONE representation of the wizard's op-chain, regardless
of how the work entered the system.

The teams/new wizard has TWO entry-modes: a *structured intake* (the constrained
extractor fills ``intake.transforms[]``) and the *classic analysis* (the job
analyzer fills ``analysis.detailed_operations[]``). Locked decision Q1 (no-branch):
both entry-modes are normalized to the SAME canonical op-chain **at ingestion**, so
everything downstream (distribute-to-skills, naming, provenance, wiring) sees ONE
shape and there is never an ``if intake else classic`` fork rippling through the
pipeline. This module is that single shape + the two pure normalizers.

This is the GENERIC tier (architecture-conformance §1): no use-case logic, no
use-case-named symbol. It maps the *intake verb vocabulary* (join/group/filter/…)
and the *analysis op kinds* (merge/transform/reconcile/…) onto the run-time op-kind
registry, reusing the existing single sources of truth:

* intake verb → run-time op kind: :data:`intake_schema.TRANSFORM_OP_TO_PRIMITIVE`
  (the honesty-gated map; an unbuildable verb yields ``kind=None`` so a later phase
  can map-or-refuse rather than silently emit a wrong op).
* analysis ``detailed_operations[].kind`` is ALREADY a run-time op kind
  (``job_analyzer`` constrains it to merge/transform/reconcile/detect/report/fetch),
  so it passes through as the canonical kind unchanged.

Pure + deterministic + NO I/O — safe to import from the extractor lane, the analysis
lane, the composer (P2), and tests/CI alike.

WIRED: :func:`intake_transforms_to_chain` is the intake lane's ingestion normalizer
(``intake_builder.build_from_mapped`` builds + consumes it); :func:`analysis_to_chain`
is the classic lane's (``team_compose.compose_team_from_analysis`` builds + consumes it,
P6b). So BOTH lanes literally build + consume the SAME :class:`CanonicalOpChain` — the
true one canonical model. The chain-coherence/fan-in normalization (reconcile-as-head,
merge-prepend, single-source reconcile-drop) lives HERE (the canonical-model home), so the
composer only maps each canonical op → a skill (op→skill) + synthesizes buildable params.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict

from services.runtime.text_utils import strip_accents_vi

from .intake_schema import TRANSFORM_OP_TO_PRIMITIVE

#: Entry-mode tags stamped onto every op's provenance + the chain. The ONLY place an
#: entry-mode is named — downstream code reads the canonical chain, never re-branches.
ENTRY_MODE_INTAKE = "intake"
ENTRY_MODE_ANALYSIS = "analysis"

# ── Canonical transform-chain taxonomy (teams-wizard-coherence P6b — the canonical-model
#    HOME for the chain-coherence rules; moved here from ``team_compose`` so BOTH lanes
#    literally build + consume the dataclass). The chain-coherence/fan-in normalization
#    lives in :func:`analysis_to_chain` (n_sources given); ``team_compose`` only maps each
#    canonical kind → a skill_type (its ``_SKILL_TYPE_FOR_KIND`` keys mirror this set).
#: The transformation op kinds the canonical op-chain may carry (fetch → a SOURCE skill,
#: report → a deliverable REPORT skill — neither is a transform-chain op).
CHAIN_OP_KINDS: frozenset[str] = frozenset({"merge", "aggregate", "transform", "reconcile", "detect"})

#: op kinds that FAN IN ≥2 inputs (combine multiple sources). A coherent chain needs exactly
#: ONE fan-in head when there are ≥2 sources (reconcile preferred for a reconciliation, else a
#: merge) so every source feeds the pipeline (no orphan source).
FAN_IN_KINDS: frozenset[str] = frozenset({"reconcile", "merge"})

#: Reconciliation intent markers (lower-cased match) in the analysis text — drives the
#: fan-in choice (reconcile vs merge) when the analysis sketches no transformation kinds.
_RECONCILE_MARKERS: tuple[str, ...] = (
    "đối soát", "doi soat", "reconcil", "khớp", "khop", "so khớp", "so khop", "match",
)


class OpProvenance(TypedDict, total=False):
    """Op-level lineage back-pointer (Q4). Mirrors ``operation_kinds.schema.json``
    ``$defs/operation.provenance`` and the TS ``SpecOperation.provenance`` exactly,
    so a CanonicalOp's provenance can be stamped straight onto a spec op in P2.

    ``intake_idx`` — the 0-based index of the source op in ITS entry-mode list
    (``intake.transforms[]`` or ``analysis.detailed_operations[]``).
    ``entry_mode``  — which ingestion lane produced it (:data:`ENTRY_MODE_INTAKE` /
    :data:`ENTRY_MODE_ANALYSIS`).
    """

    intake_idx: int
    entry_mode: str


@dataclass
class CanonicalOp:
    """ONE normalized operation, the same shape from either entry-mode.

    ``kind``  — the run-time op kind from the registry (merge/transform/reconcile/…),
                or ``None`` when the source verb has no buildable primitive (an intake
                verb whose :data:`TRANSFORM_OP_TO_PRIMITIVE` value is ``None``). A
                ``None`` kind is preserved (not coerced) so P2 can map-or-refuse
                honestly instead of silently emitting a wrong op.
    ``verb``  — the SOURCE-level label exactly as it entered (the intake verb such as
                ``"join"``/``"filter"``, or the analysis kind). Kept for lineage display
                ("← từ Phân tích: [op gốc]") and round-trip fidelity.
    ``params``      — the source params, carried through verbatim. (Per-kind param
                normalization — e.g. intake filter ``{mode,match,conditions}`` →
                run-time ``transform {rules}`` — is the executor/synthesizer concern,
                NOT this structural normalizer.)
    ``description`` — the human one-liner.
    ``provenance``  — :class:`OpProvenance` (intake_idx + entry_mode).
    """

    kind: str | None
    verb: str
    params: dict[str, Any]
    description: str
    provenance: OpProvenance = field(default_factory=dict)  # type: ignore[assignment]


@dataclass
class CanonicalOpChain:
    """An ordered list of :class:`CanonicalOp` + the entry-mode it was ingested from.

    This is the single representation that kills downstream entry-mode branching: a
    distributor/synthesizer consumes ``ops`` the same way no matter where they came
    from; ``entry_mode`` is provenance/telemetry, never a branch key.
    """

    ops: list[CanonicalOp]
    entry_mode: str


def _as_str(value: Any) -> str:
    """A defensive str coercion (the source dicts are LLM/extractor output)."""
    return value if isinstance(value, str) else ("" if value is None else str(value))


def _as_params(value: Any) -> dict[str, Any]:
    """Carry params through only when they are a dict; anything else → empty dict."""
    return dict(value) if isinstance(value, dict) else {}


def intake_transforms_to_chain(transforms: list[Any]) -> CanonicalOpChain:
    """Normalize structured-intake ``transforms[]`` → a :class:`CanonicalOpChain`.

    Each transform is ``{op, params, description, ...}`` (see ``intake_schema`` /
    ``intake_schema_defs``). The intake VERB (``op``) is mapped to its run-time op kind
    via :data:`TRANSFORM_OP_TO_PRIMITIVE` (join→merge, group→aggregate, filter→transform,
    derive→derive_column, …); an unbuildable verb maps to ``kind=None`` (map-or-refuse
    deferred to P2). Order + index are preserved as ``provenance.intake_idx``.

    Pure/deterministic. A non-list input or non-dict items degrade to an empty/partial
    chain rather than raising (the caller validates upstream; this never crashes).
    """
    ops: list[CanonicalOp] = []
    if isinstance(transforms, list):
        for idx, raw in enumerate(transforms):
            if not isinstance(raw, dict):
                continue
            verb = _as_str(raw.get("op")).strip()
            kind = TRANSFORM_OP_TO_PRIMITIVE.get(verb)
            ops.append(
                CanonicalOp(
                    kind=kind,
                    verb=verb,
                    params=_as_params(raw.get("params")),
                    description=_as_str(raw.get("description")),
                    provenance=OpProvenance(intake_idx=idx, entry_mode=ENTRY_MODE_INTAKE),
                )
            )
    return CanonicalOpChain(ops=ops, entry_mode=ENTRY_MODE_INTAKE)


def _analysis_text(analysis: dict[str, Any]) -> str:
    """Lower-cased blob of the analysis fields that signal reconciliation intent."""
    parts = [_as_str(analysis.get("summary"))]
    for br in analysis.get("business_rules") or []:
        if isinstance(br, dict):
            parts.append(_as_str(br.get("condition")))
            parts.append(_as_str(br.get("action")))
    for d in analysis.get("detailed_operations") or []:
        if isinstance(d, dict):
            parts.append(_as_str(d.get("description")))
    return " ".join(parts).lower()


def is_reconciliation(analysis: dict[str, Any]) -> bool:
    """Whether the job is a reconciliation (compare two sources) — drives the fan-in
    choice. True if a ``reconcile`` op is sketched OR the text names reconciliation."""
    for d in analysis.get("detailed_operations") or []:
        if isinstance(d, dict) and _as_str(d.get("kind")).strip().lower() == "reconcile":
            return True
    blob = _analysis_text(analysis)
    return any(m in blob for m in _RECONCILE_MARKERS)


def detailed_op_for_kind(analysis: dict[str, Any], kind: str) -> dict[str, Any]:
    """The ``detailed_operations`` sketch a chain op of ``kind`` inherits its wording from:
    the FIRST matching sketch that carries a NON-EMPTY ``description`` (a richer later
    sketch wins over an earlier description-less one), or ``{}`` if none qualifies.

    BOTH the normalized op's ``description`` (read HERE) and its BR trace (``source_br``,
    read by the composer — an op-schema field, not a canonical-model field) come from this
    ONE selected sketch, keeping them coupled exactly as the pre-P6b ``_op_description``
    did (which returned ``(desc, brs)`` of the first non-empty-description match)."""
    if isinstance(analysis, dict):
        for d in analysis.get("detailed_operations") or []:
            if (
                isinstance(d, dict)
                and _as_str(d.get("kind")).strip().lower() == kind
                and _as_str(d.get("description")).strip()
            ):
                return d
    return {}


def _normalize_analysis_kinds(analysis: dict[str, Any], *, n_sources: int,
                              sketched: bool | None = None) -> list[str]:
    """The ORDERED, COHERENT transformation op-chain kinds for this analysis (P6b — this
    chain-coherence logic was RELOCATED from the classic composer into work_chain, the
    canonical-model home, so both lanes build + consume the one dataclass).

    Drives off ``analysis.detailed_operations`` (the analysis op-chain sketch) when it
    carries transformation kinds; otherwise derives a sensible default from the job shape
    (a reconciliation → ``reconcile`` + ``detect``; else a ``transform`` clean + ``detect``).
    Then NORMALISES the chain so it is COHERENT + has exactly one fan-in head:

      * a ``reconcile`` is the fan-in (it reads the two sources) — it is moved to the HEAD
        and any ``merge`` is dropped (the reconcile already combines the two sources); a
        reconcile is dropped entirely when there are <2 sources (nothing to reconcile);
      * a ``merge`` is moved to the HEAD (a single-input op sketched before it would read
        one source only); with ≥2 sources and no fan-in, a leading ``merge`` is prepended
        so every source feeds the pipeline; with ONE source every fan-in kind is dropped
        (nothing to combine — a map's collector already concatenated its items);
      * the default chain is derived only when the analysis sketched NO operation at
        all; a sketch whose rules all live elsewhere composes an empty chain.
    """
    ops = [d for d in (analysis.get("detailed_operations") or []) if isinstance(d, dict)]
    if sketched is None:
        sketched = bool(ops)
    kinds = [k for k in (_as_str(d.get("kind")).strip().lower() for d in ops)
             if k in CHAIN_OP_KINDS]
    if not sketched:
        # No op sketch at all (a legacy / thin analysis): derive a default from the job shape.
        kinds = ["reconcile", "detect"] if (is_reconciliation(analysis) and n_sources >= 2) \
            else ["transform", "detect"]

    if n_sources < 2:
        # One stream: there is nothing to fan in — a reconcile has no second side and a
        # merge of one input is a no-op (a map's own collector already combined its items).
        kinds = [k for k in kinds if k not in FAN_IN_KINDS]

    if "reconcile" in kinds and n_sources >= 2:
        # reconcile is THE fan-in: head the chain with it, drop any merge (redundant).
        rest = [k for k in kinds if k not in ("reconcile", "merge")]
        kinds = ["reconcile"] + rest
    elif "merge" in kinds and n_sources >= 2:
        # The fan-in must HEAD the chain: a single-input op sketched before it has no
        # combined data to read yet (it would read source 0 only and orphan the rest).
        kinds = ["merge"] + [k for k in kinds if k != "merge"]
    elif n_sources >= 2:
        kinds = ["merge"] + kinds  # fan the sources in before the single-input ops

    # An analysis that sketched its operations and needs no transformation (every rule
    # already sits on a source branch, or was held back as a question) composes an EMPTY
    # chain — the deliverable reads the stream as it is; nothing is invented to fill it.
    return kinds if (kinds or sketched) else ["transform"]


def analysis_to_chain(
    analysis: dict[str, Any], *, n_sources: int | None = None, sketched: bool | None = None,
) -> CanonicalOpChain:
    """Normalize classic-analysis ``detailed_operations[]`` → a :class:`CanonicalOpChain`.

    Each detailed op is ``{kind, description, params_sketch?, source_br?}`` (see
    ``job_analyzer.ANALYSIS_TOOL_SCHEMA``). The analyzer already constrains ``kind`` to a
    run-time op kind (merge/transform/reconcile/detect/report/fetch), so it IS the canonical
    kind. Two modes (the ONLY branch is this caller-supplied intent — never an
    ``if intake else classic`` fork):

    * ``n_sources is None`` (default) — STRUCTURAL pass-through: each ``detailed_operations``
      entry → one :class:`CanonicalOp` 1:1 (kind passes through, ``verb`` mirrors it,
      ``params`` ← ``params_sketch``), ``provenance.intake_idx`` = the index within
      ``detailed_operations``. This mirrors :func:`intake_transforms_to_chain` (the raw
      structural ingestion) — it is the shape-parity contract both entry-modes satisfy.

    * ``n_sources`` given (the classic composer's ingestion normalizer, P6b) — a COHERENT
      buildable transform-chain: :func:`_normalize_analysis_kinds` derives + normalizes the
      ordered kinds (reconcile-as-fan-in-head, prepend ``merge`` for ≥2 sources with no
      fan-in, drop ``reconcile`` for a single source). Each :class:`CanonicalOp` carries the
      normalized ``kind`` (``verb`` mirrors it), the matching detailed-op ``description``
      (the analyst's wording, via :func:`detailed_op_for_kind`), its ``params_sketch`` as
      ``params``, and ``provenance.{intake_idx = chain position, entry_mode = 'analysis'}``.
      The composer synthesizes BUILDABLE params + wiring around each canonical op; this is
      the single model the classic lane builds AND consumes.

    Pure/deterministic; a missing/oddly-shaped ``analysis`` / ``detailed_operations`` → an
    empty chain (never raises — the caller validates upstream).
    """
    if not isinstance(analysis, dict):
        return CanonicalOpChain(ops=[], entry_mode=ENTRY_MODE_ANALYSIS)

    ops: list[CanonicalOp] = []
    if n_sources is None:
        # Raw structural pass-through (the shape-parity contract; mirrors the intake mapper).
        detailed = analysis.get("detailed_operations")
        if isinstance(detailed, list):
            for idx, raw in enumerate(detailed):
                if not isinstance(raw, dict):
                    continue
                kind = _as_str(raw.get("kind")).strip() or None
                ops.append(
                    CanonicalOp(
                        kind=kind,
                        verb=kind or "",
                        params=_as_params(raw.get("params_sketch")),
                        description=_as_str(raw.get("description")),
                        provenance=OpProvenance(intake_idx=idx, entry_mode=ENTRY_MODE_ANALYSIS),
                    )
                )
        return CanonicalOpChain(ops=ops, entry_mode=ENTRY_MODE_ANALYSIS)

    # Coherent normalized chain (the classic composer's ingestion normalizer). Each kind's
    # description + params_sketch come from the matching detailed-op (or empty when the kind
    # was synthesized — e.g. a default reconcile/detect or a prepended merge head).
    # ``sketched`` — whether the ORIGINAL analysis sketched operations (the composer may
    # have moved them all onto source branches or held them as questions first).
    for idx, kind in enumerate(_normalize_analysis_kinds(analysis, n_sources=n_sources,
                                                         sketched=sketched)):
        dop = detailed_op_for_kind(analysis, kind)
        ops.append(
            CanonicalOp(
                kind=kind,
                verb=kind,
                params=_as_params(dop.get("params_sketch")),
                description=_as_str(dop.get("description")).strip(),
                provenance=OpProvenance(intake_idx=idx, entry_mode=ENTRY_MODE_ANALYSIS),
            )
        )
    return CanonicalOpChain(ops=ops, entry_mode=ENTRY_MODE_ANALYSIS)


def _norm_semantic(value: Any) -> str:
    return " ".join(strip_accents_vi(_as_str(value)).lower().split())


def source_br_for_op(op: dict[str, Any], analysis: dict[str, Any]) -> list[str]:
    """Resolve analyzer BR attribution for one built op, including legacy extract shape.

    Three generic, UNIONED attribution paths (never per-case): (1) ``kind``-direct — the
    analyzer sketch of the same kind; (2) column-grounded semantic — bridges the
    run-time primitive vocabulary (``derive_column``/``aggregate``) and the analyzer
    sketch vocabulary (``transform``/``detect``), matching the columns the op produces /
    drops-on / keys-on against the sketch that creates/removes them; (3) legacy extract —
    an older ``detect + report`` extract shape matched by configured field labels. Union
    keeps both composer lanes attributing the SAME way without regressing either.
    """
    from ._op_rule_attribution import semantic_source_br

    kind = _as_str(op.get("kind")).strip().lower()
    direct = [
        str(rule_id)
        for rule_id in (detailed_op_for_kind(analysis, kind).get("source_br") or [])
        if rule_id
    ]
    semantic = semantic_source_br(op, analysis)
    if direct or semantic:
        return sorted(set(direct) | set(semantic))
    if kind != "extract":
        return []

    fields = (op.get("params") or {}).get("fields")
    labels = {
        _norm_semantic(field.get("label") or field.get("name"))
        for field in fields or []
        if isinstance(field, dict) and (field.get("label") or field.get("name"))
    }
    labels.discard("")
    if not labels:
        return []

    legacy_candidates: set[str] = set()
    for detailed in analysis.get("detailed_operations") or []:
        if isinstance(detailed, dict) and _as_str(detailed.get("kind")).lower() in {"detect", "report"}:
            legacy_candidates.update(str(v) for v in detailed.get("source_br") or [] if v)
    rules_by_id = {
        str(rule.get("id") or rule.get("rule_id")): rule
        for rule in analysis.get("business_rules") or []
        if isinstance(rule, dict) and (rule.get("id") or rule.get("rule_id"))
    }
    matched: list[str] = []
    for rule_id in sorted(legacy_candidates):
        rule = rules_by_id.get(rule_id)
        if not rule:
            continue
        text = _norm_semantic(f"{rule.get('condition', '')} {rule.get('action', '')}")
        if any(label in text for label in labels):
            matched.append(rule_id)
    return matched


def attach_op_source_br(skill_specs: list[Any], analysis: dict[str, Any] | None) -> None:
    """Stamp each executable op's ``source_br`` by inheriting the analyzer's rule
    attribution for that op KIND (``detailed_operations[].source_br``).

    This is the SHARED provenance-propagation the classic composer already does inline
    (``team_compose``: ``detailed_op_for_kind(analysis, kind).get('source_br')``). The
    intake lane (``build_from_mapped``) builds specs from ``intake.transforms`` — a
    representation that carries NO BR attribution — so without this an intake-built team
    traces NO business rule and the deterministic rule-coverage drift gate false-blocks
    activate even though the ops implement the rules. Lifting the classic-lane logic into
    ONE shared helper keeps both lanes attributing rules the SAME way (generic tier — no
    per-case, no LLM dependency).

    In-place, idempotent, deterministic: only fills an op that has NO ``source_br`` yet
    (never overwrites an already-attributed op), and no-ops when ``analysis`` carries no
    op attribution. Match is by op ``kind`` (the same key ``detailed_op_for_kind`` uses)."""
    if not isinstance(analysis, dict) or not isinstance(skill_specs, list):
        return
    for spec in skill_specs:
        if not isinstance(spec, dict):
            continue
        for op in spec.get("operations") or []:
            if not isinstance(op, dict) or op.get("source_br"):
                continue
            brs = source_br_for_op(op, analysis)
            if brs:
                op["source_br"] = brs


__all__ = [
    "ENTRY_MODE_INTAKE",
    "ENTRY_MODE_ANALYSIS",
    "CHAIN_OP_KINDS",
    "FAN_IN_KINDS",
    "OpProvenance",
    "CanonicalOp",
    "CanonicalOpChain",
    "intake_transforms_to_chain",
    "analysis_to_chain",
    "is_reconciliation",
    "detailed_op_for_kind",
    "source_br_for_op",
    "attach_op_source_br",
]
