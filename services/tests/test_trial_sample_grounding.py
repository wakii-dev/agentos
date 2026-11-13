"""spec trial-sample-grounding — Mode A must never publish a verdict from fabricated data.

ONE invariant, three failure modes it replaces (all observed on the real session that produced
this spec: dry-run green, trial red with
``[op_group_0:aggregate] aggregation field 'PHÁT SINH CÓ' absent from input columns`` and
``available_columns: ["txn_id", "amount"]``):

  * an input's columns were INVENTED when nothing could be derived → the next op failed and
    blamed the user's (correct) column mapping (R-3, OQ-2 = 2-B);
  * a source worker could not be grounded at all, because the columns that matter live on the
    CONSUMER's spec (R-3, OQ-3 = 3-A);
  * a worker downstream of that failure re-synthesized its own frame and reported ``pass`` —
    a green step sitting directly under a red one (R-4).

DB-free: pure fixture-synthesis + runner behaviour.
"""

import pandas as pd
import pytest

from services.runtime.ai.sample_data_generator import (
    _collect_columns,
    generate_pipeline_fixtures,
    generate_spec_fixtures,
)
from services.runtime.ai.trial_input_errors import (
    FixtureSynthUnavailable,
    TrialInputUnavailable,
    UploadSampleNotAvailable,
)
from services.runtime.ai.trial_runner import run_real_trial

_NO_CODE_GEN = {"escape_hatch": False, "custom_python": ""}
_PROV = {"source_br": [], "generated_by": "test", "confidence": 1.0}


def _spec(skill_id: str, *, inputs: list[dict], outputs: list[dict], operations: list[dict],
          skill_type: str = "transform", name: str = "") -> dict:
    return {
        "skill_id": skill_id, "name": name or f"An {skill_id}", "skill_type": skill_type,
        "mission": "test", "inputs": inputs, "outputs": outputs, "operations": operations,
        "acceptance_criteria": [], "code_gen": dict(_NO_CODE_GEN), "provenance": dict(_PROV),
        "version": 1,
    }


def _passthrough(skill_id: str, input_name: str, out_name: str, *, source: str = "user",
                 skill_type: str = "transform", name: str = "") -> dict:
    """An identity ingest step — exactly the shape the deterministic intake builder emits: ONE
    ``merge/concat`` op and an output with NO declared schema, so the worker itself references
    no column at all."""
    return _spec(
        skill_id, skill_type=skill_type, name=name,
        inputs=[{"name": input_name, "type": "table", "source": source}],
        outputs=[{"name": out_name, "type": "table"}],
        operations=[{"id": out_name, "kind": "merge", "input_ref": input_name,
                     "params": {"mode": "concat"}}],
    )


def _group(skill_id: str, input_name: str, out_name: str, *, by: str, field: str,
           func: str = "sum") -> dict:
    return _spec(
        skill_id,
        inputs=[{"name": input_name, "type": "table", "source": "skill"}],
        outputs=[{"name": out_name, "type": "table"}],
        operations=[{"id": out_name, "kind": "aggregate", "input_ref": input_name,
                     "params": {"group_by": [by],
                                "aggregations": [{"field": field, "func": func,
                                                  "as": f"{func}_{field}"}]}}],
    )


def _team(specs: list[dict]) -> tuple[dict, dict]:
    team = {"skills": [{"id": s["skill_id"], "name": s["name"], "skill_spec": s}
                       for s in specs]}
    nodes = [{"id": s["skill_id"]} for s in specs]
    edges = [{"source": a["skill_id"], "target": b["skill_id"]}
             for a, b in zip(specs, specs[1:])]
    return team, {"nodes": nodes, "edges": edges}


def _row(results: list[dict], skill_id: str) -> dict:
    return next(r for r in results if r["skill_id"] == skill_id)


# ── R-3 / T-4: every op that READS a column must contribute it ────────────────


def test_aggregate_columns_are_discovered():
    """The exact miss that produced the reported error: ``aggregate`` params were not read, so
    the group key and the aggregation field were absent from the synthesized frame."""
    spec = _group("g", "src", "g_out", by="NGÀY GIAO DỊCH", field="PHÁT SINH CÓ")
    columns, _ = _collect_columns(spec, "src")
    assert columns == ["NGÀY GIAO DỊCH", "PHÁT SINH CÓ"]


