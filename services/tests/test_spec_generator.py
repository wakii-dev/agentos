"""Spec generator — Capture (worker-fidelity spec, R-02).

Proves the capture end closes the loop: a requirement analysis becomes a VALIDATED
skill_spec that the interpreter executes and the contract trial verifies — fully
deterministic in mock mode (no live LLM).
"""

import asyncio
import json
import os

import pandas as pd
import pytest

from services.runtime.ai.job_analyzer import analyze_requirement
from services.runtime.ai.spec_generator import compute_spec_hash, generate_skill_specs
from services.runtime.ai.spec_inference import infer_output_schema as _infer_output_schema
from services.runtime.specs.trial import contract_trial_runner
from services.runtime.specs.validator import validate_skill_spec


def _analysis() -> dict:
    return {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [{"name": "cqt_files", "type": "file", "description": "CQT files"}],
        "business_rules": [{"id": "BR-03", "condition": "x", "action": "y", "priority": 2}],
        "decision_points": [], "human_gates": [], "summary": "Đối soát giao dịch",
        "detailed_operations": [
            {"kind": "merge", "description": "gộp",
             "params_sketch": {"mode": "concat", "expected_parts": 2,
                               "dedupe_key": ["txn_id"], "dedupe_strategy": "keep_first"}},
            {"kind": "transform", "description": "làm sạch",
             "params_sketch": {"rules": [{"type": "drop_rows", "predicate": "expr: txn_id == null"}]}},
        ],
    }


def _files() -> list[pd.DataFrame]:
    return [
        pd.DataFrame({"txn_id": ["T1", "T2"], "amount": [10, 20]}),
        pd.DataFrame({"txn_id": ["T1", None], "amount": [10, 5]}),  # dup + null
    ]


class TestGenerate:
    def test_produces_valid_spec(self):
        res = generate_skill_specs(_analysis(), mock=True)
        assert res["ok"]
        assert res["rejected"] == []
        spec = res["data"]["skill_specs"][0]
        assert validate_skill_spec(spec).ok
        assert [o["kind"] for o in spec["operations"]] == ["merge", "transform"]

    def test_input_ref_chain_wired(self):
        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        ops = spec["operations"]
        assert ops[0]["input_ref"] == "cqt_files"           # from data_source
        assert ops[1]["input_ref"] == "op_0_merge.output"   # chained

    def test_br_coverage_enforced(self):
        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        claimed = set(spec["provenance"]["source_br"])
        covered = {br for c in spec["acceptance_criteria"] for br in c.get("source_br", [])}
        assert claimed and claimed <= covered  # every claimed BR has a covering AC

    def test_acceptance_derived_from_dedupe_key(self):
        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        ids = {c["id"] for c in spec["acceptance_criteria"]}
        assert "AC-nonnull-txn_id" in ids and "AC-unique-txn_id" in ids

    def test_invalid_detailed_op_is_rejected_failclosed(self):
        bad = _analysis()
        bad["detailed_operations"] = [{"kind": "frobnicate", "params_sketch": {}}]
        res = generate_skill_specs(bad, mock=True)
        assert not res["ok"]
        assert res["rejected"]  # validation caught it, not emitted


def _analysis_with_schema() -> dict:
    """An analysis whose transform CASTS then RENAMES, so the assembler INFERS a
    real, GUARANTEED ``outputs[0].schema`` (code:string, amount:decimal).

    The rename target ``code`` is only declared because its source ``ma_gd`` is a
    cast-pinned column: ``cast`` fail-closes if ``ma_gd`` is absent, so the
    interpreter GUARANTEES ``code`` survives at the cast dtype. A rename of an
    *un-pinned* source would NOT be declared (pandas ``rename`` silently no-ops on
    an absent key, so its target is not guaranteed — declaring it would false-fail
    a clean run). This is the sound, load-bearing inference path."""
    return {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [{"name": "ledger", "type": "table"}],
        "business_rules": [], "decision_points": [], "human_gates": [],
        "summary": "Ép kiểu rồi đổi tên",
        "detailed_operations": [
            {"kind": "transform", "description": "chuẩn hoá",
             "params_sketch": {"rules": [
                 {"type": "cast", "field": "ma_gd", "to_type": "string"},
                 {"type": "rename", "map": {"ma_gd": "code"}},
                 {"type": "cast", "field": "amount", "to_type": "decimal(18,2)"},
             ]}},
        ],
    }


class TestProvenanceTenant:
    """generate_skill_specs stamps the tenant of origin into provenance."""

    def test_tenant_stamped_on_mock_path(self):
        spec = generate_skill_specs(_analysis(), tenant_id="fptshop", mock=True)["data"]["skill_specs"][0]
        assert spec["provenance"]["tenant"] == "fptshop"

    def test_tenant_empty_string_when_absent(self):
        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        assert spec["provenance"]["tenant"] == ""  # present, empty — not missing

    def test_tenant_is_part_of_deterministic_hash(self):
        a = generate_skill_specs(_analysis(), tenant_id="t1", mock=True)["data"]["skill_specs"][0]
        b = generate_skill_specs(_analysis(), tenant_id="t2", mock=True)["data"]["skill_specs"][0]
        # Different tenant -> different content -> different hash (tenant is covered).
        assert a["code_hash"] != b["code_hash"]
        # …and the stored hash still reproduces from the emitted spec (tenant incl.).
        assert compute_spec_hash(a) == a["code_hash"]
        assert compute_spec_hash(b) == b["code_hash"]


