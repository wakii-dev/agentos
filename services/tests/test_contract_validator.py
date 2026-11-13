"""Tests for contract_validator.contract_validate — the front-door intake gate.

Covers each of the four defect classes the validator must catch LOUD at the gate
(orphan node, unresolved ${ref}, missing required op param, undeclared session) plus
back-compat: every shipped finance/usecase template still passes through the gate.
"""
from __future__ import annotations

import importlib

import pytest

from services.runtime.ai.contract_validator import (
    CODE_MISSING_OP_PARAM,
    CODE_ORPHAN_NODE,
    CODE_UNDECLARED_SESSION,
    CODE_UNFILLED_PARAM,
    CODE_UNRESOLVED_REF,
    contract_validate,
    humanize_issue,
)
from services.runtime.ai.spec_workflow import (
    build_workflow_definition,
    derive_required_sessions,
)


# ── Builders ────────────────────────────────────────────────────────────────────
def _spec(skill_id, *, inputs=None, output="out", operations=None):
    return {
        "skill_id": skill_id,
        "name": skill_id,
        "skill_type": "transform",
        "mission": skill_id,
        "inputs": inputs or [],
        "outputs": [{"name": output, "type": "table"}],
        "operations": operations or [],
        "version": 1,
    }


def _step(sid, spec, *, depends_on=None, inputs=None):
    step = {"id": sid, "type": "ai_generated", "title": sid,
            "inputs": inputs or {}, "config": {"skill_spec": spec}}
    if depends_on:
        step["depends_on"] = depends_on
    return step


def _clean_two_step_def():
    """A -> B: A produces 'raw', B consumes it. Valid, no orphan, no session."""
    a = _spec("a", inputs=[], output="raw",
              operations=[{"id": "make_raw", "kind": "transform", "input_ref": None,
                           "params": {"rules": []}}])
    b = _spec("b", inputs=[{"name": "raw", "type": "table"}], output="final",
              operations=[{"id": "clean", "kind": "transform", "input_ref": "raw",
                           "params": {"rules": []}}])
    return {
        "id": "wf_clean", "name": "clean", "version": "1.0.0", "domain": "finance",
        "steps": [
            _step("a", a),
            _step("b", b, depends_on=["a"], inputs={"raw": "${raw}"}),
        ],
        "inputs": [],
    }


# ── Clean DAG passes ─────────────────────────────────────────────────────────────
class TestCleanDag:
    def test_clean_two_step_passes(self):
        assert contract_validate(_clean_two_step_def()) == []

    def test_single_step_not_orphan(self):
        # A lone source-and-sink skill is legitimate, never an orphan.
        a = _spec("solo", inputs=[], output="result")
        d = {"steps": [_step("solo", a)], "inputs": []}
        assert contract_validate(d) == []

    def test_run_input_resolves_a_ref(self):
        # A source step whose declared input is a RUN input (user upload) resolves.
        a = _spec("ingest", inputs=[{"name": "upload", "type": "file"}], output="raw",
                  operations=[{"id": "load", "kind": "transform", "input_ref": "upload",
                               "params": {}}])
        b = _spec("use", inputs=[{"name": "raw", "type": "table"}], output="rep",
                  operations=[{"id": "c", "kind": "transform", "input_ref": "raw", "params": {}}])
        d = {
            "steps": [
                _step("ingest", a, inputs={"upload": "${upload}"}),
                _step("use", b, depends_on=["ingest"], inputs={"raw": "${raw}"}),
            ],
            "inputs": [{"name": "upload", "type": "file"}],
        }
        assert contract_validate(d) == []


