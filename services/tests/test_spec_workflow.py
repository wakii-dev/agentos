"""Graph + skill_specs → runnable WorkflowDefinition (worker-fidelity P2 / R-05).

Proves activation builds an EXECUTABLE workflow: spec'd nodes become ai_generated
steps the executor runs through the interpreter, edges become depends_on, the
definition parses as a WorkflowDefinition, and the original graph is preserved for
display. The E2E test runs a built step end-to-end.
"""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from services.runtime.ai.spec_generator import generate_skill_specs
from services.runtime.ai.spec_inputs import normalize_upload_input_types
from services.runtime.ai.spec_workflow import (
    build_workflow_definition,
    derive_run_inputs,
    derive_run_inputs_from_definition,
)
from services.runtime.dsl import parse_workflow
from services.runtime.executor import Executor

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"


def _analysis() -> dict:
    return {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [{"name": "cqt_files", "type": "file", "description": "CQT"}],
        "business_rules": [{"id": "BR-03", "condition": "x", "action": "y", "priority": 2}],
        "summary": "đối soát",
        "detailed_operations": [
            {"kind": "merge", "params_sketch": {"mode": "concat", "expected_parts": 2,
                                                "dedupe_key": ["txn_id"], "dedupe_strategy": "keep_first"}},
            {"kind": "transform", "params_sketch": {"rules": [{"type": "drop_rows", "predicate": "expr: txn_id == null"}]}},
        ],
    }


def _spec(skill_id: str = "an_khoa") -> dict:
    proposal = {"skills": [{"id": skill_id, "name": "An Khoa", "skill_type": "transform"}]}
    return generate_skill_specs(_analysis(), proposal, mock=True)["data"]["skill_specs"][0]