def test_pivot_and_unpivot_columns_are_discovered():
    pivot = _spec(
        "p", inputs=[{"name": "src", "type": "table", "source": "user"}],
        outputs=[{"name": "p_out", "type": "table"}],
        operations=[{"id": "p_out", "kind": "pivot", "input_ref": "src",
                     "params": {"index": ["Chi nhánh"], "columns": ["Tháng"],
                                "values": ["Doanh số"]}}],
    )
    assert _collect_columns(pivot, "src")[0] == ["Chi nhánh", "Tháng", "Doanh số"]

    unpivot = _spec(
        "u", inputs=[{"name": "src", "type": "table", "source": "user"}],
        outputs=[{"name": "u_out", "type": "table"}],
        operations=[{"id": "u_out", "kind": "unpivot", "input_ref": "src",
                     "params": {"id_vars": ["Mã"], "value_vars": ["T1", "T2"]}}],
    )
    assert _collect_columns(unpivot, "src")[0] == ["Mã", "T1", "T2"]


def test_derive_column_reads_expr_inputs_but_never_its_own_output():
    """A derive READS existing columns and PRODUCES a new one. Feeding the produced name as an
    input column would collide with what the op writes."""
    derive = _spec(
        "d", inputs=[{"name": "src", "type": "table", "source": "user"}],
        outputs=[{"name": "d_out", "type": "table"}],
        operations=[{"id": "d_out", "kind": "derive_column", "input_ref": "src",
                     "params": {"derivations": [
                         {"as": "Chênh lệch", "expr": "Tien_cqt - Tien_bi"},
                     ]}}],
    )
    columns, _ = _collect_columns(derive, "src")
    assert "Tien_cqt" in columns and "Tien_bi" in columns
    assert "Chênh lệch" not in columns


# ── R-3 / OQ-2 = 2-B: refuse instead of inventing columns ─────────────────────


def test_no_derivable_column_refuses_instead_of_inventing_txn_id_amount():
    """The old fallback fabricated ``["txn_id", "amount"]`` — columns unrelated to the chain —
    which made the NEXT op fail with "column absent" and blamed the user's mapping."""
    spec = _passthrough("ingest", "raw", "ingest_out")
    assert _collect_columns(spec, "raw")[0] == [], "identity ingest references no column"

    with pytest.raises(FixtureSynthUnavailable) as ei:
        generate_spec_fixtures(spec)
    assert "raw" in str(ei.value)
    assert isinstance(ei.value, TrialInputUnavailable)
    # The refusal is user-facing and points at the actionable fix.
    assert ei.value.summary().startswith("Mô phỏng (dữ liệu mẫu)")
    assert ei.value.meta()["error_code"] == "fixture_synth"


def test_the_phantom_column_literals_are_gone_from_the_synthesizer():
    """Guards the removal itself: a well-meaning re-add of the fallback would silently restore
    the whole failure class."""
    from pathlib import Path

    source = Path("services/runtime/ai/_fixture_synth.py").read_text(encoding="utf-8")
    # The ASSIGNMENT, not the prose: the comment explaining the removal legitimately quotes the
    # old literal so the next reader knows why it must not come back.
    assert 'materialised = ["txn_id", "amount"]' not in source


# ── R-3 / OQ-3 = 3-A: a source worker is grounded by its CONSUMER ──────────────


def test_source_worker_inherits_the_columns_its_CONSUMER_aggregates_on():
    """Why 3-A is not optional: the intake builder gives an ingest worker one identity
    ``merge/concat`` op and a schema-less output, so it can NEVER discover a column on its own.
    Every column that matters is declared on the consumer. Without this the ingest frame is
    empty and the group op fails with "column absent" — the reported bug, one layer up."""
    ingest = _passthrough("ingest", "raw", "ingest_data")
    group = _group("grp", "ingest_data", "grp_out", by="NGÀY GIAO DỊCH", field="PHÁT SINH CÓ")

    fixtures = generate_pipeline_fixtures([ingest, group])

    frame = fixtures["ingest"]["inputs"]["raw"]
    assert "PHÁT SINH CÓ" in frame.columns
    assert "NGÀY GIAO DỊCH" in frame.columns
    # The consumer's input is produced upstream, so nothing is synthesized for it.
    assert fixtures["grp"]["inputs"] == {}


