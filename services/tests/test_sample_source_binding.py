"""The uploaded file ↔ data source link must be DETERMINISTIC (AD-5).

Spec: ``docs/specs/v3-teach-byot.html`` (AD-5) · gap: ``docs/_handoff/v3-e2e-ui-done.md`` §5 OQ-1.

The shapes below are copied from the REAL session that produced the gap
(``team_sessions.data`` of a teach session on the former kind sandbox): the Portal stored the
two dropped files under its own slot ids ``upload_1`` / ``upload_2``, while the composer
named the upload inputs after the business sources
(``sao_ke_ngan_hang_upload`` / ``so_ke_toan_noi_bo_upload``). Nothing joined the two
vocabularies, so the trial answered ``MISSING_SAMPLE_FOR_SOURCE`` for files the user had
just uploaded.

What these tests pin, in the order that matters:

1. each upload skill receives **its own** file (the end-to-end effect, through
   ``_inject_intake_sample_fixtures`` — delete the binder wiring and this goes red);
2. the pairing follows **evidence, never position** (crossed descriptions ⇒ crossed
   binding; ambiguous evidence ⇒ nothing is bound and the run is refused);
3. a skill's column set is **its own header**, never the union of every uploaded file;
4. the Mode-B/real upload ref resolves through the same link;
5. the structured-intake convention (``intake:<source>`` slots) still binds — the fix
   must not move that lane.

DB-free and model-free: pure data in, pure data out.
"""
from __future__ import annotations

import pytest

from services.api._teams_trial_fixtures import (
    SampleFixtureResolutionError,
    _inject_intake_sample_fixtures,
)
from services.runtime.ai.sample_source_binding import (
    UploadedSample,
    bind_upload_inputs,
    columns_by_skill,
    read_uploaded_samples,
    samples_from_upload_bindings,
)
from services.runtime.ai.trial_fetch_inputs import _upload_refs

BANK_FILE = "e2e-ui-mvcln8mx-sao-ke.csv"
LEDGER_FILE = "e2e-ui-mvcln8mx-so-ke-toan.csv"
BANK_COLS = ["ref", "ngay", "dien_giai", "so_tien"]
LEDGER_COLS = ["ref", "ngay_ghi", "tai_khoan", "so_tien_ghi"]


def _upload_spec(skill_id: str, input_name: str, description: str, name: str = "") -> dict:
    """The shape ``build_ingest_skill`` emits for a file source (only the fields the
    binder and the fixture injector read)."""
    return {
        "skill_id": skill_id, "name": name or f"An {skill_id}", "skill_type": "form_upload",
        "inputs": [{"name": input_name, "type": "table", "source": "upload",
                    "required": True, "description": description}],
    }


def _teach_session(*, swap: bool = False) -> dict:
    """A real teach session: Portal slot ids + per-file header + row sample."""
    first, second = (LEDGER_FILE, BANK_FILE) if swap else (BANK_FILE, LEDGER_FILE)
    first_cols, second_cols = (LEDGER_COLS, BANK_COLS) if swap else (BANK_COLS, LEDGER_COLS)
    return {"intake_spec": {"sample_columns": {
        "upload_1": {"columns": first_cols, "filename": None, "files": [
            {"filename": first, "columns": first_cols,
             "row_sample": [dict.fromkeys(first_cols, 1)]}]},
        "upload_2": {"columns": second_cols, "filename": None, "files": [
            {"filename": second, "columns": second_cols,
             "row_sample": [dict.fromkeys(second_cols, 2)]}]},
    }}}


def _teach_specs() -> list[dict]:
    """Composer-named inputs whose description quotes the file (AD-5 grounding asks the
    analysis to name the file it describes)."""
    return [
        _upload_spec("sao_ke_ngan_hang", "sao_ke_ngan_hang_upload",
                     f"Tệp sao kê ngân hàng định dạng CSV ({BANK_FILE})."),
        _upload_spec("so_ke_toan_noi_bo", "so_ke_toan_noi_bo_upload",
                     f"Tệp sổ kế toán nội bộ định dạng CSV ({LEDGER_FILE})."),
    ]