class TestInferredOutputSchema:
    """The always-present AC-schema (output_schema) criterion is LOAD-BEARING on
    the capture path: the assembler infers outputs[0].schema from rename+cast so
    acceptance.py actually verifies columns/dtypes."""

    def test_schema_inferred_from_rename_and_cast(self):
        spec = generate_skill_specs(_analysis_with_schema(), mock=True)["data"]["skill_specs"][0]
        schema = spec["outputs"][0].get("schema")
        assert schema is not None, "assembler must infer an output schema"
        # code = cast-pinned source ma_gd renamed -> string (GUARANTEED, not a bare
        # rename of an un-pinned source); amount = cast field -> to_type.
        assert schema["code"] == "string"
        assert schema["amount"] == "decimal(18,2)"

    def test_rename_of_unpinned_source_is_not_declared(self):
        # SOUNDNESS: a rename whose SOURCE is not a cast-pinned (provably-present)
        # column must NOT be declared — pandas.rename silently no-ops on an absent
        # key, so the target may never exist; declaring it would false-fail a clean
        # run. Only the cast field (amount) is guaranteed, so only it is declared.
        analysis = {
            "domain_detected": "finance", "confidence": 0.9,
            "data_sources": [{"name": "ledger", "type": "table"}],
            "business_rules": [], "decision_points": [], "human_gates": [],
            "summary": "rename un-pinned source + cast",
            "detailed_operations": [
                {"kind": "transform", "params_sketch": {"rules": [
                    {"type": "rename", "map": {"ma_gd": "code"}},     # un-pinned source
                    {"type": "cast", "field": "amount", "to_type": "decimal(18,2)"},
                ]}},
            ],
        }
        spec = generate_skill_specs(analysis, mock=True)["data"]["skill_specs"][0]
        schema = spec["outputs"][0].get("schema")
        assert schema == {"amount": "decimal(18,2)"}, schema  # 'code' NOT declared
        # And it must not false-fail when the rename source is absent at runtime.
        inputs = {"ledger": pd.DataFrame({"amount": ["10.0", "20.0"]})}  # no 'ma_gd'
        report = asyncio.run(contract_trial_runner(spec, inputs))
        by_id = {c["id"]: c["passed"] for c in report["acceptance"]}
        assert by_id["AC-schema"] is True, report["acceptance"]  # no false-fail

    def test_terminal_report_narrowing_drops_undeclared_cast_col(self):
        # SOUNDNESS: a trailing report with columns=[...] narrows the OUTPUT to
        # exactly those columns. A cast-pinned column NOT kept by the report does
        # not survive -> it must be EXCLUDED from the declared schema (else the
        # report's column-drop would false-fail a clean run). The kept report
        # column (txn_id) IS guaranteed present (report fail-closes if absent, then
        # selects data[columns]), so it is declared as 'any' (dtype unknown) — and
        # the cast-pinned 'amount' is dropped because report did not keep it.
        analysis = {
            "domain_detected": "finance", "confidence": 0.9,
            "data_sources": [{"name": "ledger", "type": "table"}],
            "business_rules": [], "decision_points": [], "human_gates": [],
            "summary": "cast then report-narrow",
            "detailed_operations": [
                {"kind": "transform", "params_sketch": {"rules": [
                    {"type": "cast", "field": "amount", "to_type": "decimal(18,2)"},
                ]}},
                {"kind": "report", "params_sketch": {"format": "csv", "columns": ["txn_id"]}},
            ],
        }
        spec = generate_skill_specs(analysis, mock=True)["data"]["skill_specs"][0]
        # report keeps only txn_id: 'amount' (cast-pinned) is dropped, txn_id is
        # the GUARANTEED report column -> declared 'any'.
        assert spec["outputs"][0].get("schema") == {"txn_id": "any"}, spec["outputs"][0]
        inputs = {"ledger": pd.DataFrame({"txn_id": ["A", "B"], "amount": ["10.0", "20.0"]})}
        report = asyncio.run(contract_trial_runner(spec, inputs))
        by_id = {c["id"]: c["passed"] for c in report["acceptance"]}
        assert by_id["AC-schema"] is True, report["acceptance"]  # no false-fail (real pass)

    def test_merge_dedupe_key_is_declared_and_survives_trial(self):
        # SOUNDNESS (T-B1, merge rule): a merge with dedupe_strategy != 'none'
        # GUARANTEES every dedupe_key column survives — merge.py raises
        # OperationError ("dedupe_key columns absent") if one is missing, so any run
        # reaching acceptance carries it. The _analysis() chain is
        # merge(dedupe txn_id) -> transform(drop_rows); txn_id is declared 'any'
        # (dtype unknown) and the real trial proves AC-schema is a true pass.
        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        assert spec["outputs"][0].get("schema") == {"txn_id": "any"}, spec["outputs"][0]
        report = asyncio.run(contract_trial_runner(spec, {"cqt_files": _files()}))
        by_id = {c["id"]: c["passed"] for c in report["acceptance"]}
        assert report["status"] == "pass", report["output_summary"]
        assert by_id["AC-schema"] is True, report["acceptance"]  # declared col survives

    def test_ac_schema_passes_for_clean_output(self):
        spec = generate_skill_specs(_analysis_with_schema(), mock=True)["data"]["skill_specs"][0]
        # ma_gd cast to string then renamed 'code'; amount cast to numeric -> both
        # declared dtypes hold (cast forces them) -> real pass.
        inputs = {"ledger": pd.DataFrame({"ma_gd": ["A", "B"], "amount": ["10.0", "20.0"]})}
        report = asyncio.run(contract_trial_runner(spec, inputs))
        by_id = {c["id"]: c["passed"] for c in report["acceptance"]}
        assert by_id["AC-schema"] is True, report["acceptance"]  # real pass, not advisory(None)

    def test_ac_schema_fails_when_declared_output_column_missing(self):
        # LOAD-BEARING FALSE (reachable in the sound model): hand a spec whose
        # declared output table never materialises the declared column -> AC-schema
        # FAILS honestly (it is a true contract violation, not a silent green).
        spec = generate_skill_specs(_analysis_with_schema(), mock=True)["data"]["skill_specs"][0]
        # Surgically declare an extra column the operations do NOT produce; the
        # interpreter output lacks it, so the always-present AC-schema must fail.
        spec["outputs"][0]["schema"]["ghost_total"] = "decimal(18,2)"
        from services.runtime.ai.spec_generator import _stamp_spec_hash
        _stamp_spec_hash(spec)
        inputs = {"ledger": pd.DataFrame({"ma_gd": ["A", "B"], "amount": ["10.0", "20.0"]})}
        report = asyncio.run(contract_trial_runner(spec, inputs))
        by_id = {c["id"]: c["passed"] for c in report["acceptance"]}
        assert by_id["AC-schema"] is False, report["acceptance"]  # honest missing-col fail
        assert report["status"] != "pass"  # a violated criterion blocks the green

    def test_aggregate_declares_group_keys_and_outputs_that_survive(self):
        # SOUNDNESS (T-B1, aggregate rule): aggregate emits EXACTLY its group_by
        # keys (kept as columns via as_index=False) + each aggregations[].as, and
        # RESETS the frame to those columns. Both are interpreter-guaranteed
        # (aggregate fail-closes on an absent group key / aggregation field). The
        # real trial proves map_id + total_amount survive and AC-schema is a true
        # pass — declaring them never false-fails.
        analysis = {
            "domain_detected": "finance", "confidence": 0.9,
            "data_sources": [{"name": "ledger", "type": "table"}],
            "business_rules": [], "decision_points": [], "human_gates": [],
            "summary": "duplicate-MAP sum",
            "detailed_operations": [
                {"kind": "aggregate", "params_sketch": {
                    "group_by": ["map_id"],
                    "aggregations": [{"field": "amount", "func": "sum", "as": "total_amount"}],
                }},
            ],
        }
        spec = generate_skill_specs(analysis, mock=True)["data"]["skill_specs"][0]
        assert spec["outputs"][0].get("schema") == {"map_id": "any", "total_amount": "any"}, \
            spec["outputs"][0]
        inputs = {"ledger": pd.DataFrame(
            {"map_id": ["M1", "M1", "M2"], "amount": [1.0, 2.0, 3.0]}
        )}
        report = asyncio.run(contract_trial_runner(spec, inputs))
        by_id = {c["id"]: c["passed"] for c in report["acceptance"]}
        assert report["status"] == "pass", report["output_summary"]
        assert by_id["AC-schema"] is True, report["acceptance"]

    def test_merge_join_key_declared_and_survives_trial(self):
        # SOUNDNESS (T-B1, merge mode=join rule): a join GUARANTEES every join_key
        # column survives (merge.py raises if a join key is absent from an input),
        # so it is declared as 'any'. A two-input join is built directly (the mock
        # composer routes one source for a single-worker analysis) and run through
        # the SAME interpreter; the join_key 'k' survives -> AC-schema is a true pass.
        spec = {
            "skill_id": "j", "name": "J", "skill_type": "transform", "version": 1,
            "mission": "join two tables",
            "inputs": [{"name": "a", "type": "table", "source": "user"},
                       {"name": "b", "type": "table", "source": "user"}],
            "outputs": [{"name": "j_out", "type": "table", "schema": _infer_output_schema([
                {"kind": "merge", "params": {"mode": "join", "join_key": ["k"]}},
            ])}],
            "operations": [{"id": "op_0_merge", "kind": "merge", "input_ref": ["a", "b"],
                            "params": {"mode": "join", "join_key": ["k"], "join_how": "inner"}}],
            "acceptance_criteria": [{"id": "AC-schema", "kind": "output_schema", "expect": "ok"}],
            "code_gen": {"escape_hatch": False, "custom_python": None},
        }
        assert spec["outputs"][0]["schema"] == {"k": "any"}, spec["outputs"][0]
        inputs = {"a": pd.DataFrame({"k": ["1", "2"], "va": [10, 20]}),
                  "b": pd.DataFrame({"k": ["1", "2"], "vb": [1, 2]})}
        report = asyncio.run(contract_trial_runner(spec, inputs))
        by_id = {c["id"]: c["passed"] for c in report["acceptance"]}
        assert report["status"] == "pass", report["output_summary"]
        assert by_id["AC-schema"] is True, report["acceptance"]

    def test_fetch_columns_not_declared_deferred(self):
        # SOUNDNESS (T-B1, fetch DEFERRED): the fetch executor returns the supplied
        # external frame VERBATIM and validates NO columns, so no column is
        # interpreter-guaranteed to survive a fetch. A fetch-only chain must declare
        # NO schema (declaring a fetch column would false-fail when the upload lacks
        # it). This pins the deliberate deferral.
        from services.runtime.ai.spec_inference import infer_output_schema
        ops = [{"kind": "fetch", "params": {"source": "upload", "columns": ["txn_id"]}}]
        assert infer_output_schema(ops) == {}

    def test_extra_passthrough_column_does_not_false_fail(self):
        # SUBSET check: an undeclared passthrough column ('note') in the output must
        # NOT break AC-schema (we declare only confident cols; extras are ignored).
        spec = generate_skill_specs(_analysis_with_schema(), mock=True)["data"]["skill_specs"][0]
        assert "note" not in spec["outputs"][0]["schema"]
        inputs = {"ledger": pd.DataFrame(
            {"ma_gd": ["A", "B"], "amount": ["10.0", "20.0"], "note": ["x", "y"]}
        )}
        report = asyncio.run(contract_trial_runner(spec, inputs))
        by_id = {c["id"]: c["passed"] for c in report["acceptance"]}
        assert by_id["AC-schema"] is True, report["acceptance"]


