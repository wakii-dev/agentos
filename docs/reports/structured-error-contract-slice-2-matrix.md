# Slice 2 Team Creation Error Matrix

> Source plan: `docs/specs/structured-error-contract-vertical-migration.html`, T-201
> Scope: active team-creation reference flow only: analyze, propose, agent spec,
> operation/graph edit, trial, and activate.
> Owner: Team Creation domain. Shared contract owner: platform error registry.

## Rules Applied

- Expected errors use a registered canonical code and `application/problem+json`.
- `location` identifies the phase, agent, operation, and/or field when that data is
  available. `context` always names the user-facing phase, step, and task.
- `resolution.detail` is text-only guidance; it never navigates, focuses, or opens UI.
- Trial and activate share issue codes, locations, and resolution for the same
  underlying readiness issue.
- Unexpected errors remain safe system errors with a trace ID.

| Flow / producer | Canonical code | Category / status | Location ownership | Context and user resolution | Retry |
| --- | --- | --- | --- | --- | --- |
| Analyze: missing requirement/source | `VALIDATION_ERROR` | validation / 422 | `team_creation`, phase `analyze`, field `input` | Analyze requirement; provide the missing requirement or source | No |
| Analyze: unsupported/invalid upload | `VALIDATION_ERROR` | validation / 400 or 413 | `team_creation`, phase `analyze`, field `file` | Analyze source; upload a supported file within the size limit | No |
| Analyze: AI/config unavailable | `DEPENDENCY_UNAVAILABLE` or `CONFIGURATION_REQUIRED` | dependency 503 / configuration 409 | `team_creation`, phase `analyze` | Analyze requirement; retry later or ask an administrator to complete configuration | Yes / No |
| Propose: analysis missing/stale | `WORKFLOW_CONTRACT_INVALID` | workflow_contract / 409 | `team_creation`, phase `propose` | Propose team; complete or rerun analysis before proposing | No |
| Propose: compose/refusal | `WORKFLOW_CONTRACT_INVALID` | workflow_contract / 422 | `team_creation`, phase `propose`, agent/operation if known | Propose team; correct the reported requirement or operation issue | No |
| Propose: AI dependency unavailable | `DEPENDENCY_UNAVAILABLE` | dependency / 503 | `team_creation`, phase `propose` | Propose team; retry after the dependent service recovers | Yes |
| Agent spec: spec absent | `WORKFLOW_CONTRACT_INVALID` | workflow_contract / 404 | `agent_spec`, phase `spec`, agent id | Configure agent specification; return to proposal and regenerate the missing agent specification | No |
| Agent spec: invalid spec fields | `VALIDATION_ERROR` | validation / 422 | `agent_spec`, phase `spec`, agent id, field/pointer | Configure agent specification; correct every listed field | No |
| Operation: invalid source/fetch/secret input | `VALIDATION_ERROR` | validation / 422 | `agent_operation`, phase `op`, agent id, operation id, field | Configure operation; correct the indicated source, fetch configuration, or secret reference | No |
| Graph/run-mode: invalid graph | `WORKFLOW_CONTRACT_INVALID` | workflow_contract / 422 | `team_graph`, phase `orchestrate`, node/edge/field if known | Configure workflow graph; correct the listed graph constraint | No |
| Graph: no proposal/graph | `WORKFLOW_CONTRACT_INVALID` | workflow_contract / 409 | `team_graph`, phase `orchestrate` | Configure workflow graph; create or regenerate the team proposal first | No |
| Trial: no proposal | `WORKFLOW_CONTRACT_INVALID` | workflow_contract / 409 | `team_creation`, phase `trial` | Run trial; create a valid team proposal first | No |
| Trial: readiness/sample/validation issue | `WORKFLOW_CONTRACT_INVALID` | workflow_contract / 422 | same source location as the underlying spec/op/graph issue | Run trial; correct the listed upstream issue before trying again | No |
| Trial: execution dependency failure | `DEPENDENCY_UNAVAILABLE` | dependency / 503 | `team_creation`, phase `trial` | Run trial; retry after the dependent service recovers | Yes |
| Activate: form fields missing | `VALIDATION_ERROR` | validation / 422 | `team_creation`, phase `activate`, field | Activate workflow; complete the required field | No |
| Activate: no graph/readiness/sample/graph issue | `WORKFLOW_CONTRACT_INVALID` | workflow_contract / 409 or 422 | exact same location as trial for the same issue | Activate workflow; correct the same upstream issue shown by trial | No |
| Activate: Temporal/runtime dependency failure | `DEPENDENCY_UNAVAILABLE` | dependency / 503 | `team_creation`, phase `activate` | Activate workflow; retry after the dependent service recovers | Yes |
| Any team-creation boundary: unclassified exception | `INTERNAL_ERROR` | system / 500 | safe phase/location only | Retry if appropriate and provide the trace ID to support | Yes |

