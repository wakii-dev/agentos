"""Contract trial of the shipped library definitions (factory T-0c, R-19/R-20).

One function, :func:`contract_trial`, is the trial a library definition must pass
before ``skills.store.mark_tested`` records its gate signature:

1. the definition compiles through the ONE build seam (``ai.mcp_step.compile_mcp_step``)
   into the ``mcp_call`` step a workflow would run;
2. the compiled call (server, tool, effects, idempotency) and the entry's declared
   ``delegation_level`` equal the tool contract the generic MCP mock serves
   (``tools/mcp_mock/fixtures`` — the same contract the real server must honour);
3. the declared inputs fill every argument and the filled arguments satisfy the
   tool's ``input_schema`` (the mock validates them);
4. the mock's answer satisfies the tool's ``output_schema`` and carries every output
   the definition promises;
5. a write is de-duplicated by its idempotency key (same answer, same audit ref).

Returns the gate signature of the op-chain that ran — the value ``mark_tested``
verifies. Synthetic data only (rules §3.2, §9).
"""
from __future__ import annotations

import re
from typing import Any

from services.runtime.ai.mcp_step import compile_mcp_step
from services.runtime.skills.versioning import gate_signature
from services.runtime.workforce_seed import load_pack
from services.tests.test_mcp_mock_contract import _example

#: Library packs shipped by T-0c (``packs/library-<family>.json``).
LIBRARY_PACKS = ("library-data-warehouse", "library-fund-report", "library-jira-confluence",
                 "library-mail", "library-promotion", "library-ptt-notify", "library-rsa",
                 "library-rules", "library-ssc")
TENANTS = ("fptshop", "long_chau")
MAINTAINER = "maint.sub-0001"
_TOKEN = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")


def library_entries() -> list[tuple[str, dict]]:
    """``[(pack_id, entry)]`` over every shipped library pack (validated by the loader)."""
    return [(name, entry) for name in LIBRARY_PACKS for entry in load_pack(name)["skills"]]


def entry_by_id(skill_id: str) -> dict:
    for _, entry in library_entries():
        if entry["skill_id"] == skill_id:
            return entry
    raise KeyError(skill_id)


def _tool(mock, server: str, tool: str) -> dict:
    for item in mock.load_fixture(server)["tools"]:
        if item["name"] == tool:
            return item
    raise AssertionError(f"the mock serves no {server}.{tool}")


def contract_trial(mock, entry: dict) -> str:
    """Run the contract trial of one library entry on the mock; return its signature."""
    import jsonschema

    spec = entry["spec"]
    where = f"{entry['skill_id']}@{entry['version']}"
    compiled = compile_mcp_step({"id": "trial", "type": "ai_generated",
                                 "config": {"skill_spec": spec}})
    assert compiled.get("type") == "activity", f"{where}: does not compile to mcp_call"
    call = compiled["inputs"]
    tool = _tool(mock, call["server"], call["tool"])
    assert call["compiled_effects"] == tool["effects"], where
    assert call["idempotency"] == tool["idempotency"], where
    assert entry.get("delegation_level") == tool["delegation_level"], where

    declared = {i["name"]: i for i in spec["inputs"]}
    arguments: dict[str, Any] = {}
    for arg, value in call["arguments"].items():
        match = _TOKEN.match(str(value))
        assert match and match.group(1) in declared, \
            f"{where}: argument {arg!r} must bind a declared input, got {value!r}"
        arguments[arg] = _example(tool["input_schema"]["properties"][arg])
    # The mock validates the call (required args, closed schema, patterns, anyOf).
    state = mock.MockState(call["server"])
    write = tool["effects"] == "write"
    key = "TRIAL-KEY-1" if write else None
    first = mock.run_call(state, call["server"], call["tool"], arguments, idempotency_key=key)
    jsonschema.validate(first.output, tool["output_schema"])
    missing = [o["name"] for o in spec["outputs"] if o["name"] not in first.output]
    assert not missing, f"{where}: the tool answer has no {missing}"
    assert set(compiled["outputs"]) == {o["name"] for o in spec["outputs"]}, where
    if write:
        again = mock.run_call(state, call["server"], call["tool"], arguments,
                              idempotency_key=key)
        assert again.replayed and again.audit_ref == first.audit_ref, where
        assert len(state.stats()["writes"]) == 1, where
    signature = gate_signature(spec)
    assert signature, f"{where}: no op-chain to sign"
    return signature


#: Synthetic rule table + facts of the rule-table trial (generic: status / channel / amount).
TRIAL_RULES = [
    {"id": "refund", "match": "all", "reason": "huỷ trên kênh web", "severity": "info",
     "conditions": [{"column": "status", "op": "==", "value": "cancelled"},
                    {"column": "channel", "op": "==", "value": "web"}]},
    {"id": "escalate", "match": "any", "reason": "số tiền lớn", "severity": "info",
     "conditions": [{"column": "amount", "op": ">", "value": "1000000"}]},
]
TRIAL_FACTS = [
    {"ref": "A", "status": "cancelled", "channel": "web", "amount": 10},
    {"ref": "B", "status": "done", "channel": "shop", "amount": 2000000},
    {"ref": "C", "status": "done", "channel": "web", "amount": 5},
]
#: The decision each fact must get (a fact no rule matches gets none).
TRIAL_DECISIONS = {"A": "refund", "B": "escalate"}


def bind_usage(entry: dict, params: dict) -> dict:
    """The spec a usage runs: the loader's own binding + the ONE skill-spec validator
    (what ``resolve_step`` does, without a DB). Malformed value ⇒ ``LibraryError``."""
    from services.runtime.specs.validator import validate_skill_spec
    from services.runtime.workforce_seed.skill_library import LibraryError, apply_params

    spec = apply_params(entry["spec"], params, entry["skill_id"])
    result = validate_skill_spec(spec)
    if not result.ok:
        raise LibraryError("; ".join(f"{e.path}: {e.message}" for e in result.errors))
    return spec


def decide(spec: dict, facts: list[dict]) -> dict[str, str]:
    """Run a bound rule-table spec through the interpreter → ``{fact ref: decision}``."""
    import asyncio

    import pandas as pd

    from services.runtime.specs.interpreter import Interpreter

    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"facts": pd.DataFrame(facts)}, extra={"run_id": "trial", "step_id": "trial"}))
    table = result.outputs["decisions"]
    return dict(zip(table["ref"], table["check_id"], strict=True))


def rule_trial(entry: dict) -> str:
    """Contract trial of a rule-table definition: given rules + facts, the decisions."""
    spec = bind_usage(entry, {"rules": TRIAL_RULES})
    got = decide(spec, TRIAL_FACTS)
    assert got == TRIAL_DECISIONS, f"{entry['skill_id']}: decided {got}"
    signature = gate_signature(entry["spec"])
    assert signature
    return signature


def trial(mock, entry: dict) -> str:
    """The contract trial that fits the definition (MCP tool on the mock, or rule table)."""
    return contract_trial(mock, entry) if entry.get("mcp_server") else rule_trial(entry)


def mark_tested_everywhere(store, mock) -> int:
    """Trial every shipped entry and record its signature in every tenant (T-0c)."""
    from services.runtime.skills.store import mark_tested
    from services.runtime.workforce_seed.skill_library import library_row_id

    done = 0
    for _, entry in library_entries():
        signature = trial(mock, entry)
        for tenant in TENANTS:
            mark_tested(store, tenant, library_row_id(entry["skill_id"], tenant),
                        version=entry["version"], signature=signature,
                        actor_sub=MAINTAINER, is_admin=True)
            done += 1
    return done
