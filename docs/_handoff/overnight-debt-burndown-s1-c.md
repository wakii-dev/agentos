# overnight-debt-burndown — S1 slice C (security P1: TD-0198 · TD-0148 · TD-0562)

> Spec `docs/specs/overnight-debt-burndown.html` · branch `feat/v3-tax-recon-onboarding` (uncommitted) · 2026-10-20.
> Every item was reproduced with a red test first. Each test goes red when its fix is reverted.
> Nothing committed. `TECHDEBT.md` and the tracker were not edited; the orchestrator syncs them.
> No `git stash` was used. Baselines were taken from a throwaway `git worktree` at HEAD, which has since been removed.

## TD ids now Done

**TD-0198, TD-0148, TD-0562.** The evidence for each is in the sections below.

## TD-0198: cross-tenant object-key IDOR (Security component)

**Root cause.** A run-form file input is an object key that the client sends back to us. The worker turned that key into bytes without checking the run's tenant:
- `upload_data._read_one_ref` read it through `load_download_frame` or `resolve_artifact_bytes`;
- `template_source` read it through `resolve_artifact_bytes`.

So `tenants/B/uploads/…` was read for a run of tenant A. There were already two separate ad-hoc prefix checks for test-run keys (`_recording_columns._validate_object_key` and `routes_recording_library._valid_test_run_key`), but nothing shared, and run inputs had no check at all.