# ── ORPHAN_NODE ──────────────────────────────────────────────────────────────────
class TestOrphanNode:
    def test_orphan_node_caught(self):
        d = _clean_two_step_def()
        # Add a 3rd step with no incoming edge and whose output nobody references.
        orphan = _spec("lonely", inputs=[], output="nobody_reads_this")
        d["steps"].append(_step("lonely", orphan))
        issues = contract_validate(d)
        codes = [i["code"] for i in issues]
        assert CODE_ORPHAN_NODE in codes
        assert any(i["where"] == "step:lonely" for i in issues if i["code"] == CODE_ORPHAN_NODE)

    def test_source_step_whose_output_is_consumed_is_not_orphan(self):
        # 'a' has no depends_on but its output 'raw' is consumed by 'b' → NOT an orphan.
        d = _clean_two_step_def()
        assert not any(i["code"] == CODE_ORPHAN_NODE for i in contract_validate(d))

    def test_node_referenced_by_step_id_is_not_orphan(self):
        # A downstream input that ${ref}s the producing STEP id (not its output name)
        # still counts as consumption.
        a = _spec("producer", inputs=[], output="x")
        b = _spec("consumer", inputs=[{"name": "producer", "type": "table"}], output="y",
                  operations=[{"id": "c", "kind": "transform", "input_ref": "producer", "params": {}}])
        d = {
            "steps": [
                _step("producer", a),
                _step("consumer", b, depends_on=["producer"], inputs={"producer": "${producer}"}),
            ],
            "inputs": [],
        }
        assert not any(i["code"] == CODE_ORPHAN_NODE for i in contract_validate(d))


# ── MISSING_OP_PARAM ─────────────────────────────────────────────────────────────
class TestMissingOpParam:
    def _single_op_def(self, op):
        spec = _spec("skill", inputs=[{"name": "src", "type": "table"}], output="out",
                     operations=[op])
        # Single step: it's source-and-sink, so no orphan/session noise — isolates the
        # op-param check. The declared input 'src' is a run input so refs resolve.
        return {"steps": [_step("skill", spec, inputs={"src": "${src}"})],
                "inputs": [{"name": "src", "type": "table"}]}

    def test_merge_join_missing_join_key(self):
        op = {"id": "m", "kind": "merge", "input_ref": "src",
              "params": {"mode": "join"}}  # no join_key
        issues = contract_validate(self._single_op_def(op))
        # The TECHNICAL op-param name lives ONLY in ``detail`` (devs) + ``param`` — never
        # in the user-facing ``message`` (Issue-1: an accountant reads ``message``).
        match = next(
            (i for i in issues if i["code"] == CODE_MISSING_OP_PARAM and i.get("param") == "join_key"),
            None,
        )
        assert match is not None
        assert "join_key" in match["detail"]
        assert "join_key" not in match["message"]  # no raw op-param name leaks to the user
        # The friendly VI line guides the accountant ("chọn cột … khớp / join key").
        assert "khớp" in match["message"] and "Bước gộp" in match["message"]

    def test_merge_concat_does_not_require_join_key(self):
        op = {"id": "m", "kind": "merge", "input_ref": "src",
              "params": {"mode": "concat"}}
        issues = contract_validate(self._single_op_def(op))
        assert not any(i["code"] == CODE_MISSING_OP_PARAM for i in issues)

    def test_merge_join_with_join_key_passes(self):
        op = {"id": "m", "kind": "merge", "input_ref": "src",
              "params": {"mode": "join", "join_key": ["id"]}}
        issues = contract_validate(self._single_op_def(op))
        assert not any(i["code"] == CODE_MISSING_OP_PARAM for i in issues)

    def test_merge_join_with_left_on_right_on_passes_no_join_key(self):
        # An asymmetric join (DIFFERENT key names per side, e.g. Ma_Doi_soat ↔
        # PaymentRequestCode) satisfies the gate via left_on+right_on WITHOUT a
        # join_key — the gate must not demand join_key when both sides are present.
        op = {"id": "m", "kind": "merge", "input_ref": "src",
              "params": {"mode": "join", "left_on": ["Ma_Doi_soat"],
                         "right_on": ["PaymentRequestCode"]}}
        issues = contract_validate(self._single_op_def(op))
        assert not any(i["code"] == CODE_MISSING_OP_PARAM for i in issues)

    def test_merge_join_with_only_left_on_still_flags_missing_join_key(self):
        # A HALF-asymmetric join (only one side named) must still refuse — left_on
        # alone cannot resolve the right side's key column.
        op = {"id": "m", "kind": "merge", "input_ref": "src",
              "params": {"mode": "join", "left_on": ["Ma_Doi_soat"]}}
        issues = contract_validate(self._single_op_def(op))
        assert any(
            i["code"] == CODE_MISSING_OP_PARAM and i.get("param") == "join_key"
            for i in issues
        )

    def test_aggregate_missing_group_by_and_aggregations(self):
        op = {"id": "agg", "kind": "aggregate", "input_ref": "src", "params": {}}
        issues = contract_validate(self._single_op_def(op))
        params = {i.get("param") for i in issues if i["code"] == CODE_MISSING_OP_PARAM}
        assert {"group_by", "aggregations"} <= params
        # TECHNICAL names stay in ``detail`` only; the friendly ``message`` never leaks them.
        details = [i["detail"] for i in issues if i["code"] == CODE_MISSING_OP_PARAM]
        assert any("group_by" in d for d in details)
        assert any("aggregations" in d for d in details)
        for i in issues:
            if i["code"] == CODE_MISSING_OP_PARAM:
                assert "group_by" not in i["message"] and "aggregations" not in i["message"]
                assert "nhóm" in i["message"]  # friendly: "Bước nhóm cần chọn cột …"

    def test_aggregate_empty_group_by_is_legal_global_agg(self):
        # An EXPLICITLY empty group_by is a legal global aggregation — not missing.
        op = {"id": "agg", "kind": "aggregate", "input_ref": "src",
              "params": {"group_by": [], "aggregations": [{"field": "amt", "func": "sum"}]}}
        issues = contract_validate(self._single_op_def(op))
        assert not any(i["code"] == CODE_MISSING_OP_PARAM for i in issues)

    def test_reconcile_missing_left_and_right_ref(self):
        op = {"id": "rec", "kind": "reconcile", "params": {"key": ["id"]}}  # no left/right
        issues = contract_validate(self._single_op_def(op))
        recon = [i for i in issues if i["code"] == CODE_MISSING_OP_PARAM]
        params = {i.get("param") for i in recon}
        assert {"left_ref", "right_ref"} <= params
        # TECHNICAL op-param names stay in ``detail``; the user-facing ``message`` is the
        # friendly "Bước đối soát cần chọn 2 bảng dữ liệu để so sánh." (no left_ref/right_ref).
        details = " ".join(i["detail"] for i in recon)
        assert "left_ref" in details and "right_ref" in details
        for i in recon:
            assert "left_ref" not in i["message"] and "right_ref" not in i["message"]
            assert "đối soát" in i["message"] and "2 bảng" in i["message"]


