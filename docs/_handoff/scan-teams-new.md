# Scan — teams/new ("Tạo team mới") flow — stability/regression audit

> Read-only diagnostic. No code modified. Scope: `services/api/routes_teams*.py`, `_teams_*.py`,
> `teams_*_store.py`, `_intake_column_gate.py`, runtime `spec_generator.py`/`activate_flow.py`,
> UI `TeamCreation.tsx` + `teamCreation/*` + `lib/api.ts` + `types/api.ts` + `builder/*`, spec
> `teams-new-derive-no-expression.html`. Date: 2026-06-17.

The flow is mature and unusually well-disciplined on the FE: a single pure reducer
(`draftReducer.ts`) is the only writer of durable state, every API handler is `try/catch +
toast(formatApiError) + finally`, SSE frames are parsed defensively, and there are **zero**
`as any` / `(api as any)` / raw `fetch()` in the teams FE. Backend is tenant+owner scoped at every
route via `_require_session`. The risk surface is concentrated in (a) a few BE↔FE shape/enum drifts
that degrade silently rather than crash, (b) one unscoped cross-tenant `agents` read, and (c) the
2954-LOC `TeamCreation.tsx` mega-component (56 commits/60d).

## 1. End-to-end endpoint map

All session state persists to `team_sessions` (single JSONB `data` blob; psycopg or in-memory
fallback). Chat persists to `team_chat_messages`. Activate writes `workflows` +
`workflow_versions` + `workflow_schedules` (+ Temporal schedule). Ingress strips `/api`; routes are
registered under `/v1/teams`.

| UI action | Method + path | Store / DB | Response (data) | FE consumer → render |
|---|---|---|---|---|
| Analyze (Phase 1) | POST `/v1/teams/from-requirement` (multipart) | `team_sessions` create/update; MinIO file | `{session_id,name,analysis,intake_structured_enabled}` | `teamFromRequirement`→`mapTeamAnalysis`→`ANALYZE` |
| Draft list | GET `/v1/teams` | `team_sessions` list_by_owner | `{data:[summary],page,page_size,total}` | `teamList`→Paginated |
| Resume / F5 | GET `/v1/teams/{id}` | `team_sessions` get (+chat, +recording hydrate) | full draft blob (see §2) | `teamGet`→`HYDRATE` |
| Edit name/phase/form/domain/mode | PATCH `/v1/teams/{id}` | `team_sessions` update | `{session_id,...updates}` | `teamUpdateMeta` (best-effort `.catch`) |
| Delete draft | DELETE `/v1/teams/{id}` | `team_sessions` delete | `{session_id,deleted}` | `teamDelete` (list page) |
| Propose team (Phase 2) | POST `/v1/teams/{id}/propose` | `team_sessions` (proposal+graph+specs) | `{agents[],new_types_needed[],orchestration:{edges,parallel_groups}}` | `teamPropose`→`PROPOSE` |
| Refine analysis (chat-lite) | POST `/v1/teams/{id}/refine` | `team_sessions` analysis | `{analysis,reply}` | `teamRefine`→`SET_ANALYSIS` |
| AI chat turn | POST `/v1/teams/{id}/chat` (SSE on POST) | `team_chat_messages` append | events `delta/tool_call/draft_updated/ask_user/done/error` | `teamChatStream` handlers |
| Chat undo | POST `/v1/teams/{id}/chat/undo` | `team_chat_messages` snapshot | `{ok,analysis}` (top-level, not `data`) | `teamChatUndo` |
| NL/spec directive (Phase 3) | POST `/v1/teams/{id}/directive` | `team_sessions` pending_* | graph: `{directive_id,interpretation,operations,changes,preview_graph,validation_errors,suggestions}`; spec: `SpecEditResult` | `teamDirective` / `teamSpecEdit` |
| Approve directive | POST `/v1/teams/{id}/directive/approve` | `team_sessions` graph/specs | **3 shapes** (graph/spec/decompose) | `teamDirectiveApprove` / `teamSpecEditApprove` |
| Undo directive | POST `/v1/teams/{id}/directive/undo` | `team_sessions` graph | `{reverted,current_graph}` | `teamDirectiveUndo` |
| Interactive editor ops | POST `/v1/teams/{id}/graph/operations` | `team_sessions` graph | `{applied[],current_graph}` | `teamGraphOperations`→`handleGraphUpdate` |
| Trial (Phase 4) | POST `/v1/teams/{id}/trial` | `team_sessions` trial_status | `{results[],overall_status,mode,real_pass,any_simulated,sample_available,publish_gate_enabled}` | `teamTrial`→`SET_TRIAL` |
| Validate contract | POST `/v1/teams/{id}/validate` | none (read-only) | `{ok,issues,blocking,counts}` | **none — no FE method** (R-2 below) |
| Activate (Phase 5) | POST `/v1/teams/{id}/activate` | `workflows`+`workflow_versions`+`workflow_schedules` | `{workflow_id,status,cron,next_run,schedule_mode,trust}` | `teamActivate`→`SET_ACTIVATION` |
| Agent spec read/edit | GET/PATCH `/v1/teams/{id}/agents/{aid}/spec` | `team_sessions` agent_specs | `{spec,version}` | `getAgentSpec`/`updateAgentSpec` |
| Fetch source / secret | PATCH `.../operations/{op}/fetch-source`, POST `.../fetch-secret` | `team_sessions` + vault | `{spec,version}` / `{secret_ref}` | `setFetchSource`/`setFetchSecret` |
| SSE progress | GET `/v1/teams/{id}/stream` | sse_bus | bus envelope `{event,data,ts}` | `connectSSE` onMessage |
| Funnel telemetry | POST `/v1/teams/{id}/telemetry` | metrics + audit | `{ok}` | `api.teamTelemetry?.(...)` (optional-chained) |
| Structured intake | POST/GET `/v1/teams/{id}/intake[/confirm|/sample-columns|/infer-join]` | `team_sessions` intake_spec | mapper/readiness shapes | IntakePanel (flag-gated) |