# ── 1. The end-to-end effect: each skill runs on ITS OWN file ───────────────

def test_teach_slots_resolve_to_the_composer_named_inputs() -> None:
    """The exact production failure: slots ``upload_1``/``upload_2`` vs inputs named after
    the business source. Before AD-5 neither input resolved and the trial refused."""
    fixtures: dict = {}
    assert _inject_intake_sample_fixtures(fixtures, _teach_specs(), _teach_session()) is True
    bank = fixtures["sao_ke_ngan_hang"]["inputs"]["sao_ke_ngan_hang_upload"]
    ledger = fixtures["so_ke_toan_noi_bo"]["inputs"]["so_ke_toan_noi_bo_upload"]
    assert list(bank.columns) == BANK_COLS
    assert list(ledger.columns) == LEDGER_COLS


def test_binding_follows_evidence_not_upload_order() -> None:
    """Same two files, SWAPPED slots: the bank source must still get the bank file.
    An order-based resolver (the thing AD-5 forbids) would cross-assign here."""
    fixtures: dict = {}
    assert _inject_intake_sample_fixtures(
        fixtures, _teach_specs(), _teach_session(swap=True)) is True
    bank = fixtures["sao_ke_ngan_hang"]["inputs"]["sao_ke_ngan_hang_upload"]
    assert list(bank.columns) == BANK_COLS          # slot upload_2 in this session
    assert list(fixtures["so_ke_toan_noi_bo"]["inputs"]
                ["so_ke_toan_noi_bo_upload"].columns) == LEDGER_COLS


def test_ambiguous_evidence_binds_nothing_and_refuses_the_run() -> None:
    """Both sources mention both files ⇒ the evidence identifies nothing. The harness
    must refuse (one actionable verdict), never pick a side (rules §0 invariant 4)."""
    both = f"Đối soát {BANK_FILE} với {LEDGER_FILE}."
    specs = [_upload_spec("a", "a_upload", both), _upload_spec("b", "b_upload", both)]
    assert bind_upload_inputs(specs, read_uploaded_samples(_teach_session())) == {}
    with pytest.raises(SampleFixtureResolutionError) as excinfo:
        _inject_intake_sample_fixtures({}, specs, _teach_session())
    assert excinfo.value.code == "MISSING_SAMPLE_FOR_SOURCE"


# ── 2. The binder's rules ──────────────────────────────────────────────────

def test_source_named_slot_still_binds_the_structured_intake_lane() -> None:
    """``intake:<source>`` slots must keep working — the fix may not move that lane."""
    sess = {"intake_spec": {"sample_columns": {
        "intake:CQT": {"files": [{"filename": "a.xlsx", "columns": ["Nam sinh"],
                                  "row_sample": [{"Nam sinh": 1990}]}]},
    }}}
    specs = [_upload_spec("cqt", "cqt_upload", "tệp CQT")]
    bound = bind_upload_inputs(specs, read_uploaded_samples(sess))
    assert bound["cqt_upload"].slot_id == "intake:CQT"


def test_one_unbound_input_and_one_unbound_file_is_not_a_guess() -> None:
    """Rule 4: with exactly one of each there is nothing to confuse it with."""
    sess = {"intake_spec": {"sample_columns": {
        "upload_1": {"files": [{"filename": "x.csv", "columns": ["a"],
                                "row_sample": [{"a": 1}]}]},
    }}}
    specs = [_upload_spec("src", "src_upload", "không nhắc tên tệp")]
    bound = bind_upload_inputs(specs, read_uploaded_samples(sess))
    assert bound["src_upload"].filename == "x.csv"