# ── UNRESOLVED_REF ───────────────────────────────────────────────────────────────
class TestUnresolvedRef:
    def test_op_input_ref_to_nothing_caught(self):
        # 'b' op references 'ghost' which is neither a declared skill input nor a
        # prior op output.
        a = _spec("a", inputs=[], output="raw")
        b = _spec("b", inputs=[{"name": "raw", "type": "table"}], output="final",
                  operations=[{"id": "c", "kind": "transform", "input_ref": "ghost",
                               "params": {}}])
        d = {
            "steps": [
                _step("a", a),
                _step("b", b, depends_on=["a"], inputs={"raw": "${raw}"}),
            ],
            "inputs": [],
        }
        issues = contract_validate(d)
        # The offending ref token ('ghost') is dev ``detail`` only — the user-facing
        # ``message`` is the friendly "thứ tự các bước / nguồn dữ liệu chưa đúng" line.
        match = next((i for i in issues if i["code"] == CODE_UNRESOLVED_REF and "ghost" in i["detail"]), None)
        assert match is not None
        assert "ghost" not in match["message"]
        assert "đầu vào" in match["message"] or "thứ tự" in match["message"]

    def test_wired_step_input_to_unproduced_name_caught(self):
        # 'b' is wired to ${missing} which no upstream step produces and is no run input.
        a = _spec("a", inputs=[], output="raw")
        b = _spec("b", inputs=[{"name": "missing", "type": "table"}], output="final",
                  operations=[{"id": "c", "kind": "transform", "input_ref": "missing",
                               "params": {}}])
        d = {
            "steps": [
                _step("a", a),
                _step("b", b, depends_on=["a"], inputs={"missing": "${missing}"}),
            ],
            "inputs": [],
        }
        issues = contract_validate(d)
        assert any(i["code"] == CODE_UNRESOLVED_REF for i in issues)

    def test_prior_op_output_resolves(self):
        # An op whose input_ref names a PRIOR op's id resolves (same-skill blackboard).
        a = _spec("a", inputs=[{"name": "src", "type": "table"}], output="out",
                  operations=[
                      {"id": "step1", "kind": "transform", "input_ref": "src", "params": {}},
                      {"id": "step2", "kind": "transform", "input_ref": "step1", "params": {}},
                  ])
        d = {"steps": [_step("a", a, inputs={"src": "${src}"})],
             "inputs": [{"name": "src", "type": "table"}]}
        assert not any(i["code"] == CODE_UNRESOLVED_REF for i in contract_validate(d))

    def test_forward_op_ref_is_unresolved(self):
        # An op referencing a LATER op's id is a forward ref → unresolved.
        a = _spec("a", inputs=[{"name": "src", "type": "table"}], output="out",
                  operations=[
                      {"id": "step1", "kind": "transform", "input_ref": "step2", "params": {}},
                      {"id": "step2", "kind": "transform", "input_ref": "src", "params": {}},
                  ])
        d = {"steps": [_step("a", a, inputs={"src": "${src}"})],
             "inputs": [{"name": "src", "type": "table"}]}
        issues = contract_validate(d)
        # The forward-ref op id ('step2') is dev ``detail`` only — never in the friendly msg.
        match = next((i for i in issues if i["code"] == CODE_UNRESOLVED_REF and "step2" in i["detail"]), None)
        assert match is not None
        assert "step2" not in match["message"]


