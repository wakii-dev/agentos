"""Contract trial of a shared-library definition → ``mark_tested`` (factory T-0c, TD-1956).

Harness: **Validation** (a definition is trialled against the tool contract before the
publish gate opens) + **Governance** (only the row's owner — the installing maintainer —
records the verdict; ``store.mark_tested`` re-derives the gate signature, so a green
trial of a different op-chain can never unlock publish).

ONE trial per definition kind (no use-case code, rules §3.2):

* **MCP definition** (:func:`contract_trial`) — on the generic MCP mock, whose
  ``tools/mcp_mock/fixtures/<server>.json`` is the SAME contract the real server must
  honour (mcp-enabler R-2/R-3):

  1. the definition compiles through the ONE build seam (``ai.mcp_step.compile_mcp_step``)
     into the ``mcp_call`` step a workflow would run;
  2. the compiled call (effects, idempotency) and the entry's ``delegation_level`` equal
     the tool's;
  3. every argument binds a declared input; synthesized arguments satisfy the tool's
     ``input_schema`` (the mock validates them);
  4. the answer AS THE HUB READS IT (``mcp_wire.hub_view`` + ``contract_view``) satisfies
     ``output_schema`` and carries every promised output (a contract promising no field —
     an open answer such as a write the system answers 204 — has none to miss);
  5. a write is de-duplicated by its idempotency key (same answer, same audit ref).

* **rule-table definition** (:func:`rule_trial`) — given a synthetic rule table + facts,
  the interpreter decides exactly the expected decisions.
* **any other definition without MCP** — its shipped contract case
  (:mod:`.contract_trial_cases`, data in ``workforce_seed/packs/trials/``).

Any mismatch raises :class:`ContractTrialError` naming the definition (fail-loud, never
an ``assert`` that ``-O`` would strip). :func:`trial_library_pack` runs the trial over
one library pack and records ``mark_tested`` per tenant; the maintainer CLI
(``skills.maintainer_cli``) is its entry point. Synthetic data only (rules §3.2, §9).

The trial target is the mock today; trialling against a registered real server is the
same contract and is not built yet (mcp-enabler OQ-1 — its metadata has not landed).
"""
from __future__ import annotations

import re
from typing import Any

from .versioning import gate_signature

_TOKEN = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")

#: Candidate strings for a ``pattern``-constrained argument (synthetic, PII-free).
PATTERN_CANDIDATES = ("X-MOCK-1", "2026-10", "2026-10-01", "MOCK-1", "MOCK", "10001",
                      "customfield_10001", "https://mock.example/x", "text/plain", "nv.mau",
                      "58088000000000000001", 'type=user and user="10001"')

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


class ContractTrialError(ValueError):
    """A library definition does not honour its tool contract (or its rule semantics)."""


def _check(ok: bool, where: str, message: str) -> None:
    if not ok:
        raise ContractTrialError(f"{where}: {message}")


def example_value(schema: dict) -> Any:
    """The smallest value that satisfies ``schema`` (synthetic argument synthesis)."""
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    kind = kind[0] if isinstance(kind, list) else kind
    if kind == "string":
        fmt = schema.get("format")
        if fmt in ("date", "date-time", "email", "uri"):
            return {"date": "2026-10-01", "date-time": "2026-10-01T00:00:00+07:00",
                    "email": "nv.mau@mock.example", "uri": "https://mock.example/x"}[fmt]
        pattern = schema.get("pattern")
        if not pattern:
            return "X-MOCK-1"
        for cand in PATTERN_CANDIDATES:
            if re.search(pattern, cand):
                return cand
        raise ContractTrialError(f"no synthetic example matches pattern {pattern!r}")
    if kind in ("integer", "number"):
        return max(1, schema.get("minimum", 1))
    if kind == "boolean":
        return True
    if kind == "array":
        return [example_value(schema["items"])]
    props = schema.get("properties") or {}
    want = set(schema.get("required") or [])
    for branch_key in ("anyOf", "oneOf"):  # first branch only (oneOf: exactly one)
        if schema.get(branch_key):
            want |= set(schema[branch_key][0].get("required") or [])
    if not want and props and schema.get("minProperties"):
        want = {next(iter(props))}
    return {k: example_value(v) for k, v in props.items() if k in want}


def _other_branch_args(schema: dict) -> set[str]:
    """Arguments only a NON-first ``oneOf`` branch requires: the trial call takes the first
    branch (exactly one may hold), so an optional input feeding another branch stays out."""
    branches = schema.get("oneOf") or []
    if not branches:
        return set()
    first = set(branches[0].get("required") or [])
    return {a for b in branches[1:] for a in b.get("required") or []} - first


def _tool(mock: Any, server: str, tool: str) -> dict:
    for item in mock.load_fixture(server)["tools"]:
        if item["name"] == tool:
            return item
    raise ContractTrialError(f"the mock serves no {server}.{tool}")


