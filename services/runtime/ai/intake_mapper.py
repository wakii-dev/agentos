"""Intake mapper — element → system primitive (R-02), DETERMINISTIC (no LLM).

Spec: ``docs/specs/teams-new-intake-mapping-layer.html`` (R-02 explicit mapping +
assessment, R-07 map-or-refuse). This is **Lane B1**: turn a validated
``IntakeSchema`` (what the constrained extractor filled — see ``intake_schema.py``)
into a :class:`MappedProposal` — one ``mapped[]`` entry per extracted element,
``unmapped[]`` seeds for anything we cannot build today, and a ``readiness``
verdict.

Mapping is deterministic: LLMs extract; closed registry rules choose primitives.
This keeps the map-or-refuse gate HONEST: a verb the
engine cannot run is surfaced as ``unknown`` + ``needs_capability``, never silently
emitted as a runnable op (the very bug class this layer exists to kill).

Map rules (R-02):

* ``source.kind`` → source primitive::

      portal → portal-fetch        (needs_session — teach-once browser replay)
      file   → upload              (form_upload / file-upload)
      folder → upload              (folder upload, glob match)
      email  → email-trigger       NOT BUILT → unknown / needs_capability
      api    → api-fetch

* ``transform.op`` → run-time op primitive **iff the op exists** in
  ``services/runtime/operations`` (``merge`` / ``aggregate`` / ``reconcile`` /
  ``transform``)::

      join      → merge
      merge     → merge
      group     → aggregate
      filter    → transform
      reconcile → reconcile
      derive    → derive_column  (add computed columns — the đối-soát DERIVE step,
                                  e.g. CL = Tien_x - Tien_y, BEFORE the filter)
      pivot     → pivot          (pandas pivot_table → flattened cross-tab)

  ``derive`` and ``pivot`` are now BUILT (the ``derive_column`` / ``pivot`` ops),
  so they map to a real primitive.  The map-or-refuse gate still fires for any verb
  whose op the live registry does NOT have (``primitive is None or primitive not in
  KNOWN_OP_KINDS``) — that honesty check is what keeps R-07 self-correcting.

* each ``transform`` cluster → a sensible ``skill_type`` from the live catalog
  (``mapping``-by-op: merge/aggregate→``transform``, reconcile→``reconcile``).

Every mapping carries a ``confidence`` (0..1) and a one-line **vi** rationale.
Unknowns get ``confidence == 0`` (validator invariant).  A non-empty ``unmapped[]``
forces ``readiness.ok == False`` (map-or-refuse: you cannot be ready while a
requirement is unsupported).

Output is validated with :func:`validate_mapped_proposal` before return (fail-loud
on an internally-inconsistent proposal — a self-check, not user input).

Deterministic, no I/O.  Safe to import from the mapper lane, the gate, and tests.
"""
from __future__ import annotations
from typing import Any

from ._intake_retention import map_outputs, map_retentions, order_mappings

from .intake_schema import (
    KNOWN_SKILL_TYPES,
    KNOWN_OP_KINDS,
    TRANSFORM_OP_TO_PRIMITIVE,
    multi_source_join_issue,
    validate_mapped_proposal,
)

# ── Source-kind → source primitive ──────────────────────────────────────────────
#
# Each value is (primitive_label, needs_capability_or_None). A None capability ⇒
# the source kind is buildable today; a non-None capability ⇒ map-or-refuse (the
# connector is not built — surfaced as unknown + an unmapped[] seed).

#: ``email`` source needs a connector that does not exist yet (R-07 / spec
#: "Out of scope": email-trigger connector). Everything else is buildable.
_SOURCE_KIND_TO_PRIMITIVE: dict[str, tuple[str, str | None]] = {
    "portal": ("portal-fetch", None),   # teach-once browser replay + session
    "file": ("upload", None),           # form_upload of a single file
    "folder": ("upload", None),         # form_upload of a folder (glob match)
    "email": ("email-trigger", "email-trigger"),  # NOT BUILT → refuse
    "api": ("api-fetch", None),
}