def test_two_nameless_sources_and_two_files_stay_unbound() -> None:
    """No evidence + no forced residual ⇒ unbound. Refusing to pair is the POINT:
    guessing would feed source #2 the columns of source #1 (TD-0053)."""
    specs = [_upload_spec("a", "a_upload", "nguồn thứ nhất"),
             _upload_spec("b", "b_upload", "nguồn thứ hai")]
    assert bind_upload_inputs(specs, read_uploaded_samples(_teach_session())) == {}


def test_filename_and_source_name_sharing_words_binds_by_a_margin() -> None:
    """Rule 3b — the realistic case: the analysis does NOT quote the filename (the real
    session's descriptions do not), but the user named the files after the thing they
    contain. "Sao kê ngân hàng" shares {sao, ke} with ``…-sao-ke.csv`` and only {ke}
    with the ledger file, so the pairing is decided by evidence on both sides."""
    specs = [
        _upload_spec("sao_ke_ngan_hang", "sao_ke_ngan_hang_upload",
                     "Tệp sao kê được tải lên từ ngân hàng để đối soát hàng ngày."),
        _upload_spec("so_ke_toan_noi_bo", "so_ke_toan_noi_bo_upload",
                     "Dữ liệu sổ sách kế toán nội bộ."),
    ]
    bound = bind_upload_inputs(specs, read_uploaded_samples(_teach_session()))
    assert bound["sao_ke_ngan_hang_upload"].filename == BANK_FILE
    assert bound["so_ke_toan_noi_bo_upload"].filename == LEDGER_FILE


def test_an_output_deliverable_misread_as_a_file_source_binds_nothing() -> None:
    """A third "source" that is really the produced report (the analysis forgot
    role=output) must not consume a file — and must not let the residual rule pair the
    remaining input with the wrong one."""
    specs = [
        _upload_spec("sao_ke_ngan_hang", "sao_ke_ngan_hang_upload", "sao kê ngân hàng"),
        _upload_spec("so_ke_toan_noi_bo", "so_ke_toan_noi_bo_upload", "sổ kế toán nội bộ"),
        _upload_spec("bao_cao_chenh_lech", "bao_cao_chenh_lech_upload",
                     "Kết quả sau khi đối soát, gửi người dùng xem xét."),
    ]
    bound = bind_upload_inputs(specs, read_uploaded_samples(_teach_session()))
    assert set(bound) == {"sao_ke_ngan_hang_upload", "so_ke_toan_noi_bo_upload"}


def test_a_tie_on_token_overlap_binds_nothing() -> None:
    """Two files equally close to one source ⇒ no evidence ⇒ no binding (not a coin flip)."""
    sess = {"intake_spec": {"sample_columns": {
        "upload_1": {"files": [{"filename": "bao-cao-thang-01.csv", "columns": ["a"],
                                "row_sample": [{"a": 1}]}]},
        "upload_2": {"files": [{"filename": "bao-cao-thang-02.csv", "columns": ["a"],
                                "row_sample": [{"a": 2}]}]},
    }}}
    specs = [_upload_spec("bao_cao_a", "bao_cao_a_upload", "báo cáo tháng"),
             _upload_spec("bao_cao_b", "bao_cao_b_upload", "báo cáo tháng")]
    assert bind_upload_inputs(specs, read_uploaded_samples(sess)) == {}


def test_a_fetch_only_team_binds_nothing() -> None:
    """No upload source ⇒ no binding and no error (a recording/portal team)."""
    specs = [{"skill_id": "p", "skill_type": "browser_automation",
              "inputs": [{"name": "p_out", "type": "table", "source": "fetch"}]}]
    assert bind_upload_inputs(specs, read_uploaded_samples(_teach_session())) == {}


# ── 3. Column truth: a skill is judged against ITS file, not the union ─────

