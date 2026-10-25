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

---

## Amendment — 2026-10-25: rows from a run input column, a configurable ceiling, collect mode

**Decider:** B (Builder), spec `docs/specs/cowork-sheet-row-enrich.html` OQ-2 (one row's failure does not stop the run) and OQ-6 (≥ 200 rows per run, default ceiling 500). Handoff contract H6.

### Decision

- **Rows from a run input.** A map's `data.over` may name a column of the run's input workbook instead of a param set: `{"input": "<run input name>", "column": "<header>", "key": "sheet_row"}`. Param-set maps (`over.param_set_id`) are unchanged.
  - At run start the expansion reads the run input's object key (tenant-scoped, MinIO) and calls `sheet_profile.link_rows` (the hyperlink target before the cell text). Each link becomes one row: `row_key = r<excel row>`, `values = {<the body recording's one iterate parameter>: url}`.
  - An empty column fails the run with `map_rows_empty`. A link that is not http(s), or a value the one parameter validator refuses, is one failed row in collect mode (no machine job), and fails the expansion in fail mode.
  - An input-fed map defaults to `login_policy = shared`: one person, one sign-in, the person's own browser profile.
- **Ceiling.** `AGENTOS_MAP_MAX_ROWS` (`config_tunables.get_map_max_rows`, default 500, at least 1) bounds every map: the param-set `PUT` (`max_length`, OpenAPI `maxItems: 500` as a static mirror of the default) and the run-start expansion. Over it, the run fails with `map_rows_over_limit` and a message that names the limit. This replaces the hard limit of 50.
- **`on_item_error = "collect"`.** It joins `"fail"` (the default, unchanged).
  - A failed child of a row does not fail the run. That covers a device job (failed, denied, expired) and a skill. A missing login still parks the run (`awaiting_login`), and a cancel still cancels it.
  - The skill child of a failed device child does not run.
  - For that row the collect emits, in each body output list, a one-row table `{__row_key, __url, __read_status: "failed", __read_reason: <reason code>}`. The part reads `ok: false, reason`. The merge after the map counts the row as a present part, so `expected_parts = N` still holds and the merge concatenates it.
- **Run status.** Collect-mode maps decide the terminal status:
  - `partially_failed` when at least one part failed and at least one succeeded;
  - `failed` when every part failed;
  - unchanged when none failed. A `degraded` run keeps its status and gains the count.
- Every skill child receives `_map_row = {row_key, values}`. The `_` prefix keeps it off the device payload and out of the replay parameters.

### Consequences

- A run of hundreds of page reads finishes with a per-row result instead of stopping at the first bad link. The `map_item` frame is unchanged.
- The per-item semantics live in `services/runtime/map_items.py`, split from `map_step.py` for its size budget. The frontier hands collect-mode children to `map_step.run_map_item`. Any other step is dispatched exactly as before, so replay is unaffected.

## Amendment 2 — 2026-10-25: one read per link, breaker, re-run a subset

Decision B via spec `cowork-sheet-row-enrich` (R-6, R-9; review pass 1).

- **One read per link.** For input-fed maps with `login_policy = shared`, rows whose links are equal after normalisation (fragment dropped, trailing `/`, scheme/host lower-cased) share the first row's device job. Each row still gets its own result frame and `__row_key`, and every count is per row, not per job.
- **Breaker.** In `collect` mode, after `AGENTOS_MAP_BREAKER_CONSECUTIVE` consecutive failed rows (default 3, `0` turns it off), the rest of the rows are not dispatched. A row counts as failed when its device job failed or its page read ended `failed`. The remaining rows end with reason `paused_after_failures`. With the breaker on, each armed device child waits for the row before it, so rows run strictly one after another.
- **Re-run a subset.** The run input `_map_only_rows = {<map id>: [row_key, …]}` limits an input-fed map to those rows. Rows not listed are neither dispatched nor rewritten. An unknown key, an empty list or a malformed value fails loud. The retry of a page-read run uses it: its input is the previous run's result copy and its rows are that run's failed rows.
- **Correct counts (TD-1907).** A row whose device job succeeded but whose read failed is a failed part, so the run status, `runs.error` and the summary agree.

### Consequences

- 200 rows at the profile's pace of 2–4 s and the breaker's sequential order take roughly 10–15 minutes. The run is a background job and its progress shows as `map_item`.