#: Transform verbs explicitly map-or-refused regardless of the registry. EMPTY now
#: that ``derive`` (→ ``derive_column``) and ``pivot`` (→ ``pivot``) are built — the
#: honesty gate below (``primitive is None or primitive not in KNOWN_OP_KINDS``) is
#: the single, self-correcting refusal path. Kept as the seam to hard-refuse a verb
#: in future without touching the gate logic.
_REFUSED_TRANSFORM_VERBS: frozenset[str] = frozenset()

#: Run-time op kind → the skill-type that runs it (catalog SoT, R-02 "step → {skill-type}").
_OP_KIND_TO_SKILL_TYPE: dict[str, str] = {
    "merge": "transform",         # join/merge → a transform-skill_type skill
    "aggregate": "transform",     # group-by-sum → transform skill_type
    "transform": "transform",     # row/column rules → transform skill_type
    "derive_column": "transform", # add computed columns → transform skill_type
    "pivot": "transform",         # cross-tab → transform skill_type
    "unpivot": "transform", "interval_continuity": "transform", "comment_staleness": "transform", "requester_version": "transform", "actor_readiness": "transform", "target_readiness": "transform", "path_template_lookup": "transform", "plan_time_slices": "transform", "file_protection": "transform", "clock_now": "transform",  # clock_now: system time (#3343) · melt · date continuity · WF-W1-03 stale-ticket (#1751) · actor PAT readiness (ams-w1-03-monitor-pat-auto) · path template (ams-log-trace-worker T-2b) · time slices (ams-log-trace-multi-chain T-9) · file password check (#2763)
    "reconcile": "reconcile",     # keyed-tolerant 3-bucket diff → reconcile skill_type
    "fetch": "fetch", "detect": "detect", "read_ref": "fetch", "write_ref": "fetch",  # read_ref, interval_*: S2b · write_ref: ams-w7-mail-send T-2
    "report": "report",
    "llm_generate": "narrative",
    "extract": "extractor", "ui_issue_check": "extractor",  # ui_issue_check: vision verdict on a page screenshot (AMS INC-02.3)
    "tool_call": "action",        # MCP write tool → action skill_type (ADR-0073)
    "workflow_call": "action",    # hand off to another workflow → handoff step (ADR-0093)
}

# Confidence tiers (deterministic constants — no fuzzy scoring at authoring time).
_CONF_HIGH = 0.9    # an unambiguous, single-meaning mapping (portal, api, join…)
_CONF_GOOD = 0.85   # buildable but with a small modelling choice (folder, group…)
_CONF_FAIR = 0.7    # buildable but the op is generic / params still needed (filter)
_CONF_NONE = 0.0    # unknown — REQUIRED to be 0 by the validator invariant

# Per-unknown penalty on the headline rollup. An unknown element (one the engine
# cannot build today) genuinely lowers how confident the WHOLE extraction is, but a
# single deferred verb in an otherwise-faithful 6-step chain must not crater the
# headline — so the penalty is a small fixed deduction per unknown, never a product.
_UNKNOWN_ROLLUP_PENALTY = 0.15


