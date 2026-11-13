# kb-doc-faq-lifecycle — Stage 3 / agent F done (T-6: daily job · BR-06 warnings · notifications)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` R-14, R-15, R-16, D-7, D-8, OQ-5 · 2026-10-27 ·
> No commit, spec not edited. **Exit gate: PASS for F's scope** (52/52 own tests; worker /
> notification regression set: no net-new red — proof below; ruff clean; guardrails ALL CLEAN;
> secret scan CLEAN).

## Files
| File | Change |
|---|---|
| `services/runtime/kb_lifecycle_daily_workflow.py` (NEW, 88) | `KbLifecycleDailyWorkflow` (sandbox-pure, activities by name), `STEP_RETRY` (same shape as `kb_ingest_workflow`), schedule id `kb-lifecycle-daily` |
| `services/runtime/activities/kb_lifecycle.py` (NEW, ~330) | 7 `@activity.defn` (plan + 6 steps), `run_step` (kb_job_run bookkeeping), step bodies, `build_lifecycle_schedule`, `configured_schedule`, `arm_kb_lifecycle_job` |
| `services/runtime/worker.py` (500 = budget) | registers `KB_LIFECYCLE_WORKFLOWS` / `KB_LIFECYCLE_ACTIVITIES`, arms the schedule at boot (try/except like the other daily jobs). 4 old comments shortened to stay at 500 LOC. |
| `services/runtime/knowledge/kb_warnings.py` (NEW, ~320) | BR-06 scan, warning lists, `on_serving_state`, `lifecycle_setting` (D-7 reader), `business_today`, `business_days_between`, `tenants` |
| `services/runtime/knowledge/kb_notify.py` (NEW, ~345) | BR-15 events: outbox `emit`, `resolve_recipients`, Vietnamese templates, `deliver_pending`, `flush`, metric `agentos_kb_notify_total{event,outcome}` |
| `services/api/routes_kb_warnings.py` (stub filled, 80) | `GET /kb/warnings/counts`, `GET /kb/warnings` |
| tests (NEW) | `test_kb_lifecycle_job.py` (11), `test_kb_warnings.py` (18), `test_kb_notify.py` (23) |

