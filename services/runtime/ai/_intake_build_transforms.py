"""Transform-op + transform-skill factories for the deterministic intake builder.

Split out of ``_intake_build_parts.py`` to keep that companion under the 500-LOC code
guardrail (the SOURCE/OUTPUT factories + the shared primitives stay there; this module
is the TRANSFORM group — intake verb → run-time op → its own DAG-node skill). Pure +
deterministic, no I/O. Import the public ``build_transform_skill`` from
``intake_builder`` (which re-exports it via ``_intake_build_parts``), not from here.

Import direction is one-way: the op→skill WRAPPING is delegated to the shared
``_skill_factory.op_to_skill`` (a leaf importing only ``skill_labels``, also used by
the classic ``analysis``-lane composer — the ONE op→skill path, teams-wizard-coherence
P2b). ``_intake_build_parts`` re-exports the transform names only at its MODULE END, so
there is no import cycle.
"""
from __future__ import annotations

import json
from typing import Any

from ._skill_factory import op_to_skill
from ._intake_column_wildcard import is_wildcard_column
from ._intake_filter_rules import filter_rules_or_issue, _operand_ref, numeric_literal
from ._intake_normalize_rules import normalize_rules_or_issue
from .intake_schema import (
    KNOWN_OP_KINDS,
    TRANSFORM_OP_TO_PRIMITIVE,
    is_buildable_transform,
)

#: A transform verb's run-time skill_type. A subset of the canonical
#: ``intake_mapper._OP_KIND_TO_SKILL_TYPE`` (the build-relevant transform/reconcile
#: rows), now genuinely consistent with it. ``agentic_enrich`` was REMOVED (spec
#: persona-inherits-skill_type T-7 / task #19): it dishonestly claimed skill_type
#: ``fetch`` while doing raw httpx + an embedded LLM call — an op with no faithful
#: skill_type. I-op now rejects any skill carrying it; the proper decomposition is
#: ``fetch`` (recording-replay) + ``llm_generate``, deferred to the creds-blocked
#: real-portal cutover (OQ-4).
_OP_KIND_TO_SKILL_TYPE: dict[str, str] = {
    "merge": "transform",
    "aggregate": "transform",
    "transform": "transform",
    "derive_column": "transform",
    "pivot": "transform",
    "unpivot": "transform",
    "reconcile": "reconcile",
    "extract": "extractor",
}


def _split_paired_on(on: Any) -> tuple[list[str], list[str]]:
    """Interpret a PAIRED ``on`` (list of ``[left, right]`` key pairs) → ``(left_on,
    right_on)``. Returns ``([], [])`` for anything that is not an all-pairs list (a flat
    ``["a","b"]`` composite key or a scalar is left for the symmetric join_key path).

    The extractor's natural spelling of an asymmetric key is a nested pair, e.g.
    ``[["Ma_Doi_soat", "PaymentRequestCode"]]`` (left key ↔ differently-named right key).
    Only NESTED 2-element entries are treated as pairs, so a symmetric composite key stays
    symmetric — the two shapes never collide."""
    if not isinstance(on, (list, tuple)) or not on:
        return [], []
    left: list[str] = []
    right: list[str] = []
    for entry in on:
        if not (isinstance(entry, (list, tuple)) and len(entry) == 2):
            return [], []  # a non-pair element ⇒ NOT the paired shape (flat/composite key)
        lft, rgt = entry
        if not (isinstance(lft, str) and lft.strip() and isinstance(rgt, str) and rgt.strip()):
            return [], []
        left.append(lft.strip())
        right.append(rgt.strip())
    return left, right