def contract_trial(mock: Any, entry: dict) -> str:
    """Trial one MCP library entry on ``mock`` (``tools.mcp_mock``); return its signature.
    A bound op (``${…}`` server/tool) is trialled on EVERY pair of its ``allowed_targets``
    (``tools.mcp_targets.call_targets``): each tool it may reach must honour the contract."""
    from ..ai.mcp_step import compile_mcp_step
    from ..tools.mcp_targets import call_targets, is_bound

    spec = entry["spec"]
    where = f"{entry['skill_id']}@{entry['version']}"
    compiled = compile_mcp_step({"id": "trial", "type": "ai_generated",
                                 "config": {"skill_spec": spec}})
    _check(compiled.get("type") == "activity", where, "does not compile to mcp_call")
    targets = call_targets(compiled["inputs"])
    _check(bool(targets), where, "names no server/tool it may call")
    for server, tool in targets:
        at = f"{where} → {server}.{tool}" if is_bound(compiled["inputs"]) else where
        _trial_target(mock, entry, {**compiled["inputs"], "server": server, "tool": tool}, at)
    _check(set(compiled["outputs"]) == {o["name"] for o in spec["outputs"]}, where,
           "compiled outputs differ from the declared outputs")
    signature = gate_signature(spec)
    _check(bool(signature), where, "no op-chain to sign")
    return str(signature)


def _trial_target(mock: Any, entry: dict, call: dict, where: str) -> None:
    """One ``call["server"].call["tool"]`` of the entry on the mock (see ``contract_trial``)."""
    from ..tools.mcp_arg_format import render_arguments
    from ..tools.mcp_client_hub import McpCallError, _validate
    from ..tools.mcp_wire import contract_view, hub_view

    spec = entry["spec"]
    tool = _tool(mock, call["server"], call["tool"])
    _check(call["compiled_effects"] == tool["effects"], where,
           f"effects {call['compiled_effects']!r} ≠ the tool's {tool['effects']!r}")
    _check(call["idempotency"] == tool["idempotency"], where,
           f"idempotency {call['idempotency']!r} ≠ the tool's {tool['idempotency']!r}")
    _check(entry.get("delegation_level") == tool["delegation_level"], where,
           f"delegation_level {entry.get('delegation_level')!r} ≠ the tool's "
           f"{tool['delegation_level']!r}")
    declared = {i["name"]: i for i in spec["inputs"]}
    left_out = _other_branch_args(tool["input_schema"])
    arguments: dict[str, Any] = {}
    for arg, value in call["arguments"].items():
        # a list arg (a root/array body field, e.g. orderCodes = ["${order_code}"]) binds
        # through every `${…}` leaf it carries, like the run-time substitution does
        leaves = value if isinstance(value, list) else [value]
        binds = [_TOKEN.match(str(v)) for v in leaves]
        _check(bool(binds) and all(m and m.group(1) in declared for m in binds), where,
               f"argument {arg!r} must bind a declared input, got {value!r}")
        if arg in left_out and all(declared[m.group(1)].get("required", True) is False
                                   for m in binds):
            continue  # an absent optional parameter is left out of the call (S1c I-1)
        arguments[arg] = example_value(tool["input_schema"]["properties"][arg])
    arguments = render_arguments(arguments, tool["input_schema"])  # as the hub sends them
    state = mock.MockState(call["server"])  # the mock validates the call itself
    write = tool["effects"] == "write"
    key = "TRIAL-KEY-1" if write else None
    first = mock.run_call(state, call["server"], call["tool"], arguments, idempotency_key=key)
    # the answer as the HUB reads it (bare array → items, declared map → entries)
    seen = hub_view(first.output)
    _check(seen is not None, where, "the tool answer is not a JSON object or array")
    seen = contract_view(seen, tool["output_schema"])
    try:  # the hub's own check, not a second path (G4.1.3)
        _validate(seen, tool["output_schema"], what="Kết quả trả về")
    except McpCallError as exc:
        raise ContractTrialError(f"{where}: the tool answer breaks output_schema: "
                                 f"{exc}") from exc
    # a contract promising no field (an open answer, e.g. a write the system answers 204)
    # has nothing a definition could miss; otherwise every declared output must be there
    if (tool["output_schema"].get("properties") or {}):
        missing = [o["name"] for o in spec["outputs"] if o["name"] not in seen]
        _check(not missing, where, f"the tool answer has no {missing}")
    if write:
        again = mock.run_call(state, call["server"], call["tool"], arguments,
                              idempotency_key=key)
        _check(again.replayed and again.audit_ref == first.audit_ref, where,
               "a replayed write was not de-duplicated by its idempotency key")
        _check(len(state.stats()["writes"]) == 1, where, "a replayed write wrote twice")


