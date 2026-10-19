"""Front-door CONTRACT VALIDATOR for a built WorkflowDefinition (Intake gate, R-04).

A single, pure, deterministic, fail-closed function — ``contract_validate`` — that
makes an invalid team *impossible to publish/activate*. It catches, AT THE GATE
(not silently at run time), the four defect classes that the week-of-bugs trace
(``wf_7c3a1adf-2f4`` / ``wf_c2810450-7fc``) confirmed leak through to a failed run:

  1. ORPHAN_NODE        — a spec'd step with no incoming edge AND whose output no
                          downstream step references (``${ref}`` / ``input_ref``).
  2. UNRESOLVED_REF     — a step input / op ``input_ref`` / ``${ref}`` not produced
                          upstream and not a declared run input.
  3. MISSING_OP_PARAM   — a required op param absent for its kind
                          (merge mode=join → ``join_key``; aggregate → ``group_by``
                          + ``aggregations``; reconcile → ``left_ref`` + ``right_ref``).
  4. UNDECLARED_SESSION — a portal / recording-fetch op whose required login session
                          (from ``derive_required_sessions``) is not declared / bound.

It operates on the SAME structures the executor consumes — a built
``WorkflowDefinition`` dict ``{steps[], inputs[]}`` whose steps carry
``config.skill_spec`` (operations/inputs/outputs) and ``depends_on`` — so a green
contract means the executor's own resolution (``interpreter._resolve_data`` +
``_wire_inputs``) cannot fail on these classes. It NEVER mutates its input and
NEVER calls an LLM / does I/O.

Public surface (for the wiring lane / activate gate)::

    contract_validate(definition: dict, *, required_sessions: list | None = None)
        -> list[dict]   # each issue: {code, severity, where, message, detail, param}

An EMPTY list means the contract holds. A non-empty list is a fail-closed gate
result: the caller (activate / publish) must refuse and surface every issue. The
issue ``code`` is one of the four constants above; ``severity`` is ``"error"`` for
all gate-blocking findings (kept as a field so a future advisory class can be
``"warn"`` without a signature change).

USER-FACING vs DEV text (Issue-1 humanization). Every issue carries TWO message fields:
``message`` (FRIENDLY VIETNAMESE — what the IntakePanel checklist + ``/intake/confirm``
surface; NO op-param names / ${refs} / <op>.output / skill_ids; keyed by ``(code, param)``via :func:`humanize_issue`) and ``detail`` (the TECHNICAL English string devs need in logs
— NEVER shown to the end user). ``param`` records WHICH structural param was missing so the
humanizer gives precise "chọn cột khớp" / "chọn 2 bảng" guidance, deterministically.
"""

from __future__ import annotations

import re
from typing import Any

# R-05 no-silent detector — the SAME pure predicate the map_intake readiness mirror
# reuses (one SoT, no drift). Re-exported below so existing importers keep reading
# ``is_unrefined_noop_op`` / ``op_provenance`` / ``_is_unrefined_noop_op`` from here.
from ._contract_noop import (
    is_unrefined_noop_op,
    needs_refinement_issues,
    op_provenance,
)
from ._contract_noop import is_unrefined_noop_op as _is_unrefined_noop_op
# UNDECLARED_SESSION check (the <500-LOC split). The issue-builder + code are passed in,
# so this import direction carries no cycle (``_contract_session`` imports nothing here).
from ._contract_session import session_issues
# Group-key silent-drop guard (D2): the deterministic "this aggregate is MEANT to group"
# predicate. ``group_key_reconcile`` is a leaf (imports only intake_schema + work_chain), so
# this edge is one-way + cycle-free.
from .group_key_reconcile import spec_grouping_intent
# De Morgan complement-overlap guard (cross-step): two ``keep_rows`` filters meant to
# partition the same input that OVERLAP (both match=any negations) → error rows leak into
# the compute branch. ``filter_complement_check`` is a stdlib-only leaf (imports nothing
# from ``ai/``), so this edge is one-way + cycle-free.
from .filter_complement_check import filter_complement_issues