## 2. BOUNDARY SHAPE audit (producer → consumer)

Field-by-field, both sides read. Most boundaries match (analysis mapper, propose, trial_status,
form_draft, chat_history, activation, graph-node normalization all align). The mismatches:

| Producer → Consumer | Field | Issue | Sev | Producer file:line | Consumer file:line |
|---|---|---|---|---|---|
| `validate_contract` → (none) | whole endpoint | BE builds the contract checklist `{ok,issues,blocking,counts}` but **no FE method calls `/validate`**. Classic wizard never shows ✅/⚠️/❌ pre-flight — contract failure only surfaces as a raw 422 toast on Activate. Checklist reaches users only on intake-flagged tenants (via `/intake/confirm`). | P2 | routes_teams.py:990 | lib/api.ts (absent; grep `/validate` → only `validateWorkflow`/`validate-dsl-pre-save`) |
| `spec_generator` / `_intake_build_transforms` → FE op renderer | `operation.kind` | BE op vocabulary includes `llm_generate` (spec_generator) and `derive_column`,`pivot` (intake builder). FE `OperationKind` union omits all three; `describeOp` switch has no case → `default: return kind`, so an op with no inline `description` renders the **raw token** ("llm_generate"/"derive_column"/"pivot") in the agent "Thao tác" list. `_build_transform_op` emits ops with **no** `description` key, so the fallback is hit. | P2 | spec_generator.py:70-110; _intake_build_transforms.py:130,148 | types/agent-spec.ts:6-14; AgentIOFlow.tsx:52-86 (default:84) |
| `_hydrate_recording_bindings` → `agents` table | `agent_id` | `SELECT … FROM agents WHERE agent_id IN (…)` has **no tenant_id predicate**. Teams-generated ids (`agent_01`, `transform_0_reconcile`) are not tenant-prefixed → a cross-tenant id collision hydrates another tenant's `config_json.recording_id` into this tenant's proposal. Blast radius bounded (replay re-binds tenant-scoped via `browser_recording_bindings`), so mostly a wrong "đã dạy" badge — but still an unscoped read in a 2-tenant app. | P2 | routes_teams.py:408 | (same; consumer is the read itself) |
| `approve_directive` → `teamDirectiveApprove` | response shape | One endpoint returns **3 different shapes**: graph `{applied,current_graph}` (l.260), spec `{applied,agent_id,agent_spec,diff}` (l.310), decompose `{applied,decomposed,into,current_graph,diff}`. Discriminated only server-side by which pending map holds the id. FE has 2 typed wrappers; `teamDirectiveApprove` reads only `current_graph` → returns `graph:undefined` if a spec/decompose approval is mis-routed through it. Works only because callers pick the right wrapper. | P2 | routes_teams_directives.py:260/310; _teams_decompose.py | lib/api.ts:1042 (`teamDirectiveApprove`) vs :1050 (`teamSpecEditApprove`) |
| graph `post_directive` → `teamDirective` type | `clarification_needed` | FE return type declares `clarification_needed: string\|null`, but the BE graph-directive response never includes it (returns `suggestions`, not `clarification_needed`). Always `undefined`; the type lies. (Spec-scope path correctly uses a different field `clarification_question`.) | P3 | routes_teams_directives.py:119 (return) | lib/api.ts:962 |
| `run_real_trial` → `draftReducer` | per-agent `mode`, summary `mode` | FE `isSimulated` keys on the exact string `r.mode==='simulated'`; `lastModeFromTrialStatus` treats summary `mode!=='sample'` as 'real'. The runner maps API mode→'A'/'B' (`_trial_mode_to_runner`) but persists `data.get("mode")`; the exact per-agent/per-summary string contract lives in `trial_runner` (out of read scope) — an unverified string coupling. | P3 | routes_teams.py:`_trial_mode_to_runner` / `_summarize_trial` | draftReducer.ts (`isSimulated`, `greensFromTrialStatus`, `lastModeFromTrialStatus`) |
| `job_analyzer` branch-rule → `mapTeamAnalysis` | `business_rules[].branches` | Decision-type rules are `{id,condition,branches}` (job_analyzer.py:114) but the mapper only reads `{condition,action}` → a branch rule renders `"<condition> → "` (empty action). Comparison-type rules `{id,condition,action,priority}` map correctly (no drift there). | P3 | job_analyzer.py:114 | lib/api.ts:509-511 (`mapTeamAnalysis`) |
| FE filter soft-warn `referencedColumns` | structured `conditions[].column` | `referencedColumns` extracts singular `column` + list keys but **not** the multi-condition `conditions[]` array → the R-3 `missingColumns` typo soft-warn never fires for a structured filter's columns. BE column-fidelity gate (`_intake_column_gate`) still catches phantom columns at activate, so it's FE-only degradation. | P3 | _intake_filter_rules.py:`_compose_conditions` | opChainHelpers.ts:`referencedColumns` |