class TestFullLoop:
    def test_generate_execute_verify(self):
        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        trial = asyncio.run(contract_trial_runner(spec, {"cqt_files": _files()}))
        assert trial["status"] == "pass", trial["output_summary"]
        by_id = {c["id"]: c["passed"] for c in trial["acceptance"]}
        assert by_id["AC-nonnull-txn_id"] is True
        assert by_id["AC-unique-txn_id"] is True

    def test_analyze_then_generate_chain(self):
        # job_analyzer (mock) now emits detailed_operations → spec_generator consumes them
        analyzed = analyze_requirement("Đối soát giao dịch ví điện tử, đối chiếu sổ cái kế toán", mock=True)
        assert analyzed["ok"]
        analysis = analyzed["data"]["analysis"]
        assert analysis.get("detailed_operations"), "job_analyzer must emit detailed_operations"
        res = generate_skill_specs(analysis, mock=True)
        assert res["ok"]
        assert all(validate_skill_spec(s).ok for s in res["data"]["skill_specs"])


class TestTeamProposalSkills:
    def test_uses_proposal_skill_identity(self):
        proposal = {"skills": [{"id": "an_khoa", "name": "An Khoa", "skill_type": "transform"}]}
        spec = generate_skill_specs(_analysis(), proposal, mock=True)["data"]["skill_specs"][0]
        assert spec["skill_id"] == "an_khoa"
        assert spec["name"] == "An Khoa"