# Deliberate re-exports: this module is the facade existing importers read these noop
# detectors from (see docstring above + ``test_teams_unified_flow_be.py`` which imports
# ``is_unrefined_noop_op`` / ``op_provenance`` FROM here). Declared so they are kept.
__all__ = [
    "is_unrefined_noop_op",
    "_is_unrefined_noop_op",
    "op_provenance",
]

# ── Issue codes (stable identifiers — the wiring lane / FE checklist keys on these)
CODE_ORPHAN_NODE = "ORPHAN_NODE"
CODE_UNRESOLVED_REF = "UNRESOLVED_REF"
CODE_MISSING_OP_PARAM = "MISSING_OP_PARAM"
CODE_UNDECLARED_SESSION = "UNDECLARED_SESSION"
#: P0-A: a present op param that names a column ABSENT from the KNOWN sampled header. Only
#: fires when ``known_columns`` is supplied (the real header IS known) — without a sample we
#: cannot judge, so the old "defer to dry-run" stance still holds for an unknown header.
CODE_COLUMN_NOT_IN_SAMPLE = "COLUMN_NOT_IN_SAMPLE"
#: teams-unified-flow R-05 (OQ-5, HARD no-silent gate): a SYNTHESIZED no-op placeholder op
#: that the user has NOT refined — a detect/transform op whose ONLY effect is a no-op
#: predicate (``expr: True`` / ``expr: False`` from ``_synth_params`` / the operation
#: synthesizer's ``needs_detail`` marker). Previously this only raised a warning in the v2
#: builder UI (legacy ``services/ui``, not ported) so a chain could read "sẵn sàng" then
#: run a no-op. It is now a
#: BLOCKING gate issue: the team cannot activate until the placeholder is refined into a
#: real predicate (or removed). An explicit, logged override can bypass it (see
#: ``contract_validate(allow_unrefined=...)``) — default is BLOCK.
CODE_NEEDS_REFINEMENT = "NEEDS_REFINEMENT"

#: De Morgan complement-overlap (cross-step): two ``keep_rows`` filters reading the SAME
#: input whose conditions are element-wise NEGATIONS but BOTH use ``match=any`` (OR). The
#: complement of an OR-filter must be AND — two OR negations OVERLAP, so the error/QC rows
#: leak into the valid/compute branch and the aggregate over-counts. A cross-step
#: (not single-op) structural defect; build-HARD (see ``spec_workflow._BUILD_HARD_CONTRACT_CODES``).
CODE_FILTER_COMPLEMENT_OVERLAP = "FILTER_COMPLEMENT_OVERLAP"

#: SILENT-WRONG guard (go-live hardening): an op param still carries an UNFILLED user-
#: parameter PLACEHOLDER of the form ``<PARAM:...>`` (e.g. a ``keep_rows`` condition
#: ``value: "<PARAM:Năm sinh>"``). No producer surfaces it as a run input and NO runtime
#: seam substitutes it — the op would compare against the literal placeholder string and
#: silently produce a WRONG result. Build-HARD: refuse to publish until the step is given a
#: concrete value/column (or the parameter is wired as a real run input — see the B0+B1
#: user-parameter feature). The token vocabulary is intentionally NARROW (``<PARAM:...>``)
#: so it can never false-positive on an expression predicate that uses ``<`` / ``>``.
CODE_UNFILLED_PARAM = "UNFILLED_PARAM"

SEVERITY_ERROR = "error"

#: An UNFILLED user-parameter placeholder the intake/synth left in an op param. Deliberately
#: requires the ``PARAM:`` marker inside the angle brackets so a comparison expression
#: (``x < 0 … y > 0``) can never match. Case-insensitive on the ``PARAM`` keyword.
_PARAM_PLACEHOLDER = re.compile(r"<\s*PARAM\s*:[^<>]*>", re.IGNORECASE)

# A RUN-INPUT / blackboard reference is ``${name}`` or ``${a.b}``. We extract the
# leading identifier (``name`` / ``a``) — the dotted suffix is an op-output facet
# resolved from the same producer, so the producer identity is the head token.
_REF = re.compile(r"\$\{\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\}")