class TestBuild:
    def test_specd_node_becomes_ai_generated_step(self):
        graph = {"nodes": [{"id": "an_khoa", "data": {"label": "An Khoa"}}], "edges": []}
        defn = build_workflow_definition(graph, [_spec()], workflow_id="wf_1", name="W")
        step = defn["steps"][0]
        assert step["type"] == "ai_generated"
        assert step["config"]["skill_spec"]["skill_id"] == "an_khoa"
        assert step["inputs"] == {"cqt_files": "${cqt_files}"}  # input wired from run vars

    def test_parses_as_workflow_definition(self):
        graph = {"nodes": [{"id": "an_khoa", "data": {"label": "An Khoa"}}], "edges": []}
        defn = build_workflow_definition(graph, [_spec()], workflow_id="wf_1", name="W")
        wf = parse_workflow(defn)  # must not raise — it's a valid runnable definition
        assert wf.id == "wf_1"
        assert wf.steps[0].type == "ai_generated"

    def test_edges_become_depends_on(self):
        graph = {
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [{"source": "a", "target": "b"}],
        }
        specs = [_spec("a"), _spec("b")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_2", name="W")
        b = next(s for s in defn["steps"] if s["id"] == "b")
        assert b["depends_on"] == ["a"]
        parse_workflow(defn)  # depends_on validates (no dangling / cycle)

    def test_unspecd_node_is_noop(self):
        graph = {"nodes": [{"id": "mystery", "data": {"label": "?"}}], "edges": []}
        defn = build_workflow_definition(graph, [], workflow_id="wf_3", name="W")
        assert defn["steps"][0]["type"] == "noop"
        parse_workflow(defn)

    def test_graph_preserved_for_display(self):
        graph = {"nodes": [{"id": "an_khoa"}], "edges": [], "parallel_groups": [["an_khoa"]]}
        defn = build_workflow_definition(graph, [_spec()], workflow_id="wf_4", name="W")
        assert defn["nodes"] == graph["nodes"]
        assert defn["parallel_groups"] == [["an_khoa"]]

    def test_dangling_edge_filtered(self):
        graph = {"nodes": [{"id": "a"}], "edges": [{"source": "ghost", "target": "a"}]}
        defn = build_workflow_definition(graph, [_spec("a")], workflow_id="wf_5", name="W")
        # edge to a non-existent node must not create a dangling depends_on
        assert "depends_on" not in defn["steps"][0]
        parse_workflow(defn)

    def test_node_id_binds_spec_by_slug(self):
        # The graph node id is the RAW proposal id ("An Khoa"); the spec's skill_id
        # is slug-normalized ("an_khoa"). They must still bind — matching only by
        # exact id would silently drop the spec and emit a no-op (silent-green).
        graph = {"nodes": [{"id": "An Khoa", "data": {"label": "An Khoa"}}], "edges": []}
        defn = build_workflow_definition(graph, [_spec("an_khoa")], workflow_id="wf_slug", name="W")
        step = defn["steps"][0]
        assert step["type"] == "ai_generated"
        assert step["config"]["skill_spec"]["skill_id"] == "an_khoa"
        parse_workflow(defn)

    def test_orphan_spec_logs_warning(self, caplog):
        # A spec that matches no node must not be silently dropped — it's surfaced.
        import logging
        graph = {"nodes": [{"id": "node_a"}], "edges": []}
        with caplog.at_level(logging.WARNING, logger="agentos.ai.spec_workflow"):
            defn = build_workflow_definition(graph, [_spec("totally_other")], workflow_id="wf_orphan", name="W")
        assert defn["steps"][0]["type"] == "noop"  # node had no matching spec
        assert any("did not match any graph node" in r.message for r in caplog.records)

    def test_duplicate_node_id_rejected(self):
        import pytest
        graph = {"nodes": [{"id": "a"}, {"id": "a"}], "edges": []}
        with pytest.raises(ValueError, match="duplicate node id"):
            build_workflow_definition(graph, [_spec("a")], workflow_id="wf_dup", name="W")


class TestRunInputs:
    """The materializer must surface RUN-LEVEL inputs (free ${refs} the user supplies)
    as the workflow's top-level ``inputs`` — without this the run form rendered
    "no parameters" and the run then failed on a missing file/date/enum."""

    def test_build_surfaces_free_input_as_run_input(self):
        # _spec()'s ``cqt_files`` (a file data source) is referenced as ${cqt_files}
        # and produced by no upstream step → it MUST surface as a top-level run input.
        graph = {"nodes": [{"id": "an_khoa", "data": {"label": "An Khoa"}}], "edges": []}
        defn = build_workflow_definition(graph, [_spec()], workflow_id="wf_in", name="W")
        by_name = {i["name"]: i for i in defn.get("inputs", [])}
        assert "cqt_files" in by_name, defn.get("inputs")
        assert by_name["cqt_files"]["required"] is True

    def test_upstream_output_is_not_a_run_input(self):
        # b depends on a; the executor flattens a's outputs into ctx.vars, so b's
        # input that matches an upstream output name is NOT a run input. Only genuine
        # free vars (a's own file input) are surfaced.
        graph = {
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [{"source": "a", "target": "b"}],
        }
        defn = build_workflow_definition(graph, [_spec("a"), _spec("b")], workflow_id="wf_up", name="W")
        names = {i["name"] for i in defn.get("inputs", [])}
        out_names = {
            o["name"]
            for s in (defn["steps"])
            for o in (s.get("config", {}).get("skill_spec", {}).get("outputs", []) or [])
            if o.get("name")
        }
        assert names.isdisjoint(out_names)  # no run input is also an upstream output

    def test_derive_from_definition_backfills_legacy(self):
        # A stored team-built definition whose top-level inputs was never populated:
        # the read-time fallback recovers the file input from the persisted steps.
        defn = {
            "steps": [{
                "id": "n1", "type": "ai_generated",
                "inputs": {"file_upload": "${file_upload}"},
                "config": {"skill_spec": {
                    "skill_id": "a",
                    "inputs": [{"name": "file_upload", "type": "file[]", "required": True}],
                    "outputs": [],
                }},
            }],
        }
        out = derive_run_inputs_from_definition(defn)
        assert out == [{"name": "file_upload", "type": "file[]", "required": True}]

    def test_activity_outputs_are_not_exposed_as_user_inputs(self):
        defn = {
            "steps": [
                {
                    "id": "read_period", "type": "activity", "activity": "dataset_read",
                    "inputs": {"dataset_id": "${stored.dataset_id}"}, "data": "legacy-shape",
                },
                {
                    "id": "filter_rows", "type": "ai_generated",
                    "inputs": {"frame": "${frame}", "cutoff": "${cutoff}"},
                    "config": {"skill_spec": {
                        "skill_id": "filter_rows",
                        "inputs": [
                            {"name": "frame", "type": "table", "source": "skill"},
                            {"name": "cutoff", "type": "date", "source": "user"},
                        ],
                        "outputs": [],
                    }},
                },
            ],
        }

        assert derive_run_inputs_from_definition(defn) == [
            {"name": "cutoff", "type": "date", "required": True},
        ]

    def test_upload_single_file_typed_as_form_file(self):
        # An intake single-file upload skill_spec input encodes the RUNTIME frame shape
        # ("table"), but ``source == "upload"`` ⇒ the run form must see a FILE type so it
        # renders a FileDrop, NOT a text field. A single file → "file"; ``source`` is
        # carried so the FE can defend. render facets (accept) still flow through.
        steps = [{
            "id": "n1", "type": "ai_generated",
            "inputs": {"f": "${cqt_upload}"},
            "config": {"skill_spec": {"skill_id": "a", "inputs": [], "outputs": []}},
        }]
        node_spec = {"n1": {"skill_id": "a", "inputs": [
            {"name": "cqt_upload", "type": "table", "source": "upload",
             "required": True, "accept": "*.xlsx"}]}}
        out = derive_run_inputs(steps, set(), node_spec)
        assert out == [{"name": "cqt_upload", "type": "file", "required": True,
                        "source": "upload", "accept": "*.xlsx"}]

    def test_upload_folder_typed_as_form_file_array(self):
        # A folder/multi upload (skill_spec type already "file[]") stays "file[]".
        steps = [{"id": "n1", "type": "ai_generated", "inputs": {"f": "${folder_upload}"},
                  "config": {"skill_spec": {"skill_id": "a", "inputs": [], "outputs": []}}}]
        node_spec = {"n1": {"skill_id": "a", "inputs": [
            {"name": "folder_upload", "type": "file[]", "source": "upload", "required": True}]}}
        out = derive_run_inputs(steps, set(), node_spec)
        assert out == [{"name": "folder_upload", "type": "file[]", "required": True,
                        "source": "upload"}]

    def test_non_upload_input_type_unchanged(self):
        # A non-upload input keeps its declared type + carries NO source marker — the
        # fix is scoped to the ``source == "upload"`` marker only.
        steps = [{"id": "n1", "type": "ai_generated", "inputs": {"f": "${some_date}"},
                  "config": {"skill_spec": {"skill_id": "a", "inputs": [], "outputs": []}}}]
        node_spec = {"n1": {"skill_id": "a", "inputs": [
            {"name": "some_date", "type": "date", "required": True}]}}
        out = derive_run_inputs(steps, set(), node_spec)
        assert out == [{"name": "some_date", "type": "date", "required": True}]


class TestNormalizeUploadInputTypes:
    """Read-time (get_workflow) retroactive fix: a STORED run-level input a user upload
    skill_spec declares as ``source:"upload"`` but typed as a runtime frame shape
    (``table``) is coerced to the FORM's file type so RunNew renders a FileDrop."""

    def test_stored_table_upload_normalized_to_file(self):
        defn = {"steps": [{"id": "n1", "config": {"skill_spec": {"skill_id": "a", "inputs": [
            {"name": "cqt_upload", "type": "table", "source": "upload"}]}}}]}
        inputs = [{"name": "cqt_upload", "type": "table", "required": True}]
        out = normalize_upload_input_types(defn, inputs)
        assert out == [{"name": "cqt_upload", "type": "file", "required": True,
                        "source": "upload"}]

    def test_stored_folder_upload_normalized_to_file_array(self):
        defn = {"steps": [{"id": "n1", "config": {"skill_spec": {"skill_id": "a", "inputs": [
            {"name": "folder_upload", "type": "file[]", "source": "upload"}]}}}]}
        inputs = [{"name": "folder_upload", "type": "table", "required": True}]
        out = normalize_upload_input_types(defn, inputs)
        assert out[0]["type"] == "file[]"
        assert out[0]["source"] == "upload"

    def test_already_file_type_is_identity(self):
        # An upload already typed file[] needs no change → SAME list object (hot path).
        defn = {"steps": [{"id": "n1", "config": {"skill_spec": {"skill_id": "a", "inputs": [
            {"name": "f", "type": "file[]", "source": "upload"}]}}}]}
        inputs = [{"name": "f", "type": "file[]", "required": True}]
        assert normalize_upload_input_types(defn, inputs) is inputs

    def test_no_upload_worker_is_identity(self):
        # No ``source:"upload"`` spec input → nothing to normalize → SAME object.
        defn = {"steps": [{"id": "n1", "config": {"skill_spec": {"skill_id": "a", "inputs": [
            {"name": "d", "type": "date"}]}}}]}
        inputs = [{"name": "d", "type": "date"}]
        assert normalize_upload_input_types(defn, inputs) is inputs

    def test_non_upload_table_input_left_untouched(self):
        # A source:"user" table (not an upload) is NOT rewritten — only the upload
        # marker triggers the fix, so a genuine tabular user input keeps its type.
        defn = {"steps": [{"id": "n1", "config": {"skill_spec": {"skill_id": "a", "inputs": [
            {"name": "up", "type": "table", "source": "upload"},
            {"name": "tbl", "type": "table", "source": "user"}]}}}]}
        inputs = [
            {"name": "up", "type": "table", "required": True},
            {"name": "tbl", "type": "table", "required": True},
        ]
        out = normalize_upload_input_types(defn, inputs)
        by_name = {i["name"]: i for i in out}
        assert by_name["up"]["type"] == "file"
        assert by_name["tbl"]["type"] == "table"
        assert "source" not in by_name["tbl"]

    def test_dotted_ref_is_not_a_run_input(self):
        # ${a.b} is a structured/blackboard reference, never a user-supplied run input.
        defn = {
            "steps": [{
                "id": "n1", "type": "ai_generated",
                "inputs": {"x": "${prev.result}", "y": "${free_var}"},
                "config": {"skill_spec": {"skill_id": "a", "inputs": [], "outputs": []}},
            }],
        }
        names = {i["name"] for i in derive_run_inputs_from_definition(defn)}
        assert names == {"free_var"}  # the dotted ref is excluded

    def test_duplicate_edge_deduped(self):
        graph = {
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [{"source": "a", "target": "b"}, {"source": "a", "target": "b"}],
        }
        defn = build_workflow_definition(graph, [_spec("a"), _spec("b")], workflow_id="wf_dupedge", name="W")
        b = next(s for s in defn["steps"] if s["id"] == "b")
        assert b["depends_on"] == ["a"]  # not ["a", "a"]
        parse_workflow(defn)

    def test_upload_input_downstream_of_a_node_stays_a_run_input(self):
        # Two sheet sources of one workbook chained danh_ba → tang_ca_thang: the second
        # source's upload input must still be its own run-form file, never the sole
        # upstream's frame (run_d599c36200dc4eec: "no readable file resolved from [{…}]").
        def _upload(aid):
            return {"skill_id": aid, "skill_type": "form_upload",
                    "inputs": [{"name": f"{aid}_upload", "type": "table", "source": "upload"}],
                    "outputs": [{"name": f"{aid}_data", "type": "table"}],
                    "operations": [{"id": f"op_{aid}", "kind": "merge",
                                    "params": {"mode": "concat"}, "input_ref": f"{aid}_upload"}]}
        graph = {"nodes": [{"id": "danh_ba"}, {"id": "tang_ca_thang"}],
                 "edges": [{"source": "danh_ba", "target": "tang_ca_thang"}]}
        defn = build_workflow_definition(
            graph, [_upload("danh_ba"), _upload("tang_ca_thang")], workflow_id="wf_up", name="W",
        )
        step = next(s for s in defn["steps"] if s["id"] == "tang_ca_thang")
        assert step["inputs"]["tang_ca_thang_upload"] == "${tang_ca_thang_upload}"
        names = {i["name"] for i in derive_run_inputs_from_definition(defn)}
        assert names == {"danh_ba_upload", "tang_ca_thang_upload"}

    def test_self_edge_dropped_not_a_cycle(self):
        # A self-edge a->a must not become a self-depends_on (which the DSL
        # validator would reject as a cycle). build_workflow_definition drops it.
        graph = {"nodes": [{"id": "a"}], "edges": [{"source": "a", "target": "a"}]}
        defn = build_workflow_definition(graph, [_spec("a")], workflow_id="wf_self", name="W")
        assert "depends_on" not in defn["steps"][0]
        parse_workflow(defn)  # would raise "cycle detected" if self-edge leaked through


class TestExecutableEndToEnd:
    def test_built_step_executes_through_interpreter(self):
        graph = {"nodes": [{"id": "an_khoa", "data": {"label": "An Khoa"}}], "edges": []}
        defn = build_workflow_definition(graph, [_spec()], workflow_id="wf_e2e", name="W")
        wf = parse_workflow(defn)
        step = wf.steps[0]

        # Run the ai_generated step on a bare executor with run inputs in ctx.vars
        # (mirrors how the executor resolves ${cqt_files} from the run).
        ex = Executor.__new__(Executor)
        files = [pd.DataFrame({"txn_id": ["T1", "T2"], "amount": [1, 2]}),
                 pd.DataFrame({"txn_id": ["T1", None], "amount": [1, 9]})]
        ctx = SimpleNamespace(vars={"cqt_files": files}, workspace=None, run_id="r1")
        outputs = asyncio.run(ex._run_ai_generated_step(step, ctx))
        # The spec's declared output is produced — merge+clean executed through the
        # interpreter. The 'transform' skill_type is a SYNTHESISED role, so its base
        # chain comes from synthesize_operations(mock=True); the worker's OWN detailed
        # ops then have their fidelity carried onto that SCOPED chain
        # (spec_generator._assemble_spec_from_analysis → carry_detailed_fidelity), so
        # the merge dedupe_key (txn_id) AND the analyzer's "drop_rows: txn_id == null"
        # BOTH execute. Proof of execution: concat of the two 2-row frames = 4 rows;
        # the duplicate (T1, amount=1) is deduped AND the null-txn_id row is dropped
        # → 2 clean rows (T1, T2).
        #
        # Restored 2026-06-19 (golden_e2e_fidelity_fix): carrying detailed fidelity is
        # the fix for the silent-green regression test_golden_e2e catches — a dirty
        # (null-key) row must NOT survive. Asserting the null row is dropped is the
        # NON-silent-green contract (the previous "len == 3 / null NOT dropped"
        # assertion pinned the 8d89a19/d960341 regression).
        out = next(iter(outputs.values()))
        assert isinstance(out, pd.DataFrame)
        assert len(out) == 2                 # dedupe removed the dup + drop-null removed the null row
        assert out["txn_id"].is_unique       # deduped (merge dedupe_key carried)
        assert out["txn_id"].notna().all()   # null-txn_id row dropped (transform fidelity carried)


class TestCrossStepWiring:
    """A downstream input whose NAME diverges from the upstream output name must
    still wire — explicitly, via the sole dependency's declared output — and the
    2-worker pipeline must resolve end-to-end through the interpreter."""

    @staticmethod
    def _upstream_spec() -> dict:
        return {
            "skill_id": "an_merge", "name": "An Merge", "skill_type": "transform",
            "inputs": [{"name": "raw_files", "type": "file[]", "source": "user"}],
            "outputs": [{"name": "merged_table", "type": "table"}],
            "operations": [
                {"id": "op_merge", "kind": "merge", "input_ref": "raw_files",
                 "params": {"mode": "concat", "dedupe_key": ["txn_id"],
                            "dedupe_strategy": "keep_first"}},
            ],
            "acceptance_criteria": [],
            "code_gen": {"escape_hatch": False, "custom_python": None},
            "provenance": {"source_br": [], "generated_by": "t", "confidence": 0.5},
            "version": 1, "code_hash": "sha256:" + "0" * 64,
        }

    @staticmethod
    def _downstream_spec() -> dict:
        # input name "feed_in" does NOT match upstream output "merged_table".
        return {
            "skill_id": "an_clean", "name": "An Clean", "skill_type": "transform",
            "inputs": [{"name": "feed_in", "type": "table", "source": "skill"}],
            "outputs": [{"name": "clean_table", "type": "table"}],
            "operations": [
                {"id": "op_clean", "kind": "transform", "input_ref": "feed_in",
                 "params": {"rules": [
                     {"type": "drop_rows", "predicate": "expr: txn_id == null"}]}},
            ],
            "acceptance_criteria": [],
            "code_gen": {"escape_hatch": False, "custom_python": None},
            "provenance": {"source_br": [], "generated_by": "t", "confidence": 0.5},
            "version": 1, "code_hash": "sha256:" + "0" * 64,
        }

    def test_divergent_input_wired_to_sole_dependency_output(self):
        graph = {
            "nodes": [{"id": "an_merge"}, {"id": "an_clean"}],
            "edges": [{"source": "an_merge", "target": "an_clean"}],
        }
        defn = build_workflow_definition(
            graph, [self._upstream_spec(), self._downstream_spec()],
            workflow_id="wf_wire", name="W",
        )
        clean = next(s for s in defn["steps"] if s["id"] == "an_clean")
        # feed_in does not match merged_table by name, so it is wired explicitly
        # to the sole upstream output. A single-dependency step also carries the
        # engine-owned, '?'-optional fetch-receipt passthrough (``_``-prefixed wiring,
        # not a business input; read only by ``specs.fetch_receipt_output``).
        assert clean["inputs"] == {
            "feed_in": "${merged_table}",
            "_fetch_receipt": "${an_merge.fetch_receipt?}",
        }
        assert clean["depends_on"] == ["an_merge"]
        parse_workflow(defn)

    def test_pipeline_resolves_end_to_end_through_interpreter(self):
        graph = {
            "nodes": [{"id": "an_merge"}, {"id": "an_clean"}],
            "edges": [{"source": "an_merge", "target": "an_clean"}],
        }
        defn = build_workflow_definition(
            graph, [self._upstream_spec(), self._downstream_spec()],
            workflow_id="wf_wire2", name="W",
        )
        wf = parse_workflow(defn)
        merge_step = next(s for s in wf.steps if s.id == "an_merge")
        clean_step = next(s for s in wf.steps if s.id == "an_clean")

        ex = Executor.__new__(Executor)
        files = [pd.DataFrame({"txn_id": ["T1", "T2"], "amount": [1, 2]}),
                 pd.DataFrame({"txn_id": ["T1", None], "amount": [1, 9]})]
        ctx = SimpleNamespace(vars={"raw_files": files}, workspace=None, run_id="r2")

        # Step 1 — upstream produces merged_table; executor flattens it into vars.
        out1 = asyncio.run(ex._run_ai_generated_step(merge_step, ctx))
        for k, v in out1.items():
            ctx.vars.setdefault(k, v)
        assert "merged_table" in ctx.vars  # available for the downstream ${merged_table}

        # Step 2 — downstream resolves feed_in from merged_table via explicit wiring.
        out2 = asyncio.run(ex._run_ai_generated_step(clean_step, ctx))
        result = out2["clean_table"]
        assert isinstance(result, pd.DataFrame)
        assert result["txn_id"].notna().all()  # null row dropped downstream
        assert result["txn_id"].is_unique       # dedupe happened upstream

    def test_ambiguous_fanin_left_bare_and_logged(self, caplog):
        import logging
        # two upstream deps, both with single outputs → ambiguous; do not guess.
        up_a = self._upstream_spec()
        up_b = dict(self._upstream_spec())
        up_b["skill_id"] = "an_merge_b"
        up_b["outputs"] = [{"name": "merged_b", "type": "table"}]
        down = self._downstream_spec()
        graph = {
            "nodes": [{"id": "an_merge"}, {"id": "an_merge_b"}, {"id": "an_clean"}],
            "edges": [{"source": "an_merge", "target": "an_clean"},
                      {"source": "an_merge_b", "target": "an_clean"}],
        }
        with caplog.at_level(logging.WARNING, logger="agentos.ai.spec_workflow"):
            defn = build_workflow_definition(
                graph, [up_a, up_b, down], workflow_id="wf_ambig", name="W",
            )
        clean = next(s for s in defn["steps"] if s["id"] == "an_clean")
        # ambiguous → left as the bare name (interpreter fail-closes if unresolved)
        assert clean["inputs"] == {"feed_in": "${feed_in}"}
        assert any("ambiguous" in r.message for r in caplog.records)

    def test_ambiguous_unresolved_input_fails_closed_not_silent_empty(self):
        # Proves the END of the fail-closed contract: when the bare ${feed_in} does
        # NOT resolve in run vars (the ambiguous fan-in was left unwired), running
        # the downstream step must RAISE — never silently produce an empty frame.
        # MR-M / P3-3: the ai_generated branch now fails LOUD at REF-RESOLUTION time
        # (UnresolvedReferenceError) — earlier and more specific than the op-level
        # OperationError/InterpreterError it used to surface. Either is a valid
        # fail-closed outcome; accept all three.
        import pytest

        from services.runtime.operations import OperationError
        from services.runtime.specs.interpreter import InterpreterError
        from services.runtime.refs import UnresolvedReferenceError

        up_a = self._upstream_spec()
        up_b = dict(self._upstream_spec())
        up_b["skill_id"] = "an_merge_b"
        up_b["outputs"] = [{"name": "merged_b", "type": "table"}]
        down = self._downstream_spec()
        graph = {
            "nodes": [{"id": "an_merge"}, {"id": "an_merge_b"}, {"id": "an_clean"}],
            "edges": [{"source": "an_merge", "target": "an_clean"},
                      {"source": "an_merge_b", "target": "an_clean"}],
        }
        defn = build_workflow_definition(
            graph, [up_a, up_b, down], workflow_id="wf_ambig2", name="W",
        )
        wf = parse_workflow(defn)
        clean_step = next(s for s in wf.steps if s.id == "an_clean")

        ex = Executor.__new__(Executor)
        # feed_in is NOT in vars → ${feed_in} resolves to None → op rejects None.
        ctx = SimpleNamespace(vars={}, workspace=None, run_id="r_ambig")
        with pytest.raises((OperationError, InterpreterError, UnresolvedReferenceError)):
            asyncio.run(ex._run_ai_generated_step(clean_step, ctx))