No-expression builders (item 3, `teams-new-derive-no-expression.html`): the FE seeds
(`opChainHelpers.ADD_OP_KINDS`) and structured `DerivePicker`/`FilterPicker` param shapes are
**well-aligned** with the tolerant BE normalizers — `_normalize_derivations` accepts structured
`{as,kind,left,right,sep}`, `{derivations:[{as,expr}]}`, and `{field,expr}`; `filter_rules_or_issue`
accepts `{column,predicate}`, `{mode,match,conditions[]}`, `rules`, and full-expr; `reconcile`
aliases `left/right/on`↔`left_ref/right_ref/key`; `_col_ref` quotes spaced/Vietnamese headers via
`col['…']` on both derive and filter. Map-or-refuse is honored (no silent no-op ops). The only
drift is the FE soft-warn gap above (P3).

## 3. Error handling

- **Solid:** every API handler — `handleAnalyze`/`handlePropose`/`runTrial`/`handleActivate`/
  `reloadTeam`/`onDomainOverride` — wraps `try/catch → toast(formatApiError) → finally setLoading(false)`.
  SSE `onMessage` (TeamCreation.tsx:~800) parses with `try/catch → return` (tolerates torn frames).
  `teamChatStream` (lib/api.ts) handles non-stream 4xx/429 via `onopen` and never auto-retries a turn.
- **`handleGraphOps` has no try/catch** (TeamCreation.tsx:1149) — it re-throws the 422 GRAPH_INVALID
  to the diagram child by design ("revert + surface inline"). If `NeonOrchestrationDiagram`'s handler
  doesn't `await/catch`, this is an unhandled rejection. **Verify the child catches.** [P3]
- **Silent best-effort swallows:** phase/name/form-draft persistence `.catch(()=>{})` (TeamCreation.tsx
  ~744/~754/~770), telemetry, `draft_updated` SSE re-sync. Phase-persist *does* handle 404→`SESSION_GONE`;
  the rest fail invisibly — a persistent save outage gives no user signal. [P3]
- **Activate structured errors flattened:** 409 publish-gate (`{error,message,trial_status}`) and 422
  `GRAPH_INVALID` (`{error,message,contract}`) carry a rich checklist, but `handleActivate` passes them
  through `formatApiError` → a single toast string; the `contract`/`blocking` detail is dropped. [P3]
- **BE broad `except Exception`** in best-effort hydration (`_hydrate_recording_bindings`,
  `chat_history` in `get_draft`, `_detect_required_sessions`, orchestration design, spec-gen in
  `/propose`) — all `logger.warning`, non-fatal ("never break resume"). Acceptable but broad. [P3]