class TestMultiSource:
    """Two-source workers must keep BOTH sources — never collapse to data_sources[0]."""

    def _two_source_analysis(self) -> dict:
        return {
            "domain_detected": "finance",
            "summary": "Đối soát BI với CQT",
            "data_sources": [
                {"name": "BI portal", "type": "table"},
                {"name": "CQT portal", "type": "file", "file_count": 6},
            ],
            "business_rules": [{"id": "BR-03"}, {"id": "BR-05"}],
            "detailed_operations": [],
        }

    def _scoped_analysis(self) -> dict:
        # CQT + BCBH are real inputs; HD_Loi is a pipeline-GENERATED output that
        # must never become a worker input.
        return {
            "domain_detected": "finance", "summary": "Đối soát hóa đơn CQT với BCBH",
            "data_sources": [
                {"name": "HDBR CQT", "type": "file"},
                {"name": "HDBR BCBH", "type": "file"},
                {"name": "HD Loi", "type": "file",
                 "access_method": "Sinh ra tự động trong quá trình xử lý Phase 3"},
            ],
            "business_rules": [{"id": "BR-03"}, {"id": "BR-05"}],
            "detailed_operations": [],
        }

    def test_each_worker_scoped_to_its_own_source(self):
        # A transform_cqt worker gets ONLY the CQT source; transform_bcbh gets ONLY
        # BCBH — NOT every source merged into one nonsensical table.
        proposal = {"skills": [
            {"id": "worker_03_transform_cqt", "name": "An Khoa", "skill_type": "transform"},
            {"id": "worker_04_transform_bcbh", "name": "An Tuyền", "skill_type": "transform"},
        ]}
        specs = generate_skill_specs(self._scoped_analysis(), proposal, mock=True)["data"]["skill_specs"]
        by_id = {s["skill_id"]: s for s in specs}
        cqt_inputs = [i["name"] for i in by_id["worker_03_transform_cqt"]["inputs"]]
        bcbh_inputs = [i["name"] for i in by_id["worker_04_transform_bcbh"]["inputs"]]
        assert cqt_inputs == ["hdbr_cqt"], cqt_inputs
        assert bcbh_inputs == ["hdbr_bcbh"], bcbh_inputs

    def test_explicit_composer_source_binding_overrides_heuristic(self):
        # The composer declares each worker's sources; the generator must honour that
        # explicit binding rather than guessing by id/mission token overlap.
        from services.runtime.ai.spec_generator import _sources_for_skill
        analysis = {"data_sources": [
            {"name": "CQT portal", "type": "file"},
            {"name": "BI report", "type": "file"},
            {"name": "Ref DB", "type": "database"},
        ]}
        # a transform worker whose id screams "cqt" but is BOUND to BI → BI wins
        t = _sources_for_skill(analysis, {"id": "worker_03_transform_cqt", "sources": ["BI report"]}, "transform")
        assert [s["name"] for s in t] == ["BI report"]
        # a reconcile worker bound to a non-default pair → exactly that pair
        r = _sources_for_skill(analysis, {"id": "worker_07_reconcile", "sources": ["CQT portal", "Ref DB"]}, "reconcile")
        assert [s["name"] for s in r] == ["CQT portal", "Ref DB"]
        # an unmatched binding falls through to the heuristic (never empty)
        f = _sources_for_skill(analysis, {"id": "worker_x", "sources": ["does-not-exist"]}, "transform")
        assert len(f) == 1

    def test_generated_output_source_is_not_an_input(self):
        # The "Sinh ra tự động" source is an OUTPUT — it must not appear as an input
        # on any worker (the "merge all 6 incl. 2 generated files" bug).
        proposal = {"skills": [{"id": "worker_07_reconcile", "name": "An Thảo", "skill_type": "reconcile"}]}
        spec = generate_skill_specs(self._scoped_analysis(), proposal, mock=True)["data"]["skill_specs"][0]
        names = {i["name"] for i in spec["inputs"]}
        assert "hd_loi" not in names, names
        # reconcile compares the two REAL file sources
        assert names == {"hdbr_cqt", "hdbr_bcbh"}, names

    def test_reconcile_worker_compares_two_distinct_inputs(self):
        proposal = {"skills": [{"id": "an_minh", "name": "An Minh", "skill_type": "reconcile"}]}
        spec = generate_skill_specs(self._two_source_analysis(), proposal, mock=True)["data"]["skill_specs"][0]
        assert validate_skill_spec(spec).ok
        recon = [o for o in spec["operations"] if o["kind"] == "reconcile"]
        assert recon, spec["operations"]
        p = recon[0]["params"]
        input_names = {i["name"] for i in spec["inputs"]}
        # left/right resolve to two DIFFERENT declared inputs (not the same ref)
        assert p["left_ref"] != p["right_ref"]
        assert p["left_ref"] in input_names and p["right_ref"] in input_names

    def test_single_multifile_source_carries_real_part_count(self):
        analysis = {
            "domain_detected": "finance", "summary": "Gộp file CQT",
            "data_sources": [{"name": "CQT files", "type": "file", "file_count": 6}],
            "business_rules": [{"id": "BR-06"}], "detailed_operations": [],
        }
        proposal = {"skills": [{"id": "an_khoa", "name": "An Khoa", "skill_type": "transform"}]}
        spec = generate_skill_specs(analysis, proposal, mock=True)["data"]["skill_specs"][0]
        merge = [o for o in spec["operations"] if o["kind"] == "merge"]
        assert merge, spec["operations"]
        assert merge[0]["params"]["expected_parts"] == 6

    def test_self_reconcile_rejected_by_validator(self):
        # left_ref == right_ref compares a source to itself (always reconciles
        # clean) — the validator must reject it so it can never ship silent-green.
        bad = {
            "skill_id": "x", "name": "x", "skill_type": "reconcile", "version": 1,
            "inputs": [{"name": "only_one", "type": "table"}],
            "outputs": [{"name": "out", "type": "table"}],
            "operations": [{"id": "op0", "kind": "reconcile",
                            "params": {"left_ref": "only_one", "right_ref": "only_one", "key": ["id"]}}],
            "acceptance_criteria": [{"id": "AC-schema", "kind": "output_schema", "expect": "ok"}],
            "provenance": {"source_br": []},
        }
        res = validate_skill_spec(bad)
        assert not res.ok
        assert any("self" in str(e).lower() or "same ref" in str(e) for e in res.errors)

    def test_repeated_dedupe_key_yields_no_duplicate_ac_ids(self):
        # Removing the per-key `break` must not produce duplicate acceptance ids when
        # a dedupe_key repeats (within an op or across merge ops) — the validator
        # does not flag duplicate AC ids, and a {id: passed} consumer would collapse
        # them, masking a result.
        from services.runtime.ai.spec_generator import _acceptance_from_operations
        ops = [{"id": "m1", "kind": "merge", "params": {"dedupe_key": ["k", "k", "j"]}},
               {"id": "m2", "kind": "merge", "params": {"dedupe_key": ["k"]}}]
        ids = [a["id"] for a in _acceptance_from_operations(ops, ["BR-1"])]
        assert len(ids) == len(set(ids)), ids
        assert "AC-nonnull-k" in ids and "AC-unique-j" in ids

    def test_reconcile_bad_refs_rejected_by_validator(self):
        # A reconcile whose refs don't resolve must be caught at capture time.
        bad = {
            "skill_id": "x", "name": "x", "skill_type": "reconcile", "version": 1,
            "inputs": [{"name": "only_one", "type": "table"}],
            "outputs": [{"name": "out", "type": "table"}],
            "operations": [{"id": "op0", "kind": "reconcile",
                            "params": {"left_ref": "only_one", "right_ref": "ghost", "key": ["id"]}}],
            "acceptance_criteria": [{"id": "AC-schema", "kind": "output_schema", "expect": "ok"}],
            "provenance": {"source_br": []},
        }
        res = validate_skill_spec(bad)
        assert not res.ok
        assert any("right_ref" in str(e) for e in res.errors)