## Migration Mapping

| Legacy codes / shapes | Target canonical code |
| --- | --- |
| `INVALID_SPEC`, `SPEC_INVALID`, field error arrays | `VALIDATION_ERROR` with `errors[]` and exact agent/field pointer |
| `GRAPH_INVALID`, `NO_GRAPH`, `NOT_RUNNABLE`, `NEEDS_SPEC`, `SAMPLE_GEN_FAILED` | `WORKFLOW_CONTRACT_INVALID` with stable sub-context and original issue source |
| `COMPOSE_FAILED`, `TRIAL_FAILED`, `ACTIVATE_FAILED` caused by a dependency | `DEPENDENCY_UNAVAILABLE` |
| `COMPOSE_FAILED`, `TRIAL_FAILED`, `ACTIVATE_FAILED` caused by invalid user/workflow data | `WORKFLOW_CONTRACT_INVALID` |
| Raw `HTTPException` string/dict response | Canonical `AppException` at the API boundary |

## Observed Code Frontier

This section records the implementation boundary before Slice 2 code changes.
It prevents a route marker from claiming that a sibling legacy branch migrated.

| Area | Current producer/consumer | Current gap to close in Slice 2 |
| --- | --- | --- |
| Analyze request | `routes_teams.create_from_requirement` returns raw `HTTPException` dictionaries for name/input/file/parser validation. | Convert expected validation branches to canonical problems with `recruit` phase and field ownership. |
| Analyze background/SSE | `_run_analysis` persists `{code, message_vi}` and emits the same minimal `analysis_failed` SSE payload; `TeamCreation.resolveAnalysis` renders it with a local `friendlyFail` toast. | Persist and emit a canonical-safe problem shape, then render it through the shared presenter as a persistent phase error. |
| Propose | `routes_teams_propose` returns legacy `COMPOSE_FAILED` plus untyped `issues`. | Preserve each issue as a `ValidationIssue` with phase, agent/operation pointer when available. |
| Agent specs and operations | `routes_teams_specs` returns `SPEC_NOT_FOUND`, `INVALID_SPEC`, and ad-hoc fetch/config exceptions. | Adapt validator output once into canonical issue locations; do not make the UI infer paths from raw strings. |
| Graph and directives | `routes_teams_directives` and activate preflight use legacy `GRAPH_INVALID` / `SPEC_INVALID` shapes. | Use one graph/spec issue adapter so graph editors retain exact node, edge, agent, operation, and field information. |
| Trial and activate | `routes_teams_trial` and `routes_teams_activate` independently map readiness failures to legacy codes/statuses. | Make both consume the same issue source and expose the same canonical code, location, context, and resolution. |
| TeamCreation UI | `TeamCreation` still has local analysis failure copy and uses toast-only handling for several synchronous paths. Existing `ErrorMessage` already renders canonical what/where/task/fix/trace content but does not render canonical `errors[]`. | Reuse and extend the shared presenter for persistent summary, inline field errors, and grouped multiple issues. Do not alter `DraftState` or editor wiring. |

## Non-goals and Safety Boundaries

- No deployment is performed by the implementation agent. Human deployment and UI
  acceptance remain mandatory at Gate S2.
- The migration must not change analysis, proposal, graph, trial, activation, or
  `DraftState` business behavior. It changes only expected-error representation
  and presentation, except where a legacy branch currently loses an error's
  ownership or actionable resolution.
- Legacy errors outside the explicitly marked Team Creation branches remain on the
  existing compatibility adapter until their own slice.
- The existing `routes_teams.py` and `TeamCreation.tsx` are above normal size
  thresholds. Slice 2 must extract shared error helpers/components rather than
  enlarge their route-local or page-local error logic.

## Implementation Order

1. Extend the shared registry/factory with team-creation context builders and
   validation issue adapters; do not create per-route presenters.
2. Migrate analyze/propose and their SSE failure states.
3. Migrate spec, operation, and graph validators while preserving exact pointer data.
4. Migrate trial and activate from the same readiness issue source.
5. Replace TeamCreation local raw/fallback handlers with the shared presenter and
   persistent summaries/inline field errors.
6. Add contract, integration, VI/EN, stale/resume, multi-error, and retry tests.

## Open Implementation Decisions Resolved

- Reuse `VALIDATION_ERROR`, `WORKFLOW_CONTRACT_INVALID`,
  `DEPENDENCY_UNAVAILABLE`, `CONFIGURATION_REQUIRED`, and `INTERNAL_ERROR` from
  the shared registry rather than adding one code for every legacy string.
- Preserve legacy branch behavior until each migrated branch is explicitly added to
  its route marker. A marker never claims sibling branches are migrated.
- A validator's `errors[]` is the source of truth for trial/activate readiness
  messaging; UI must not reconstruct error semantics from raw strings.