def _build_transform_op(
    op_id: str, verb: str, params: dict[str, Any], input_refs: list[str]
) -> tuple[dict[str, Any] | None, str | None]:
    """Build ONE run-time op from an intake transform verb + its params.

    Returns ``(op, None)`` on success, or ``(None, issue)`` for an UNBUILT verb
    (map-or-refuse — never a fake op). ``input_refs`` are the names this op consumes
    (a list; merge takes ≥2, the keyed ops take their refs from params)."""
    primitive = TRANSFORM_OP_TO_PRIMITIVE.get(verb)
    if not is_buildable_transform(verb) or primitive is None or primitive not in KNOWN_OP_KINDS:
        # Map-or-refuse: an unbuilt op (derive/pivot) must NOT be emitted as a fake op.
        return None, (
            f"Phép biến đổi '{verb}' chưa có op tương ứng trong engine "
            f"(chưa được xây dựng) — không thể dựng. Hãy gửi yêu cầu bổ sung năng lực."
        )

    op: dict[str, Any] = {"id": op_id, "kind": primitive}

    if primitive == "merge":
        # join → mode=join (VLOOKUP); a bare merge → concat/union. join_key from params.
        if verb == "join":
            jp: dict[str, Any] = {
                "mode": "join",
                "join_how": params.get("how") or params.get("join_how") or "inner",
            }
            # Asymmetric join (DIFFERENT key names per side — the inferred Số RSA↔OrderCode
            # case the JoinSuggest pre-fills) → left_on/right_on; else the same-name
            # join_key. A key_normalize (strip_apostrophe …) canonicalises keys inline, so
            # the join works on raw exports without a separate normalize-derive step.
            left_on, right_on = params.get("left_on"), params.get("right_on")
            # Tolerate the extractor's PAIRED spelling of asymmetric keys: ``on`` as a list
            # of 2-element [left, right] pairs (e.g. [["Ma_Doi_soat","PaymentRequestCode"]])
            # — the natural way to say "left key ↔ differently-named right key". A FLAT
            # ``on`` list stays a symmetric composite join_key (unchanged). This closes the
            # silent-wrong path where a nested ``on`` fell through to an empty join_key.
            if not (left_on and right_on):
                paired_left, paired_right = _split_paired_on(params.get("on"))
                if paired_left and paired_right:
                    left_on, right_on = paired_left, paired_right
            if left_on and right_on:
                jp["left_on"] = [left_on] if isinstance(left_on, str) else list(left_on)
                jp["right_on"] = [right_on] if isinstance(right_on, str) else list(right_on)
            else:
                join_key = params.get("on") or params.get("join_key")
                if isinstance(join_key, str):
                    join_key = [join_key]
                jp["join_key"] = list(join_key) if join_key else []
            kn = params.get("key_normalize")
            if kn:
                jp["key_normalize"] = [kn] if isinstance(kn, str) else list(kn)
            jp.update({"mark_unmatched": True} if params.get("mark_unmatched") else {})
            op["params"] = jp
        else:  # verb == "merge"
            mode = params.get("mode") or "concat"
            mp: dict[str, Any] = {"mode": mode}
            if mode == "union":
                # UNION of one key column per input into ONE distinct column (the key
                # spine). Carry through the columns to project (aligned to input order)
                # + the output column name; without this they were dropped and the op
                # was un-buildable. Accept ``on`` as an alias for the column list.
                uc = params.get("union_columns") or params.get("on")
                if isinstance(uc, str):
                    uc = [uc]
                mp["union_columns"] = list(uc) if uc else []
                as_col = params.get("as") or params.get("output_column") or params.get("field")
                if isinstance(as_col, str) and as_col.strip():
                    mp["as"] = as_col.strip()
                kn = params.get("key_normalize")
                if kn:
                    mp["key_normalize"] = [kn] if isinstance(kn, str) else list(kn)
            op["params"] = mp
        op["input_ref"] = list(input_refs)
        # T-2 (spec intake-source-binding R-2): a ≥2-input concat/join fan-in carries
        # ``expected_parts`` so merge.py fails CLOSED at runtime instead of silently concat-ing
        # one frame ("join mất vế 2"); mirrors team_compose. EXCLUDES union (own per-column
        # guard + exact-dict unit contract) + a single ref (a folder wires 1 ref → N files at run).
        if len(input_refs) >= 2 and op["params"].get("mode") != "union":
            op["params"]["expected_parts"] = len(input_refs)

    elif primitive == "extract":
        from ._intake_extract import build_extract_params
        fields, issue = build_extract_params(params.get("fields"))
        if issue:
            return None, issue
        op["params"] = {"fields": fields}
        op["input_ref"] = input_refs[0] if input_refs else None

    elif primitive == "aggregate":
        op["params"] = {
            "group_by": list(params.get("by") or params.get("group_by") or []),
            "aggregations": _normalize_aggregations(params),
        }
        op["input_ref"] = input_refs[0] if input_refs else None

    elif primitive == "reconcile":
        # reconcile reads left_ref/right_ref FROM PARAMS (interpreter._resolve_data).
        # The IntakeSchema's own vocabulary is ``left`` / ``right`` (what the extractor
        # emits and the FE ReconcilePicker fills) — accept BOTH spellings, mirroring the
        # ``on``→``join_key`` / ``by``→``group_by`` aliasing above, so a user-filled
        # picker edit actually reaches the build (a left/right-only fill must not be a
        # silent no-op that leaves MISSING_OP_PARAM unresolved).
        left = (
            params.get("left_ref") or params.get("left")
            or (input_refs[0] if len(input_refs) > 0 else None)
        )
        right = (
            params.get("right_ref") or params.get("right")
            or (input_refs[1] if len(input_refs) > 1 else None)
        )
        op["params"] = {
            "left_ref": left,
            "right_ref": right,
            "key": list(params.get("key") or params.get("on") or []),
        }
        if params.get("compare_fields"):
            op["params"]["compare_fields"] = list(params["compare_fields"])
        if params.get("tolerance") is not None:
            op["params"]["tolerance"] = params["tolerance"]
        kn = params.get("key_normalize")
        if kn:
            op["params"]["key_normalize"] = [kn] if isinstance(kn, str) else list(kn)

    elif primitive == "derive_column":
        # derive → add computed columns (đối-soát DERIVE step). The FE RawParams picker
        # stores a single {field, expr}; the extractor / advanced authoring may emit a
        # full {derivations: [{as, expr}]} list. Accept all three and normalize to the
        # op's canonical ``derivations`` shape (the op also takes a ``rules`` alias, but
        # we always emit the canonical key for a stable build).
        derivations = _normalize_derivations(params)
        # spec derive-date-format R-9: an LLM authors these expressions with Python datetime
        # idioms the sandbox forbids (``.hour``, ``(a-b).total_seconds()``, ``.replace(hour=)``,
        # ``.normalize()``, ``+ Timedelta(...)``). Rewrite them deterministically to the safe
        # ``dt_*`` vocabulary at build (fixed table, semantics-preserving; anything unmappable
        # is left for the sandbox to reject loudly). Not "make the LLM write it right" — a
        # generic-tier transform on the expression itself.
        from services.runtime.specs.expr_rewrite import rewrite_safe_idioms

        col_formats = params.get("column_formats")
        for _d in derivations:
            if isinstance(_d, dict) and isinstance(_d.get("expr"), str):
                # Comparison rewriting is deliberately disabled at build: dt_le/dt_eq keep
                # their legacy false-on-missing contract, while raw operators now propagate
                # null. Rewriting would therefore not be semantics-preserving on nullable
                # inputs. The gated API remains available for explicitly non-null analyses.
                _d["expr"] = rewrite_safe_idioms(_d["expr"])
        op["params"] = {"derivations": derivations}
        # spec derive-date-format R-8: the date format the USER declared for each TEXT date
        # column this derive reads rides down to the op, which parses those columns ONCE
        # (vectorised, explicit format) before evaluating the expression. Only non-blank
        # string entries are carried, so a half-filled picker never fabricates a format.
        # ``date_columns`` (the LLM's DETECTION, R-4) is a UI hint only — it is deliberately
        # NOT forwarded: at run time the op derives the same set from the expression itself.
        if isinstance(col_formats, dict):
            cleaned_formats = {
                str(col): value.strip()
                for col, value in col_formats.items()
                if isinstance(col, str) and col.strip()
                and isinstance(value, str) and value.strip()
            }
            if cleaned_formats:
                op["params"]["column_formats"] = cleaned_formats
        op["input_ref"] = input_refs[0] if input_refs else None

    elif primitive == "pivot":
        # pivot → pandas pivot_table cross-tab. index/columns/values are column lists
        # (from the sampled-column pickers); aggfunc defaults to sum. A scalar from a
        # single-select picker is coerced to a one-element list so the op always sees
        # the list shape it requires.
        op["params"] = {
            "index": _as_list(params.get("index")),
            "columns": _as_list(params.get("columns")),
            "values": _as_list(params.get("values")),
            "aggfunc": params.get("aggfunc") or "sum",
        }
        op["input_ref"] = input_refs[0] if input_refs else None

    elif primitive == "unpivot":
        # unpivot → pandas melt (wide-to-long). id_vars = the identifier columns to
        # KEEP as-is (multi-select from sampled cols); value_vars = the columns to
        # UNFOLD (omit → every non-id column, in the frame's declared order). A scalar
        # from a single-select picker is coerced to a list so the op always sees the
        # list shape. var_name / value_name are the output column names (an intake
        # picker may spell them as ``var_col`` / ``value_col`` for readability — both
        # are accepted). ``dropna`` drops rows whose unfolded cell is NaN (default
        # ``True``; the schedule use-case wants those rows gone — a blank weekday cell
        # means the employee didn't work that day).
        op_params: dict[str, Any] = {
            "id_vars": _as_list(params.get("id_vars")),
        }
        # value_vars is OPTIONAL: an intake picker that lets the user tick "auto (every
        # non-id column)" simply omits value_vars. Include it only when the user
        # explicitly listed columns, so the op takes its natural default.
        vv_list = [v for v in _as_list(params.get("value_vars")) if not is_wildcard_column(v)]
        if vv_list:  # a "*" / "<tất cả cột…>" placeholder = the op default (all non-id)
            op_params["value_vars"] = vv_list
        var_name = params.get("var_name") or params.get("var_col")
        if isinstance(var_name, str) and var_name.strip():
            op_params["var_name"] = var_name.strip()
        value_name = params.get("value_name") or params.get("value_col")
        if isinstance(value_name, str) and value_name.strip():
            op_params["value_name"] = value_name.strip()
        dropna = params.get("dropna")
        if isinstance(dropna, bool):
            op_params["dropna"] = dropna
        op["params"] = op_params
        op["input_ref"] = input_refs[0] if input_refs else None

    else:  # primitive == "transform" — filter (keep/drop rows) OR normalize (col cleanup)
        # Both intake verbs lower to the run-time ``transform`` op but compose DIFFERENT
        # rules: ``normalize`` (the no-expression Excel cleanup — date→dd/MM/yyyy, strip
        # apostrophe, trim…) vs ``filter`` (keep_rows/drop_rows predicate).
        if verb == "normalize":
            rules, t_issue = normalize_rules_or_issue(params)
            refuse_msg = (
                "Bước chuẩn hóa chưa hợp lệ — hãy chọn cột và cách xử lý "
                "(vd: chuẩn hóa ngày, bỏ dấu nháy đầu)."
            )
        else:
            rules, t_issue = filter_rules_or_issue(params)
            refuse_msg = "Bước lọc chưa có điều kiện hợp lệ — hãy chọn cột và điều kiện lọc."
        if t_issue is not None or not rules:
            # Map-or-refuse / fail-LOUD: a transform with no usable rule must NOT be
            # emitted as an empty (``rules: []``) op. Such an op is BOTH schema-invalid
            # (rules must be non-empty) AND, if it slipped through, a runtime no-op — the
            # "filter step present but does nothing" / "normalize never ran" defect.
            return None, (t_issue or refuse_msg)
        op["params"] = {"rules": rules}
        op["input_ref"] = input_refs[0] if input_refs else None

    return op, None


