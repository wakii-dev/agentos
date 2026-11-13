"""Tests for ``services.runtime.ai.intake_mapper`` (spec teams-new-intake-mapping-layer R-02/R-07).

Covers, per the task brief:
  * SOURCE KINDS — each kind maps to the right source primitive (portal→portal-fetch,
    file/folder→upload, api→api-fetch); email→unknown+needs_capability (not built);
    an output-role source → report skill_type (not an input connector).
  * TRANSFORMS — an EXISTING op verb maps to its real op kind (join→merge,
    group→aggregate, filter→transform, reconcile→reconcile); a non-existent /
    deferred verb (derive, pivot) → unknown + an unmapped[] seed with
    needs_capability; NEVER silently emitted as a runnable op.
  * ASSESSMENT — every mapped entry carries a confidence (0..1) + a non-empty vi
    rationale; unknowns get confidence == 0.
  * SKILL-TYPE per cluster — a reconcile chain picks the reconcile skill_type; a
    pure merge/aggregate chain picks the transform skill_type; both registered.
  * READINESS — clean intake ⇒ ok True; any unmapped ⇒ ok False (map-or-refuse).
  * THE 7 REAL ĐỐI-SOÁT SHAPES — join+group+derive partially map, with derive
    flagged unknown (the canonical reconciliation shape), and the proposal is
    schema-coherent (validates) for every shape.

All deterministic, no I/O — runs identically in mock and live CI.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.intake_mapper import (
    MappedProposal,
    map_intake,
    overall_confidence,
)
from services.runtime.ai.intake_schema import (
    KNOWN_SKILL_TYPES,
    KNOWN_OP_KINDS,
    example,
    make_empty,
    validate_intake,
    validate_mapped_proposal,
)

TENANT = "fptshop"


# ── helpers ──────────────────────────────────────────────────────────────────


def _src(name: str, kind: str, role: str = "input", **extra) -> dict:
    s = {"name": name, "kind": kind, "auth": "none", "role": role, "description": f"{name} ({kind})"}
    s.update(extra)
    return s


def _tr(op: str, **params) -> dict:
    return {"op": op, "params": dict(params), "description": f"phép {op}"}


def _intake(sources=None, transforms=None) -> dict:
    d = make_empty()
    d["goal"] = "đối soát"
    d["sources"] = sources or []
    d["transforms"] = transforms or []
    return d


def _entry_for(proposal: MappedProposal, element_ref: str) -> dict:
    for m in proposal.mapped:
        if m["element_ref"] == element_ref:
            return m
    raise AssertionError(f"no mapped entry for {element_ref!r}: {[m['element_ref'] for m in proposal.mapped]}")


# ── tenant_id guard ───────────────────────────────────────────────────────────


def test_tenant_id_required():
    with pytest.raises(ValueError):
        map_intake(_intake(), tenant_id="")
    with pytest.raises(ValueError):
        map_intake(_intake(), tenant_id="   ")


def test_non_dict_intake_rejected():
    with pytest.raises(TypeError):
        map_intake(["not", "a", "dict"], tenant_id=TENANT)  # type: ignore[arg-type]


# ── SOURCE KINDS map right ─────────────────────────────────────────────────────


def test_portal_source_maps_to_portal_fetch():
    p = map_intake(_intake(sources=[_src("Cổng BI", "portal", auth="login")]), tenant_id=TENANT)
    e = _entry_for(p, "sources[0]")
    assert e["primitive_kind"] == "source"
    assert e["primitive"] == "portal-fetch"
    assert e["unknown"] is False
    assert 0 < e["confidence"] <= 1


def test_file_source_maps_to_upload():
    p = map_intake(_intake(sources=[_src("File CQT", "file")]), tenant_id=TENANT)
    e = _entry_for(p, "sources[0]")
    assert e["primitive"] == "upload"
    assert e["unknown"] is False


def test_folder_source_maps_to_upload():
    p = map_intake(_intake(sources=[_src("Thư mục hóa đơn", "folder", match="*.xlsx")]), tenant_id=TENANT)
    e = _entry_for(p, "sources[0]")
    assert e["primitive"] == "upload"
    assert e["unknown"] is False


def test_api_source_maps_to_api_fetch():
    p = map_intake(_intake(sources=[_src("API ERP", "api")]), tenant_id=TENANT)
    e = _entry_for(p, "sources[0]")
    assert e["primitive"] == "api-fetch"
    assert e["unknown"] is False


def test_email_source_is_unknown_with_needs_capability():
    # email-trigger connector is NOT built → map-or-refuse, NOT silently mapped.
    p = map_intake(_intake(sources=[_src("Hộp thư hóa đơn", "email")]), tenant_id=TENANT)
    e = _entry_for(p, "sources[0]")
    assert e["unknown"] is True
    assert e["confidence"] == 0
    assert e["primitive"] == ""  # no primitive assigned
    assert len(p.unmapped) == 1
    assert p.unmapped[0]["needs_capability"] == "email-trigger"
    assert p.readiness["ok"] is False  # cannot be ready with an unmapped element


def test_output_role_source_maps_to_report_not_input():
    # An output deliverable must NOT be mapped to a fetch/upload INPUT connector.
    p = map_intake(_intake(sources=[_src("Báo cáo chênh lệch", "file", role="output")]), tenant_id=TENANT)
    e = _entry_for(p, "sources[0]")
    assert e["primitive_kind"] == "skill_type"
    assert e["primitive"] == "report"
    assert e["unknown"] is False


# ── TRANSFORMS: existing op maps; non-existent op → unmapped + needs_capability ─


@pytest.mark.parametrize(
    "verb,expected_op",
    [
        ("join", "merge"),
        ("merge", "merge"),
        ("group", "aggregate"),
        ("filter", "transform"),
        ("reconcile", "reconcile"),
    ],
)
def test_existing_transform_op_maps_to_real_op_kind(verb, expected_op):
    p = map_intake(_intake(transforms=[_tr(verb)]), tenant_id=TENANT)
    e = _entry_for(p, "transforms[0]")
    assert e["primitive_kind"] == "transform"
    assert e["primitive"] == expected_op
    assert e["primitive"] in KNOWN_OP_KINDS  # honesty: the op actually exists
    assert e["unknown"] is False
    assert 0 < e["confidence"] <= 1
    assert not p.unmapped  # buildable verb adds no unmapped seed


@pytest.mark.parametrize("verb,op", [("derive", "derive_column"), ("pivot", "pivot")])
def test_derive_and_pivot_now_map_to_their_built_ops(verb, op):
    # derive / pivot are BUILT now → a buildable mapped entry, NO unmapped seed.
    p = map_intake(_intake(transforms=[_tr(verb)]), tenant_id=TENANT)
    e = _entry_for(p, "transforms[0]")
    assert e["unknown"] is False
    assert e["primitive"] == op
    assert e["primitive"] in KNOWN_OP_KINDS
    assert 0 < e["confidence"] <= 1
    assert not p.unmapped


def test_genuinely_unbuilt_transform_op_is_unmapped_with_needs_capability():
    # A verb the registry has NO op for → unknown + an unmapped seed, NOT a runnable op.
    p = map_intake(_intake(transforms=[_tr("teleport")]), tenant_id=TENANT)
    e = _entry_for(p, "transforms[0]")
    assert e["unknown"] is True
    assert e["confidence"] == 0
    assert e["primitive"] == ""  # never silently emits an op
    assert len(p.unmapped) == 1
    assert p.unmapped[0]["needs_capability"] == "teleport"
    assert "teleport" in p.unmapped[0]["requirement"]
    assert p.readiness["ok"] is False


def test_unknown_transform_never_emits_a_runnable_op_kind():
    # Belt-and-braces: an unknown entry's primitive must never be a real op kind.
    p = map_intake(_intake(transforms=[_tr("teleport"), _tr("warp")]), tenant_id=TENANT)
    for e in p.mapped:
        if e["unknown"]:
            assert e["primitive"] not in KNOWN_OP_KINDS
            assert e["primitive"] == ""


# ── ASSESSMENT: confidence + one-line vi rationale present ──────────────────────


def test_every_mapped_entry_has_confidence_and_rationale():
    p = map_intake(example(), tenant_id=TENANT)
    assert p.mapped, "expected at least one mapping for the worked example"
    for e in p.mapped:
        assert isinstance(e["confidence"], float)
        assert 0 <= e["confidence"] <= 1
        assert isinstance(e["rationale"], str) and e["rationale"].strip()
        # one-LINE rationale (no newlines)
        assert "\n" not in e["rationale"]


def test_unknown_entries_have_zero_confidence():
    p = map_intake(_intake(transforms=[_tr("teleport")]), tenant_id=TENANT)
    for e in p.mapped:
        if e["unknown"]:
            assert e["confidence"] == 0


# ── SKILL-TYPE per transform cluster ───────────────────────────────────────────


def test_reconcile_chain_picks_reconcile_skill_type():
    p = map_intake(_intake(transforms=[_tr("join"), _tr("reconcile")]), tenant_id=TENANT)
    cluster = _entry_for(p, "transforms[*]")
    assert cluster["primitive_kind"] == "skill_type"
    assert cluster["primitive"] == "reconcile"
    assert cluster["primitive"] in KNOWN_SKILL_TYPES


def test_pure_merge_aggregate_chain_picks_transform_skill_type():
    p = map_intake(_intake(transforms=[_tr("join"), _tr("group")]), tenant_id=TENANT)
    cluster = _entry_for(p, "transforms[*]")
    assert cluster["primitive"] == "transform"
    assert cluster["primitive"] in KNOWN_SKILL_TYPES


def test_no_cluster_skill_type_when_all_transforms_refused():
    # Use genuinely-unbuilt verbs (derive/pivot are buildable now).
    p = map_intake(_intake(transforms=[_tr("teleport"), _tr("warp")]), tenant_id=TENANT)
    refs = [m["element_ref"] for m in p.mapped]
    assert "transforms[*]" not in refs  # nothing buildable to run


# ── READINESS ──────────────────────────────────────────────────────────────────


def test_clean_intake_is_ready():
    # A genuinely CLEAN intake — join + group with COMPLETE params (P2-A: empty params on
    # these ops are now a build refusal, so map readiness must reflect it; a clean intake
    # uses real params so readiness stays ok, matching the build).
    p = map_intake(
        _intake(
            sources=[_src("File A", "file"), _src("File B", "file")],
            transforms=[
                _tr("join", on=["Key"], how="outer"),
                _tr("group", by=["Key"], agg={"Amt": "sum"}),
            ],
        ),
        tenant_id=TENANT,
    )
    assert not p.unmapped
    assert p.readiness["ok"] is True
    assert p.readiness["issues"] == []


def test_empty_sources_is_not_ready():
    p = map_intake(_intake(sources=[], transforms=[_tr("join")]), tenant_id=TENANT)
    assert p.readiness["ok"] is False
    assert any("nguồn" in i.lower() for i in p.readiness["issues"])


# ── SINGLE readiness SoT: map-readiness must REFUSE a ≥2-producer-no-join intake the
#    same way build_from_mapped does — never "sẵn sàng" then silently blocked at build ──


def test_two_producers_no_join_is_not_ready_with_join_issue():
    # 2 file sources, only a SINGLE-input filter (no join/merge/reconcile fan-in) →
    # the builder would silently drop source B. map-readiness MUST agree: ok=False with
    # the actionable Gộp/Nối issue (multi_source_join_issue SoT — kills #3).
    p = map_intake(
        _intake(
            sources=[_src("File A", "file"), _src("File B", "file")],
            transforms=[_tr("filter", predicate="expr: x > 0")],
        ),
        tenant_id=TENANT,
    )
    assert not p.unmapped  # filter IS buildable — this is NOT a map-or-refuse case
    assert p.readiness["ok"] is False
    assert any("gộp" in i.lower() and "2 nguồn" in i for i in p.readiness["issues"])


def test_two_producers_no_transform_at_all_is_not_ready():
    # 2 sources, ZERO transforms — the report could consume only one. ok=False + join issue.
    p = map_intake(
        _intake(sources=[_src("File A", "file"), _src("File B", "file")], transforms=[]),
        tenant_id=TENANT,
    )
    assert p.readiness["ok"] is False
    assert any("gộp" in i.lower() for i in p.readiness["issues"])


def test_single_source_no_join_is_still_ready():
    # ONE producer, no fan-in needed → readiness unaffected (the join check must NOT fire).
    p = map_intake(
        _intake(
            sources=[_src("File A", "file")],
            transforms=[_tr("filter", predicate="expr: x > 0")],
        ),
        tenant_id=TENANT,
    )
    assert p.readiness["ok"] is True
    assert not any("gộp" in i.lower() for i in p.readiness["issues"])


def test_two_producers_with_reconcile_fan_in_is_ready():
    # 2 sources + a reconcile (a fan-in primitive) → the sources ARE combined → ready.
    p = map_intake(
        _intake(
            sources=[_src("File A", "file"), _src("File B", "file")],
            transforms=[_tr("reconcile")],
        ),
        tenant_id=TENANT,
    )
    assert p.readiness["ok"] is True
    assert not any("gộp" in i.lower() for i in p.readiness["issues"])


def test_map_readiness_and_build_agree_on_two_producers_no_join():
    # The WHOLE point of the shared helper: map-readiness ok==False ⟺ build refuses, for
    # the SAME input. Proves the two verdicts cannot diverge (kills #3 instability).
    from services.runtime.ai.intake_builder import build_from_mapped

    intake = _intake(
        sources=[_src("File A", "file"), _src("File B", "file")],
        transforms=[_tr("filter", predicate="expr: x > 0")],
    )
    intake["output"] = [{"name": "R", "format": "xlsx", "description": "r"}]
    mapped = map_intake(intake, tenant_id=TENANT)
    assert mapped.readiness["ok"] is False  # map stage refuses
    built = build_from_mapped(intake, mapped.as_dict(), tenant_id=TENANT, name="Hai nguồn")
    assert built["ok"] is False  # build stage ALSO refuses — they agree
    assert any("gộp" in i.lower() for i in built["issues"])


def test_any_unmapped_forces_not_ready():
    # 'teleport' is a genuinely unbuilt verb → unmapped seed → NOT ready.
    p = map_intake(
        _intake(sources=[_src("File A", "file")], transforms=[_tr("join"), _tr("teleport")]),
        tenant_id=TENANT,
    )
    assert p.unmapped
    assert p.readiness["ok"] is False
    assert p.readiness["issues"]


# ── proposal coherence (the validator must accept our own construction) ─────────


def test_worked_example_proposal_validates():
    intake = example()
    assert validate_intake(intake) == []  # the example is a valid intake
    p = map_intake(intake, tenant_id=TENANT)
    assert validate_mapped_proposal(p.as_dict()) == []


def test_as_dict_round_trips_keys():
    p = map_intake(example(), tenant_id=TENANT)
    d = p.as_dict()
    # overall_confidence is the headline rollup (root-cause fix #4) — an additive,
    # schema-permitted key (MappedProposal schema has additionalProperties: True).
    assert set(d) == {"mapped", "unmapped", "readiness", "overall_confidence"}
    assert 0.0 <= d["overall_confidence"] <= 1.0


# ── THE 7 REAL ĐỐI-SOÁT SHAPES (join + group + derive + filter → FULLY map) ─────
#
# Seven canonical reconciliation BRD shapes (tax-invoice / cash / portal-vs-file
# variants). Each is a 2-source join → group-sum → derive-the-difference → filter
# chain — the EXACT pattern from the pilot. With ``derive`` now BUILT (the
# ``derive_column`` op — the đối-soát DERIVE-before-filter step), every shape maps
# FULLY: no unmapped transform seed, and (given sources) the proposal is READY.

_SEVEN_DOI_SOAT_SHAPES: list[dict] = [
    # 1 — tax-invoice recon (BI portal + CQT file), the pilot shape
    _intake(
        sources=[_src("Cổng BI", "portal", auth="login"), _src("File CQT", "file"),
                 _src("Báo cáo lệch", "file", role="output")],
        transforms=[
            _tr("join", on=["Số HĐ", "Ký hiệu"], how="outer"),
            _tr("group", by=["Ngày", "Số HĐ"], agg={"Tiền": "sum"}),
            _tr("derive", field="CL", expr="Tien_BI - Tien_CQT"),
            _tr("filter", column="CL", predicate="expr: CL != 0"),
        ],
    ),
    # 2 — cash recon (BRV vs BCQ), two uploaded files
    _intake(
        sources=[_src("File BRV", "file"), _src("File BCQ", "file")],
        transforms=[
            _tr("join", on=["MAP"], how="outer"),
            _tr("group", by=["MAP"], agg={"DT": "sum"}),
            _tr("derive", field="CL_DT", expr="DT_BRV - DT_BCQ"),
        ],
    ),
    # 3 — portal-vs-folder (folder of daily exports)
    _intake(
        sources=[_src("Cổng KH", "portal", auth="otp"), _src("Thư mục ngày", "folder", match="*.csv")],
        transforms=[
            _tr("join", on=["Mã"], how="inner"),
            _tr("group", by=["Mã"], agg={"SL": "sum"}),
            _tr("derive", field="Lech", expr="A - B"),
            _tr("filter", column="Lech", predicate="expr: Lech > 0"),
        ],
    ),
    # 4 — api-vs-file recon
    _intake(
        sources=[_src("API ERP", "api"), _src("File kho", "file")],
        transforms=[
            _tr("join", on=["SKU"], how="outer"),
            _tr("group", by=["SKU"], agg={"Ton": "sum"}),
            _tr("derive", field="CL_Ton", expr="Ton_ERP - Ton_File"),
        ],
    ),
    # 5 — three-way-ish (still 2-source join + group + derive)
    _intake(
        sources=[_src("File A", "file"), _src("File B", "file")],
        transforms=[
            _tr("merge", mode="join", on=["Key"]),
            _tr("group", by=["Key"], agg={"Amt": "sum"}),
            _tr("derive", field="Diff", expr="A - B"),
            _tr("filter", column="Diff", predicate="expr: Diff != 0"),
        ],
    ),
    # 6 — VAT recon (group on multiple keys)
    _intake(
        sources=[_src("Cổng Thuế", "portal", auth="login"), _src("Sổ VAT", "file")],
        transforms=[
            _tr("join", on=["Ký hiệu", "Số HĐ"], how="outer"),
            _tr("group", by=["Ký hiệu", "Số HĐ"], agg={"VAT": "sum"}),
            _tr("derive", field="CL_VAT", expr="VAT_Portal - VAT_So"),
        ],
    ),
    # 7 — revenue recon (folder + file)
    _intake(
        sources=[_src("Thư mục DT", "folder", match="*.xlsx"), _src("File tổng", "file")],
        transforms=[
            _tr("join", on=["Ngày"], how="outer"),
            _tr("group", by=["Ngày"], agg={"DT": "sum"}),
            _tr("derive", field="CL", expr="DT_folder - DT_tong"),
            _tr("filter", column="CL", predicate="expr: CL != 0"),
        ],
    ),
]


@pytest.mark.parametrize("shape_index", range(len(_SEVEN_DOI_SOAT_SHAPES)))
def test_seven_doi_soat_shapes_fully_map_with_derive_built(shape_index):
    intake = _SEVEN_DOI_SOAT_SHAPES[shape_index]
    # each shape is itself a valid intake
    assert validate_intake(intake) == [], f"shape {shape_index} is not a valid intake"

    p = map_intake(intake, tenant_id=TENANT)

    # FULL: every transform is buildable now (join/group/derive/filter all map).
    transform_entries = [m for m in p.mapped if m["element_ref"].startswith("transforms[") and m["element_ref"] != "transforms[*]"]
    buildable = [m for m in transform_entries if not m["unknown"]]
    refused = [m for m in transform_entries if m["unknown"]]
    assert buildable, f"shape {shape_index}: expected buildable transforms"
    assert not refused, f"shape {shape_index}: no transform should be refused now"

    # derive specifically maps to the derive_column op (the đối-soát DERIVE step).
    derive_idxs = [i for i, t in enumerate(intake["transforms"]) if t["op"] == "derive"]
    for di in derive_idxs:
        e = _entry_for(p, f"transforms[{di}]")
        assert e["unknown"] is False
        assert e["primitive"] == "derive_column"
        assert 0 < e["confidence"] <= 1

    # join/group are buildable in every shape
    assert any(m["primitive"] in ("merge", "aggregate") for m in buildable)

    # map-or-refuse: nothing refused + sources present ⇒ READY (a real đối-soát builds).
    assert not p.unmapped, f"shape {shape_index}: expected no unmapped seeds"
    assert p.readiness["ok"] is True

    # and the whole proposal is schema-coherent
    assert validate_mapped_proposal(p.as_dict()) == []


def test_seven_shapes_buildable_join_group_have_real_op_kinds():
    # Across all 7 shapes, every buildable transform maps to a registered op kind.
    for intake in _SEVEN_DOI_SOAT_SHAPES:
        p = map_intake(intake, tenant_id=TENANT)
        for m in p.mapped:
            if m["primitive_kind"] == "transform" and not m["unknown"]:
                assert m["primitive"] in KNOWN_OP_KINDS


# ── P2-A: PER-OP PARAM readiness — map_intake must reflect the build's per-op param
#    refusals (an op-kind-supported but PARAM-incomplete transform). map-readiness must
#    not say "sẵn sàng" while build_from_mapped refuses the SAME op. Reuses the build's
#    own _build_transform_op (no re-implemented checks ⇒ no drift). ─────────────────────


def _single_source_intake(transforms: list[dict]) -> dict:
    # ONE producer + ONE output (no join needed) so the ONLY readiness lever under test is
    # per-op PARAM completeness (the join/source readiness checks stay satisfied).
    intake = _intake(sources=[_src("File A", "file")], transforms=transforms)
    intake["output"] = [{"name": "R", "format": "xlsx", "description": "r"}]
    return intake


def test_empty_filter_params_make_readiness_not_ready():
    # A single-source filter with EMPTY params → build_from_mapped refuses ("Bước lọc chưa
    # có điều kiện…"); map readiness MUST agree (was the gap: ok=True / "sẵn sàng").
    intake = _single_source_intake([_tr("filter")])  # _tr → params == {}
    p = map_intake(intake, tenant_id=TENANT)
    assert p.readiness["ok"] is False
    assert any("lọc" in i.lower() and "điều kiện" in i.lower() for i in p.readiness["issues"])


def test_empty_filter_map_readiness_and_build_agree_same_issue():
    # The whole point: map-readiness issue text == the build's refusal text for the SAME op
    # (map==build parity, the instability class these P2 fixes close).
    from services.runtime.ai.intake_builder import build_from_mapped

    intake = _single_source_intake([_tr("filter")])
    mapped = map_intake(intake, tenant_id=TENANT)
    assert mapped.readiness["ok"] is False
    built = build_from_mapped(intake, mapped.as_dict(), tenant_id=TENANT, name="Lọc rỗng")
    assert built["ok"] is False
    # The exact filter-needs-condition refusal appears in BOTH verdicts.
    map_filter_issues = [i for i in mapped.readiness["issues"] if "lọc" in i.lower()]
    build_filter_issues = [i for i in built["issues"] if "lọc" in i.lower()]
    assert map_filter_issues, "map readiness missing the filter refusal"
    assert build_filter_issues, "build missing the filter refusal"
    # SAME canonical text (the shared _build_transform_op / filter_rules_or_issue SoT).
    assert set(map_filter_issues) & set(build_filter_issues), (
        f"map={map_filter_issues!r} build={build_filter_issues!r} disagree"
    )


def test_valid_filter_condition_does_not_over_block_readiness():
    # A filter WITH a valid condition → readiness stays ok (no over-block / false refusal).
    intake = _single_source_intake([_tr("filter", column="CL", predicate="!= 0")])
    p = map_intake(intake, tenant_id=TENANT)
    assert p.readiness["ok"] is True
    assert not any("lọc" in i.lower() and "điều kiện" in i.lower() for i in p.readiness["issues"])


def test_empty_normalize_params_make_readiness_not_ready():
    # normalize with no column/op → its own param refusal must surface at the map stage.
    intake = _single_source_intake([_tr("normalize")])
    p = map_intake(intake, tenant_id=TENANT)
    assert p.readiness["ok"] is False
    assert any("chuẩn hóa" in i.lower() for i in p.readiness["issues"])


def test_empty_derive_params_make_readiness_not_ready():
    # derive with no expression → derive_column has no derivations → build refuses; map agrees.
    from services.runtime.ai.intake_builder import build_from_mapped

    intake = _single_source_intake([_tr("derive")])
    mapped = map_intake(intake, tenant_id=TENANT)
    assert mapped.readiness["ok"] is False
    built = build_from_mapped(intake, mapped.as_dict(), tenant_id=TENANT, name="Tạo cột rỗng")
    assert built["ok"] is False  # map and build both refuse the empty derive


def test_param_readiness_skips_unconfirmed_transform():
    # An empty filter that is NOT confirmed in mapped (unknown seed) is NOT probed — the
    # confirmed-decision mirrors build_from_mapped / multi_source_join_issue.
    from services.runtime.ai._intake_build_parts import transform_param_issues

    intake = _single_source_intake([_tr("filter")])
    # Mark the filter UNCONFIRMED (unknown seed) → not probed → no param issue from it.
    mapped = {"mapped": [
        {"element_ref": "sources[0]", "primitive_kind": "source", "primitive": "upload",
         "confidence": 0.9, "rationale": "x", "unknown": False},
        {"element_ref": "transforms[0]", "primitive_kind": "transform", "primitive": "",
         "confidence": 0.0, "rationale": "x", "unknown": True},
    ], "unmapped": []}
    assert transform_param_issues(intake, mapped) == []
    # Absent mapped ⇒ all confirmed ⇒ the empty filter IS probed (build narrows it later).
    assert transform_param_issues(intake, {}) != []


def test_param_readiness_skips_join_merge_reconcile_wiring_ops():
    # join/merge/reconcile refusals are WIRING (covered by multi_source_join_issue + build),
    # not probeable from params alone — transform_param_issues must NOT probe them (a bare
    # join would otherwise spuriously refuse for lack of real refs).
    from services.runtime.ai._intake_build_parts import transform_param_issues

    intake = _intake(
        sources=[_src("File A", "file"), _src("File B", "file")],
        transforms=[_tr("join"), _tr("reconcile"), _tr("merge")],
    )
    # No param-level issue from the wiring ops (their gate is multi_source_join_issue).
    assert transform_param_issues(intake, {}) == []


# ── Headline rollup (overall_confidence) — root-cause fix #4 (UX trust) ───────
#
# Regression for "the headline reads 25% while every per-element score is high".
# The OLD implicit rollup multiplied the per-element confidences:
#     0.9*0.9*0.85*0.85*0.7*0.7 ≈ 0.255  → "Độ tin cậy: 25%" (under-sells a good
# extraction and tells the user to abandon to manual mode unnecessarily). The fix
# uses a representative MEAN, so a faithful high-confidence chain reads HIGH.


def _conf_entry(score: float, *, unknown: bool = False) -> dict:
    return {
        "element_ref": "x",
        "primitive_kind": "op",
        "primitive": "" if unknown else "merge",
        "confidence": 0.0 if unknown else score,
        "rationale": "x",
        "unknown": unknown,
    }


def test_overall_confidence_high_chain_is_not_the_product():
    # The exact set from the bug report: portal-fetch .9, report .9, derive .85,
    # aggregate .85, filter .7, normalize .7.
    scores = [0.9, 0.9, 0.85, 0.85, 0.7, 0.7]
    mapped = [_conf_entry(s) for s in scores]

    rolled = overall_confidence(mapped)

    product = 1.0
    for s in scores:
        product *= s
    # What the OLD implicit (multiplicative) rollup gave: ~0.287 → a "≈25-29%"
    # headline that under-sells a 6-step faithful chain and pushes the user to
    # abandon to manual mode. The longer the chain, the closer the product → 0.
    assert product == pytest.approx(0.287, abs=0.01)

    # The NEW rollup must NOT read like that product — it must read HIGH.
    assert rolled >= 0.7
    assert rolled > product + 0.3  # decisively above the old multiplicative reading
    # Specifically, the arithmetic mean of the six scores (rounded to 3dp by the helper).
    assert rolled == pytest.approx(sum(scores) / len(scores), abs=1e-3)  # ≈0.817
    assert rolled == pytest.approx(0.817, abs=0.005)


def test_overall_confidence_all_low_reads_low():
    # Honesty on the low end: a genuinely low-confidence chain still reads low.
    mapped = [_conf_entry(0.3) for _ in range(5)]
    rolled = overall_confidence(mapped)
    assert rolled == pytest.approx(0.3, abs=1e-6)
    assert rolled < 0.6  # below the FE's "offer manual fallback" threshold, correctly


def test_overall_confidence_unknown_dents_but_does_not_zero():
    # One deferred verb in an otherwise-high chain dents the headline a little, never
    # craters it (the buildable part still counts) — and an unknown's pinned-0 score
    # is EXCLUDED from the mean (it is reflected only by the bounded penalty).
    high = [_conf_entry(0.9), _conf_entry(0.85), _conf_entry(0.8)]
    rolled_clean = overall_confidence(high)
    rolled_with_unknown = overall_confidence([*high, _conf_entry(0.0, unknown=True)])
    assert rolled_with_unknown < rolled_clean      # the unknown drags it down…
    assert rolled_with_unknown >= 0.6              # …but the chain still reads OK


def test_overall_confidence_edge_cases():
    assert overall_confidence([]) == 0.0                       # nothing extracted
    assert overall_confidence([_conf_entry(0.0, unknown=True)]) == 0.0  # all unknown


def test_overall_confidence_surfaced_in_proposal_dict():
    # The headline must be exposed on the MappedProposal dict the API/FE consume.
    intake = _intake(
        sources=[_src("Cổng BI", "portal")],
        transforms=[_tr("join"), _tr("group")],
    )
    proposal = map_intake(intake, tenant_id=TENANT).as_dict()
    assert "overall_confidence" in proposal
    assert 0.0 <= proposal["overall_confidence"] <= 1.0
    # A clean portal+join+group intake (all high/good elements) reads HIGH, not ~0.25.
    assert proposal["overall_confidence"] >= 0.7
