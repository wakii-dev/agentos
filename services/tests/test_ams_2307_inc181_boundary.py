"""#2307 — the getPosOrderStatus call of wf_ams_inc_18_1 1.3.0 on the REAL path (spec
ams-inc-18-1-aegis nháp 13, R-5 / R-10, T-8 / T-20, AD-36; lesson #2323: test the wiring
library → compiler → resolved call, never the op alone).

Path: the pack loads (``workforce_seed.load_pack``), the library entry
``mcp_ict_order_read_get_pos_order_status@1.0.0`` in ``library-ict-sales`` binds the step's
params (``contract_trial.bind_usage`` + ``data_flow.usage_problems``, what ``resolve_step``
does), the workflow compiles (``compile_workflows`` lowers the fetch op into the ``mcp_call``
step the engine runs) and one ``for_each`` item resolves (``step_for_each.child_step`` +
``executor._resolve_value``). The resolved arguments are exactly what reaches the aegis tool:
``orderCode`` of the ticket's order ONLY (nháp 13: không shop_code / created_after), no
unresolved ``${…}``, and the identity is the ticket's Monitor. The step guard requires
``code_pos_valid == 1`` — a malformed code is rejected before any call (order_code_rejected).

Red when reverted: renaming ``order_code`` in the library usage (bind fails), sending
``created_after`` / ``shop_code`` (arguments differ), dropping ``actor_from``
(the item identity is gone), dropping the ``code_pos_valid`` gate (the tool gets a bad code).
"""
from __future__ import annotations

import json

from services.runtime import step_for_each as fe
from services.runtime.executor import _resolve_value
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows

PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_18_1"
SID = "s02a_get_pos_order_status"
ITEM = {"code": "ICTMOCKPOSORDER180001", "monitor_email": "monitor.mau01@mock.example"}
VARS = {"s00b_ticket_facts": {"rows_derived": [{"lookup": 1, "code_pos_valid": 1,
                                               "lookup_items": [ITEM]}]}}


def _entry() -> dict:
    return next(e for e in load_pack("library-ict-sales")["skills"]
                if e["skill_id"] == "mcp_ict_order_read_get_pos_order_status"
                and e["version"] == "1.0.0")


def _pack_step() -> dict:
    wf = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == WF)
    return next(s for s in wf["definition"]["steps"] if s["id"] == SID)


def _compiled_step() -> dict:
    compiled = compile_workflows(load_pack(PACK_ID), "fptshop")
    definition = next(c.definition for k, c in compiled.items() if k.startswith(WF))
    return next(s for s in definition["steps"] if s["id"] == SID)


def test_the_step_binds_the_library_usage_cleanly():
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.workforce_seed.data_flow import usage_problems

    step = _pack_step()
    assert step["skill_ref"] == {"skill_id": "mcp_ict_order_read_get_pos_order_status",
                               "version": "1.0.0"}
    spec = bind_usage(_entry(), step["params"])
    assert usage_problems(spec, step) == []


def test_one_item_resolves_to_the_exact_aegis_call_as_the_monitor():
    step = _compiled_step()
    items = fe.resolve_items(step, VARS, _resolve_value)
    assert items == [ITEM]
    child = fe.child_step(step, 0, items[0])
    assert child["inputs"]["_item_actor_sub"] == ITEM["monitor_email"]
    resolved = _resolve_value(child["inputs"], {**VARS, "pos": ITEM}, fail_loud=True)
    assert (resolved["server"], resolved["tool"]) == ("ict-order-read", "getPosOrderStatus")
    assert resolved["arguments"] == {"orderCode": ITEM["code"]}
    assert "${" not in json.dumps(resolved, ensure_ascii=False)


def test_a_malformed_code_never_reaches_the_tool():
    """nháp 13 (a): the guard checks the code format before the call — code_pos_valid 0
    ⇒ the step is skipped, order_code_rejected is decided in s02b_facts."""
    step = _pack_step()
    assert "code_pos_valid == 1" in step["guard"]


def test_the_resolved_arguments_fit_the_tool_contract():
    """The mock's input_schema is the aegis contract (additionalProperties false, strings)."""
    import jsonschema

    tools = json.load(open("tools/mcp_mock/fixtures/ict-order-read.json", encoding="utf-8"))["tools"]
    tool = next(t for t in tools if t["name"] == "getPosOrderStatus")
    step = _compiled_step()
    child = fe.child_step(step, 0, ITEM)
    resolved = _resolve_value(child["inputs"], {**VARS, "pos": ITEM}, fail_loud=True)
    jsonschema.validate(resolved["arguments"], tool["input_schema"])