#: SINGLE-INPUT param verbs the map readiness can PROBE for per-op param completeness
#: WITHOUT real input refs. Their primitives consume ONE table and refuse purely on their
#: own params (filter/normalize→``transform`` rules, derive→``derive_column`` derivations,
#: group→``aggregate`` group_by/agg, pivot→``pivot`` index/values) — so a throwaway
#: ``["__probe__"]`` ref builds a faithful op or returns the canonical param refusal.
#: join/merge/reconcile are DELIBERATELY excluded: their refusals are about wiring (which
#: producers feed them) — covered by ``multi_source_join_issue`` + the build — and
#: :func:`_build_transform_op` needs their REAL refs (left/right/join_key) to judge them,
#: so a probe ref would mis-report. Derived from :data:`TRANSFORM_OP_TO_PRIMITIVE` so it
#: stays in lock-step with the verb→primitive SoT (no hand-kept verb list to drift).
_PROBEABLE_PARAM_PRIMITIVES: frozenset[str] = frozenset(
    {"transform", "derive_column", "aggregate", "pivot", "unpivot"}
)


def transform_param_issues(intake: dict[str, Any], mapped: dict[str, Any]) -> list[str]:
    """Per-op PARAM refusals the deterministic build would raise — for map readiness.

    map_intake's readiness must agree with what :func:`build_from_mapped` actually
    refuses: a CONFIRMED single-input transform with INCOMPLETE params (an empty filter
    condition, a derive with no expression, a group with no aggregation…) is refused by the
    build, but map readiness only checked op-kind support + the join wiring, so it would say
    "sẵn sàng" then the build blocks. This reuses the SAME gates the build runs (no
    re-implemented checks ⇒ no drift) to surface those param refusals at the map stage.

    For each confirmed single-input param op we run, on a throwaway ``["__probe__"]`` ref,
    the EXACT three refusal paths ``build_from_mapped`` uses — in build order:

      1. :func:`_build_transform_op`'s own ``issue`` (filter/normalize — empty rules);
      2. the contract gate ``_op_required_param_issues`` (aggregate — missing
         group_by/aggregations), humanized via the build's ``humanize_issue``;
      3. the schema gate ``validate_skill_spec`` (derive — empty ``derivations``; pivot —
         empty index/values), surfaced via the build's ``_friendly_spec_issue``.

    So the issue TEXT the user sees at the map stage is byte-identical to the build's
    refusal (map==build parity, the instability class these P2 fixes close).

    Mirrors how ``build_from_mapped`` / ``multi_source_join_issue`` decide CONFIRMED:
    a non-empty ``mapped['mapped']`` lists the user-confirmed element_refs (an ``unknown``
    entry is a map-or-refuse seed → not confirmed); an absent/empty mapped ⇒ treat all
    confirmed (the build narrows it later). Only SINGLE-INPUT param ops are probed
    (:data:`_PROBEABLE_PARAM_PRIMITIVES`); join/merge/reconcile are skipped (their refusals
    are WIRING — which producers feed them — covered by ``multi_source_join_issue`` + the
    build, and they need real refs a probe cannot supply).

    Pure + deterministic; NEVER raises (a builder/validator bug surfaces as no issue, not a
    crash — the build remains the hard gate). Returns the strings deduped + order-stable.
    """
    if not isinstance(intake, dict):
        return []
    transforms = intake.get("transforms") if isinstance(intake.get("transforms"), list) else []

    # CONFIRMED refs: empty/absent mapped ⇒ all confirmed; an ``unknown`` seed → not.
    confirmed: set[str] | None = None
    mapped_list = mapped.get("mapped") if isinstance(mapped, dict) else None
    if isinstance(mapped_list, list):
        confirmed = {
            str(m["element_ref"]) for m in mapped_list
            if isinstance(m, dict) and m.get("element_ref") and not m.get("unknown")
        }

    issues: list[str] = []
    seen: set[str] = set()

    def _add(msg: str | None) -> None:
        if msg and msg not in seen:
            seen.add(msg)
            issues.append(msg)

    for i, tr in enumerate(transforms):
        if not isinstance(tr, dict):
            continue
        ref = f"transforms[{i}]"
        if confirmed is not None and ref not in confirmed:
            continue
        verb = str(tr.get("op") or "")
        primitive = TRANSFORM_OP_TO_PRIMITIVE.get(verb)
        if primitive not in _PROBEABLE_PARAM_PRIMITIVES:
            # Unbuilt verb (None) → op-kind gate already refuses; join/merge/reconcile →
            # wiring refusals covered by multi_source_join_issue + the build. Skip here.
            continue
        params = tr.get("params") if isinstance(tr.get("params"), dict) else {}
        try:
            _probe_transform_param_refusals(i, verb, params, _add)
        except Exception:  # noqa: BLE001 — never let a builder/validator bug crash readiness; build is the hard gate
            continue
    return issues