def overall_confidence(mapped: list[dict[str, Any]]) -> float:
    """Roll the per-element ``mapped[]`` confidences up to ONE headline score (0..1).

    Why a MEAN, not a product
    -------------------------
    The headline answers "how confident is this extraction overall?" — a
    *representative* question, not a *joint-probability* one. Multiplying the
    per-element confidences (the previous, implicit behaviour) is mathematically
    wrong for that question: a faithful 6-step chain of high-confidence mappings
    ``[0.9, 0.9, 0.85, 0.85, 0.7, 0.7]`` multiplies to ``≈0.25`` purely because it
    has MORE steps — i.e. the more correctly we map a job, the LOWER the headline
    reads. That under-sells a good extraction and pushes the user to abandon to
    manual mode for no reason. The longer a faithful chain gets, the closer a
    product drives toward 0, which is the opposite of the intended signal.

    We use the **arithmetic mean of the KNOWN (non-unknown) element confidences**,
    then subtract a small per-unknown penalty (capped). Properties:

      * A chain of high elements reads HIGH — the example above → mean ``≈0.82``.
      * Honest on the low end — if the elements are genuinely low (e.g. all 0.3),
        the mean is ``0.3`` and the headline reads low.
      * An unknown element drags the headline down a little (``_UNKNOWN_ROLLUP_PENALTY``
        each, total bounded) WITHOUT zeroing it — the buildable part still counts.
      * No elements at all → ``0.0`` (nothing was extracted to be confident about).
      * All elements unknown → ``0.0`` (no known confidence + full penalty).

    Pure + deterministic (no I/O). ``unknown`` entries are pinned to confidence 0
    by the validator invariant, so they are EXCLUDED from the mean (they would
    otherwise double-count as both a 0 in the average AND a penalty) and only the
    bounded penalty reflects them.
    """
    if not mapped:
        return 0.0
    known = [
        float(m.get("confidence") or 0.0)
        for m in mapped
        if isinstance(m, dict) and not m.get("unknown")
    ]
    unknown_count = sum(
        1 for m in mapped if isinstance(m, dict) and m.get("unknown")
    )
    if not known:
        return 0.0
    mean = sum(known) / len(known)
    # Bound the total penalty so a few unknowns dent but never invert the headline.
    penalty = min(_UNKNOWN_ROLLUP_PENALTY * unknown_count, 0.45)
    return round(max(0.0, min(1.0, mean - penalty)), 3)


class MappedProposal:
    """Convenience wrapper around the MappedProposal dict.

    The canonical artifact is the plain dict (what the schema validates and what
    the FE / persistence consume); this class just gives :func:`map_intake` a
    typed return that is also ``dict``-like for callers that want attribute access.
    ``.as_dict()`` is the dict the rest of the system uses.
    """

    __slots__ = ("mapped", "unmapped", "readiness")

    def __init__(
        self,
        mapped: list[dict[str, Any]],
        unmapped: list[dict[str, Any]],
        readiness: dict[str, Any],
    ) -> None:
        self.mapped = mapped
        self.unmapped = unmapped
        self.readiness = readiness

    def as_dict(self) -> dict[str, Any]:
        return {
            "mapped": self.mapped,
            "unmapped": self.unmapped,
            "readiness": self.readiness,
            # Headline "Độ tin cậy" for the WHOLE extraction — a representative MEAN
            # of the per-element confidences (NOT a product, which under-sells a long
            # faithful chain). See overall_confidence() for the rationale.
            "overall_confidence": overall_confidence(self.mapped),
        }


def _mapped_entry(
    *,
    element_ref: str,
    primitive_kind: str,
    primitive: str,
    confidence: float,
    rationale: str,
    unknown: bool,
) -> dict[str, Any]:
    """Build one schema-shaped ``mapped[]`` entry (enforces the unknown⇒conf-0 rule)."""
    return {
        "element_ref": element_ref,
        "primitive_kind": primitive_kind,
        "primitive": primitive,
        # Validator invariant: an unknown entry can have NO confidence in a primitive.
        "confidence": _CONF_NONE if unknown else float(confidence),
        "rationale": rationale,
        "unknown": bool(unknown),
    }