# ── Friendly Vietnamese mapping (Issue-1) ────────────────────────────────────────
# The END-USER (an accountant) reads ``message``; the dev reads ``detail``. The map is
# keyed by ``code`` and, for a MISSING_OP_PARAM, the specific missing ``param`` — so a
# "join needs join_key" becomes "Bước gộp cần chọn cột để khớp (join key)", never the raw
# "merge mode=join requires 'join_key'". No op-param names / ${refs} / <op>.output / skill
# ids ever reach this text. ``None`` param falls back to the per-code default.
_FRIENDLY_MISSING_PARAM: dict[str, str] = {
    "join_key": "Bước gộp cần chọn cột để khớp (join key) giữa hai bảng.",
    "group_by": "Bước nhóm cần chọn cột để nhóm và phép tính tổng hợp.",
    "aggregations": "Bước nhóm cần chọn cột nhóm + phép tính (ví dụ: cộng tiền).",
    "left_ref": "Bước đối soát cần chọn 2 bảng dữ liệu để so sánh.",
    "right_ref": "Bước đối soát cần chọn 2 bảng dữ liệu để so sánh.",
}

_FRIENDLY_BY_CODE: dict[str, str] = {
    CODE_MISSING_OP_PARAM: "Một bước xử lý còn thiếu lựa chọn bắt buộc — hãy mở bước đó và điền đủ.",
    CODE_UNRESOLVED_REF: "Có bước chưa nhận đúng dữ liệu đầu vào — thứ tự các bước hoặc nguồn dữ liệu chưa đúng.",
    CODE_ORPHAN_NODE: "Có một bước chưa được nối vào luồng — hãy nối nó vào bước trước/sau hoặc bỏ bước đó.",
    CODE_UNDECLARED_SESSION: "Nguồn lấy từ cổng cần khai báo phiên đăng nhập — hãy dạy đăng nhập một lần cho cổng này.",
    CODE_COLUMN_NOT_IN_SAMPLE: "Có bước tham chiếu tới cột không có trong file mẫu — hãy chọn lại đúng tên cột thật trong dữ liệu.",
    CODE_NEEDS_REFINEMENT: "Có một bước AI mới dựng khung, chưa rõ điều kiện thật — hãy mở bước đó và điền điều kiện/cột cụ thể trước khi kích hoạt.",
    CODE_FILTER_COMPLEMENT_OVERLAP: "Hai bước lọc cùng đọc một nguồn và là phủ định của nhau nhưng đều dùng “bất kỳ điều kiện” (OR) nên giao nhau — dòng lỗi sẽ lọt sang nhánh hợp lệ và bị tính trùng. Bước giữ dòng hợp lệ (phần bù) cần dùng “tất cả điều kiện” (AND).",
    CODE_UNFILLED_PARAM: "Có một bước còn để trống giá trị tham số (còn ký hiệu <PARAM:…> chưa điền) — hãy mở bước đó và nhập giá trị/chọn cột cụ thể trước khi kích hoạt.",
}

#: A safe last-resort friendly line (a code we did not anticipate).
_FRIENDLY_FALLBACK = "Cấu hình luồng chưa hợp lệ — hãy kiểm tra lại các bước."


def humanize_issue(code: str, param: str | None = None) -> str:
    """Map a contract issue ``(code, param)`` to a FRIENDLY Vietnamese line an accountant
    understands — NO op-param names / ${refs} / <op>.output / skill ids. Deterministic +
    pure: the single source of user-facing intake-issue text (reused by the routes
    boundary humanizer so the checklist + the confirm issues never diverge)."""
    if code == CODE_MISSING_OP_PARAM and param:
        msg = _FRIENDLY_MISSING_PARAM.get(param)
        if msg:
            return msg
    return _FRIENDLY_BY_CODE.get(code, _FRIENDLY_FALLBACK)


def _issue(
    code: str,
    where: str,
    message: str,
    severity: str = SEVERITY_ERROR,
    *,
    param: str | None = None,
) -> dict:
    """Build one issue row carrying BOTH the friendly user text (``message``) and the
    technical dev text (``detail``). ``message`` is the humanized VI line (FE-rendered);
    ``detail`` is the original technical English (op params / ${refs}) kept for logs +
    a dev panel; ``param`` records the specific missing structural param when known."""
    row = {
        "code": code,
        "severity": severity,
        "where": where,
        "message": humanize_issue(code, param),
        "detail": message,
    }
    if param:
        row["param"] = param
    return row


