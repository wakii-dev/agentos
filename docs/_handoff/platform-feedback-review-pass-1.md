# "Báo lỗi & góp ý" intake: feedback domain, triage API and Portal widget (#1809)

The change adds a structured way for any signed-in Portal user to report a platform problem or suggestion to the AI team. They get a floating "Báo lỗi" button that captures context, a screenshot or a ≤60 s screen recording and files. Reports go to a new `platform_feedback*` domain (three tables, a platform-wide `FB-xxxx` sequence, MinIO objects under `tenants/<t>/feedback/<id>/`). Reporters follow their own reports on `/feedback`, and the AI team triages through `GET /feedback/triage` + `PATCH /feedback/{id}`. It deliberately copies the `/issues` template (typed errors, keyset cursor, the one `PgStore`, the vocab-from-CHECK pattern) without reusing `/issues`, so no business owner's inbox changes. The core security pieces hold up: authZ, the 404 no-oracle scoping, the upload checks (extension allowlist + declared-type agreement + magic bytes + UTF-8, no SVG), and download-only presigned links.

Watch for: the server-side Redactor (`mask_identity=True`) masks capitalised Vietnamese UI wording and parts of the user agent as `«NAME_n»`, so the AI team gets reports it can't read (confirmed by running it). "Service principal ⇒ triage" in practice means the shared `agentos-runtime` worker token gets cross-tenant read/write over every report and attachment. Team replies on a `closed` report are refused on one path and accepted on the other.

**Verdict**: NEEDS_CHANGES

## High-level view

The backend follows the canonical paths. It reads multipart through `_upload_read.read_bounded` with a remaining-budget cap, writes objects through the one upload door (`routes_uploads._store_upload_to_object_store`), keys are minted from `tenant_key_prefix` and re-checked with `require_tenant_scoped_key` before any read, the router is registered in `include_tail_routers`, and the kill switch lives in `config_flags_extra`. Every new file fits its G5 budget. The touched 500-LOC files (`migrations/__init__.py`, `config_flags_extra.py` at 499) stay at or under the cap.

Isolation is enforced in the store's `WHERE tenant_id AND reporter_sub`. RLS on the three tables is declarative (ENABLE without FORCE, the app connects as owner, TD-0437). So today the triage cross-tenant read works and RLS does not interfere. When a non-owner runtime role lands, every feedback query will return zero rows, because this store never sets `app.tenant` and triage has no BYPASSRLS path. That gap is shared with `/issues` and the other standalone tenant tables, not new here.

Redaction runs server-side on the description, replies and every string in `context`. It is the right idea, but the chosen policy is tuned for HR/finance identity masking. On feedback text it masks button and screen names and mangles system-generated fields, while still missing JWT/Bearer/URL tokens server-side (OQ-4, accepted by the spec).

The triage gate admits `feedback.triage` (platform.admin, admin-floor) or any `kind=service` principal. The spec chose this (AD-5). The code shows that "service principal" means the `agentos-runtime` worker client-credentials token, which is far wider than "the AI team".

On the FE, capture is started synchronously inside the click (user activation preserved), tracks are always stopped, and no object URLs are created. The widget sits in its own `ErrorBoundary fallback={null}`, and the boundary's default behaviour is unchanged. `App.tsx` adds two routes with no nav item, and no existing permission's role set changes. The console wrapper, though, is installed app-wide even when the feature is switched off.

<details>
<summary>Issues (10)</summary>