class TestLLMPathRedaction:
    """The real (non-mock) LLM path must (1) mask identity BEFORE send and
    (2) RESTORE tokens in the returned spec — masked sentinels («NAME_1») must
    never reach the persisted spec / the user."""

    def test_redacted_tokens_are_restored_in_returned_spec(self):
        from services.runtime.ai.llm_service import LLMResponse

        captured: dict = {}

        class StubLLM:
            def complete_with_tool(self, **kw):
                # Assert the model never saw the raw identity (redaction on send).
                captured["user_prompt"] = kw["user_prompt"]
                # Model echoes the redacted token back into the mission text.
                return LLMResponse(
                    text="", model="stub", usage={}, latency_ms=1,
                    tool_input={"skill_specs": [{
                        "skill_id": "an_khoa", "name": "An Khoa", "skill_type": "transform",
                        "mission": "Đối soát cho «NAME_1»",
                        "inputs": [{"name": "cqt_files", "type": "file[]", "source": "user"}],
                        "outputs": [{"name": "out", "type": "table"}],
                        "operations": [{"id": "op0", "kind": "transform", "input_ref": "cqt_files",
                                        "params": {"rules": [{"type": "rename", "map": {"a": "b"}}]}}],
                        "acceptance_criteria": [{"id": "AC-schema", "kind": "output_schema", "expect": "ok"}],
                        "provenance": {"source_br": []},
                        "version": 1, "code_hash": "sha256:" + "0" * 64,
                    }]})

        analysis = dict(_analysis())
        analysis["summary"] = "Đối soát cho công ty Nguyễn Văn An"
        res = generate_skill_specs(analysis, mock=False, llm=StubLLM())
        assert res["ok"], res.get("rejected")
        # Identity was masked on the way to the model …
        assert "Nguyễn Văn An" not in captured["user_prompt"]
        # … and restored on the way back (no leftover sentinel).
        mission = res["data"]["skill_specs"][0]["mission"]
        assert "«NAME_1»" not in mission
        assert "Nguyễn Văn An" in mission


