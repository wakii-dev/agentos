# portal-notifications — stage 1 BE done (T-1 + T-4 backend)

> Spec `docs/specs/portal-notifications.html` · issue #2243 · branch `feat/2243-portal-notifications`
> Status: code + tests written, ruff clean. **EKS pytest NOT run: ECR auth blocked (see "Exit gate").**

## Files changed

| File | What |
|---|---|
| `services/runtime/notification_feed.py` (new, 277 LOC) | Feed builder: event→kind DATA dict, owned-run SQL, run meta, read state, mark read + prune, R-5 dedupe, repeat collapse, metrics |
| `services/api/_notification_approvals.py` (new, 73 LOC) | `decidable_pending(store, p, tenant, cutoff)` — approvals the principal may DECIDE, composed from the existing gates |
| `services/api/routes_me.py` (115 → 198 LOC, budget 400) | `GET /me/notifications`, `POST /me/notifications/read` in the existing root-mounted `me` router |
| `services/runtime/migrations/user_notification_reads.py` (new) | `user_notification_reads` + `user_notification_cursor` (idempotent) |
| `services/runtime/migrations/_steps_platform.py` | `_apply_user_notification_prefs_postgres` also applies the new DDL (see decision D-6) |
| `services/api/config_run_limits.py` | `NOTIFICATIONS_WINDOW_DAYS=7`, `_LIMIT_DEFAULT=30`, `_LIMIT_MAX=50`, `_READ_PRUNE_DAYS=14`, `_CURSOR_OVERLAP_SECONDS=60` |
| `services/tests/test_notification_feed.py` (new) | 19 tests (PG `pg_store` + route via `TestClient`, principal injected) |

## API (final shape — identical to spec §Design)

`GET /me/notifications?since=<cursor>&limit=<1..50, default 30>` (auth `current_principal`; FE `/bff/api/me/notifications`)

```json
{
  "items": [
    {"key": "approval:appr_3f9c1a2b4d5e6f70", "kind": "approval_new", "severity": "warn",
     "toast": true, "title_key": "notifications.approval_new",
     "params": {"workflow_name": "Đối soát ví điện tử", "step": "s04_review"},
     "href": "/approvals?id=appr_3f9c1a2b4d5e6f70",
     "created_at": "2026-11-17T15:45:06.997556+00:00", "read": false},
    {"key": "run:run_eaa60ec19b284e14:run.degraded:285760", "kind": "run_failed",
     "severity": "error", "toast": true, "title_key": "notifications.run_failed",
     "params": {"workflow_name": "Tiếp nhận & phân loại ticket (bước 1–3)", "step": ""},
     "href": "/runs/run_eaa60ec19b284e14",
     "created_at": "2026-11-17T15:45:06.997556+00:00", "read": false}
  ],
  "unread": 2,
  "cursor": "2026-11-17T15:45:06.997556+00:00",
  "in_app": true
}
```
(The run row is a real dev-EKS audit event returned by the feed SQL; the approval id is illustrative.)

- `title_key` = `"notifications." + kind` (5 values). `params` always has both keys (`step` = approval `step_id`; `""` for runs).
- `key`: `approval:<approval_id>` · `run:<run_id>:<event_type>:<audit_events.id>` (FE treats it opaque).
- `cursor`: ISO time of the newest item in the window; `""` when the feed is empty. With `since`,
  `items` = items newer than `since − 60 s` (overlap; FE dedupes by key). `unread` always counts the whole window.
- Errors: bad `since` → 422 `BAD_CURSOR`; `limit` outside 1..50 → 422; store fault → 503 `NOTIFICATIONS_UNAVAILABLE`; no token → 401.

`POST /me/notifications/read` body `{"keys": [...]}` (1..50 strings ≤ 200 chars) and/or `{"all": true}` → **204**.
Empty body / non-string keys / non-bool `all` → 422. Prunes the user's read marks older than 14 days in the same transaction.

## Decisions