def _ref_head(ref: Any) -> str | None:
    """Head identifier of a ``${name}`` / ``${a.b}`` / bare ``name`` reference.

    Returns ``None`` for a non-string or a non-reference value. A bare string (an
    op ``input_ref`` is stored bare, e.g. ``"portal_raw"``) is taken whole (its head
    token before any dot)."""
    if not isinstance(ref, str):
        return None
    s = ref.strip()
    if not s:
        return None
    m = _REF.fullmatch(s)
    token = m.group(1) if m else s
    # head token before the first dot (``op_id.output`` → ``op_id``)
    return token.split(".", 1)[0] or None


def _iter_refs(value: Any) -> list[str]:
    """Every reference head in a value that may be a str, a list of str, or a dict
    of str values (the wired ``step.inputs`` map). Deterministic order."""
    heads: list[str] = []
    if isinstance(value, str):
        h = _ref_head(value)
        if h:
            heads.append(h)
    elif isinstance(value, (list, tuple)):
        for v in value:
            heads.extend(_iter_refs(v))
    elif isinstance(value, dict):
        for v in value.values():
            heads.extend(_iter_refs(v))
    return heads


def _embedded_refs(value: Any) -> list[str]:
    """Every ``${...}`` reference embedded ANYWHERE inside a (possibly larger)
    string — used for wired ``step.inputs`` values like ``"${a} - ${b}"``. A plain
    bare token is NOT a ref here (only ``${...}`` syntax), because a free-text param
    must not be mistaken for a dependency."""
    heads: list[str] = []
    if isinstance(value, str):
        for m in _REF.finditer(value):
            head = m.group(1).split(".", 1)[0]
            if head:
                heads.append(head)
    elif isinstance(value, (list, tuple)):
        for v in value:
            heads.extend(_embedded_refs(v))
    elif isinstance(value, dict):
        for v in value.values():
            heads.extend(_embedded_refs(v))
    return heads