class TestDeterministicCodeHash:
    """code_hash is a real, self-excluding, reproducible content hash."""

    def test_code_hash_is_real_sha256_not_placeholder(self):
        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        assert spec["code_hash"].startswith("sha256:")
        digest = spec["code_hash"].split(":", 1)[1]
        assert len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)
        assert digest != "0" * 64  # placeholder retired

    def test_same_analysis_yields_identical_spec_and_hash(self):
        a = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        b = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        assert a == b                         # byte-for-byte identical spec
        assert a["code_hash"] == b["code_hash"]

    def test_hash_matches_compute_spec_hash(self):
        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        assert spec["code_hash"] == compute_spec_hash(spec)

    def test_hash_excludes_itself_recompute_reproduces(self):
        # Mutating only code_hash must NOT change what compute_spec_hash returns;
        # recomputing on the emitted spec reproduces the stored value.
        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        expected = compute_spec_hash(spec)
        tampered = dict(spec)
        tampered["code_hash"] = "sha256:" + "f" * 64
        assert compute_spec_hash(tampered) == expected
        assert compute_spec_hash(tampered) == spec["code_hash"]

    def test_changing_a_param_changes_the_hash(self):
        base = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        changed_analysis = _analysis()
        changed_analysis["detailed_operations"][0]["params_sketch"]["dedupe_key"] = ["other_id"]
        changed = generate_skill_specs(changed_analysis, mock=True)["data"]["skill_specs"][0]
        assert changed["code_hash"] != base["code_hash"]

    def test_changing_skill_identity_changes_the_hash(self):
        base = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        proposal = {"skills": [{"id": "an_khoa", "name": "An Khoa", "skill_type": "transform"}]}
        other = generate_skill_specs(_analysis(), proposal, mock=True)["data"]["skill_specs"][0]
        assert other["code_hash"] != base["code_hash"]

    def test_unicode_canonicalisation_is_stable(self):
        # ensure_ascii=False path: Vietnamese mission must hash reproducibly.
        a = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        assert compute_spec_hash(a) == compute_spec_hash(dict(a))

    def test_hash_is_key_insertion_order_independent(self):
        # sort_keys canonicalisation: same content in different insertion order
        # (top-level AND nested) must hash identically. Guards against any future
        # switch away from sort_keys that would make persistence order leak in.
        s1 = {"b": 1, "a": {"y": 2, "x": 3}, "code_hash": "ignored"}
        s2 = {"a": {"x": 3, "y": 2}, "b": 1}
        assert compute_spec_hash(s1) == compute_spec_hash(s2)

    def test_hash_survives_json_roundtrip(self):
        # The spec is persisted/transported as JSON. Recomputing the hash on the
        # round-tripped spec MUST reproduce the stored value (Unicode-safe).
        import json

        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        roundtrip = json.loads(json.dumps(spec, ensure_ascii=False))
        assert compute_spec_hash(roundtrip) == spec["code_hash"]

    def test_hash_is_stable_across_processes(self):
        # Reproducibility must not depend on PYTHONHASHSEED (no set/dict-hash
        # ordering leaking into the canonical form). Recompute in a fresh
        # interpreter with a randomised seed and compare to this process.
        import subprocess
        import sys

        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        in_process = spec["code_hash"]
        code = (
            "import json,sys;"
            "from services.runtime.ai.spec_generator import compute_spec_hash;"
            "print(compute_spec_hash(json.load(sys.stdin)))"
        )
        out = subprocess.run(
            [sys.executable, "-c", code],
            input=json.dumps(spec, ensure_ascii=False),
            capture_output=True, text=True,
            env={**os.environ, "PYTHONHASHSEED": "424242"},
        )
        assert out.returncode == 0, out.stderr
        assert out.stdout.strip() == in_process

    def test_restamp_is_idempotent(self):
        # Re-stamping (mock assembler stamps, generate_skill_specs re-stamps) must
        # never change the value — code_hash is excluded from its own input.
        from services.runtime.ai.spec_generator import _stamp_spec_hash

        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        first = spec["code_hash"]
        _stamp_spec_hash(spec)
        _stamp_spec_hash(spec)
        assert spec["code_hash"] == first

    def test_reordering_operations_changes_the_hash(self):
        # Operation ORDER is semantically load-bearing (input_ref chaining), so a
        # different order must yield a different hash — the canonical form is not
        # accidentally order-insensitive for list values.
        spec = generate_skill_specs(_analysis(), mock=True)["data"]["skill_specs"][0]
        reordered = dict(spec)
        reordered["operations"] = list(reversed(spec["operations"]))
        assert compute_spec_hash(reordered) != spec["code_hash"]