- **D-1 Who gets "approval_new" (R-1).** Exactly the /approvals inbox pipeline (`routes_approvals._visible_rows`: tenant + R-10 cross-tenant + `membership.visible_approvals` + R-21), minus R-21 view-only rows (`can_decide is False`), plus the decide route's other gates batched: `membership.has_permission(p, "approvals.decide")`, `routes_approvals.approver_role_required` (O-4 `via` from `membership.may_decide` only when the role alone refuses) and SoD (run initiator ≠ me, mirrors `_assert_not_initiator`). Reason: legacy role-based approvals (no worker/assignee) are in `visible_approvals` for EVERY tenant user — without these gates every user would get toasts for cards that 403 on decide. No assignment logic re-implemented.
- **D-2 Admin.** `_visible_rows` gives an admin all tenants; the feed keeps the admin's home tenant (+ legacy tenant-less rows). Runs: same owner rule as anyone (own workflows, home tenant). An admin is never fed every tenant's events.
- **D-3 No tenant.** Empty feed (200, `cursor ""`) instead of `tenant_of`'s 403 — fail-closed (nothing returned, nothing written) without breaking the shell's 30 s poll. `POST` is a 204 no-op.
- **D-4 Run owner SQL** = `COALESCE(NULLIF(btrim(owner_sub),''), btrim(created_by))` (run_owner precedence); initiator `IS NULL OR btrim(initiator) = ANY(NON_PERSON_INITIATORS)` (constant imported, `""` and NULL both covered). Tenant = `runs.tenant_id` (the authority `list_approvals` also uses).
- **D-5 Repeat collapse (new, found on dev EKS data).** `store.set_run_status` audits a write that leaves the status unchanged — dev EKS has 6 `run.awaiting_login` rows for one run within 3 s. The feed keeps only the first of a streak of identical events per run; `run.running` is fetched (never listed) as a streak separator so a run that waits again after resuming is a new item. **Review pass 1:** the collapse moved into the SQL (`LAG(event_type) OVER (PARTITION BY run_id ORDER BY id)` over the run's whole history, before the cutoff and the LIMIT) so a streak's key never shifts to a later repeat when the cap/cutoff cuts its first row (a shifted key re-announced an old wait). Re-measured on dev EKS: worst owner 47 ms. Tests: `test_a_repeated_status_write_is_one_item`, `test_a_streak_keeps_its_first_key_when_the_cap_cuts_it`. (The audit-write duplication itself is out of scope — worth a `kind::tech-debt` issue: `set_run_status` should not audit a no-op status write.)
- **D-6 Migration registration.** `migrations/__init__.py` is at exactly 500 LOC (budget 500, no baseline), so the new DDL is applied by the existing `_apply_user_notification_prefs_postgres` step (same feature: per-user notification tables). Step snapshot in `test_migration_registry_split.py` unchanged.
- **D-7 Constants** live in `config_run_limits.py` (`config_tunables.py` is at 494/500 and re-exports from there by convention); no env reads.
- **D-8 No new audit_events index.** EXPLAIN ANALYZE on dev EKS (PG 17.6, 285 k audit rows, 123 k in 7 days, long_chau 85 k/week): the spec's audit-driven form (tenant index walk) is not used; the query drives from the owner's workflows → `idx_runs_workflow_started` → `idx_audit_run`. Worst owner (80 workflows, 1 709 runs in window, 4 246 events) **47–53 ms**; an owner with nothing **0.2 ms**. Without the run-window predicate (`started_at ≥ cutoff OR finished_at IS NULL OR finished_at ≥ cutoff`) the same owner took 295 ms — the predicate is exact (a run with an event in the window started in it, is still open, or finished in it).
- **D-9 Run event cap** = 50 (`NOTIFICATIONS_LIMIT_MAX`) newest owned-run events; `unread` is counted over that set + all windowed approvals.

## Metrics

- `agentos_notifications_feed_seconds{op="build"|"mark_read"}` (histogram; buckets up to 2.5 s, 0.15 s bucket for the < 150 ms target)
- `agentos_notifications_feed_errors_total{op="build"|"mark_read"|"route", kind=<exception class>}`

## Exit gate

| Check | Result |
|---|---|
| `ruff check` on the 7 changed/new py files | **All checks passed** |
| `bash scripts/lint-guardrails.sh` (whole repo) | 1 error, **not from this change**: `services/api/config_infra.py (501 LOC > 500)` (file untouched here). No error/warning names any changed file. |
| Feed SQL on dev EKS (read-only txn, EXPLAIN ANALYZE) | valid, 53 ms worst owner, rows as expected |
| Pure helpers (local, no DB): `run_items` collapse/R-5, `approval_items`, `parse_cursor` | as expected |
| `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_notification_feed.py services/tests/test_me_notifications.py services/tests/test_approval_assigned_sub.py services/tests/test_approval_required_visibility.py services/tests/test_migration_registry_split.py services/tests/test_fresh_db_migrate_pg.py -o addopts=''` | **NOT RUN — blocked before build** (below) |

```
aws: [ERROR]: An error occurred (AccessDeniedException) when calling the GetAuthorizationToken operation:
User: arn:aws:iam::<acct>:user/<dev-user> is not authorized to perform: ecr:GetAuthorizationToken on resource: *
because no identity-based policy allows the ecr:GetAuthorizationToken action
 ✗ ECR get-authorization-token failed (profile agentos-dev) — needs ecr:GetAuthorizationToken (OQ-1)
```
The only AWS profile on the machine (`agentos-dev`) lacks `ecr:GetAuthorizationToken`, so the in-cluster
build cannot push the test image. Not mocked. **To do once ECR access is back:** run the command above and
paste the counts here (19 tests in `test_notification_feed.py`).

Test count written: **19** in `services/tests/test_notification_feed.py`.

## Deviation from the spec contract

None in field names/types. Clarifications: run `key` carries the audit id as a 4th segment
(`run:<run_id>:<event>:<id>`, the spec shows `run:<run_id>:<event>`; keys are opaque to the FE);
`cursor` is `""` (not absent) when the feed is empty.