def _op_required_param_issues(op: dict, where: str, *, grouping_intent: bool = False) -> list[dict]:
    """MISSING_OP_PARAM — the required params per op kind that the operation
    implementation raises ``OperationError`` on when absent. Mirroring those exact
    contracts (merge.py / aggregate.py / reconcile.py) so the gate fails LOUD here
    instead of at run.

    Only flags a param as MISSING when it is absent or empty. A present-but-wrong value
    (a join_key naming a column that doesn't exist) WAS deferred to a dry-run here — but
    for a portal/fetch team the dry-run never replays the fetch, so that deferral left a
    phantom-column chain "ready". P0-A closes that: when the REAL sampled header is known
    (``known_columns`` passed to :func:`contract_validate`), a present-but-absent column is
    reported as ``COLUMN_NOT_IN_SAMPLE`` (see ``_column_fidelity_issues``); without a known
    header the deferral still holds (we cannot judge a column we have not sampled).

    ``grouping_intent`` (group-key silent-drop guard, D2): when True the owning skill is MEANT
    to group per a key (its mission/description says so — :func:`spec_grouping_intent`), so a
    present-but-EMPTY ``group_by`` is NOT a legal global aggregation but a DROPPED key that
    would silently emit ONE global-sum row. Flag it MISSING (fail loud). When False (the
    default, and for a global-total agg) an explicitly-empty ``group_by`` stays legal — no
    false-block."""
    issues: list[dict] = []
    kind = op.get("kind")
    params = op.get("params") if isinstance(op.get("params"), dict) else {}

    def _absent(key: str) -> bool:
        v = params.get(key)
        # ``0`` / ``False`` are not valid for any of these structural params; an
        # empty list / empty string is "missing" (the op raises on it too).
        return v is None or v == "" or v == [] or v == {}

    if kind == "merge":
        # A join needs EITHER a symmetric ``join_key`` OR an asymmetric ``left_on``+
        # ``right_on`` pair (DIFFERENT key names per side, e.g. Số RSA ↔ OrderCode). Only
        # flag the gap when BOTH ways are absent (merge.py raises on exactly that case).
        # A ``union`` merge validates its ``union_columns`` at the schema layer.
        if params.get("mode") == "join" and _absent("join_key") and not (
            not _absent("left_on") and not _absent("right_on")
        ):
            issues.append(_issue(
                CODE_MISSING_OP_PARAM, where,
                "merge mode=join requires 'join_key'",
                param="join_key",
            ))
    elif kind == "aggregate":
        # aggregate.py: group_by must be a list (may be empty for a global agg) AND
        # aggregations must be a non-empty list. Treat a MISSING group_by key as the
        # gap (an explicitly-empty group_by list is a legal global aggregation)...
        if "group_by" not in params:
            issues.append(_issue(
                CODE_MISSING_OP_PARAM, where,
                "aggregate requires 'group_by' (a list; may be empty for a global aggregation)",
                param="group_by",
            ))
        elif grouping_intent and _absent("group_by"):
            # ...UNLESS the skill is MEANT to group (mission/description wording): a
            # present-but-EMPTY group_by would then silently collapse per-group output into
            # ONE global-sum row (the group-key silent-drop defect). Fail loud, reusing the
            # SAME friendly group_by line. After the activate-time D1 auto-reconcile from the
            # intake SoT, a still-empty group_by here means there is NO key to restore — so a
            # group meant to group cannot publish silently wrong.
            issues.append(_issue(
                CODE_MISSING_OP_PARAM, where,
                "aggregate is meant to group per a key (per-group intent in the skill "
                "mission/description) but group_by is empty — it would silently emit a "
                "single global-sum row instead of one row per group",
                param="group_by",
            ))
        if _absent("aggregations"):
            issues.append(_issue(
                CODE_MISSING_OP_PARAM, where,
                "aggregate requires a non-empty 'aggregations' list",
                param="aggregations",
            ))
    elif kind == "reconcile":
        if _absent("left_ref"):
            issues.append(_issue(
                CODE_MISSING_OP_PARAM, where,
                "reconcile requires 'left_ref'",
                param="left_ref",
            ))
        if _absent("right_ref"):
            issues.append(_issue(
                CODE_MISSING_OP_PARAM, where,
                "reconcile requires 'right_ref'",
                param="right_ref",
            ))
    return issues


def _unfilled_param_issues(op: dict, where: str) -> list[dict]:
    """UNFILLED_PARAM — the op still carries an unfilled ``<PARAM:...>`` user-parameter
    placeholder in its ``params`` (recursively: a ``keep_rows`` condition value, a rule,
    a nested list). No producer surfaces it and no runtime seam substitutes it, so the op
    would compare against the literal placeholder text and silently produce a WRONG
    result. One issue per op (dedup); pure; [] when clean. The ``<PARAM:...>`` token is
    NARROW by design so an expression predicate using ``<`` / ``>`` never false-matches."""
    params = op.get("params")
    if not isinstance(params, dict):
        return []
    stack: list[Any] = [params]
    while stack:
        v = stack.pop()
        if isinstance(v, str):
            if _PARAM_PLACEHOLDER.search(v):
                return [_issue(
                    CODE_UNFILLED_PARAM, where,
                    "op param contains an unfilled <PARAM:...> placeholder "
                    "(no run input / runtime substitution resolves it)",
                )]
        elif isinstance(v, dict):
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
    return []


def _op_param_scalar_ref_heads(op: dict) -> list[str]:
    """Every ``${ref}`` head embedded in an op's ``params`` VALUES — EXCLUDING the data-ref
    keys (``input_ref``/``left_ref``/``right_ref``) which are validated as frame refs
    elsewhere. Used to catch a DANGLING ``${param}`` (a B0 run-time user parameter whose
    matching run-input was never declared, or a typo) that would otherwise reach the op as
    the literal ``${name}`` and run silently wrong."""
    params = op.get("params")
    if not isinstance(params, dict):
        return []
    heads: list[str] = []
    for k, v in params.items():
        if k in ("input_ref", "left_ref", "right_ref"):
            continue
        heads.extend(_embedded_refs(v))
    return heads