# ── UNDECLARED_SESSION ───────────────────────────────────────────────────────────
class TestUndeclaredSession:
    def _recording_def(self, recording_id="rec_real123"):
        fetch = _spec("an_fetch", inputs=[], output="raw",
                      operations=[{"id": "op_fetch", "kind": "fetch",
                                   "params": {"source": "recording",
                                              "access_method": "browser_recording",
                                              "recording_id": recording_id}}])
        use = _spec("an_use", inputs=[{"name": "raw", "type": "table"}], output="rep",
                    operations=[{"id": "c", "kind": "transform", "input_ref": "raw", "params": {}}])
        return {
            "steps": [
                _step("an_fetch", fetch),
                _step("an_use", use, depends_on=["an_fetch"], inputs={"raw": "${raw}"}),
            ],
            "inputs": [],
        }

    def test_undeclared_session_caught(self):
        d = self._recording_def()
        issues = contract_validate(d)  # no required_sessions passed → fail-closed
        assert any(i["code"] == CODE_UNDECLARED_SESSION for i in issues)

    def test_declared_session_passes(self):
        d = self._recording_def()
        rs = derive_required_sessions(d)
        assert rs and not rs[0]["pending"]
        issues = contract_validate(d, required_sessions=rs)
        assert not any(i["code"] == CODE_UNDECLARED_SESSION for i in issues)

    def test_pending_recording_is_not_undeclared_session(self):
        # A still-pending (untaught) recording is a TEACH gap, not an undeclared
        # session — the session gate must not double-report it.
        d = self._recording_def(recording_id="rec_pending_an_fetch")
        issues = contract_validate(d)
        assert not any(i["code"] == CODE_UNDECLARED_SESSION for i in issues)