def test_grounding_reaches_through_a_pass_through_step():
    """Transitive: a pass-through between the source and the op that names the columns must not
    break grounding (a one-hop lookup would return the pass-through's empty column set)."""
    ingest = _passthrough("ingest", "raw", "ingest_data")
    relay = _passthrough("relay", "ingest_data", "relay_data", source="skill")
    group = _group("grp", "relay_data", "grp_out", by="Ngày", field="Số tiền")

    frame = generate_pipeline_fixtures([ingest, relay, group])["ingest"]["inputs"]["raw"]
    assert "Số tiền" in frame.columns and "Ngày" in frame.columns


def test_a_chained_pipeline_actually_runs_green_on_the_grounded_frame():
    """End of the argument: grounded columns are not just present, they make the trial PASS —
    the state the reported session should have reached."""
    ingest = _passthrough("ingest", "raw", "ingest_data")
    group = _group("grp", "ingest_data", "grp_out", by="Ngày", field="Số tiền")
    team, graph = _team([ingest, group])

    data = run_real_trial(team, graph, mode="A",
                          sample_fixtures=generate_pipeline_fixtures([ingest, group]))["data"]

    assert [r["status"] for r in data["results"]] == ["pass", "pass"]
    assert data["overall_status"] == "pass"


# ── R-2 / OQ-1 = 1-B: an upload input is never synthesized ────────────────────


def test_an_upload_input_is_never_synthesized():
    """The user's own file cannot be stood in for: the point of the check is to exercise the
    op-chain against THAT file's real columns."""
    ingest = _passthrough("up", "up_upload", "up_data", source="upload",
                          skill_type="form_upload")
    group = _group("grp", "up_data", "grp_out", by="Ngày", field="Số tiền")

    fixtures = generate_pipeline_fixtures([ingest, group])
    assert fixtures["up"]["inputs"] == {}, "an upload input must not receive a synthetic frame"


def test_upload_without_a_sample_reports_simulated_naming_the_source():
    """R-2 (a): honest ``simulated`` + an actionable reason — NOT an ``error`` blaming a column,
    and NOT the legacy mock's ``pass``."""
    ingest = _passthrough("up", "up_upload", "up_data", source="upload",
                          skill_type="form_upload", name="An Nhi")
    team, graph = _team([ingest])

    data = run_real_trial(team, graph, mode="A", sample_fixtures={"up": {"inputs": {}}})["data"]

    row = _row(data["results"], "up")
    assert row["status"] == "simulated" and row["mode"] == "simulated"
    assert row["error_meta"]["error_code"] == "upload_sample"
    assert "tệp mẫu" in row["output_summary"]
    assert data["real_pass"] is False


def test_upload_WITH_a_real_sample_runs_for_real():
    """R-2 (c): the resolved branch still earns a genuine verdict — the refusal is per input,
    not a whole-run block."""
    ingest = _passthrough("up", "up_upload", "up_data", source="upload",
                          skill_type="form_upload")
    team, graph = _team([ingest])
    real = pd.DataFrame({"PHÁT SINH CÓ": [1000, 2000]})

    data = run_real_trial(team, graph, mode="A",
                          sample_fixtures={"up": {"inputs": {"up_upload": real}}})["data"]

    row = _row(data["results"], "up")
    assert row["status"] == "pass" and row["mode"] == "executed"


def test_the_refusal_is_raised_not_swallowed_into_the_mock():
    """The trap this spec had to disarm: ``_fixture_inputs_for`` caught bare ``Exception`` and
    fell back to ``_simulate_skill_mock``, which reports ``pass`` — a false green."""
    from services.runtime.ai.trial_runner import _fixture_inputs_for

    ingest = _passthrough("up", "up_upload", "up_data", source="upload",
                          skill_type="form_upload")
    with pytest.raises(UploadSampleNotAvailable):
        _fixture_inputs_for({"skill_spec": ingest, "name": "An Nhi"}, {"inputs": {}})


# ── R-4: downstream of a failure is skipped, never a fresh green ──────────────


def _broken_group(skill_id: str, input_name: str, out_name: str) -> dict:
    """Fails for a reason grounding cannot fix (unknown aggregation func), so the test asserts
    the SKIP propagation rather than accidentally re-testing column discovery."""
    spec = _group(skill_id, input_name, out_name, by="Ngày", field="Số tiền")
    spec["operations"][0]["params"]["aggregations"][0]["func"] = "khong_ton_tai"
    return spec


