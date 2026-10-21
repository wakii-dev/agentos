# ADR-0073 — `action` owns the op kind `tool_call` (the write side of an MCP tool)

**Status:** Accepted
**Date:** 2026-10-21
**Decider:** B (Builder) — KhoiPD@fpt.com (spec `mcp-enablement` OQ-5 and OQ-6, approved in chat 2026-10-21)
**Affected pillars / streams:** Runtime: skill types, op-family, build seam, Governance (approval gate)
**Related plan(s):** `docs/specs/mcp-enablement.html` R-1, R-5, Reviewer Log Pass 0 · ADR-0061 (MCP gateway) · ADR-0053 (L3+ needs an approval ancestor)

---

## Context

A skill reaches a company system through an MCP tool. Until now the only way to do that was a hand-written `{"type": "activity", "activity": "mcp_call"}` step in a seed pack (`services/runtime/workforce_seed/packs/hr-leave-request.json` 1.0.0). That step sat outside the skill-type system, so Dạy việc could not propose it, the skill-spec validator never saw it, and the approval gate (`tools/mcp_policy.assert_approval_ancestor`) ran only in the seed loader.

The op-family invariant ties every interpreter op kind to exactly one skill type, in both directions:

- `skill_types.SKILL_TYPE_OP_FAMILY` (forward);
- `ai/intake_mapper._OP_KIND_TO_SKILL_TYPE` (inverse);
- `services/tests/test_op_family.py` pins them as inverses.

`action` (L3, "Thực thi hành động bên ngoài") had an empty family on purpose. Pass 0 of the spec showed that a single new op `mcp` mapping to *either* `fetch` or `action` would break the 1:1 mapping, because `skill_type_for_op` can return only one owner.

## Decision

- An MCP **read** MUST be a `fetch` op with `params.source = "mcp"`, alongside the existing `api` and `recording` sources. It is not a new op kind. It binds at **L0**, the level of the `fetch` skill (OQ-6). Who may actually read what is enforced by the gateway, `allowed_tools` and `mcp_servers.allow_tools`, not by a delegation level.
- An MCP **write** MUST be the new op kind **`tool_call`**. `action` is its only owner: `SKILL_TYPE_OP_FAMILY["action"] == {"tool_call"}` and `_OP_KIND_TO_SKILL_TYPE["tool_call"] == "action"`. The mapping stays 1:1.
  - Effective level: `max(tool, L3)`.
  - `idempotency` is always `run_step`.
  - R-8 (submitting a form through a recording) will reuse this same op kind instead of adding another one.
- Neither op runs in the interpreter. The build compiles a skill whose only op is one of these into the existing `mcp_call` activity, under the same step id. The compiler is `services/runtime/ai/mcp_step.py`. It is called from `spec_workflow.build_workflow_definition` and from the seed loader. There is no second tool caller.
- Every path that makes a definition runnable MUST run the one gate, `services/runtime/tools/mcp_gate.assert_mcp_gate`. The gate does three things:
  - resolves each step's effective level from the op kind plus the tenant catalog;
  - refuses a `fetch` skill that calls a `write` tool;
  - requires an `approval` ancestor in front of every L3+ step (R-5).

## Consequences

### Positive
- Read and write tools become ordinary skills. They go through the skill-spec validator (schema, I-op, I-tool), Dạy việc (R-4) and the persona registry (`An Thao Tác` for `action`).
- The approval rule is enforced at build, at activation and at publish, on top of seed time. This also covers an ad-hoc chat plan: a single `action` skill has no approval step, so it is refused.
- The leave-request pack (1.1.0) is now authored from skills. It compiles to the same steps 1.0.0 shipped, with the same ids, tools, arguments, guards and outputs. The only differences are a provenance key `mcp_for`, and `run_id` now coming from the activity context.

### Negative
- `action` is no longer op-less. Any code that assumed "action carries no op" must treat `tool_call` as `action`'s op. `intent/dispatch.compile_ephemeral` can now compile `skill:action`; the build gate refuses it.
- A write tool declared above L3 cannot bind to any skill type, because `action` is L3. Adding one would need a new decision.

### Neutral
- `mcp_call` itself is unchanged. Policy intersection, idempotency ledger, redaction and audit stay in `activities/mcp_call.py` and `tools/mcp_policy.py`.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | One op kind `mcp` that maps to `fetch` or `action` depending on the tool | Breaks the 1:1 op-family invariant: `skill_type_for_op` has a single answer (Pass 0 [P1]). |
| A2 | Two new op kinds `mcp_read` and `mcp_write` | The read side duplicates `fetch`, a second way to say "read data from a source". `params.source` already selects the source. |
| A3 | Keep MCP as a hand-written activity outside the skill system | Dạy việc cannot propose it and the gate stays seed-only. This is the gap the spec closes. |
| A4 | Read tools keep their declared level (e.g. L1) against an L0 `fetch` | `binding.check_tool_delegation` would refuse every read. B chose L0 (OQ-6). |

## Implementation Tasks

### Backend (`services/runtime/`, `services/api/`)
- `services/runtime/specs/schemas/operation_kinds.schema.json`:
  - `params_fetch.source` gains `mcp`, which needs `server` and `tool`;
  - new `params_tool_call`;
  - `tool_call` added to the kind enum.
- `services/runtime/specs/fetch_sources.py`: canonical params and config for `mcp`.
- `services/runtime/skill_types/__init__.py`: `SKILL_TYPE_OP_FAMILY["action"]`.
- `services/runtime/ai/intake_mapper.py`: `_OP_KIND_TO_SKILL_TYPE["tool_call"]`.
- `services/runtime/ai/skill_labels.py`: `PERSONA_BY_SKILL_TYPE["action"]`.
- `services/runtime/ai/_skill_factory.py`: MCP ops output `structured_data`.
- `services/runtime/tools/binding.py`: `check_mcp_tool_delegation` (a read binds at L0 to `fetch`; a write binds at `max(tool, L3)` to `action`).
- `services/runtime/ai/mcp_step.py` (new): the compiler.
- `services/runtime/tools/mcp_gate.py` (new): the shared resolver and gate.
- Gate wiring:
  - `ai/spec_workflow.py` (static);
  - `ai/activate_flow.py` (tenant catalog);
  - `workflow_versions/publish.py` (tenant catalog);
  - `workforce_seed/loader.py` (pack catalog);
  - `intent/dispatch.py` (maps the refusal to `DispatchError`).
- `services/api/routes_teams_activate.py`: maps `ERR_MCP_*` to a 422 that names the step.

### Tests
- `services/tests/test_op_family.py`: the deliberate invariant change.
- `services/tests/test_mcp_gate.py`: compiler, static and catalog gate, activate, publish, ad-hoc plan.
- `services/tests/test_routes_teams_activate.py`: the teach activate door.
- `services/tests/test_workforce_seed_pack.py`: pack 1.1.0, Golden 2 parity, backward-compatible hand-written steps.
- `services/tests/test_tool_binding.py` and `services/tests/test_fetch_sources.py`.

## References

- Spec: `docs/specs/mcp-enablement.html` (R-1, R-5, OQ-5, OQ-6, Reviewer Log Pass 0)
- Related ADRs: ADR-0053 (approval ancestor for L3+), ADR-0061 (MCP gateway)