def test_unredact_obj_walks_nested_structures():
    from services.runtime.ai.redactor import Redactor, RedactionPolicy
    r = Redactor()
    pol = RedactionPolicy(domain="finance", feature="t", mask_identity=True, use_presidio_ner=False)
    obj = {"summary": "Công ty Nguyễn Văn An", "rules": [{"who": "Trần Thị Bình duyệt"}]}
    red, tm = r.redact(obj, pol)
    assert "«NAME_1»" in red["summary"]  # redaction happened
    restored = r.unredact_obj(red, tm)
    assert restored["summary"] == "Công ty Nguyễn Văn An"
    assert restored["rules"][0]["who"] == "Trần Thị Bình duyệt"


# --- Bug B regression: real analyses often omit detailed_operations; every
# data-processing worker must still get a valid (skeleton) spec to edit. ---
class TestSkeletonWhenNoDetailedOps:
    def test_spec_per_worker_from_skill_type(self):
        analysis = {
            "domain_detected": "finance",
            "data_sources": [{"name": "cqt", "type": "file"}],
            "business_rules": [{"id": "BR-06", "condition": "x", "action": "y", "priority": 2}],
            "summary": "đối soát",
            # NO detailed_operations — the real LLM analyzer may omit them.
        }
        proposal = {"skills": [
            {"id": "ag_up", "name": "An Hoàng", "skill_type": "form_upload"},
            {"id": "ag_tf", "name": "An Tuấn", "skill_type": "transform"},
            {"id": "ag_map", "name": "An Khoa", "skill_type": "mapping"},
            {"id": "ag_det", "name": "An Bảo", "skill_type": "detect"},
            {"id": "ag_rep", "name": "An Thu", "skill_type": "report"},
            {"id": "ag_appr", "name": "An Lan", "skill_type": "approval"},
        ]}
        res = generate_skill_specs(analysis, proposal, tenant_id="fptshop", mock=True)
        assert res["ok"]
        assert res["rejected"] == []
        specs = res["data"]["skill_specs"]
        # 5 processing workers get a spec; the approval worker is skipped.
        assert len(specs) == 5
        # Synthesis (not a lone dedupe skeleton) respects each worker's role.
        first_kind = {s["skill_id"]: s["operations"][0]["kind"] for s in specs}
        assert first_kind["ag_up"] == "fetch"
        assert first_kind["ag_det"] == "detect"
        assert first_kind["ag_rep"] == "report"
        # A transform worker over a multi-file source → chain starts with merge + has transform.
        tf_ops = next(s for s in specs if s["skill_id"] == "ag_tf")["operations"]
        tf_kinds = [o["kind"] for o in tf_ops]
        assert "merge" in tf_kinds and "transform" in tf_kinds
        for s in specs:
            assert validate_skill_spec(s).ok, s["skill_id"]
            assert s["provenance"]["tenant"] == "fptshop"
            # R-02: every synthesised op carries a human-readable description (no silent skeleton).
            assert all(o.get("description") for o in s["operations"]), s["skill_id"]


class TestOperationDescriptionSchema:
    """R-02 schema change: an operation may carry `description` + `source_br`."""

    def test_op_with_description_and_source_br_validates(self):
        spec = {
            "skill_id": "p",
            "name": "p",
            "skill_type": "transform",
            "version": 1,
            "inputs": [{"name": "tbl", "type": "table"}],
            "outputs": [{"name": "out", "type": "table"}],
            "operations": [
                {
                    "id": "op_0_transform",
                    "kind": "transform",
                    "input_ref": "tbl",
                    "params": {"rules": [{"type": "dedupe"}]},
                    "description": "Khử trùng lặp bản ghi.",
                    "source_br": ["BR-07"],
                }
            ],
        }
        result = validate_skill_spec(spec)
        assert result.ok, [str(e) for e in result.errors]

    def test_operation_kinds_schema_allows_description_and_source_br(self):
        import json
        from pathlib import Path

        from services.runtime.specs import validator as v

        schema = json.loads(
            (Path(v.__file__).parent / "schemas" / "operation_kinds.schema.json")
            .read_text(encoding="utf-8")
        )
        op_props = schema["$defs"]["operation"]["properties"]
        assert "description" in op_props
        assert "source_br" in op_props