def test_worker_after_an_ERROR_is_skipped_not_passed():
    ingest = _passthrough("ingest", "raw", "ingest_data")
    broken = _broken_group("grp", "ingest_data", "grp_out")
    report = _passthrough("rpt", "grp_out", "rpt_out", source="skill")
    team, graph = _team([ingest, broken, report])

    data = run_real_trial(
        team, graph, mode="A",
        sample_fixtures=generate_pipeline_fixtures([ingest, broken, report]),
    )["data"]

    assert _row(data["results"], "grp")["status"] == "error"
    downstream = _row(data["results"], "rpt")
    assert downstream["status"] == "skipped", "a green step under a red one is a false green"
    assert downstream["mode"] == "skipped"
    assert downstream["error_meta"]["blocked_on"] == ["grp_out"]
    assert data["overall_status"] == "fail" and data["real_pass"] is False


def test_worker_after_a_SIMULATED_upstream_is_skipped_too():
    """The reported session's shape: the upload worker had no sample, so everything after it was
    unverifiable — yet the report step reported ``pass`` on a frame it synthesized itself."""
    upload = _passthrough("up", "up_upload", "up_data", source="upload",
                          skill_type="form_upload")
    group = _group("grp", "up_data", "grp_out", by="Ngày", field="Số tiền")
    report = _passthrough("rpt", "grp_out", "rpt_out", source="skill")
    team, graph = _team([upload, group, report])

    data = run_real_trial(team, graph, mode="A",
                          sample_fixtures={"up": {"inputs": {}}})["data"]

    statuses = {r["skill_id"]: r["status"] for r in data["results"]}
    assert statuses == {"up": "simulated", "grp": "skipped", "rpt": "skipped"}
    assert data["overall_status"] != "pass"
    assert data["real_pass"] is False


def test_a_skipped_row_can_never_roll_up_to_pass():
    from services.runtime.ai.trial_runner import _gate_status

    assert _gate_status([{"status": "pass", "mode": "executed"},
                         {"status": "skipped", "mode": "skipped"}]) != "pass"


def test_a_skipped_row_rolls_up_to_SIMULATED_which_is_what_gates_publish():
    """Pin the exact roll-up VALUE, not just "not pass".

    ``_gate_status`` returning ``"simulated"`` (rather than ``"partial"``) is what the server
    activate gate accepts for Mode-A stage 1 (``_teams_gates`` allows ``pass|simulated``) and
    what the FE hydrates its Mode-A green from. Dropping ``_SKIPPED`` from that branch silently
    turns this run into ``"partial"`` — stage 1 then refuses a team whose only unverified step
    was blocked by an honestly-simulated upstream, and the previous assertion (``!= "pass"``)
    would not notice."""
    from services.runtime.ai.trial_runner import _gate_status

    rows = [{"status": "pass", "mode": "executed"},
            {"status": "simulated", "mode": "simulated"},
            {"status": "skipped", "mode": "skipped"}]
    assert _gate_status(rows) == "simulated"

    # The same rows with a real failure outrank everything → 'fail' (never 'simulated').
    assert _gate_status([*rows, {"status": "fail", "mode": "executed"}]) == "fail"


@pytest.mark.parametrize("source", ["skill", "table"])
def test_missing_upstream_input_names_the_upstream_not_a_sample_upload(source):
    """TD-0197 — RED when an input fed by another step falls to FixtureSynthUnavailable,
    whose copy tells the user to upload a sample file for data an upstream step makes."""
    from services.runtime.ai.trial_input_errors import UpstreamOutputMissing
    from services.runtime.ai.trial_inputs import _assert_declared_inputs_present

    spec = {"skill_id": "s2", "name": "Đối chiếu",
            "inputs": [{"name": "bang_tong_hop", "type": "dataframe", "source": source,
                        "description": "bước Tổng hợp"}]}
    with pytest.raises(UpstreamOutputMissing) as ei:
        _assert_declared_inputs_present(spec, {})
    assert ei.value.meta()["error_code"] == "upstream_output"
    assert "tải tệp mẫu" not in ei.value.reason
    assert "bang_tong_hop" in ei.value.reason and "bước Tổng hợp" in ei.value.reason
