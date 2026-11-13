"""B0 — sync_user_param_inputs: declare a source:"user" run-input for every ${name}
run-time parameter the edit surface wrote into a filter/detect comparison value, so the
build rail surfaces + fills it. Adds only; type inferred from the comparison op; scoped to
transform/detect (llm_generate ${blackboard} refs untouched)."""

from services.runtime.ai.spec_inputs import sync_user_param_inputs


def _spec(op_kind="transform", value="${nam_sinh}", cond_op=">=", inputs=None, outputs=None):
    return {
        "skill_id": "flt", "name": "flt", "skill_type": "transform", "mission": "m", "version": 1,
        "inputs": inputs if inputs is not None else [{"name": "raw", "type": "table", "source": "user"}],
        "outputs": outputs if outputs is not None else [{"name": "out", "type": "table"}],
        "operations": [{"id": "op_f", "kind": op_kind, "input_ref": "raw",
                        "params": {"rules": [{"type": "keep_rows", "match": "all",
                                   "conditions": [{"column": "Năm sinh", "op": cond_op, "value": value}]}]}}],
    }


def _inputs_by_name(spec):
    return {i["name"]: i for i in spec["inputs"]}


def test_numeric_comparison_param_declared_as_decimal():
    out = sync_user_param_inputs(_spec(value="${nam_sinh}", cond_op=">="))
    p = _inputs_by_name(out)["nam_sinh"]
    assert p == {"name": "nam_sinh", "type": "decimal", "source": "user", "required": True}


def test_equality_param_declared_as_string():
    out = sync_user_param_inputs(_spec(value="${trang_thai}", cond_op="=="))
    assert _inputs_by_name(out)["trang_thai"]["type"] == "string"


def test_already_declared_not_duplicated():
    spec = _spec(value="${nam_sinh}", inputs=[
        {"name": "raw", "type": "table", "source": "user"},
        {"name": "nam_sinh", "type": "int", "source": "user"}])
    out = sync_user_param_inputs(spec)
    assert out is spec  # nothing added → same object
    assert [i["name"] for i in out["inputs"]].count("nam_sinh") == 1


def test_literal_value_adds_nothing():
    spec = _spec(value="1990")
    assert sync_user_param_inputs(spec) is spec


def test_ref_matching_op_output_not_declared():
    # A ${name} that names an op output is an upstream ref, not a user param → skip.
    spec = _spec(value="${out}")
    assert sync_user_param_inputs(spec) is spec


def test_llm_generate_ref_not_declared():
    # Prompt-templating op is out of the transform/detect scope → its ${x} is not a param.
    spec = {
        "skill_id": "g", "name": "g", "skill_type": "narrative", "mission": "m", "version": 1,
        "inputs": [{"name": "raw", "type": "table", "source": "user"}],
        "outputs": [{"name": "rep", "type": "artifact"}],
        "operations": [{"id": "op_g", "kind": "llm_generate", "input_ref": "raw",
                        "params": {"prompt": "Tóm tắt ${something_upstream}"}}],
    }
    assert sync_user_param_inputs(spec) is spec


def test_prepare_spec_edit_declares_param(monkeypatch):
    # The route helper runs the sync before validation, so a toggled ${param} persists as a
    # declared run-input.
    from services.api._teams_spec import prepare_spec_edit
    prior = _spec(value="1990")  # existing spec (no param yet)
    prior["skill_id"] = "flt"
    sess = {"skill_specs": [prior], "team_proposal": {"skills": []}}
    edited = _spec(value="${nam_sinh}", cond_op=">=")  # user toggled → ${nam_sinh}
    edited["skill_id"] = "flt"
    out = prepare_spec_edit(sess, "flt", edited)
    assert out["status"] == "ok", out
    names = {i["name"]: i for i in out["spec"]["inputs"]}
    assert "nam_sinh" in names and names["nam_sinh"]["source"] == "user"