def test_columns_by_skill_is_per_source_never_the_union() -> None:
    columns = columns_by_skill(_teach_specs(), read_uploaded_samples(_teach_session()))
    assert columns["sao_ke_ngan_hang"] == BANK_COLS
    assert columns["so_ke_toan_noi_bo"] == LEDGER_COLS
    # The union would have made the ledger's amount column look available to the bank
    # source — the silently-wrong answer AD-5 removes.
    assert "so_tien_ghi" not in columns["sao_ke_ngan_hang"]
    assert "dien_giai" not in columns["so_ke_toan_noi_bo"]


def test_the_draft_projection_reports_each_source_its_own_columns() -> None:
    """The user-visible effect, through the SAME projection the draft endpoint returns
    (``GET /v2/setup/teach/{id}`` → ``skill_input_columns``). Measured live before the
    fix: BOTH upload skills listed all seven columns of both files."""
    from services.api.teams_draft_read_helpers import compute_skill_input_columns

    specs = _teach_specs()
    sess = {
        **_teach_session(),
        "skill_specs": specs,
        "current_graph": {"nodes": [{"id": s["skill_id"]} for s in specs], "edges": []},
    }
    projection = compute_skill_input_columns(sess)
    assert [c["column"] for c in projection["sao_ke_ngan_hang"]] == BANK_COLS
    assert [c["column"] for c in projection["so_ke_toan_noi_bo"]] == LEDGER_COLS


def test_an_unbound_source_still_falls_back_to_the_sampled_union() -> None:
    """A source whose file could not be identified keeps the previous behaviour — the
    projection degrades, it does not go blank."""
    from services.api.teams_draft_read_helpers import compute_skill_input_columns

    specs = [_upload_spec("a", "a_upload", "nguồn thứ nhất"),
             _upload_spec("b", "b_upload", "nguồn thứ hai")]
    sess = {
        **_teach_session(),
        "skill_specs": specs,
        "current_graph": {"nodes": [{"id": s["skill_id"]} for s in specs], "edges": []},
    }
    projection = compute_skill_input_columns(sess)
    assert [c["column"] for c in projection["a"]] == BANK_COLS + LEDGER_COLS[1:]


# ── 4. The inventory reader ────────────────────────────────────────────────

def test_reader_handles_both_slot_shapes_and_recovers_the_filename() -> None:
    sess = {
        "sample_columns": {                      # legacy: one file ON the slot
            "upload_1": {"columns": ["a", "b"], "row_sample": [{"a": 1, "b": 2}]},
        },
        "upload_bindings": {                     # filename lives here for that shape
            "upload_1": {"filename": "legacy.csv", "key": "tenants/t/uploads/legacy.csv"},
        },
    }
    [sample] = read_uploaded_samples(sess)
    assert (sample.slot_id, sample.filename, sample.columns) == (
        "upload_1", "legacy.csv", ("a", "b"))


def test_reader_skips_a_slot_with_no_readable_header() -> None:
    """A workbook uploaded before its sheet was picked grounds nothing — it must not
    become a phantom candidate the binder could pair with."""
    sess = {"intake_spec": {"sample_columns": {"upload_1": {"files": [{"filename": "w.xlsx"}]}}}}
    assert read_uploaded_samples(sess) == []


# ── 5. Mode-B / real run: the same link resolves the object-store ref ──────

def test_mode_b_upload_ref_resolves_through_the_slot_link() -> None:
    """``upload_bindings`` is keyed by slot id, the input by business source: before AD-5
    ``_upload_refs`` returned nothing for ≥2 sources, so a real trial had no file."""
    bindings = {
        "upload_1": {"filename": BANK_FILE, "key": f"tenants/t/uploads/{BANK_FILE}"},
        "upload_2": {"filename": LEDGER_FILE, "key": f"tenants/t/uploads/{LEDGER_FILE}"},
    }
    specs = _teach_specs()
    slot_by_input = {
        name: s.slot_id
        for name, s in bind_upload_inputs(specs, samples_from_upload_bindings(bindings)).items()
    }
    refs = _upload_refs(specs[0], bindings, allow_single_legacy_fallback=False,
                        slot_by_input=slot_by_input)
    assert refs == {"sao_ke_ngan_hang_upload": f"tenants/t/uploads/{BANK_FILE}"}


