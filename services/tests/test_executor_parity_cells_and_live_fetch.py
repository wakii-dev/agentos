"""Dev Executor ⇄ Temporal parity (#2445) — offline, no PG.

1. A table bound INSIDE a row cell (``rows: [{pl_rows: ${s01.rows_mapped?}}]``) reaches the
   interpreter in its Temporal wire form (records), so ``col['pl_rows'] or []`` works on
   both engines (was: "truth value of a DataFrame is ambiguous" in-process only).
2. An ``ai_generated`` step's ``source == "live"`` fetch op is resolved through the generic
   live-capability resolver before the interpreter runs, like ``run_skill_spec``
   (``workflow.py``) — was: ``FetchNotAvailable`` in-process only.
Synthetic, PII-free data.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pandas as pd

from services.runtime.executor import Executor
from services.runtime.executor_parity import wire_cells
from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs

_MAPPED = pd.DataFrame([{"pl": "PL1.2", "assignee": "nv.mau01"},
                        {"pl": "PL2.1", "assignee": "nv.mau02"}])


def _derive_spec(expr: str) -> dict:
    return {
        "skill_id": "column_derive", "name": "Tính cột", "skill_type": "transform", "version": 1,
        "inputs": [{"name": "rows", "type": "table", "source": "skill", "required": True}],
        "outputs": [{"name": "rows_derived", "type": "table"}],
        "operations": [{"id": "derive", "kind": "derive_column", "input_ref": "rows",
                        "params": {"derivations": [{"as": "people", "expr": expr}],
                                   "column_formats": {}}}],
    }


def _bare_executor() -> Executor:
    return Executor.__new__(Executor)  # interpreter-only: no Store


def test_wire_cells_gives_a_cell_the_temporal_records_and_keeps_whole_tables():
    inputs = {"rows": [{"pl_rows": _MAPPED, "pl": "PL1.2"}], "table": _MAPPED,
              "files": [_MAPPED], "arguments": {"rows": _MAPPED}}
    wired = wire_cells(inputs)
    assert wired["rows"][0]["pl_rows"] == jsonsafe_outputs(_MAPPED)  # what Temporal holds
    assert wired["rows"][0]["pl_rows"] == _MAPPED.to_dict(orient="records")
    assert wired["arguments"]["rows"] == _MAPPED.to_dict(orient="records")
    assert wired["table"] is _MAPPED and wired["files"][0] is _MAPPED  # whole-table inputs
    empty = pd.DataFrame(columns=["pl", "assignee"])
    # a 0-row table carries its columns as the SAME envelope the Temporal blackboard holds
    assert wire_cells({"rows": [{"x": empty}]})["rows"][0]["x"] == jsonsafe_outputs(empty)


def test_a_table_in_a_row_cell_reads_like_on_temporal():
    """The W1-02 ``s02e_transform`` shape: ``(col['pl_rows'] or [])`` over a looked-up table."""
    expr = "[map_value('assignee', r, '') for r in (col['pl_rows'] or []) if r]"
    step = SimpleNamespace(id="s02e_transform", config={"skill_spec": _derive_spec(expr)},
                           inputs={"rows": [{"pl_rows": "${s01_mapping.rows_mapped?}"}]},
                           risky_action=False)
    ctx = SimpleNamespace(vars={"s01_mapping": {"rows_mapped": _MAPPED}}, workspace=None,
                          run_id="r-cells")
    out = asyncio.run(_bare_executor()._run_ai_generated_step(step, ctx))
    assert list(out["rows_derived"]["people"].iloc[0]) == ["nv.mau01", "nv.mau02"]


def test_a_live_fetch_op_is_resolved_before_the_interpreter(monkeypatch):
    from services.runtime import activities
    from services.runtime.specs import run_skill_spec_exec

    seen: dict = {}

    async def comments(ctx, *, run_id=None, fetch=None, **_):
        seen.update(ctx=ctx, run_id=run_id, fetch=fetch)
        return {"records": [{"created": "2026-10-23T02:00:00.000000Z", "id": "1",
                             "unresolved": 0}]}

    async def interpreter(spec, inputs, **kwargs):
        seen["fetch_passed"] = kwargs["fetch"]
        return {"rows": kwargs["fetch"]["fetch_data"]["read_comments"]}

    monkeypatch.setitem(activities.REGISTRY, "ticket_agent_comments", comments)
    monkeypatch.setattr(run_skill_spec_exec, "execute_skill_spec_step", interpreter)
    spec = {"skill_id": "ticket_agent_comments", "operations": [{
        "id": "read_comments", "kind": "fetch",
        "params": {"source": "live", "access_method": "ticket_agent_comments",
                   "params": {"issue_key_input": "issue_key"}}}]}
    store = SimpleNamespace(get_run=lambda run_id: {"tenant_id": "long_chau"})
    ex = Executor.__new__(Executor)
    ex.store = store
    step = SimpleNamespace(id="s03r_required_agent_comments", config={"skill_spec": spec},
                           inputs={"issue_key": "${ticket.key}"}, risky_action=False)
    ctx = SimpleNamespace(vars={"ticket": {"key": "AMS-101"}}, workspace=None,
                          run_id="r-live")
    out = asyncio.run(ex._run_ai_generated_step(step, ctx))
    # the resolver got the run's tenant, step and RESOLVED inputs (workflow.py's arguments)
    assert seen["run_id"] == "r-live"
    assert seen["ctx"]["tenant_id"] == "long_chau" and seen["ctx"]["store"] is store
    assert seen["ctx"]["task_id"] == "s03r_required_agent_comments"
    assert seen["ctx"]["inputs"] == {"issue_key": "AMS-101"}
    assert list(out["rows"]["id"]) == ["1"]


def _library_spec(skill_id: str, version: str) -> dict:
    import json
    from pathlib import Path

    packs = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
    for path in sorted(packs.glob("library-*.json")):
        for e in json.loads(path.read_text(encoding="utf-8")).get("skills") or []:
            if (e["skill_id"], e["version"]) == (skill_id, version):
                return e["spec"]
    raise AssertionError(f"no library defines {skill_id}@{version}")


def test_an_ai_generated_step_sees_the_run_inputs_like_on_temporal():
    """``workflow.py`` threads the run inputs under ``_inputs`` (``resolved.setdefault``), so
    ``comment_staleness`` reads the run's frozen clock (W1-03 ``s03_stale``) — in-process it
    failed loud "needs the run's frozen clock" though the run carried one."""
    tickets = [{"key": f"VADS-{n}", "assignee_name": f"nv.mau{n}", "reporter_name": "tn.mau",
                "monitor_name": "gs.mau", "comments": [{
                    "author_name": "tn.mau", "created": "2026-10-23T09:00:00.000+0700",
                    "body": f"[~nv.mau{n}] nhờ anh kiểm tra và cập nhật tiến độ giúp"}]}
               for n in (11, 12)]
    step = SimpleNamespace(id="s03_stale",
                           config={"skill_spec": _library_spec("comment_staleness", "1.5.0")},
                           inputs={"tickets": "${s02_get_issue.items}", "bot_username": "bot"},
                           risky_action=False)
    ctx = SimpleNamespace(vars={"s02_get_issue": {"items": tickets}}, workspace=None,
                          run_id="r-clock",
                          inputs={"_param_clock": {"at": "2026-10-26T09:00:00+07:00",
                                                   "tz": "Asia/Ho_Chi_Minh"}})
    out = asyncio.run(_bare_executor()._run_ai_generated_step(step, ctx))
    stale = out["stale"]
    assert list(stale["key"]) == ["VADS-11", "VADS-12"]
    assert stale["comment_body"].iloc[0].startswith(  # #2934: AMS sheet row 7
        "Đến hiện tại vẫn chưa có thông tin phản hồi mới nhất trên ticket này, nhờ [~nv.mau11]")