1. **[P1] Redactor over-masks feedback text** (confirmed) — `services/runtime/feedback/redaction.py:17-42`: `mask_identity=True` turns "Bấm Lưu…", "Màn Hình Phê Duyệt Hóa Đơn…", console "Workflow Detail Page" and the UA's "Intel Mac"/"AppleWebKit" into `«NAME_n»`. Stop redacting the system-generated context fields (`url`, `route`, `user_agent`, `app_build`, `locale`, `viewport`), and pick a policy (or ask the owner via an OQ) that masks contact data without the capitalised-name heuristic on descriptions. Add a pytest that pins a UI-label description surviving intact.
2. **[P2] Worker runtime token = cross-tenant triage** (confirmed code path, risk likely) — `routes_feedback.py:80,87`: `p.is_service` admits every `agentos-runtime` worker token to list, read, download and PATCH all tenants' reports. Gate service principals on a dedicated client scope (`Principal.scopes`, as kb-learning-loop R-3 does), or record the owner's acceptance explicitly alongside OQ-2.
3. **[P2] Team reply on closed report is path-dependent** (confirmed) — `store.py:390-438` (`patch`) accepts `reply` on a `closed` report, while `add_reply` (`store.py:352,363`) answers 409 for the same team member. Apply the closed check in `patch` when `reply` is sent without a reopening `status`, and test it.
4. **[P2] Triage detail requires `feedback.submit` + a tenant** (confirmed) — `require_viewer` (`routes_feedback.py:89-92`) checks `feedback.submit` and `tenant_of(p)` before considering triage. A human triager whose submit right was narrowed on the matrix, or whose token has no chain, can list `/feedback/triage` but gets 403 on detail, reply and download. Check triage first, then fall back to the reporter gate.
5. **[P3] Partial object-store failure leaves uncounted orphans** (confirmed) — `attachments.put_all` (`attachments.py:146-157`) raises on the Nth file after N-1 objects were written. Those keys never reach `_orphaned`, so `agentos_feedback_orphan_objects_total` under-reports. Count or log the already-written keys before raising.
6. **[P3] NER degradation is silent despite the "fail-loud" docstring** (confirmed) — `redaction.py:9-11` promises fail-loud, but `ner_required` defaults to False, so an unavailable NER layer quietly falls back to regex only. Either set `ner_required=True` (and accept 500s) or fix the docstring.
7. **[P3] Diagnostics installed when the feature is off** (confirmed) — `FeedbackButton.tsx:63-68` installs the console/error wrappers before the `settings.isSuccess` check. With the kill switch off (or a 403), every `console.error`/`warn` in the app is still wrapped, JSON-stringified (`diagnostics.ts:66`) and regex-redacted for nothing. Install only once settings succeed.
8. **[P3] Recording can outlive an unmounted widget** (likely) — `FeedbackButton.tsx:116-124`: if the widget unmounts between `getDisplayMedia` resolving and `recordingRef` being set (logout or AppShell teardown), the unmount cleanup has already run. The stream keeps recording until the 60 s cap with the browser share indicator on. Guard with a mounted ref and cancel the late handle.
9. **[P3] Lists ship full `context`** (confirmed) — `/feedback/mine` and `/feedback/triage` serialize every row's up-to-64 KiB `context` (`store.py:280-288`). At `limit=200` that is up to ~12.8 MB per page, and the FE list never shows it. Use a list projection without `context`, or document the trade-off.
10. **[P3] Reply length duplicated on FE** (confirmed) — `FeedbackReplyForm.tsx:27` hardcodes `MAX_REPLY = 4000` while every other limit comes from `GET /feedback/settings`. Publish `max_reply` in settings, or reuse `max_description` if they are meant to be equal.

</details>

<details>
<summary>Details</summary>

### Redactor policy vs. what a feedback report contains

The spec (R-7) asks the server to "run the standard Redactor on description, replies and context strings". The shared `Redactor` with `mask_identity=True` is built for HR/finance documents. Its Vietnamese-name heuristic treats any run of two or more capitalised words as a person. Feedback text is full of exactly that: button and screen labels. Running `redact_text`/`redact_context` from the worktree with the project venv gives:

```text
'Bấm Lưu thì trang trắng'                       → '«NAME_1» thì trang trắng'
'Màn Hình Phê Duyệt Hóa Đơn treo'               → '«NAME_1» treo'
console 'TypeError at Workflow Detail Page'     → 'TypeError at «NAME_1»'
user_agent 'Mozilla/5.0 (Macintosh; Intel Mac OS X …) AppleWebKit/537.36 …'
                                                → '… (Macintosh; «NAME_2» OS X …) «NAME_3» (KHTML, …'
'ctx https://x/runs?token=abc'                  → unchanged (no URL-token rule server-side)
```