def _map_source(index: int, source: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Map one ``sources[i]`` element → (mapped_entry, optional unmapped_seed).

    An ``output``-role source is the deliverable the flow PRODUCES — it is mapped
    to the ``report``/output primitive, never to a fetch/upload INPUT (mirrors the
    job_analyzer role split so a produced file is never re-requested as an input).
    """
    ref = f"sources[{index}]"
    name = str(source.get("name") or ref)
    kind = source.get("kind")
    role = source.get("role")

    # An OUTPUT source is a deliverable, not an input connector → report primitive.
    if role == "output":
        return (
            _mapped_entry(
                element_ref=ref,
                primitive_kind="skill_type",
                primitive="report",
                confidence=_CONF_HIGH,
                rationale=f"'{name}' là kết quả đầu ra → kỹ năng report xuất file, không phải nguồn đầu vào.",
                unknown=False,
            ),
            None,
        )

    primitive, needs_cap = _SOURCE_KIND_TO_PRIMITIVE.get(str(kind), ("", "unknown-source"))

    if needs_cap is not None:
        # Map-or-refuse: connector not built (e.g. email-trigger). unknown + seed.
        reason = (
            f"Nguồn dạng '{kind}' chưa có connector được xây dựng."
            if kind in {"email"}
            else f"Loại nguồn '{kind}' không nằm trong tập hỗ trợ."
        )
        entry = _mapped_entry(
            element_ref=ref,
            primitive_kind="source",
            primitive="",  # no primitive could be assigned
            confidence=_CONF_NONE,
            rationale=f"'{name}': {reason} Đã gửi yêu cầu bổ sung năng lực.",
            unknown=True,
        )
        seed = {
            "requirement": f"Nguồn '{name}' ({kind})",
            "reason": reason,
            "needs_capability": needs_cap,
        }
        return entry, seed

    # Buildable source. Rationale + confidence per kind.
    if kind == "portal":
        rationale = f"'{name}' là cổng cần đăng nhập → portal-fetch (dạy 1 lần, có phiên)."
        conf = _CONF_HIGH
    elif kind == "folder":
        rationale = f"'{name}' là thư mục nhiều file → upload theo mẫu glob."
        conf = _CONF_GOOD
    elif kind == "api":
        rationale = f"'{name}' là API → api-fetch gọi trực tiếp."
        conf = _CONF_HIGH
    else:  # file
        rationale = f"'{name}' là file người dùng tải lên → upload."
        conf = _CONF_HIGH

    return (
        _mapped_entry(
            element_ref=ref,
            primitive_kind="source",
            primitive=primitive,
            confidence=conf,
            rationale=rationale,
            unknown=False,
        ),
        None,
    )


def _map_transform(index: int, transform: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Map one ``transforms[i]`` verb → (mapped_entry, optional unmapped_seed).

    Buildable verb → a ``transform`` mapped entry with ``primitive`` =
    ``TRANSFORM_OP_TO_PRIMITIVE[op]`` (an op kind that the registry actually has).
    A refused verb (``derive`` / ``pivot``) → unknown + a needs_capability seed.
    """
    ref = f"transforms[{index}]"
    op = transform.get("op")
    desc = str(transform.get("description") or "").strip()

    op_str = str(op)
    primitive = TRANSFORM_OP_TO_PRIMITIVE.get(op_str)

    # Map-or-refuse: deferred verb, OR a verb the registry has no op for.
    if op_str in _REFUSED_TRANSFORM_VERBS or primitive is None or primitive not in KNOWN_OP_KINDS:
        cap = "derive_column" if op_str == "derive" else ("pivot" if op_str == "pivot" else op_str)
        reason = (
            f"Phép '{op_str}' chưa có op tương ứng trong engine (chưa được xây dựng)."
        )
        entry = _mapped_entry(
            element_ref=ref,
            primitive_kind="transform",
            primitive="",  # no buildable op could be assigned
            confidence=_CONF_NONE,
            rationale=(
                f"Phép biến đổi '{op_str}'"
                + (f" ({desc})" if desc else "")
                + " chưa hỗ trợ → đã gửi yêu cầu bổ sung năng lực."
            ),
            unknown=True,
        )
        seed = {
            "requirement": f"Phép biến đổi '{op_str}'" + (f": {desc}" if desc else ""),
            "reason": reason,
            "needs_capability": cap,
        }
        return entry, seed

    # Buildable verb → real op primitive. Confidence per verb meaning.
    if op_str in ("join", "merge"):
        conf = _CONF_HIGH
        rationale = f"'{op_str}' ghép dữ liệu theo khóa → op {primitive}."
    elif op_str == "group":
        conf = _CONF_GOOD
        rationale = f"'{op_str}' gộp + cộng → op {primitive} (aggregate)."
    elif op_str == "reconcile":
        conf = _CONF_HIGH
        rationale = f"'{op_str}' đối soát theo khóa, dung sai → op {primitive}."
    elif op_str == "derive":
        conf = _CONF_GOOD
        rationale = f"'{op_str}' thêm cột tính toán (vd CL = Tien_x − Tien_y) → op {primitive}."
    elif op_str == "pivot":
        conf = _CONF_GOOD
        rationale = f"'{op_str}' xoay bảng chéo (pivot_table) → op {primitive}."
    elif op_str == "extract":
        conf = _CONF_GOOD
        rationale = "'extract' trích trường dữ liệu từ một tài liệu theo cấu hình người dùng → op extract."
    elif op_str == "unpivot":
        conf = _CONF_GOOD
        rationale = (
            f"'{op_str}' bung bảng ngang thành dọc (nhiều cột → nhiều dòng, "
            f"pandas melt) → op {primitive}."
        )
    else:  # filter → generic transform op (params still needed)
        conf = _CONF_FAIR
        rationale = f"'{op_str}' lọc dòng theo điều kiện → op {primitive} (rule)."

    return (
        _mapped_entry(
            element_ref=ref,
            primitive_kind="transform",
            primitive=primitive,
            confidence=conf,
            rationale=rationale,
            unknown=False,
        ),
        None,
    )


def _pick_cluster_skill_type(buildable_op_kinds: list[str]) -> str:
    """Pick ONE sensible ``skill_type`` for the whole transform cluster (R-02).

    Heuristic, deterministic: if any op is ``reconcile`` the cluster is an
    đối-soát and the ``reconcile`` skill_type owns it; otherwise the generic
    ``transform`` skill_type runs the merge/aggregate/filter chain. Always returns
    an id that is actually registered (catalog SoT) — falls back to ``transform``.
    """
    from ._intake_skill_type import pick_cluster_skill_type
    return pick_cluster_skill_type(buildable_op_kinds, KNOWN_SKILL_TYPES)


def map_intake(intake: dict[str, Any], *, tenant_id: str) -> MappedProposal:
    """Map a validated IntakeSchema → a :class:`MappedProposal` (R-02, DETERMINISTIC).

    Args:
        intake: a (schema-valid) IntakeSchema dict — see :func:`intake_schema.example`.
            Mapping is tolerant of a structurally-thin intake (missing optional
            lists default to empty) so the readiness checklist can still report.
        tenant_id: the tenant this intake belongs to. Carried for parity with the
            extractor lane / persistence (tenant-scoped artifact, R-09); the
            mapping rules themselves are tenant-agnostic today (no per-tenant
            capability gating yet), but the signature is fixed so a future
            per-tenant capability set is a non-breaking change.

    Returns:
        A :class:`MappedProposal`. ``.as_dict()`` passes
        :func:`validate_mapped_proposal` (asserted before return — a self-check on
        our own construction, fail-loud on an internally-inconsistent proposal).

    The proposal is NOT a composed graph (R-01 invariant) — it is element→primitive
    proposals + map-or-refuse seeds for the user to review/confirm.
    """
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise ValueError("tenant_id is required (tenant-scoped intake artifact, R-09)")
    if not isinstance(intake, dict):
        raise TypeError("intake must be an IntakeSchema dict")

    sources = intake.get("sources") if isinstance(intake.get("sources"), list) else []
    transforms = intake.get("transforms") if isinstance(intake.get("transforms"), list) else []

    mapped: list[dict[str, Any]] = []
    unmapped: list[dict[str, Any]] = []
    issues: list[str] = []

    # ── Sources ──────────────────────────────────────────────────────────────
    for i, src in enumerate(sources):
        if not isinstance(src, dict):
            continue
        entry, seed = _map_source(i, src)
        mapped.append(entry)
        if seed is not None:
            unmapped.append(seed)
            issues.append(
                f"Nguồn '{seed['requirement']}' chưa hỗ trợ "
                f"(cần năng lực: {seed['needs_capability']})."
            )

    # ── Transforms (op-chain) ──────────────────────────────────────────────────
    buildable_op_kinds: list[str] = []
    for i, tr in enumerate(transforms):
        if not isinstance(tr, dict):
            continue
        entry, seed = _map_transform(i, tr)
        mapped.append(entry)
        if seed is not None:
            unmapped.append(seed)
            issues.append(
                f"Phép '{tr.get('op')}' chưa hỗ trợ "
                f"(cần năng lực: {seed['needs_capability']})."
            )
        elif not entry["unknown"]:
            buildable_op_kinds.append(entry["primitive"])

    # ── Skill-type per transform cluster (R-02 "step → {skill-type}") ──────────
    # One representative skill_type for the buildable op-chain, so the user starts
    # from a sensible skill_type (overridable in the choice UX, R-03). Only emitted
    # when at least one transform is buildable (an empty/all-refused chain has no
    # cluster to run).
    if buildable_op_kinds:
        cluster_type = _pick_cluster_skill_type(buildable_op_kinds)
        mapped.append(
            _mapped_entry(
                element_ref="transforms[*]",
                primitive_kind="skill_type",
                primitive=cluster_type,
                confidence=_CONF_GOOD,
                rationale=(
                    f"Chuỗi biến đổi ({', '.join(buildable_op_kinds)}) "
                    f"→ kỹ năng loại '{cluster_type}'."
                ),
                unknown=False,
            )
        )

    retention_mappings, retention_issues = map_retentions(
        intake.get("retentions") or [], _mapped_entry,
    )
    mapped.extend(retention_mappings)
    issues.extend(retention_issues)
    mapped.extend(map_outputs(intake.get("output") or [], sources, _mapped_entry))
    order_mappings(mapped)
    ok = not unmapped and not issues
    if not sources:
        ok = False
        issues.append("Chưa có nguồn dữ liệu nào.")
    # SINGLE readiness SoT: the builder REFUSES a ≥2-producer-no-join intake (it would
    # silently drop all but one source — the R-07 honesty breach). Apply the SAME check
    # here so map-readiness can never say "sẵn sàng" while the build will block. Built
    # over the proposal we just assembled (so the confirmed/unknown view matches the
    # build's). One shared helper ⇒ the two verdicts cannot diverge.
    join_issue = multi_source_join_issue(
        intake, {"mapped": mapped, "unmapped": unmapped}
    )
    if join_issue is not None:
        ok = False
        issues.append(join_issue)
    # SINGLE readiness SoT (per-op PARAM completeness): the deterministic build REFUSES a
    # confirmed single-input transform whose params are incomplete (an empty filter
    # condition, a derive with no expression, a group with no aggregation…). Surface those
    # SAME refusals here — reusing the build's own ``_build_transform_op`` (no re-implemented
    # checks ⇒ no drift) — so map-readiness can never say "sẵn sàng" while the build blocks.
    # Lazy/function-local import (cycle-proof, like the codebase's other deferred imports):
    # ``_intake_build_parts`` pulls in the builder factory chain.
    from ._intake_build_parts import transform_param_issues, transform_param_op_issues

    _mapped_view = {"mapped": mapped, "unmapped": unmapped}
    for param_issue in transform_param_issues(intake, _mapped_view):
        ok = False
        issues.append(param_issue)
    # Structured per-op issues (same gates, no drift) so the op-chain editor can COLOR the
    # exact step that is incomplete + name its skill — the readiness names "An Uyên" but the
    # editor showed no skill, so the user couldn't tell WHICH step to fix (teams-unified-flow).
    op_issues = transform_param_op_issues(intake, _mapped_view)
    readiness = {"ok": ok, "issues": issues, "op_issues": op_issues}

    proposal = MappedProposal(mapped=mapped, unmapped=unmapped, readiness=readiness)

    # Self-check: our own construction must satisfy the schema + coherence rules
    # (readiness.ok==False while unmapped non-empty; unknown⇒confidence==0).
    # Fail-loud on a builder bug — this is OUR output, not user input.
    errors = validate_mapped_proposal(proposal.as_dict())
    if errors:
        raise AssertionError(
            "intake_mapper produced an invalid MappedProposal: " + "; ".join(errors)
        )
    return proposal


__all__ = ["MappedProposal", "map_intake"]