## Schedule (D-8, R-14)
- Id **`kb-lifecycle-daily`**, action = start `KbLifecycleDailyWorkflow` (arg `{}`), workflow id `kb-lifecycle-daily:run`, task queue `agentos-default`, `overlap=SKIP`.
- Spec = `ScheduleSpec(cron_expressions=[cron], time_zone_name=zone)`. **`time_zone_name` verified on the installed SDK** (`dataclasses.fields(ScheduleSpec)`; venv has **temporalio 1.30.0**, not 1.34 — field name is the same). Unknown zone ⇒ `ZoneInfo` raises at build time (never a silent UTC cron).
- cron / zone are DATA: `kb_lifecycle_setting` `daily_job_cron` (`"5 0 * * *"`), `daily_job_timezone` (`"Asia/Ho_Chi_Minh"`), shared row, re-read at every worker boot. **Arming is create-or-update** (`ScheduleAlreadyRunningError` ⇒ `handle.update`) — pattern of `triggers.daily_jobs` / `intent.coverage_job`. An admin edit of the cron takes effect at the next worker restart (no live re-arm — note for H's config screen).
- Payload overrides for a manual run: `{"day": "YYYY-MM-DD", "tenants": [...]}`.

## Activities (in order, per tenant; each writes ONE `kb_job_run` row `job='kb_lifecycle.<step>'`, detail.day)
| Activity name | Body | Notes |
|---|---|---|
| `kb_lifecycle_plan` | `kb_warnings.business_today` (zone setting) + `kb_warnings.tenants` | Monday ⇒ `weekly` |
| `kb_lifecycle_apply_dates` | `doc_lifecycle.apply_dates(conn, tenant, today)` | T-4 contract |
| `kb_lifecycle_cutovers` | `doc_lifecycle.run_due_cutovers` | logs + records `drift` if its `overdue[].new_id` ≠ Portal list |
| `kb_lifecycle_scan` | `kb_warnings.scan_empty_faq` | BR-06 (a) drift repair via `serving_gate.recompute`, (b) set/clear |
| `kb_lifecycle_reminders` | lists ⇒ `kb_notify.emit` with dedupe keys | cutover overdue + OCR over SLA: once per day; expiring: once per expiry date; BR-06 digest: one per department per day |
| `kb_lifecycle_quality` | `faq_quality_metrics.check_thresholds(period='document')` daily + `'week'` on Mondays | only `kind=='breach'` items are sent; `not_configured`/`not_supported` logged + `config_gaps` in detail |
| `kb_lifecycle_notify` | `kb_notify.deliver_pending` | step outcome `partial` when any message failed; never raises for a message |
`run_step`: `running` row committed first on its own connection, body in its own transaction, row closed `ok`/`partial`/`failed` (+`error`,`message`); a failing body is re-raised (Temporal retries per `STEP_RETRY`; `ValueError`/`KeyError`/`LookupError`/`NotImplementedError`/`PermissionError` non-retryable). The workflow records a failed step and **continues with the next step** (steps independent + idempotent).

## Warnings (R-15 / BR-06) — `kb_warnings.WARNING_KINDS`
| kind | rule | `since` |
|---|---|---|
| `empty_faq_serving` | (a) `serving` ∧ `empty_faq_since` set (written by `serving_gate.recompute`) | `empty_faq_since` |
| `empty_faq_not_serving` | (b) not serving ∧ lifecycle ∈ {pending_effective, effective} ∧ `status='ready'` ∧ 0 active FAQ (incl. `ai_no_faq`) — **listed after the job's scan** | `empty_faq_since` (written by the scan) |
| `cutover_overdue` | `replace_confirmed IS TRUE` ∧ new `effective` ∧ not serving ∧ old ∈ active states ∧ old serving (= `replacement.run_due` overdue rule) + `pending_faq[]` | `effective_from` |
| `expiring_soon` | `effective` ∧ `effective_to` ∈ (today, today+`expiry_notice_days`] | `effective_to` |
| `ocr_over_sla` | lifecycle `ocr_review` ∧ Mon–Fri days since `updated_at` > `ocr_sla_business_days` | `updated_at` |
Settings resolved department → tenant → shared; a missing key without default ⇒ `KeyError` (fail-loud). Processing/failed docs and `lifecycle_status IS NULL` rows are never listed.

## Portal API contract (mounted via `routes_kb_faq_lifecycle.router`; no `/api` prefix)
- `GET /kb/warnings/counts` — `kb.read` ⇒ `{day: "YYYY-MM-DD", counts: {<kind>: n ×5}, total}`
- `GET /kb/warnings?kind=<k[,k]>&department=<slug>` — `kb.read` ⇒ `{day, items: [{kind, document_id, display_code, title, uploader_username, category_id, department_slug, since (ISO), ai_no_faq?, supersedes_id?, supersedes_display_code?, pending_faq?: [{faq_id, display_seq, question}]}], counts}`; 422 `VALIDATION_ERROR` (+`allowed`) on unknown kind.
- Scope: `department_access.visible_departments` (platform admin = all, else active memberships); rows of categories **without owner department** only for callers authorised `kb.admin` and only without a `department` filter. `tenant_id` stripped by `KbJSONResponse`.
- **T-8 (H): add both paths to `contracts/` (agentos-core.yaml) — `test_kb_openapi_route_coverage` is red until then (with the other S3 routes).** T-9 (I): Portal badge/list reads these.

## Notifications (R-16 / BR-15) — `kb_notify`
Outbox = `kb_job_run` row `job='kb_notify.<event>'`, `outcome='running'` (pending) → `ok`/`partial`/`failed`, `detail = {event, document_id, dedupe_key, payload, delivery}`. Recipients resolved at delivery time; address = `activities.notify_send._keycloak_email`; sender = `notifications.service.send_text`. Channel `disabled` ⇒ `ok` (Portal only); channel failed / no address / directory down / sender crash ⇒ recorded per row, `ERROR` log, metric — never raised. At-most-once (no re-send of a failed row).

| event (`kb_notify.EVENT_*`) | recipients | payload keys | **call site to wire (S4 / orchestrator)** |
|---|---|---|---|
| `faq_waiting_author` | uploader | `count` | after FAQ generation commits (`kb_derive` / `faq_publish`) with N Mở FAQ |
| `faq_waiting_lead` | `kb.lead` of dept | `count` | `faq_approval.approve` level-1 → Chờ duyệt; `_kb_faq_db.create_manual` by kb.author |
| `faq_changed_by_lead` | `payload.author` | `author`, `faq_id`/`faq_label`, `action` (`edit`/`cancel`), `reason?` | `_kb_faq_db.update_manual` + `faq_delete.cancel_faq` when actor is final stage and the FAQ was approved/added by a level-1 user |
| `empty_faq_serving` | leads | — | **`kb_warnings.on_serving_state(conn, tenant, state)` right after every `serving_gate.recompute`** (faq_approval.recompute_serving, cancel/remove, manual add, doc_lifecycle.transition, replacement) |
| `empty_faq_digest` | leads of `payload.department_slug` | `documents[]`, `count` | daily job (done) |
| `ai_no_faq` | uploader + leads | — | `kb_derive` when `ai_no_faq` is set |
| `processing_error` | uploader + leads | `reason?` | ingest failure path (`kb_ingest` / `kb_ingest_mark_interrupted`) |
| `cutover_overdue` / `expiring_soon` / `ocr_over_sla` | leads / leads / uploader | `date`, `pending_faq` / `date` / `sla` | daily job (done) |
| `quality_breach` | setting `ai_quality_recipients` (JSON list of usernames; NOT seeded — unset ⇒ row `failed`, reason `ai_quality_recipients_not_configured`, ERROR log) | `period`, `breaches[]` | daily job (done) |
Event paths: `kb_notify.emit(conn, tenant, event, document_id=…, dedupe_key=…, **payload)` inside the transaction, then (optional "báo ngay") `kb_notify.flush(tenant)` AFTER commit; the daily job delivers anything left (backstop).

## Tests (`:5434`, mutex, `-n 0`)
- Own: `test_kb_lifecycle_job.py` 11 · `test_kb_warnings.py` 18 · `test_kb_notify.py` 23 → **52 passed, 0 skipped** (the time-skipping Temporal server was available; `test_real_contracts_when_ready` ran against D's / G's real `apply_dates` / `run_due_cutovers` / `check_thresholds`).
  Covers: names = registrations; worker registers + arms; arm create-then-update + cron/zone from settings; bad zone fails; plan day in zone + Monday weekly; real-sandbox workflow runs every step and continues past a failed one; **job twice ⇒ second run changes nothing and sends nothing** (R-14) + 12 logged runs; broken channel ⇒ job `partial`, not failed; failed step recorded then raised; BR-06 (a) immediate + dedupe, drift repair; BR-06 (b) enter/keep since/leave/processing+failed excluded/legacy excluded; expiring with department override; OCR SLA business days; cutover overdue + pending FAQ; API scope (lead / admin / outsider / filter / 422); 11 events × recipients; delivery ok/failed/partial/directory/disabled/crash/not-configured; outbox rollback + dedupe; templates.
- Regression (26 files importing `worker.py` / notifications + coverage/daily-job/sandbox/openapi/sot guards): 288+ passed. Reds: `test_worker_workflows_sandbox::test_the_list_covers_every_workflow_group…` and `test_sot_guard::test_no_raw_os_environ…` — **red on a clean detached worktree at the branch base (c8b66475) too** (pre-existing); `test_kb_openapi_route_coverage` ×2 — all 13 new S3 routes not yet in contracts (H/T-8).
- `ruff check` on all 9 files: clean. `lint-guardrails.sh --staged` + `secret-scan.sh --staged` with a PRIVATE `GIT_INDEX_FILE` copy: ALL CLEAN / CLEAN (shared index untouched).

## For the orchestrator / other slices
1. **P2 boundary (serving_gate, C's file):** `serving_gate.recompute` clears `empty_faq_since` on every NON-serving row (`_WRITE_SQL`: `NOT serving ⇒ NULL`). For BR-06 (b) rows that erases the date the scan wrote, so any FAQ event on such a document resets "thiếu FAQ từ ngày" to the next scan. Fix (one writer rule): in `_WRITE_SQL`, when not serving keep `empty_faq_since` iff lifecycle ∈ {pending_effective, effective} ∧ `status='ready'` ∧ active = 0 (else NULL). Ledger it if not fixed in S4.
2. `test_worker_workflows_sandbox._registered_workflows` should add `KB_LIFECYCLE_WORKFLOWS` (my workflow already passes the REAL sandbox in `test_kb_lifecycle_job`); that test is pre-existing red (missing `VENDOR_OAUTH_WORKFLOWS`).
3. Wire the call sites in the table above (S4); `faq_waiting_*` counts are also already visible on the Portal through the approval badges (`department_access.pending_counts`).
4. Seed `ai_quality_recipients` per tenant (T-11) or quality breaches stay Portal-only (`/kb/quality/breaches`) with a failed row each day.

## Autonomous decisions
- Outbox in `kb_job_run` (no new table, migrations not in my list): a rolled-back event sends nothing; pending = `running`.
- "Waiting since" for OCR = `kb_document.updated_at` (no dedicated column); business days = Mon–Fri, no holiday calendar.
- Reminder cadence: cutover overdue + OCR SLA daily; expiring once per expiry date; BR-06 digest one per department per day; BR-06 (a) once per empty episode.
- Disabled channel counts as delivered to the Portal (`ok`), a failed channel as `failed` — no automatic re-send (at-most-once, like `mcp_credentials_jobs`).
- Warnings API: unowned-category rows only for `kb.admin` holders (a plain `kb.read` employee never sees document titles outside their department).