class TestUnfilledParam:
    """UNFILLED_PARAM: an op param still holding a ``<PARAM:...>`` placeholder the intake
    /synth never filled → silent-wrong at run → build-HARD refusal. Narrow token so an
    expression predicate using ``<`` / ``>`` never false-matches (the go-live guard)."""

    def _filter_spec(self, value):
        op = {"id": "op_filter", "kind": "transform", "input_ref": "raw",
              "params": {"rules": [{"type": "keep_rows", "match": "all",
                                    "conditions": [{"op": ">=", "column": "Năm sinh", "value": value}]}]}}
        spec = _spec("flt", inputs=[{"name": "raw", "type": "table"}], output="out", operations=[op])
        return {
            "id": "wf_p", "name": "p", "version": "1.0.0", "domain": "finance",
            "steps": [_step("flt", spec, inputs={"raw": "${raw}"})],
            "inputs": [{"name": "raw", "type": "table", "source": "user"}],
        }

    def test_unfilled_param_placeholder_caught(self):
        issues = contract_validate(self._filter_spec("<PARAM:Năm sinh>"))
        assert any(i["code"] == CODE_UNFILLED_PARAM for i in issues), issues

    def test_placeholder_case_insensitive(self):
        issues = contract_validate(self._filter_spec("<param: gì đó >"))
        assert any(i["code"] == CODE_UNFILLED_PARAM for i in issues), issues

    def test_concrete_value_is_clean(self):
        issues = contract_validate(self._filter_spec("1990"))
        assert not any(i["code"] == CODE_UNFILLED_PARAM for i in issues), issues

    def test_expression_with_lt_gt_operators_is_not_flagged(self):
        # An expr predicate using < / > comparison operators must NOT false-match the
        # <PARAM:...> token (the exact calibration risk from usecase4's scored rules).
        expr = "expr: (2 if closing_left < 0 else 0) + (1 if abs(variance) > 0 else 0)"
        op = {"id": "op_x", "kind": "transform", "input_ref": "raw",
              "params": {"rules": [{"type": "keep_rows", "match": "all", "value": expr}]}}
        spec = _spec("x", inputs=[{"name": "raw", "type": "table"}], output="out", operations=[op])
        d = {"id": "wf_e", "name": "e", "version": "1.0.0", "domain": "finance",
             "steps": [_step("x", spec, inputs={"raw": "${raw}"})],
             "inputs": [{"name": "raw", "type": "table", "source": "user"}]}
        assert not any(i["code"] == CODE_UNFILLED_PARAM for i in contract_validate(d)), contract_validate(d)

    def test_build_hard_refuses_publish(self):
        # UNFILLED_PARAM is build-HARD: build_workflow_definition must RAISE (→ GRAPH_INVALID).
        op = {"id": "op_filter", "kind": "transform", "input_ref": "raw",
              "params": {"rules": [{"type": "keep_rows", "match": "all",
                                    "conditions": [{"op": ">=", "column": "c", "value": "<PARAM:x>"}]}]}}
        spec = _spec("flt", inputs=[{"name": "raw", "type": "table"}], output="out", operations=[op])
        src = _spec("src", inputs=[{"name": "raw", "type": "table"}], output="raw",
                    operations=[{"id": "ing", "kind": "merge", "input_ref": "raw", "params": {"mode": "concat"}}])
        graph = {
            "nodes": [{"id": "src"}, {"id": "flt"}],
            "edges": [{"source": "src", "target": "flt"}],
            "inputs": [{"name": "raw", "type": "table", "source": "user"}],
        }
        with pytest.raises(ValueError):
            build_workflow_definition(graph, [src, spec], workflow_id="wf_ph", name="ph")