def bind_usage(entry: dict, params: dict) -> dict:
    """The spec a usage runs: the loader's own binding + the ONE skill-spec validator
    (what ``resolve_step`` does, without a DB). Malformed value ⇒ ``LibraryError``."""
    from ..specs.validator import validate_skill_spec
    from ..workforce_seed.skill_library import LibraryError, apply_params

    spec = apply_params(entry["spec"], params, entry["skill_id"])
    result = validate_skill_spec(spec)
    if not result.ok:
        raise LibraryError("; ".join(f"{e.path}: {e.message}" for e in result.errors))
    return spec


def decide(spec: dict, facts: list[dict]) -> dict[str, str]:
    """Run a bound rule-table spec through the interpreter → ``{fact ref: decision}``."""
    import asyncio

    import pandas as pd

    from ..specs.interpreter import Interpreter

    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"facts": pd.DataFrame(facts)}, extra={"run_id": "trial", "step_id": "trial"}))
    table = result.outputs["decisions"]
    return dict(zip(table["ref"], table["check_id"], strict=True))


def rule_trial(entry: dict) -> str:
    """Contract trial of a rule-table definition: given rules + facts, the decisions."""
    where = f"{entry['skill_id']}@{entry['version']}"
    got = decide(bind_usage(entry, {"rules": TRIAL_RULES}), TRIAL_FACTS)
    _check(got == TRIAL_DECISIONS, where, f"decided {got}, expected {TRIAL_DECISIONS}")
    signature = gate_signature(entry["spec"])
    _check(bool(signature), where, "no op-chain to sign")
    return str(signature)


def trial(mock: Any, entry: dict) -> str:
    """The contract trial that fits the definition: MCP tool on the mock, else its shipped
    contract case (``contract_trial_cases``), else the rule-table trial."""
    from ..workforce_seed.skill_library import spec_targets

    if entry.get("mcp_server") or spec_targets(entry.get("spec")):  # bound: no mcp_server
        return contract_trial(mock, entry)
    from .contract_trial_cases import case_for, case_trial

    case = case_for(entry)
    return case_trial(entry, case) if case is not None else rule_trial(entry)


def trial_library_pack(store: Any, pack: dict, *, tenants: list[str], maintainer_sub: str,
                       mock: Any, record: bool = True) -> list[dict]:
    """Trial every entry of ONE library pack; with ``record``, ``mark_tested`` each row.

    The rows must already be installed (``seed_worker_pack(pack, owner_sub=…)``) and owned
    by ``maintainer_sub`` (``mark_tested`` checks it). Every entry is trialled BEFORE any
    verdict is recorded, so one failing definition records nothing for the pack.
    Returns ``[{skill_id, version, signature, tenants}]``.
    """
    from ..workforce_seed.skill_library import library_row_id
    from .store import mark_tested

    if not (maintainer_sub or "").strip():
        raise ContractTrialError("the trial needs the maintainer subject (row owner)")
    results = [{"skill_id": e["skill_id"], "version": e["version"],
                "signature": trial(mock, e), "tenants": list(tenants) if record else []}
               for e in pack["skills"]]
    if record:
        for item in results:
            item["already_published"] = []
            for tenant in tenants:
                row_id = library_row_id(item["skill_id"], tenant)
                if _published_as_trialled(store, tenant, row_id, item["version"],
                                          item["signature"]):
                    item["already_published"].append(tenant)
                    continue
                mark_tested(store, tenant, row_id, version=item["version"],
                            signature=item["signature"], actor_sub=maintainer_sub)
    return results


def _published_as_trialled(store: Any, tenant: str, row_id: str, version: str,
                           signature: str) -> bool:
    """A PUBLISHED row whose ``version`` already carries this exact trial signature needs
    no new verdict (an extended pack re-trialled on CI, T-14). Recording it again would
    either refuse (current version) or DEMOTE the row to ``tested`` (an older version of a
    multi-version entry, e.g. rule_check_summary 1.0.0 under 1.1.0). Any other state —
    draft/tested, or a signature that differs — goes to ``mark_tested`` (records or refuses
    loud)."""
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT s.status, v.gate_signature "
               "FROM skills s JOIN skill_versions v ON v.skill_id = s.id "
               "AND v.tenant_id = s.tenant_id "
               "WHERE s.tenant_id=%s AND s.id=%s AND v.version=%s", (tenant, row_id, version))
    return bool(row) and row["status"] == "published" \
        and (row["gate_signature"] or "") == signature


__all__ = ["ContractTrialError", "PATTERN_CANDIDATES", "TRIAL_DECISIONS", "TRIAL_FACTS",
           "TRIAL_RULES", "bind_usage", "contract_trial", "decide", "example_value",
           "rule_trial", "trial", "trial_library_pack"]