def test_mode_b_without_the_link_still_honours_a_name_keyed_binding() -> None:
    """Back-compat: a binding already keyed by the input name resolves as before."""
    bindings = {"src_upload": {"key": "tenants/t/uploads/x.csv"}}
    spec = _upload_spec("src", "src_upload", "tệp")
    assert _upload_refs(spec, bindings, allow_single_legacy_fallback=False) == {
        "src_upload": "tenants/t/uploads/x.csv"}


def test_samples_from_bindings_carries_slot_and_filename_only() -> None:
    samples = samples_from_upload_bindings({"upload_1": {"filename": "a.csv"}})
    assert samples == [UploadedSample("upload_1", "a.csv", ())]


# ── 6. Composition grounded in the real headers ────────────────────────────

def _reconcile_analysis() -> dict:
    """The real analysis shape of the teach session (names + the filename in the text)."""
    return {
        "summary": "Đối soát hàng ngày giữa sao kê ngân hàng và sổ kế toán nội bộ.",
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [
            {"name": "Sao kê ngân hàng", "type": "file",
             "description": f"Tệp sao kê ngân hàng ({BANK_FILE})."},
            {"name": "Sổ kế toán nội bộ", "type": "file",
             "description": f"Sổ kế toán nội bộ ({LEDGER_FILE})."},
        ],
        "business_rules": [
            {"id": "BR1", "condition": "lệch > 0", "action": "báo cáo", "priority": 1}],
        "decision_points": [], "human_gates": [],
        "detailed_operations": [
            {"kind": "reconcile", "description": "Đối soát hai nguồn", "source_br": ["BR1"]}],
    }


def _reconcile_params(result: dict) -> dict:
    specs = [card["skill_spec"] for card in result["data"]["skills"] if card.get("skill_spec")]
    return next(op["params"] for spec in specs for op in spec.get("operations") or []
                if op.get("kind") == "reconcile")


def test_reconcile_joins_on_a_column_the_files_actually_have() -> None:
    """The second live blocker after the sample link: the op ran and died with
    ``left missing key columns ['mã giao dịch']`` — a key invented from prose. Grounded,
    the key is the one column both files share (``ref``)."""
    from services.runtime.ai.team_composer import propose_team

    params = _reconcile_params(propose_team(
        _reconcile_analysis(), tenant_id="t", session_id="s",
        samples=read_uploaded_samples(_teach_session()),
    ))
    assert params["key"] == ["ref"]
    # so_tien vs so_tien_ghi: nothing is comparable BY NAME, and the op contract rejects
    # a one-sided compare field — so the honest answer is none (the user maps them).
    assert params["compare_fields"] == []


def test_composition_without_samples_keeps_the_prose_scaffold() -> None:
    """No sample uploaded yet ⇒ unchanged behaviour (the class-generic hints)."""
    from services.runtime.ai.team_composer import propose_team

    params = _reconcile_params(propose_team(
        _reconcile_analysis(), tenant_id="t", session_id="s"))
    assert params["key"] == ["id"] and params["compare_fields"] == ["amount"]


def test_grounded_columns_prefer_an_identifier_and_compare_shared_amounts() -> None:
    from services.runtime.ai._synth_params import grounded_reconcile_columns

    assert grounded_reconcile_columns([
        ["ngay", "ma_gd", "so_tien"], ["ma_gd", "so_tien", "ghi_chu"],
    ]) == (["ma_gd"], ["so_tien"])
    assert grounded_reconcile_columns(None) is None
    # No shared column: the key still comes from a REAL header, so the activate gate can
    # name the side that lacks it (an invented name would tell the user nothing).
    key, compare = grounded_reconcile_columns([["ref_a"], ["ref_b"]])
    assert key == ["ref_a"] and compare == []