# ── Back-compat: shipped templates still pass ────────────────────────────────────
class TestDanglingParamRef:
    """RC1/RC2: a ${param} in a filter/detect op's params is AUTO-SURFACED as a
    ``source:"user"`` run-input at the shared build seam (``build_workflow_definition``
    now runs ``sync_user_param_inputs``), so it resolves to a declared run-input and is
    NOT flagged UNRESOLVED_REF — the user is asked for it on the run form instead of the
    op running silently wrong against the literal "${name}". Scoped to transform/detect so
    llm_generate ${blackboard} prompt refs are never touched."""

    def _filter(self, value, *, inputs):
        op = {"id": "op_f", "kind": "transform", "input_ref": "raw",
              "params": {"rules": [{"type": "keep_rows", "match": "all",
                         "conditions": [{"column": "Năm sinh", "op": ">=", "value": value}]}]}}
        spec = _spec("flt", inputs=inputs, output="out", operations=[op])
        # Build via the REAL builder so step-bindings + top-level run-inputs are wired the
        # way a genuine activate produces them (a hand-built def would miss the ${param}
        # step-binding a declared input gets). UNRESOLVED_REF is not build-hard, so a
        # dangling ref does not raise here — it surfaces in the returned issues.
        graph = {"nodes": [{"id": "flt"}], "edges": []}
        return build_workflow_definition(graph, [spec], workflow_id="wf_d", name="d")

    def test_declared_param_ref_is_clean(self):
        # ${nam_sinh} + the skill declares nam_sinh (source:user) → surfaced run-input → OK.
        d = self._filter("${nam_sinh}", inputs=[
            {"name": "raw", "type": "table"},
            {"name": "nam_sinh", "type": "int", "source": "user"}])
        assert not any(i["code"] == CODE_UNRESOLVED_REF for i in contract_validate(d)), contract_validate(d)

    def test_undeclared_param_ref_is_auto_surfaced(self):
        # RC2: ${nam_sinh} with NO explicit declaration is AUTO-DECLARED as a
        # source:"user" run-input at the build seam (was previously left dangling →
        # UNRESOLVED_REF + invisible on the run form). It is now (a) NOT flagged
        # UNRESOLVED_REF and (b) surfaced in the built definition's top-level inputs so
        # the run form asks the user for it.
        d = self._filter("${nam_sinh}", inputs=[{"name": "raw", "type": "table"}])
        assert not any(i["code"] == CODE_UNRESOLVED_REF for i in contract_validate(d)), contract_validate(d)
        assert "nam_sinh" in {i["name"] for i in d.get("inputs", [])}, d.get("inputs")

    def test_literal_value_is_clean(self):
        d = self._filter("1990", inputs=[{"name": "raw", "type": "table"}])
        assert not any(i["code"] == CODE_UNRESOLVED_REF for i in contract_validate(d))

    def test_llm_generate_prompt_ref_not_flagged(self):
        # A prompt-templating op referencing an undeclared ${x} is NOT flagged (out of the
        # transform/detect scope — llm_generate owns its own ${blackboard} resolution).
        op = {"id": "op_llm", "kind": "llm_generate", "input_ref": "raw",
              "params": {"prompt": "Summarize ${some_upstream_thing}"}}
        spec = _spec("gen", inputs=[{"name": "raw", "type": "table"}], output="out", operations=[op])
        d = {"id": "wf_l", "name": "l", "version": "1.0.0", "domain": "finance",
             "steps": [_step("gen", spec, inputs={"raw": "${raw}"})],
             "inputs": [{"name": "raw", "type": "table", "source": "user"}]}
        assert not any(
            i["code"] == CODE_UNRESOLVED_REF and "some_upstream_thing" in i.get("message", "")
            for i in contract_validate(d)
        ), contract_validate(d)


class TestBackCompatTemplates:
    @pytest.mark.parametrize("mod,pre", [
        ("builtin_usecase1_team", "USECASE1"),
        ("builtin_usecase2_team", "USECASE2"),
        ("builtin_usecase3_team", "USECASE3"),
        ("builtin_usecase4_team", "USECASE4"),
        ("builtin_usecase5_team", "USECASE5"),
        ("builtin_usecase6_team", "USECASE6"),
    ])
    def test_usecase_template_passes_contract(self, mod, pre):
        m = importlib.import_module(f"services.runtime.ai.{mod}")
        graph = getattr(m, f"{pre}_GRAPH")
        specs = getattr(m, f"{pre}_SKILL_SPECS")
        wid = getattr(m, f"{pre}_WORKFLOW_ID")
        d = build_workflow_definition(graph, specs, workflow_id=wid, name=pre, domain="finance")
        # Declare the sessions the team genuinely needs (the run form / trial binds
        # them) — a real recording-fetch team is valid once its session is declared.
        rs = derive_required_sessions(d)
        issues = contract_validate(d, required_sessions=rs)
        assert issues == [], f"{pre} unexpectedly failed contract: {issues}"


# ── Robustness ───────────────────────────────────────────────────────────────────
class TestRobustness:
    def test_non_dict_definition_fails_closed(self):
        issues = contract_validate(None)  # type: ignore[arg-type]
        assert issues and issues[0]["code"] == CODE_UNRESOLVED_REF

    def test_empty_definition_is_clean(self):
        assert contract_validate({"steps": [], "inputs": []}) == []

    def test_does_not_mutate_input(self):
        import copy
        d = _clean_two_step_def()
        before = copy.deepcopy(d)
        contract_validate(d)
        assert d == before

    def test_malformed_step_does_not_crash(self):
        d = {"steps": ["not-a-dict", {"id": "ok"}], "inputs": []}
        # Must not raise; returns a (possibly empty) list.
        assert isinstance(contract_validate(d), list)