**Fix: one shared helper, `services/infra/object_key_scope.py`.**
- It provides `require_tenant_scoped_key`, `is_tenant_scoped_key` and `tenant_key_prefix`.
- It is fail-closed. It refuses a missing or unclean tenant, a non-string or empty key, empty, `.` or `..` segments, `\` and NUL, and anything outside `tenants/{tenant}/[sub…]/`.

**Where it is used:**
- **Worker chokepoint.** Every run door ends here: `POST /runs`, v2 run, schedules, intent dispatch, cross-domain, rerun, resolution replay and trial.
  - `upload_data._read_one_ref` and `materialize_upload_inputs` take a new `tenant_id` kwarg.
  - `run_skill_spec_exec` passes `tenant_id` to the materializer and also as `extra["tenant_id"]`.
  - `trial_fetch_inputs` passes `tenant_id`.
  - `template_source` checks only client-supplied refs. The portal artifact keys from `_portal_workbook_key` are internal, so they are not checked.
- **API fail-fast.** `_run_start_service.assert_input_object_keys_in_tenant` runs in `routes_runs.start_run` (net 0 lines; the file is at its 400-line budget). A forged `tenants/<other>/…` input gets a canonical 403 `PERMISSION_DENIED` and no run row is created.
- **Test-run readers.** `_recording_columns._validate_object_key` and `routes_recording_library._valid_test_run_key` now delegate to the same helper.

**Residual risks (not fixed):**
- The dev-only local-path branch (`_is_safe_local_upload`) is bounded to `UPLOAD_DIR` but not per user.
- Internal keys (`runs/…` and `edge/…`) are not tenant-prefixed by design.

## TD-0148: login JWT in the WebSocket query string (Security component)

**Root cause.**
- `RecordingStudio` fell back to `?token=<JWT>` whenever the ticket mint failed.
- The Sessions page never minted a ticket. It used `browser_ws_url` as given, and `routes_sessions` and `recording_start` appended `?token=<dev JWT>` under dev auth.
- Server side, `resolve_ws_principal` still accepted the JWT whenever no ticket was present. So the leak class stayed open for any client.

**Fix: tickets everywhere, no JWT on any WebSocket.**
- `_ws_ticket.resolve_ws_principal(*, ticket, scope)` is now ticket-only. A missing or invalid ticket raises, and the socket closes 4001.
- The `token` query parameter was removed from `routes_sessions_ws.browser_ws`, `routes_recording.recording_stream_ws`, and their v2 delegators (`routes_v2_sessions_actions`, `routes_v2_recording`).
- `_owner_proxy.proxy_ws_to_owner` now forwards only the ticket.
- The dev-token append was removed from `routes_sessions.session_start` and `routes_recording.recording_start`.
- The existing mint endpoints in `routes_ws_tickets` are unchanged and remain the only way to get a ticket.

**Frontend:**
- New helper `v2TicketedWebSocketUrl(path, ticket)` in `lib/v2ResourceUrl.ts`. It throws when there is no ticket and strips any `token` from the URL.
- `RecordingStudio` mints the ticket and shows the existing "generic" start error on failure. It never opens the socket on failure.
- `useSessionsPage` mints `sessionBrowserTicket` for both a new session and a re-login.
- `Sessions.tsx` now shows `captureError` even when the capture modal is not open. Before, the error was invisible.

**Not done:**
- `_ws_authenticate` and `_recording_shared.ws_authenticate` are now unused by WebSockets. They are kept because tests import them; this is ledger P3.
- The nginx log strip stays with DevOps.
- `docs/guide/*` was not updated. The only UI change is an error note.

## TD-0562: BFF denylist bypass via encoding (Security component, BFF)

**Result: the generator test FAILED, so the BFF was fixed.**
- Percent-encoding, `%2f`, double encoding and case variants were already blocked.
- **Dot segments and `\` were not.** `normalizedCorePath` did not resolve `.`, `..` or `%2e`, but the forwarding `fetch` (WHATWG URL parsing) does, and it also reads `\` as `/`. So `/bff/api/x/%2e%2e/auth/login` passed the gate and reached core as `/auth/login`. The contract test listed 1,974 such variants, and the real-socket test reproduced the bypass.
- `app.inject` hides this, because light-my-request resolves dot segments itself. That is why S0 could not reproduce it.

**Fix in `services/bff/src/proxy.ts::normalizedCorePath`:**
- Any `.` or `..` segment after decoding, separated by `/` or `\`, returns `null`, which means 404 `core_path_not_proxied`. No first-party client sends dot segments.
- `\` is treated as `/` in the comparison.

**New test, `services/bff/test/proxyDenylistVariants.test.ts`.** Its generator covers encodings × case × `//` × `/./` × `%2e` × `..` × `\` × trailing `/` × query, which is more than 500 variants per denied path. It has three checks:
- a pure contract check (gate vs. an independent wire oracle);
- a raw-socket check (`curl --path-as-is` style);
- an inject check that also asserts some variants really do reach core.

## Files changed (this slice only)

**Created:**
- `services/infra/object_key_scope.py`
- `services/tests/test_object_key_scope.py`
- `services/bff/test/proxyDenylistVariants.test.ts`
- `services/ui-v2/src/components/sessions/useSessionsPage.test.tsx`
- `services/ui-v2/src/components/wizard/RecordingStudio.test.tsx`

**Edited, backend:**
- `services/api/`: `_run_start_service.py`, `routes_runs.py`, `_recording_columns.py`, `routes_recording_library.py`, `_ws_ticket.py`, `routes_sessions_ws.py`, `routes_v2_sessions_actions.py`, `routes_recording.py`, `routes_v2_recording.py`, `_owner_proxy.py`, `routes_sessions.py`
- `services/runtime/`: `specs/upload_data.py`, `specs/run_skill_spec_exec.py`, `report_delivery/template_source.py`, `ai/trial_fetch_inputs.py`

**Edited, BFF:** `services/bff/src/proxy.ts`.

**Edited, ui-v2:** `src/lib/v2ResourceUrl.ts` (+ its test), `src/components/wizard/RecordingStudio.tsx`, `src/components/sessions/useSessionsPage.ts`, `src/components/sessions/sessionsModel.ts`, `src/pages/Sessions.tsx`.

**Tests migrated to tickets or the tenant kwarg:**
- `test_browser_ws_endpoint.py` (+3 new tests; the old "token path still works" test was removed);
- `test_recording_stream_state_loss.py` (the token regression is inverted to 4001);
- `test_routes_sessions_runs_characterization.py`;
- `test_upload_data.py`.

No off-limits file was touched: no intent files, no `routes_kb_chat*`, no `runtime/devices/**`, no `edge_dispatch.py`, no `scripts/e2e/**`.

## Real test output

**Red first, before each fix:**

| Test | Result before the fix |
|---|---|
| `test_object_key_scope.py` | 6 failed, 23 passed |
| `test_browser_ws_endpoint.py` | 3 failed (JWT accepted → 4004; `?token=` in `session_start`; resolver signature) |
| FE vitest | 5 failed (helper, sessions hook ×3, studio fallback) |
| BFF variants | 2 failed (1,974 contract leaks; the socket test reached core) |

**After the fixes:**

| Run | Result |
|---|---|
| `pytest services/tests/test_object_key_scope.py -n 0` (PG 5434) | 29 passed |
| Every backend test file that references a touched module (93 files, `-n 0`, PG 5434) | **1258 passed, 10 failed, 1 skipped** |
| `cd services/ui-v2 && npm run check:fe` | lint, tsc and e2e-tsc clean |
| `npx vitest run` (ui-v2) | **63 files, 590 tests passed** |
| `cd services/bff && npm run check` | tsc and eslint clean; **10 files, 142 tests passed** |

**All 10 backend failures are pre-existing.** They were re-run in a clean `git worktree` at HEAD and are red there too, with identical assertion errors:
- `test_er2_operation_provenance::test_concat_join_and_reconcile_union_all_contributing_sources`
- `test_intake_fetch_columns` (6 tests)
- `test_temporal_ai_generated` (2 tests)
- `test_v2_setup_recording_contracts::test_v2_columns_and_params_exact_envelopes`

**Verdict: the branch adds no net-new failure.**

Ruff is clean on every touched Python file, except one pre-existing unused `import json` in `run_skill_spec_exec.py` that this slice did not touch.

## For the orchestrator (ledger lines, not written here)

- **P3:** `routes_sessions._ws_authenticate` and `_recording_shared.ws_authenticate` are dead after TD-0148. Delete them along with `test_ws_auth_client_roles.py` and the characterization symbol.
- **P3:** TD-0198 residual: the local-path upload read (dev only) is not scoped per user.
- **E2E not run on kind.** This is S3's job. The recording and sessions WebSockets must be checked through the ingress with a real Keycloak user.