class TestScopedSkillTypesGetSpecs:
    """Regression for the 'An Khoa — Đặc tả chưa được tạo' bug.

    Every SCOPED data-processing worker (transform / form_upload / fetch / …) must get a
    VALID spec from the skill_type-aware synthesizer, NOT inherit the whole-team
    ``detailed_operations`` chain whose free-form ``params_sketch`` (source as a human
    label, merge key as a string, report format 'Excel (.xlsx)', cast rules without
    ``to_type``, detect checks as ``expr/name``) fails operation_kinds validation — which
    rejected transform/form_upload workers (no spec generated; 'Tạo lại đặc tả' a no-op).
    Non-op skill_types (approval/notify) stay spec-less BY DESIGN — skipped, not rejected.
    """

    def _team(self) -> dict:
        return {"skills": [
            {"id": "worker_fetch_bi", "name": "An Minh", "skill_type": "fetch", "sources": ["Cổng BI"]},
            {"id": "worker_upload_cqt", "name": "An Linh", "skill_type": "form_upload", "sources": ["File CQT"]},
            {"id": "worker_transform_bi", "name": "An Khoa", "skill_type": "transform", "sources": ["Cổng BI"]},
            {"id": "worker_transform_cqt", "name": "An Tú", "skill_type": "transform", "sources": ["File CQT"]},
            {"id": "worker_reconcile", "name": "An Hà", "skill_type": "reconcile", "sources": ["Cổng BI", "File CQT"]},
            {"id": "worker_detect", "name": "An Phúc", "skill_type": "detect", "sources": []},
            {"id": "worker_report", "name": "An Thảo", "skill_type": "report", "sources": []},
            {"id": "worker_approval", "name": "An Việt", "skill_type": "approval", "sources": []},
            {"id": "worker_notify", "name": "An Châu", "skill_type": "notify", "sources": []},
        ]}

    def _analysis(self) -> dict:
        # The analyzer's free-form params_sketch — the exact non-canonical shape that
        # rejected transform/form_upload before the fix.
        return {
            "domain_detected": "finance", "confidence": 0.7, "summary": "Đối soát BI vs CQT",
            "data_sources": [
                {"name": "Cổng BI", "type": "web_application", "description": "Cổng BI"},
                {"name": "File CQT", "type": "file", "description": "File CQT"},
            ],
            "business_rules": [{"id": "BR-01", "condition": "x", "action": "y", "priority": 1}],
            "decision_points": [], "human_gates": [],
            "detailed_operations": [
                {"kind": "fetch", "params_sketch": {"source": "Cổng BI (Business Intelligence Portal)",
                                                    "filter": "kỳ", "output_fields": ["Số hóa đơn"]}},
                {"kind": "transform", "params_sketch": {"rules": [{"to": "string", "type": "cast", "field": "Số hóa đơn"}],
                                                        "apply_to": ["Cổng BI"]}},
                {"kind": "reconcile", "params_sketch": {"key": "Số hóa đơn", "join_type": "full outer join"}},
                {"kind": "report", "params_sketch": {"format": "Excel (.xlsx)", "sheets": [{"name": "Tổng hợp"}]}},
            ],
        }

    def test_scoped_data_workers_all_get_valid_specs(self):
        res = generate_skill_specs(self._analysis(), self._team(), mock=True)
        assert res["ok"] is True
        assert res["rejected"] == [], f"no data-processing worker should be rejected: {res['rejected']}"
        by_id = {s["skill_id"] for s in res["data"]["skill_specs"]}
        for aid in ("worker_fetch_bi", "worker_upload_cqt", "worker_transform_bi",
                    "worker_transform_cqt", "worker_reconcile", "worker_detect", "worker_report"):
            assert aid in by_id, f"{aid} must have a generated spec (was rejected before the fix)"
        # Non-op skill_types are intentionally spec-less — skipped, NOT rejected.
        assert "worker_approval" not in by_id
        assert "worker_notify" not in by_id
        # Defence in depth: every emitted spec re-validates against operation_kinds.
        for s in res["data"]["skill_specs"]:
            assert validate_skill_spec(s).ok, f"{s['skill_id']} spec must validate"

    def test_transform_worker_is_scoped_not_whole_pipeline(self):
        """A transform worker gets its OWN normalize chain (transform ops), not the whole
        team's fetch→merge→reconcile→detect→report pipeline."""
        res = generate_skill_specs(self._analysis(), self._team(), mock=True)
        spec = next(s for s in res["data"]["skill_specs"] if s["skill_id"] == "worker_transform_bi")
        kinds = {op["kind"] for op in spec["operations"]}
        assert "transform" in kinds
        assert "reconcile" not in kinds and "report" not in kinds, \
            "a scoped transform worker must not carry the whole-team reconcile/report ops"