def _op_input_ref_heads(op: dict) -> list[str]:
    """Every ref head an op consumes: its ``input_ref`` (str / list) PLUS, for a
    reconcile, its ``left_ref`` / ``right_ref`` (which live in ``params`` and ARE the
    op's real inputs — the interpreter resolves them, not ``input_ref``)."""
    heads: list[str] = []
    heads.extend(_iter_refs(op.get("input_ref")))
    if op.get("kind") == "reconcile":
        params = op.get("params") if isinstance(op.get("params"), dict) else {}
        for key in ("left_ref", "right_ref"):
            h = _ref_head(params.get(key))
            if h:
                heads.append(h)
    return heads


def _spec_of(step: dict) -> dict | None:
    spec = (step.get("config") or {}).get("skill_spec")
    return spec if isinstance(spec, dict) else None


def contract_validate(
    definition: dict,
    *,
    required_sessions: list[dict] | None = None,
    known_columns: list[str] | None = None, source_columns: dict[str, Any] | None = None,
    allow_unrefined: bool = False,
) -> list[dict]:
    """Validate a built ``WorkflowDefinition`` against the intake CONTRACT.

    Returns a deterministic list of issues (empty ⇒ the contract holds). Pure: never
    mutates ``definition`` and never does I/O. Fail-closed: any structurally ambiguous
    construct is reported, not assumed valid.

    ``allow_unrefined`` (R-05 / OQ-5 override): when False (DEFAULT) a synthesized no-op
    placeholder op the user has not refined is reported as a BLOCKING
    ``NEEDS_REFINEMENT`` issue (the HARD no-silent gate). When True the caller has taken
    an EXPLICIT, LOGGED override decision to ship the placeholders as-is, so the
    NEEDS_REFINEMENT class is suppressed — the override path must record that choice (the
    gate never silently bypasses itself; the default is BLOCK).

    ``required_sessions`` is the list of sessions the team has DECLARED / BOUND (the
    same shape ``derive_required_sessions`` returns, keyed by ``recording_id`` /
    ``skill_id``). When omitted, NO recording-fetch session is considered declared, so
    every real (non-pending) recording-fetch op surfaces an UNDECLARED_SESSION issue —
    fail-closed by default.

    ``known_columns`` (P0-A) is the REAL sampled header (union across uploads): an op param
    naming a column absent from the frame THAT op reads is reported ``COLUMN_NOT_IN_SAMPLE``
    (omitted/empty ⇒ the header is unknown, so nothing is judged). ``source_columns``
    (TD-0568) maps a ROOT ref → that source's real header, letting the per-FRAME walk state a
    reshape exactly; without it a multi-root reconcile degrades to the permissive union.
    """
    issues: list[dict] = []
    if not isinstance(definition, dict):
        return [_issue(
            CODE_UNRESOLVED_REF, "definition",
            "definition is not a dict — cannot validate contract",
        )]

    steps = definition.get("steps")
    steps = steps if isinstance(steps, list) else []

    # ── Producer index: every output name a step DECLARES (executor flattens step
    # outputs into ctx.vars by name) + the step id itself (a downstream ${ref} may
    # name the producing step). Also collect each step's declared skill inputs.
    produced_names: set[str] = set()  # downstream-resolvable output names
    step_ids: set[str] = set()
    for step in steps:
        if not isinstance(step, dict):
            continue
        sid = step.get("id")
        if sid:
            step_ids.add(sid)
        spec = _spec_of(step)
        if spec:
            for out in spec.get("outputs") or []:
                if isinstance(out, dict) and out.get("name"):
                    produced_names.add(out["name"])

    # Declared RUN-LEVEL inputs (the values the user supplies on the run form).
    run_input_names: set[str] = set()
    for inp in definition.get("inputs") or []:
        if isinstance(inp, dict) and inp.get("name"):
            run_input_names.add(inp["name"])

    # Anything a downstream ${ref} can legally resolve to.
    resolvable = produced_names | run_input_names | step_ids

    # ── Downstream consumption set: every ref head consumed by ANY step's wired
    # inputs (${ref}) — used by the orphan check to know whether a step's output is
    # referenced by someone.
    consumed_heads: set[str] = set()
    for step in steps:
        if not isinstance(step, dict):
            continue
        consumed_heads.update(_embedded_refs(step.get("inputs")))

    for step in steps:
        if not isinstance(step, dict):
            continue
        sid = step.get("id") or "<unknown>"
        where = f"step:{sid}"
        spec = _spec_of(step)
        depends_on = step.get("depends_on") or []
        if not isinstance(depends_on, list):
            depends_on = []

        # ── UNRESOLVED_REF (a): wired step.inputs (${ref}) must resolve to a produced
        # output, a run input, or a producing step id.
        for raw in (step.get("inputs") or {}).values() if isinstance(step.get("inputs"), dict) else []:
            for head in _embedded_refs(raw):
                if head not in resolvable:
                    issues.append(_issue(
                        CODE_UNRESOLVED_REF, where,
                        f"input reference ${{{head}}} is not produced by any upstream "
                        f"step output and is not a declared run input",
                    ))

        if spec:
            # In-skill producers: the declared skill inputs (wired to ${ref}) + each
            # op's id (and ``op_id.output``). The interpreter seeds the namespace with
            # exactly these (interpreter.py:193,217-218), so an op input_ref resolves
            # iff its head is one of them.
            local_inputs = {
                i.get("name") for i in (spec.get("inputs") or [])
                if isinstance(i, dict) and i.get("name")
            }
            op_ids: set[str] = set()
            operations = spec.get("operations") or []
            # Group-key silent-drop guard (D2): does this skill MEAN to group per a key
            # (mission/title/op-description wording)? Computed ONCE per spec; an aggregate op
            # with an empty group_by under this intent fails loud below (a global-total agg —
            # no wording — keeps its legal empty group_by).
            grouping_intent = spec_grouping_intent(spec, extra_text=str(step.get("title") or ""))

            # ── UNRESOLVED_REF (b): op input_ref / reconcile left_ref+right_ref must
            # resolve to a declared skill input OR a PRIOR op output (same-skill
            # blackboard). Forward refs (an op consuming a later op) are unresolved.
            for op in operations:
                if not isinstance(op, dict):
                    continue
                op_where = f"{where}:op:{op.get('id') or op.get('kind') or '?'}"
                for head in _op_input_ref_heads(op):
                    if head not in local_inputs and head not in op_ids:
                        issues.append(_issue(
                            CODE_UNRESOLVED_REF, op_where,
                            f"op input reference {head!r} is neither a declared skill "
                            f"input nor a prior operation output in this skill",
                        ))
                # ── MISSING_OP_PARAM
                issues.extend(_op_required_param_issues(op, op_where, grouping_intent=grouping_intent))
                # ── UNFILLED_PARAM: a still-unfilled <PARAM:...> placeholder in the op
                # params → silent-wrong at run. Build-HARD (see spec_workflow).
                issues.extend(_unfilled_param_issues(op, op_where))
                # ── UNRESOLVED_REF (d): a DANGLING ${param} in a filter/detect op's params
                # (B0 user-parameter refs). A ${name} value must resolve to a declared skill
                # input (the surfaced run-input), a prior op output, a run input, or an
                # upstream producer — else it reaches the op as the literal "${name}" and runs
                # silently wrong. Scoped to transform/detect (the B0 comparison-value targets)
                # so a prompt-templating op (llm_generate ${blackboard} refs) is never
                # false-flagged.
                if op.get("kind") in ("transform", "detect"):
                    for head in _op_param_scalar_ref_heads(op):
                        if head not in local_inputs and head not in op_ids and head not in resolvable:
                            issues.append(_issue(
                                CODE_UNRESOLVED_REF, op_where,
                                f"op parameter reference ${{{head}}} resolves to no declared "
                                f"input/parameter, prior op output, or run input",
                            ))
                # Register this op's id AFTER its own refs are checked (no self/forward).
                oid = op.get("id")
                if oid:
                    op_ids.add(oid)

            # ── UNRESOLVED_REF (c): a declared skill input that the build wired but
            # whose name is neither produced upstream nor a run input is a dangling
            # contract. _wire_inputs leaves such a name as ${name} → the interpreter
            # fail-closes at run. Catch it at the gate.
            for iname in sorted(n for n in local_inputs if n):
                wired = (step.get("inputs") or {}).get(iname) if isinstance(step.get("inputs"), dict) else None
                # The build records the resolved ${ref}; if absent fall back to the name.
                heads = _embedded_refs(wired) if wired else [iname]
                for head in heads:
                    if head not in resolvable:
                        issues.append(_issue(
                            CODE_UNRESOLVED_REF, where,
                            f"skill input {iname!r} resolves to ${{{head}}} which is not "
                            f"produced upstream and is not a declared run input",
                        ))

        # ── ORPHAN_NODE: a step with NO incoming edge AND whose declared output no
        # downstream step references. A single-step workflow is legitimately
        # source-and-sink, so skip the orphan check when there is exactly one step.
        if len(steps) > 1 and not depends_on:
            out_names = set()
            if spec:
                out_names = {
                    o.get("name") for o in (spec.get("outputs") or [])
                    if isinstance(o, dict) and o.get("name")
                }
            # The step id can also be the ${ref} head some downstream consumes.
            produces = (out_names | {step.get("id")}) - {None}
            if not (produces & consumed_heads):
                issues.append(_issue(
                    CODE_ORPHAN_NODE, where,
                    f"step {sid!r} has no incoming edge and its output is referenced "
                    f"by no downstream step (orphan node — it cannot hand off work)",
                ))

    # ── NEEDS_REFINEMENT (R-05 / OQ-5 HARD no-silent gate): a synthesized no-op placeholder
    # op the user has NOT refined would run as a no-op while readiness says "sẵn sàng" (the
    # audit-P2 silent-green class). Promote it from an FE-only warning to a BLOCKING gate
    # issue, UNLESS the caller takes an explicit, logged override (``allow_unrefined``).
    if not allow_unrefined:
        issues.extend(needs_refinement_issues(
            steps, spec_of=_spec_of, make_issue=_issue, code=CODE_NEEDS_REFINEMENT,
        ))

    # ── FILTER_COMPLEMENT_OVERLAP (De Morgan guard, CROSS-STEP): two ``keep_rows`` filters
    # reading the SAME input whose conditions are element-wise NEGATIONS but BOTH use
    # ``match=any`` (OR) OVERLAP — the error/QC rows leak into the valid/compute branch and
    # the aggregate silently OVER-counts (the run_bf63bb34b08a4aa1 cost-double-count). The
    # complement of an OR-filter must be AND; this fails loud so a future team that wires the
    # split with OR/OR cannot publish silently wrong. Deterministic + conservative: fires
    # ONLY on a true negated pair (≥2 conditions, both OR, same producer) — a legitimate
    # standalone OR filter, or the correct A=any/B=all complement, is never flagged. Lives in
    # ``filter_complement_check`` (a stdlib-only leaf); fed ``_issue`` so the row shape
    # matches, with a dynamic step-named friendly message.
    issues.extend(filter_complement_issues(
        steps, make_issue=_issue, code=CODE_FILTER_COMPLEMENT_OVERLAP,
    ))

    # ── UNDECLARED_SESSION: every recording-fetch op that NEEDS a bound login session
    # (derive_required_sessions) must have that session declared/bound. A PENDING
    # recording (still a sentinel) is "needs teaching", not "undeclared session" — the
    # teach gate owns it, so it is not reported here. Logic lives in ``_contract_session``
    # (the <500-LOC split); ``_issue`` is passed in so the issue shape is identical.
    issues.extend(session_issues(
        definition, required_sessions, make_issue=_issue, code=CODE_UNDECLARED_SESSION,
    ))

    # ── COLUMN_NOT_IN_SAMPLE (P0-A + TD-0568): an op references a column the frame IT READS
    # does not carry — judged per FRAME (``_intake_column_flow``) with the chain-wide union as
    # the per-op fail-open fallback. Only when ``known_columns`` is supplied (else the header
    # is unknown and the old defer-to-dry-run stance holds). The check lives in
    # ``intake_column_check`` so the FE soft-warn, readiness gate + this gate never diverge.
    if known_columns:
        from services.runtime.ai.intake_column_check import column_fidelity_contract_issues

        issues.extend(column_fidelity_contract_issues(
            steps, known_columns, make_issue=_issue, source_columns=source_columns,
            code=CODE_COLUMN_NOT_IN_SAMPLE))

    return issues