def transform_param_op_issues(
    intake: dict[str, Any], mapped: dict[str, Any]
) -> list[dict[str, Any]]:
    """Structured sibling of :func:`transform_param_issues` for the FE.

    Same gates, same text (no drift) — but keyed to the OP that fails, returning
    ``[{op_index, message}]`` so the op-chain editor can locate + COLOR the exact step that
    is incomplete (the readiness names the skill, e.g. "An Uyên", but the editor showed no
    skill name → the user couldn't map error↔step; this restores that map). Deduped per
    (op_index, message); order-stable. NEVER raises.
    """
    if not isinstance(intake, dict):
        return []
    transforms = intake.get("transforms") if isinstance(intake.get("transforms"), list) else []
    confirmed: set[str] | None = None
    mapped_list = mapped.get("mapped") if isinstance(mapped, dict) else None
    if isinstance(mapped_list, list):
        confirmed = {
            str(m["element_ref"]) for m in mapped_list
            if isinstance(m, dict) and m.get("element_ref") and not m.get("unknown")
        }
    out: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()
    for i, tr in enumerate(transforms):
        if not isinstance(tr, dict):
            continue
        ref = f"transforms[{i}]"
        if confirmed is not None and ref not in confirmed:
            continue
        verb = str(tr.get("op") or "")
        if TRANSFORM_OP_TO_PRIMITIVE.get(verb) not in _PROBEABLE_PARAM_PRIMITIVES:
            continue
        params = tr.get("params") if isinstance(tr.get("params"), dict) else {}

        def _add(msg: str | None, _i: int = i) -> None:
            if msg and (_i, msg) not in seen:
                seen.add((_i, msg))
                out.append({"op_index": _i, "message": msg})

        try:
            _probe_transform_param_refusals(i, verb, params, _add)
        except Exception:  # noqa: BLE001 — never crash readiness; the build is the hard gate
            continue
    return out


