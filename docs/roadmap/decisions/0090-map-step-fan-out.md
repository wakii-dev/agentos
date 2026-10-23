# ADR-0090 — The map step (fan-out) is an Orchestration DSL construct, not a skill type

**Status:** Accepted
**Date:** 2026-10-21
**Decider:** B (Builder) — KhoiPD@fpt.com (spec `teach-recorded-workflow-e2e` Q7 + R-20, approved in chat 2026-10-21)
**Affected pillars / streams:** Runtime: Orchestration (workflow DSL, compiler, scheduler), Edge device jobs, Governance (sign-in by a person)
**Related plan(s):** `docs/specs/teach-recorded-workflow-e2e.html` R-7, R-8, R-20, D-7 · reverses OQ-2 of `docs/specs/tax-reconciliation-onboarding.html`
**Full record:** `docs/adr/adr-map-step-fan-out.html`

---

## Context

A process often runs the same step once per item of a list (N branches, N accounts), each item signed in by hand to a different account. The DSL has no map/foreach, so the only option was OQ-2 of the earlier spec: N copied device steps. That puts the list in the structure, and every copy shares one browser profile.

## Decision

- `map` is a node kind of the workflow DSL (Orchestration). It is **not** a skill type: the registry stays at 17.
- The list is data: `over.param_set_id` points at a `workflow_param_sets` row, edited through `GET/PUT /workflows/{wf_id}/param-sets/{step_id}`. Row values are the recording's `mode = iterate` parameters, checked by the one parameter validator.
- `spec_workflow.py` compiles a map, through the new `services/runtime/map_step.py`, into N children with stable ids `<nid>__device[i]`. A retry is idempotent on `(run_id, step_id)`.
- The merge after a map gets `expected_parts = len(param_set)`. A missing part fails closed with `parts_missing`.
- Concurrency is 1 for `placement = device`.
- Browser profile (R-20):
  - A device step that runs once uses the person's **default** Chrome profile.
  - A map body whose rows are different accounts (`login_policy = fresh`) uses one **isolated** profile per row. The profile is keyed by `sha256(tenant, workflow, step, row_key)`, never by an account name.
  - Session checks and "open the sign-in page" apply to both.
  - The host refuses a missing or invalid profile with `profile_missing`, and a profile that cannot run the extension with `profile_unavailable`. There is no fallback to the default profile.
- N copied steps keep working for backward compatibility. The composer prefers `map`.

## Consequences

- Positive: adding or removing an item changes data, not structure. Each item gets its own session and an account check before download, and can be retried on its own.
- Negative: an isolated profile needs the Cowork extension inside it. Branded Chrome 137+ no longer loads extensions from `--load-extension`, so this needs a policy force-install or a one-time install per profile (OQ-8).
- Contracts: `contracts/schemas/edge-job.schema.json` (`EdgeJobProfile`), `contracts/openapi/agentos-core.yaml` (`WorkflowParamSet*`, `RunMapItemEvent`), `contracts/schemas/recording-param-schema.schema.json` (`iterate`).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Keep N copied steps (old OQ-2) | The list is part of the structure, and sessions leak between items. Kept only as a fallback. |
| A2 | A new skill type `map`/`loop` | Looping is orchestration, not a job. It would change the registry of 17 and the op family. |
| A3 | Loop inside one activity | Loses per-item durable retry, stable ids and i/N progress. |
| A4 | One shared profile, clear cookies between items | Destroys sign-ins the person keeps for the next period, and leaks if clearing misses something. |