# ── Issue-1: every surfaced issue carries a FRIENDLY message + a TECHNICAL detail ──
class TestFriendlyMessages:
    """Every issue row carries TWO message fields (Issue-1): ``message`` is FRIENDLY VI an
    accountant reads (no op-params / ${refs} / <op>.output / skill ids); ``detail`` keeps
    the technical English devs need. The friendly text is derived deterministically from
    (code, param) so the two never drift."""

    # The set of tokens that must NEVER appear in a user-facing ``message``.
    _LEAK_TOKENS = ("${", "<op>", ".output", "_ref", "op_", "skill_id", "input_ref")

    def _all_issues(self) -> list[dict]:
        """One definition that trips MISSING_OP_PARAM + UNRESOLVED_REF + ORPHAN_NODE +
        UNDECLARED_SESSION at once — to assert friendliness across every code."""
        # recording fetch (undeclared session) → reconcile missing left/right (param) +
        # a ghost op ref (unresolved) + a detached orphan node.
        fetch = _spec("an_fetch", inputs=[], output="raw",
                      operations=[{"id": "op_fetch", "kind": "fetch",
                                   "params": {"source": "recording",
                                              "access_method": "browser_recording",
                                              "recording_id": "rec_real999"}}])
        bad = _spec("an_bad", inputs=[{"name": "raw", "type": "table"}], output="rep",
                    operations=[
                        {"id": "rec", "kind": "reconcile", "params": {"key": ["id"]}},
                        {"id": "ghosted", "kind": "transform", "input_ref": "ghost", "params": {}},
                    ])
        orphan = _spec("lonely", inputs=[], output="nobody_reads_this")
        d = {
            "steps": [
                _step("an_fetch", fetch),
                _step("an_bad", bad, depends_on=["an_fetch"], inputs={"raw": "${raw}"}),
                _step("lonely", orphan),
            ],
            "inputs": [],
        }
        return contract_validate(d)  # no required_sessions → undeclared session trips

    def test_message_is_friendly_detail_is_technical(self):
        issues = self._all_issues()
        codes = {i["code"] for i in issues}
        assert {CODE_MISSING_OP_PARAM, CODE_UNRESOLVED_REF, CODE_ORPHAN_NODE,
                CODE_UNDECLARED_SESSION} <= codes
        for i in issues:
            msg = i["message"]
            # FRIENDLY: a non-empty VI string with NO technical token.
            assert msg and isinstance(msg, str)
            for tok in self._LEAK_TOKENS:
                assert tok not in msg, f"leaked {tok!r} into user message: {msg!r}"
            # TECHNICAL detail is preserved for devs (the original English string).
            assert i["detail"] and isinstance(i["detail"], str)
            # The friendly text equals the deterministic humanizer output for (code, param).
            assert msg == humanize_issue(i["code"], i.get("param"))

    def test_missing_op_param_carries_param_field(self):
        issues = self._all_issues()
        recon = [i for i in issues if i["code"] == CODE_MISSING_OP_PARAM]
        params = {i.get("param") for i in recon}
        assert {"left_ref", "right_ref"} <= params
        # The reconcile friendly line is the "chọn 2 bảng" guidance (one per missing ref).
        for i in recon:
            assert "đối soát" in i["message"] and "2 bảng" in i["message"]

    def test_humanize_issue_param_specific_and_fallback(self):
        assert "khớp" in humanize_issue(CODE_MISSING_OP_PARAM, "join_key")
        assert "nhóm" in humanize_issue(CODE_MISSING_OP_PARAM, "group_by")
        assert "2 bảng" in humanize_issue(CODE_MISSING_OP_PARAM, "left_ref")
        # An unknown param falls back to the per-code generic friendly line.
        generic = humanize_issue(CODE_MISSING_OP_PARAM, "totally_unknown")
        assert generic == humanize_issue(CODE_MISSING_OP_PARAM)
        # An unknown CODE falls back to the safe generic line (never empty).
        assert humanize_issue("SOME_NEW_CODE")

    def test_non_dict_definition_failclosed_message_is_friendly(self):
        issues = contract_validate(None)  # type: ignore[arg-type]
        assert issues
        # Even the fail-closed sentinel surfaces a friendly message (the raw "not a dict"
        # English stays in detail).
        assert "dict" not in issues[0]["message"]
        assert "dict" in issues[0]["detail"]