def _probe_transform_param_refusals(
    index: int, verb: str, params: dict[str, Any], add: Any
) -> None:
    """Run the build's three param-refusal gates for ONE probed transform; ``add`` each
    refusal it would raise. Reuses the build's own gates + friendly humanizers so the map
    text equals the build text (no drift). Lazy imports keep this cycle-proof + only paid
    when a transform is actually probed."""
    op, issue = _build_transform_op(f"probe{index}", verb, params, ["__probe__"])
    # Gate 1 — filter/normalize empty-rules refusal (the op never builds).
    if issue is not None:
        add(issue)
        return
    if not isinstance(op, dict):
        return

    # Gate 0b — R-05 no-silent (OQ-5): the build does NOT refuse a transform whose params
    # SYNTHESIZE to a no-op placeholder (a filter/detect whose predicate is the ``expr:
    # True`` / ``expr: False`` scaffold) — it builds a valid-but-useless op, so readiness
    # would say "sẵn sàng" then run a no-op. Mirror the activate-gate NEEDS_REFINEMENT
    # check HERE (the SAME ``is_unrefined_noop_op`` detector — no drift) so map readiness
    # blocks too. Reuses the build's own synthesized op (map==build parity).
    from ._contract_noop import is_unrefined_noop_op

    if is_unrefined_noop_op(op):
        from .contract_validator import CODE_NEEDS_REFINEMENT, humanize_issue

        add(humanize_issue(CODE_NEEDS_REFINEMENT))
        return

    # Gate 2 — the contract param gate (aggregate's group_by/aggregations). Humanized via
    # the build's own humanize_issue so the line matches _humanize_build_failure exactly.
    from .contract_validator import _op_required_param_issues, humanize_issue

    contract_issues = _op_required_param_issues(op, where=f"probe:{verb}")
    for c_issue in contract_issues:
        code = c_issue.get("code")
        param = c_issue.get("param")
        if code:
            add(humanize_issue(code, param))
    if contract_issues:
        # The build's contract gate raises GRAPH_INVALID and never reaches the schema gate
        # for the SAME op — short-circuit too so map mirrors the build's ONE refusal (not a
        # superset that would show an extra, differently-worded schema line for one cause).
        return

    # Gate 3 — the schema gate (derive's empty derivations; pivot's empty index/values).
    # Build the FULL skill_spec (the build validates each step's skill_spec) and surface a
    # schema failure as the build's friendly _friendly_spec_issue line. Probe input types
    # are unknown → default ``table`` (the build's own upstream default).
    spec, _node, build_issue = build_transform_skill(
        index, verb, params, "", input_refs=["__probe__"], upstream_input_types={},
    )
    if build_issue is not None:
        add(build_issue)
        return
    if not isinstance(spec, dict):
        return
    from services.runtime.specs.validator import validate_skill_spec

    result = validate_skill_spec(spec)
    if not result.ok:
        from .intake_builder import _friendly_spec_issue

        add(_friendly_spec_issue(spec))


