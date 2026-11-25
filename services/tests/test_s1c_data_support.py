"""Support for the S1c-data tests — NO tests here (``test_s1c_data_*`` = the slice glob).

* :func:`step_id` / :func:`step_of` — a step by its ROLE, never its positional id (#1604).
* :func:`bound_pilot` — the SHIPPED pilot pack (W1 / W3). Since S1d the data-flow
  bindings this module proposed (step ``inputs``, ``for_each``, pack ``tables``, the W3
  ``keyed_reconcile`` comparison) are generated / authored into the finished packs.
* :class:`MockMcp` — ``mcp_call`` stand-in that runs every call on the REAL mock contract
  (``tools.mcp_mock.run_call``: input-schema validation, fixture modes, write ledger) and
  answers as the hub reads it (``mcp_wire.hub_view`` + ``contract_view``),
  keyed exactly like ``activities.mcp_call`` (``sha256(run_id, step_id)`` for a write).
* :class:`ModelDouble` — the extraction tool call (quote-grounded: a value is returned only
  when it occurs verbatim in the document) and the draft text (records the prompt).
Synthetic, PII-free data only (rules §9).
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from services.tests._pack_step_params import effective_step

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"



#: A generated step id: ``s<TT>[part letter]_<role>`` (``_pack_from_template_steps``).
_STEP_ID = re.compile(r"^s\d+[a-z]?_(?P<role>.+)$")


def step_id(steps: list[dict], role: str, *, table: str | None = None) -> str:
    """The id of THE step playing ``role`` (the id after its ``s<TT>[a-z]_`` position).

    The generator numbers steps by template row and part letter, so a row added, split or
    re-bound renumbers every later step (#1604). A test names the step by its role — and,
    for a role a workflow has more than once (``mapping``), by the pack table it reads.
    Exactly one match or the test fails loud with the candidates."""
    found = [s["id"] for s in steps
             if (m := _STEP_ID.match(s["id"])) and m["role"] == role
             and (table is None
                  or (s.get("inputs") or {}).get("reference") == f"${{table.{table}}}")]
    assert len(found) == 1, (role, table, [s["id"] for s in steps])
    return found[0]


def workflow_steps(pack: dict, wf_id: str) -> list[dict]:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)["definition"]["steps"]


def step_of(pack: dict, wf_id: str, role: str, *, table: str | None = None) -> dict:
    """The step dict (mutable, inside ``pack``) playing ``role`` in ``wf_id``."""
    steps = workflow_steps(pack, wf_id)
    sid = step_id(steps, role, table=table)
    return next(s for s in steps if s["id"] == sid)


def _extracted() -> tuple[str, ...]:
    pack = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text(encoding="utf-8"))
    step = effective_step(step_of(pack, "wf_ams_w1_01", "detect"))
    return tuple(f["name"] for f in step["params"]["fields"])


#: The W1-01 extraction fields (the shipped pack's own ``s02_detect`` params).
EXTRACTED = _extracted()


def bound_pilot(pack_id: str, workflows: tuple[str, ...] | None = None) -> dict:
    """The SHIPPED pilot pack (a deep copy). S1d folded the bindings this module used to
    patch in (step ``inputs``, ``for_each``, pack ``tables``, the ``keyed_reconcile``
    comparison) into the generator / the authoring overlays, so the finished pack already
    carries them (``scripts/pack_from_template.py --finish``). ``workflows`` keeps only
    those."""
    pack = json.loads((PACKS / f"{pack_id}.json").read_text(encoding="utf-8"))
    if workflows is not None:
        pack["workflows"] = [w for w in pack["workflows"] if w["id"] in workflows]
        pack["intent_labels"] = [lb for lb in pack.get("intent_labels") or []
                                 if lb.split(":", 1)[1] in workflows]
        scoped = (pack.get("deployment") or {}).get("workflow_tenants")
        if scoped:
            pack["deployment"]["workflow_tenants"] = {
                k: v for k, v in scoped.items() if k in workflows}
    return copy.deepcopy(pack)


def _as_hub_reads(server: str, tool: str, output: Any) -> Any:
    """The answer AS THE HUB READS IT — the ONE rule (``mcp_wire.hub_view`` +
    ``contract_view``) the real ``mcp_call`` and the golden engine share: an aegis bare
    array → ``{"items": …}``, a declared name → value map → entries (#1604: the double
    returned the raw array, so a W1-02 aegis list read failed only here)."""
    from services.runtime.tools.mcp_wire import contract_view, hub_view
    from tools.mcp_mock import _tool_entry

    seen = hub_view(output)
    if seen is None:
        return output
    return contract_view(seen, _tool_entry(server, tool).get("output_schema"))


class MockMcp:
    """``mcp_call`` on the real mock contract (one ``MockState`` per server).

    ``records`` (``{server: [record, …]}``) seeds a server's records the way a golden does
    (``POST /<server>/__records``, ``tools/mcp_mock/records.py``): a tool that declares
    ``records`` then answers per object it is asked about (one ticket per ``issue_key``)."""

    def __init__(self, modes: dict[str, str] | None = None,
                 outputs: dict[str, dict] | None = None,
                 records: dict[str, list[dict]] | None = None):
        from tools.mcp_mock import MockState

        self._cls, self.states, self.calls = MockState, {}, []
        self.modes, self.outputs = dict(modes or {}), dict(outputs or {})
        self.records = copy.deepcopy(records or {})

    def state(self, server: str):
        if server not in self.states:
            self.states[server] = self._cls(server)
            for qualified, mode in self.modes.items():
                if qualified.startswith(server + "."):
                    self.states[server].set_mode(qualified, mode)
            if self.records.get(server):
                self.states[server].seed_records(self.records[server])
        return self.states[server]

    async def __call__(self, ctx: Any, **inputs: Any) -> dict:
        import jsonschema

        from services.runtime.activities.mcp_call import idempotency_key
        from tools.mcp_mock import _tool_entry, run_call

        server, tool, args = inputs["server"], inputs["tool"], dict(inputs["arguments"])
        write = inputs.get("compiled_effects") == "write"
        key = idempotency_key(ctx["run_id"], inputs["step_id"]) if write else None
        self.calls.append({"step_id": inputs["step_id"], "usage_id": inputs.get("usage_id"),
                           "server": server, "tool": tool, "arguments": args, "key": key})
        canned = self.outputs.get(f"{server}.{tool}")
        if canned is not None:  # a test value, still held to the tool's output contract
            jsonschema.validate(canned, _tool_entry(server, tool)["output_schema"])
            output = copy.deepcopy(canned)
        else:
            tenant = (inputs.get("tenant_id") or (ctx.get("vars") or {}).get("chain")
                      or inputs.get("_tenant_id"))  # the activity's tenant resolution (S2b)
            output = run_call(self.state(server), server, tool, args,
                              idempotency_key=key, tenant=tenant).output
        output = _as_hub_reads(server, tool, output)
        return {"ok": True, "output": output, "server": server, "tool": tool,
                "idempotency_key": key, "reused": False, **output}


class ModelDouble:
    """Quote-grounded extraction + recorded drafts (no network, no key)."""

    def __init__(self, values: dict[str, str]):
        self.values, self.prompts = values, []

    def complete_with_tool(self, *_a: Any, user_prompt: str = "", tools: Any = None,
                           **_k: Any) -> Any:
        names = list((tools or [{}])[0].get("input_schema", {}).get("properties", {})
                     .get("data", {}).get("properties", {}) or self.values)
        data, evidence = {}, {}
        for name in names:
            value = self.values.get(name)
            found = isinstance(value, str) and value in user_prompt
            data[name] = value if found else None
            evidence[name] = {"source_span": {"quote": value} if found else None}
        return SimpleNamespace(tool_input={"data": data, "evidence": evidence})

    def complete_text(self, _svc: Any, **kwargs: Any) -> Any:
        self.prompts.append(kwargs.get("user_prompt") or "")
        return SimpleNamespace(text="Bản nháp (mô hình giả lập).")
