# digital-worker-factory — Stage S1c slice `route` (trigger tenancy · cross-worker handoff · credential_headers) — 2026-10-25

> Worktree `tmp/wt-factory-s1`, branch `feat/digital-worker-factory-s1`. Nothing committed. No kind.
> Harness: **Governance/Security** (R-14 tenancy fail-loud at load + lint) · **Orchestration** (handoff resolves the
> caller tenant's instance; one payload for both engines) · **Tool** (one `credential_headers` shape at the pack boundary).

## Pilot cases closed (failing → green)
| Gap (pilot handoff) | Fix (generic tier) |
|---|---|
| **W1 G-6 (P1 security)** ho_shared W1 ticket trigger polled FADS+TADS+VADS+LADS+ADS247 from BOTH instances | `deployment.tenant_params.<tenant>.<name>` + `${tenant.<name>}`, bound per instance at install (`pack_v2.instance_view`, triggers + definition). Loader (`_validate_document` → `pack_v2.check_tenant_scoping`) and so lint refuse: an ho_shared ticket query without `${tenant.*}`, two tenants binding to the same query, a reference without a value for some tenant, `${tenant.*}` / `tenant_params` outside ho_shared, malformed params. |
| **W1 G-4 / W3 I-2** cross-worker `allowed_targets` = lint findings; canonical id finds no row at run | Lint (`check_handoffs(..., ctx)`): a target may be a workflow of any known worker pack (`LintContext.workflows`, worker packs on disk + linted packs) installed in every tenant of the caller. Runtime: `activities.handoff.tenant_instance` maps an allowed canonical id to `<id>.<caller tenant>` when that row's `definition._pack_ref.workflow_id` is that id — before the unchanged loop/depth, permission and readiness checks. |
| (found) in-process executor dropped `allowed_targets` + target binding → dev engine skipped the allowlist | `triggers.workflows.handoff_payload` = the ONE payload builder; `executor_handoff` uses it (Temporal body unchanged in behaviour). |
| **W1 G-5 / W3 P-2 / W6W7 OQ-4** `credential_headers` schema = array, writer = object | `writers._stored_headers`: the schema's array of names → stored `{name: "secret"}`; anything else (object, empty, duplicates) refused; the hub rule (`check_credential_headers`) still runs in the transaction. |

## Files changed
- `services/runtime/workforce_seed/pack_v2.py` (394) — `TENANT_REF`, `tenant_params`, `bind_tenant_params`, `check_tenant_scoping`; `instance_view` binds.
- `services/runtime/workforce_seed/loader.py` — 1 line: `check_tenant_scoping` in `_validate_document`.
- `services/runtime/workforce_seed/writers.py` — `_stored_headers` (server writer).
- `services/runtime/activities/handoff.py` — `tenant_instance`, used in `start_handoff`.
- `services/runtime/triggers/workflows.py` — `handoff_payload` (extracted from `run_handoff_step`).
- `services/runtime/executor_handoff.py` — uses `handoff_payload` (**outside my list; minimal, parity bug**).
- `scripts/_pack_lint_workflow.py` (`check_handoffs` + ctx), `scripts/_pack_lint_context.py` (`worker_workflows`, `LintContext.workflows`), `scripts/pack_lint.py` (1 line: pass ctx).
- `contracts/schemas/worker-pack.schema.json` — ONLY `WorkerPackDeploymentHoShared.properties.tenant_params` (re-read from disk before edit; S1c-data edits kept) + `make contracts-gen` (py/ts/rs regenerated, ok).
- Data: `packs/ams-w1-ticket-coordination.json` — `deployment.tenant_params` {fptshop: `ams_projects=FADS`, long_chau: `TADS, VADS, LADS, ADS247`}; W1-01 ticket query and W1-03 step JQL → `project in (${tenant.ams_projects})` (**required: the new loader rule refuses the old pack**). `services/tests/fixtures/pack_lint/worker-good.json` — same scoping (ho_shared ticket fixture).
- Tests adjusted to the one shape: `services/tests/test_dwf_lib2_loader_servers.py` (array valid, object refused), `services/tests/_dwf_wire_support.py` (`[HEADER]`).
- New: `services/tests/test_s1c_route_{tenancy,handoff,seed}.py` + `test_s1c_route_support.py` (helpers, no tests).

## Contracts
- `deployment` (ho_shared): `tenant_params: {<tenant ∈ tenants>: {<name ^[a-z][a-z0-9_]{0,63}$>: non-empty string}}`. Reference `${tenant.<name>}` anywhere in a workflow's `triggers` / `definition`; bound at install, never reaches the run DSL. Stored definition + `trigger_cursor.query` carry the bound value.
- Handoff: `allowed_targets` may list canonical ids of other packs; resolved id = `<id>.<parent run tenant>` iff that row exists in the tenant with `_pack_ref.workflow_id == id`; else unchanged. Payload `{parent_run_id, step_id, target_workflow, inputs, item_key, target_binding?, allowed_targets?}` identical on both engines.
- `mcp_servers[].credential_headers` (pack) = `["X-Name", …]` → row `{"X-Name": "secret"}`.

## Tests (PG :5434, mutex, `-n 0`)
- `test_s1c_route_*.py` → **`25 passed`**. Includes the P1 gate: real seed + owner bind + publish (+ post-publish arming) + `poll_once` per instance, Jira double honouring the JQL ⇒ fptshop spawns only FADS, long_chau only TADS/VADS/LADS/ADS247, every run row in its own tenant, cursor query = bound instance query; W1-01's installed hand-off step on the in-process `Executor` → `wf_ams_inc_01_1` (W3), `wf_ams_sr_09_1` (W6), `wf_ams_sr_06_1` (W7) each mint exactly one child run on `<id>.fptshop` (long_chau instance also runnable, gets none); a non-listed target refused; resolved instance still refused when not published / subject not on the roster.
- Neighbours + key regression (`test_dwf_pack_lint`, ticket_poll, handoff ×3, route) → `118 passed`. Wider set (24 files: wire/trigger/seed/lint/schema/s1 pilots) → `6 failed, 380 passed` before the lint-fixture fix; after it the remaining 4 are **not from this slice**:
  - `test_dwf_pack_from_template::test_drafts_are_not_discovered_by_the_loader` — Stage 1 promotion (I-1, known).
  - `test_s1_w1_pack::test_the_only_lint_findings_are_the_declared_platform_gaps` — pins `{handoff, rai}`; `handoff` is now gone (G-4 closed, flips by design) and `data_flow` is new (S1c-data). Owner: update pin to `{rai}` + S1c-data's set.
  - `test_s1_w3_pack::test_lint_reports_no_finding` — 9 `data_flow` findings (S1c-data).
  - `test_s1_w1_pack::test_golden_passes_offline[wf_ams_w1_02]` — `nan` not JSON compliant in lookup cases; W1-02 has no `${tenant.*}`/trigger/handoff, so `instance_view` binding is a no-op for it — attributed to concurrent data-flow edits (not proven on a baseline: shared tree).
- ruff clean; `secret-scan.sh` on changed/new files → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (each file → `git show HEAD:<f>`, run route tests, restore → 25 passed)
| Reverted | Result |
|---|---|
| `loader.py` (no scoping check) | 8 failed |
| `pack_v2.py` (no params/binding) | 18 failed, 6 errors |
| `activities/handoff.py` (no `tenant_instance`) | 5 failed |
| `executor_handoff.py` (old payload) | 1 failed (allowlist on dev engine) |
| `writers.py` (object-only) | 1 failed |
| `_pack_lint_workflow.py` (own-pack only) | 4 failed |
⚠️ The swap was ~17 s per file in the shared tree; diffs re-checked afterwards (S1c-data's `loader.py` lines present). Orchestrator: re-diff `loader.py`, `writers.py`, `handoff.py`, `executor_handoff.py`, `_pack_lint_workflow.py` against the other slices' handoffs.

## Open questions / new debt (orchestrator to ledger)
- **P1 (author/generator)** W1-01 hands only `{issue_key}` but targets require more: W3 `wf_ams_inc_01_1` declares only `order_code` (no `issue_key` ⇒ "undeclared input"), W6/W7 require `username/role/scope`, `attachment_id/period/requester_email` ⇒ every real W1→target hand-off is refused `HandoffInputInvalid` (fail-loud, correct). Needs per-target input mapping (W1 extraction fields → target inputs) or targets that take `issue_key` and fetch the rest.
- **P2** Tenant-param scope: W6W7 G-3 (per-workflow tenant subset) is not covered — `tenant_params` scopes values, not which workflows install where.
- **P3** `set_published` alone does not arm triggers; callers must run `refresh_published_examples` (post-commit hooks). Correct by design, easy to miss in tests (my first PG run did).
- Pilot test pins: `test_s1_w1_pack`/`test_s1_w1_seed` still set `credential_headers` via SQL — can now declare `["X-Jira-Token"]` in the packs (author choice, real header names = OQ-W67-4).

## Versions
No new dependency; Context7 not used (no new library API) — `unverified`.