def _as_list(value: Any) -> list[str]:
    """Coerce a picker value (a scalar from a single-select, or a list) to a string
    list — empty for None/blank. Used by the pivot picker's index/columns/values."""
    if isinstance(value, list):
        return [str(v) for v in value if isinstance(v, str) and v.strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


#: Structured derive-builder ``kind`` → the binary operator / mode it composes to. Accepts
#: VI/EN spellings the FE radios emit. ``concat`` (Excel ``&``) joins as strings.
_DERIVE_KINDS: dict[str, str] = {
    "concat": "concat", "noi": "concat", "nối": "concat", "&": "concat",
    "add": "+", "cong": "+", "cộng": "+", "+": "+",
    "sub": "-", "tru": "-", "trừ": "-", "-": "-",
    "mul": "*", "nhan": "*", "nhân": "*", "*": "*", "x": "*",
    "div": "/", "chia": "/", "/": "/",
}


def _concat_term(ref: str) -> str:
    """Excel ``&``-faithful stringification of one concat operand, via the engine's
    ``cell_text`` helper: an unmatched outer-join cell (``None``) → ``""`` (not the
    literal ``"None"`` that would poison a MAP/key the đối-soát concat builds — e.g.
    ``MAP = Ký hiệu HĐ & Số HĐ Đỏ``), and an integral float (``12.0`` — pandas upcasts an
    int column holding a NaN) → ``"12"`` (not ``"12.0"``) so the key matches the other
    file's plain integer key. Strings / non-integral numbers pass through unchanged."""
    return f"cell_text({ref})"


def _compose_derive_expr(kind: str, left: str, right: str, sep: str) -> str | None:
    """Compose the no-expression derive builder's ``{kind, left, right, sep}`` → an
    expr-engine expression. ``concat`` (Excel ``=A&B``) joins both columns as strings,
    NULL-safe (a blank cell → ``""`` like Excel, never the literal ``"None"`` — see
    :func:`_concat_term`), with an optional separator literal; arithmetic kinds emit
    ``L <op> R``. Operands go through :func:`_operand_ref` so spaced/Vietnamese
    headers work. Returns ``None`` when un-buildable (unknown kind / missing column)."""
    mode = _DERIVE_KINDS.get((kind or "").strip().lower())
    if not mode or not str(left).strip() or not str(right).strip():
        return None
    lref, rref = _operand_ref(left), _operand_ref(right)  # a bare number is a literal
    if mode == "concat":
        if sep:
            return f"{_concat_term(lref)} + {json.dumps(str(sep), ensure_ascii=False)} + {_concat_term(rref)}"
        return f"{_concat_term(lref)} + {_concat_term(rref)}"
    # Arithmetic (add/sub/mul/div): wrap each operand in ``num()`` so a column read as a
    # locale-formatted STRING ("4,428.57", "34,000") is coerced to a number first — without
    # it a per-row gross-margin derive (doanh thu − giá vốn) over a comma-number column does
    # string-minus-string and the op raises. num() is a no-op on real numerics + treats a
    # blank/null cell as 0 (Excel-faithful arithmetic).
    return f"num({lref}) {mode} num({rref})"


def _normalize_derivations(params: dict[str, Any]) -> list[dict[str, Any]]:
    """Intake ``derive`` params → the derive_column op's ``derivations`` list.

    Accepted shapes (most→least explicit):
      * an explicit ``derivations`` list of ``{as, expr}`` → kept (only well-formed
        entries; ``field`` is accepted as an ``as`` alias);
      * a ``rules`` list (the op's alias spelling) → same normalization;
      * the STRUCTURED no-expression builder ``{as/field, kind, left, right, sep}`` →
        composed into one ``{as, expr}`` (the Tạo-cột picker — no hand-written formula);
      * the FE single ``{field, expr}`` (free-expression escape-hatch) → one derivation.
    An empty/blank result lets the op fail-closed with its own precise error (vs. us
    silently emitting a fake op), keeping map-or-refuse honest at run time."""
    explicit = params.get("derivations")
    if not isinstance(explicit, list):
        explicit = params.get("rules")
    if isinstance(explicit, list):
        out: list[dict[str, Any]] = []
        for d in explicit:
            if not isinstance(d, dict):
                continue
            as_name = d.get("as") or d.get("field")
            expr = d.get("expr")
            if isinstance(as_name, str) and as_name.strip() and isinstance(expr, str) and expr.strip():
                out.append({"as": as_name.strip(), "expr": expr.strip()})
        return out

    kind = params.get("kind")
    # Structured no-expression builder: {as/field, kind, left, right, sep} → compose.
    if isinstance(kind, str) and kind.strip() and kind.strip().lower() not in ("expr", "free"):
        as_name = params.get("as") or params.get("field")
        left, right = str(params.get("left") or ""), str(params.get("right") or "")
        composed = _compose_derive_expr(kind, left, right, str(params.get("sep") or ""))
        if isinstance(as_name, str) and as_name.strip() and composed:
            deriv: dict[str, Any] = {"as": as_name.strip(), "expr": composed}
            # Attach a vectorised fast-path descriptor for add/sub/mul so the derive op
            # computes the column without a per-row loop (no MAX_PREDICATE_ROWS cap — the
            # 1M-row gross-margin case). The composed ``expr`` (num()-wrapped) remains the
            # per-row fallback for ≤cap frames + the empty-frame probe. div/concat keep the
            # expr-only path. ``_vec`` is consumed by ``derive_column``; it is additive +
            # ignored by any other reader.
            mode = _DERIVE_KINDS.get(kind.strip().lower())
            if mode in ("+", "-", "*") and all(c and numeric_literal(c) is None for c in (left, right)):
                deriv["_vec"] = {"op": mode, "left": left, "right": right}
            return [deriv]
        return []

    # FE single-derivation free-expression shape: {field, expr}.
    field = params.get("field") or params.get("as")
    expr = params.get("expr")
    if isinstance(field, str) and field.strip() and isinstance(expr, str) and expr.strip():
        return [{"as": field.strip(), "expr": expr.strip()}]
    return []


#: Aggregation-shape normalization moved to the pure ``_intake_agg_rules`` module (RC-3
#: SoT, shared with the extractor's canonicalizer). Aliased to the historical private name
#: so this module + ``_intake_build_parts``' re-export + the tests keep importing it here.
from ._intake_agg_rules import normalize_aggregations as _normalize_aggregations  # noqa: F401,E402  (deliberate end-of-module re-export, aliased to historical private name)


def build_transform_skill(
    index: int,
    verb: str,
    params: dict[str, Any],
    description: str,
    *,
    input_refs: list[str],
    upstream_input_types: dict[str, str],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    """A buildable transform → (skill_spec, node, None) or (None, None, issue).

    Each transform is its own DAG node consuming ``input_refs`` and declaring typed inputs."""
    skill_id = f"transform_{index}_{verb}"
    out_name = f"{skill_id}_out"
    op_id = f"op_{verb}_{index}"

    op, issue = _build_transform_op(op_id, verb, params or {}, input_refs)
    if issue is not None:
        return None, None, issue

    # Keep the semantic verb for persona selection; shared op_to_skill owns wrapping.
    skill_type = _OP_KIND_TO_SKILL_TYPE.get(op["kind"], "transform")
    task = (description.strip() or f"Bước {verb}")[:120]
    spec, node = op_to_skill(
        skill_id,
        op,
        skill_type=skill_type,
        op_label=verb,
        mission=description.strip() or f"Thực hiện phép '{verb}'.",
        node_desc=task,
        input_refs=input_refs,
        upstream_types=upstream_input_types,
        out_name=out_name,
        node_type="transform",
    )
    return spec, node, None


__all__ = [
    "build_transform_skill",
    "_build_transform_op",
    "transform_param_issues",
    "_as_list",
    "_normalize_derivations",
    "_normalize_aggregations",
    "_OP_KIND_TO_SKILL_TYPE",
]