The token map is dropped by design, so this is irreversible. The AI team loses the very words that locate a bug, and `context.user_agent` becomes unusable. The test suite does not catch it: `test_the_description_and_context_are_stored_redacted` only asserts that the fake email and phone are gone, and its fixture description ("Bấm Lưu thì trang trắng") is itself mangled without any assertion noticing. The fix belongs in this domain, not the shared redactor. Don't redact fields the client generates itself (url/route are already token-scrubbed by `redact.ts`, UA/build/locale/viewport carry no personal data), and choose a policy for free text that keeps contact masking without the capitalised-name rule. Whether names in descriptions must still be masked is an owner call (G4.1.6 ⇒ OQ). Server-side JWT/Bearer coverage stays OQ-4 as the spec records.

### Triage principals: platform.admin and the worker runtime token

`feedback.triage` is `_ADMIN_ONLY` with `admin_floor=True`, and the RBAC matrix tests pin it. So among humans only platform.admin (or a role a platform admin explicitly maps on `/admin/rbac`) gets the cross-tenant view. That matches the "admin is cross-tenant" convention the spec cites.

The other half of the gate is `p.is_service`. Per `auth.require_service_principal` and the `Principal` docstring, a service principal is the `agentos-runtime` client-credentials token that worker pods carry, scoped elsewhere by worker↔session binding. Here it is unscoped: any holder can page through every tenant's reports, download their screenshots and recordings via presigned URLs, and PATCH statuses and public replies (which reporters see as "team AI"). The spec's intent is "the AI team's automation", but nothing distinguishes that from an ordinary worker. `Principal.scopes` already exists for the same problem (an optional client scope on a door), so requiring a `feedback.triage` scope for `kind=service` would narrow it without a new Keycloak role.

```text
human ──feedback.submit──► create / mine / own detail, reply, download
human ──feedback.triage──► triage list, PATCH, any detail ─┐
kind=service (any worker) ─────────────────────────────────┴► same, all tenants
```

`require_viewer` also orders its checks reporter-first. A triager is admitted to detail, reply and download only if they also hold `feedback.submit` and their token has a tenant chain. That is inconsistent with `require_triage`, which needs neither.

### Two team-reply doors disagree on `closed`

Team replies have two doors. One is `POST /feedback/{id}/replies` as a triage viewer (with files). The other is `PATCH {reply}` (no files). Only the first enforces "closed ⇒ 409". A `PATCH {"reply": "…"}` on a closed report succeeds and appends a public reply the reporter can no longer answer. Both doors are in the contract, so the fix is a shared closed-check, not removing a path.

### Write order, orphans and the object store

The orphan accounting only covers a DB failure after all objects are stored. A MinIO failure on the third of five files raises out of `put_all` with two objects already written and no log or metric naming them. The same path in `add_reply` also routes a late `FeedbackConflict` (report closed between the pre-check and the locked re-read) through `_orphaned`, which logs it as "DB write failed". That is cosmetic, but it will confuse whoever reads the alert.

For the download link, the BFF passes the core's 302 through (`coreClient.ts` uses `redirect: 'manual'`), so the FE's `BASE + /feedback/.../attachments/...` link reaches the presigned URL. The stream fallback buffers the whole object (≤ 50 MiB) in the API pod.

On the kill switch: FastAPI parses a multipart body before any dependency runs, so a disabled or unauthenticated `POST /feedback` is fully read before the 404/401. Every other upload route behaves the same way, so this is not new exposure.

### Portal widget: capture, diagnostics and app-wide side effects

One capture edge remains. The unmount cleanup cancels `recordingRef.current`, but that ref is only set after the `startRecording` promise resolves. Unmounting while the share picker is open leaves a live 60 s recording nobody can stop except through the browser's own "Stop sharing".