- No raw `fetch()`, no `as any`, no `(api as any)` anywhere in the teams FE. ✓

## 4. TeamCreation.tsx fragility (item 5)

- **2954 LOC** — ~10× the FE 300-LOC component guardrail (`.kiro/steering/frontend.md`); **56 commits
  in 60 days** (the churn epicenter). **98 hook calls** (`useState`/`useRef`/`useEffect`/`useCallback`/`useMemo`),
  ~34 of them `useState` for transient UI alongside the reducer.
- **Good:** durable state is the pure `draftReducer` (single writer, unit-testable) — the structural
  fix for the prior F-30/F-31 scatter. Helpers (`isTaught`/`needsTeaching`/`evaluatePublishGate`) are
  centralized.
- **Regression-prone spots** (dense scar-tissue comments F-05/F-22/F-28/F-30/F-31/R-13/W2.5 mark each):
  1. **Two different SSE frame shapes** parsed in one component — bus envelope `{event,data,ts}` for
     `/stream` vs bare payload for the chat POST stream (TeamCreation.tsx:~795 unwrap logic). Easy to
     confuse when editing.
  2. **3 graph-node shapes** normalized in `handleGraphUpdate`/`teamGet` (propose node vs directive DSL
     vs editor node, with `position`/`stepType`/`needs_spec` round-trip). A dropped field re-snaps drags.
  3. **`selectedAgent` is a local snapshot** that must be manually re-pointed after `RELOAD`/`GRAPH_UPDATE`
     (TeamCreation.tsx reloadTeam + handleGraphUpdate) — the documented "blind fix" bug class; any new
     mutation path must remember to re-sync it.
  4. **Propose idempotency** (`proposeStale` + `recruitBaselineRef` + two confirm dialogs) and **publish-gate
     hydration** (`trialModeGreen` high-water from `trial_status`) are subtle invariants spread across the
     reducer + component + backend; the false-green hole is closed only as long as all three stay in lock-step.
- **Recommendation:** extract per-phase panels (Recruit/Propose/Orchestrate/Trial/Activate) into child
  components and move chat/telemetry/SSE wiring into hooks; the reducer already makes this safe.

## 5. Tenant-scoping (item 6)

- **Good:** all routes call `_require_session(session_id, tenant_id, store, actor=p.username)` →
  404 if absent, 403 on tenant mismatch, 403 on owner mismatch (legacy owner-less sessions stay
  tenant-scoped). `list_by_owner`, `team_chat_messages` reads/writes, snapshot/undo are all tenant-scoped.
  `tenant_of(p)` is fail-closed (no username fallback).
- **Gap [P2]:** `_hydrate_recording_bindings` reads the shared `agents` table by `agent_id` with **no
  tenant predicate** (routes_teams.py:408) — see §2.
- **Minor [P3]:** `activate_workflow` re-fetches the session via `get_teams_session_store().get(session_id)`
  with no tenant arg (activate_flow.py ~`name/domain` block) — reached only after route-level
  `_require_session`, so defense-in-depth only.

## 6. Top-5 prioritized risks

1. **[P2] Unscoped cross-tenant `agents` read** (routes_teams.py:408) — add a `tenant_id` predicate (or
   prove `agent_id` is globally unique + tenant-owned). Multi-tenant app (FPTShop/Long Châu).
2. **[P2] `/validate` contract checklist is dead from the FE** (routes_teams.py:990) — classic-wizard
   users get no pre-flight readiness; wire a `teamValidate` + render `blocking[]`, or render the `contract`
   block already returned on the activate 422.
3. **[P2] Op-kind enum drift** — add `llm_generate`/`derive_column`/`pivot` to `OperationKind`
   (agent-spec.ts:6) and `describeOp` cases (AgentIOFlow.tsx:52) so LLM/derive/pivot ops don't render as
   raw tokens.
4. **[P2] Polymorphic `/directive/approve`** (routes_teams_directives.py:260/310 + decompose) vs 2 FE
   wrappers — discriminate on a `kind` field in the response (or split endpoints) so a mis-routed approval
   can't silently yield `graph:undefined`.
5. **[P3→structural] `TeamCreation.tsx` 2954 LOC / 56 commits/60d** — decompose into phase panels + hooks;
   it is the regression epicenter and 10× over the FE size guardrail.

---
**P0/P1 count: 0 P0, 0 P1** (highest severity = 4× P2: unscoped `agents` read, unconsumed `/validate`, op-kind enum drift, polymorphic `/directive/approve`).