The diagnostics module only wraps and chains, so console output is unchanged. But it is installed in the widget's mount effect, which runs even when `/feedback/settings` returns 404/403. With the feature off, every app `console.error`/`warn` is still JSON-stringified in full before clipping and run through the redaction regexes. DevTools also attributes every app console call to `diagnostics.ts`. Gating the install on `settings.isSuccess` keeps the "kill switch ⇒ no behaviour" promise.

Captured blobs stay in the draft after Cancel (by design, so the panel can close during capture). A recording therefore stays in memory until submit or reload, and nothing tells the user.

### Tests

The PG tests follow the `test_issues_api.py` template: a local FastAPI app, dev tokens for seed users across two chains, `patch("services.api.app._store", pg_store)` on a cloned migrated DB, and only S3 faked at the lazy-import seams the production code actually uses. The `pg_conn` migration test compares a catalog signature after two re-applies, which covers idempotency. Read for plausibility only; pytest was not run (EKS unreachable). On the FE, the 10 feedback vitest files (135 tests) pass, and `npm run check:fe` (tokens, i18n, tsc) is clean. The full vitest run shows 2 failures in `auditEventCatalog.test.ts` (missing labels for `approval.auto_rule.*`, `http.client.connect`, `pack.catalog.reseed`) and `Approvals.test.tsx`. Neither touches feedback code; they were not baseline-checked against `origin/ci`.

Not tested: a description made of UI labels surviving redaction. A team `PATCH reply` on a closed report. A partial `put_all` failure. A triage user without `feedback.submit`. Cursor paging across equal `created_at`. Unmount during an in-flight `getDisplayMedia`. The whole flow through ingress and BFF (T-12 E2E still pending).

</details>

<details>
<summary>File map</summary>

- `contracts/openapi/agentos-core.yaml` — `feedback` tag, 8 operations, `Feedback*` schemas; `contracts/generated/{python,ts}` regenerated (Python enum renumbering `Kind→Kind1…` is generator churn; only named schemas are imported).
- `services/api/routes_feedback.py` (new) — router, kill-switch dependency, `require_triage` / `require_viewer`, error mapping.
- `services/api/_feedback_forms.py` (new) — bounded multipart reading, context JSON parsing.
- `services/api/_v2_bootstrap.py` — registers the router.
- `services/api/config_flags_extra.py` — `feedback_enabled()`.
- `services/api/permissions.py` — `feedback.submit`, `feedback.triage`.
- `services/runtime/feedback/{__init__,store,attachments,redaction}.py` (new) — vocabulary, transitions, limits, store, file classification + MinIO, server redaction.
- `services/runtime/migrations/platform_feedback.py` (new) + `__init__.py`, `_schema_assert.py`, `_status_vocab.py` — schema, registry, canary, CHECK vocab.
- `services/tests/test_feedback_{api,store}.py`, `test_platform_feedback_migration.py` (new); `test_rbac_matrix.py`, `test_tenant_member_converge.py`, `test_migration_registry_split.py` — expectation updates.
- `services/ui-v2/src/components/feedback/*` (new) — button, panel, attachments, timeline, reply form, detail modal, capture/recorder/diagnostics/redact/buildInfo modules + tests.
- `services/ui-v2/src/lib/feedback{Api,Types}.ts`, `pages/MyFeedback.tsx` (new) — typed client, types, "Báo cáo của tôi".
- `services/ui-v2/src/{App.tsx,components/AppShell.tsx,components/ErrorBoundary.tsx}` — routes, widget mount, optional `fallback`.
- `services/ui-v2/src/lib/auditEventCatalog.ts`, `i18n/{vi.json,en/admin.json,en/feedback.json}`, `scripts/fe-i18n-rules.json` — audit labels and messages.
- `docs/guide/{user-guide,agentops-user-guide}.html`, `docs/specs/platform-feedback.html`, `docs/_handoff/platform-feedback*.md` — docs.

Full diff: `git diff` + untracked files in `tmp/wt-1809` (branch `feat/1809-platform-feedback`, base `origin/ci` @ 1b4210d6).

</details>
