# cowork-sheet-row-enrich — Stage 2b · F2 done (Cowork host: capture_page, H9 origin rules, Q1 site-grant decision)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md` · reads stage-1A, 1F1, 1D2, 2a.
> 2026-10-25 · no commit / push / stash · contracts/** untouched.
> Harness components: **Governance** (per-person read consent, decided only in the host window) · **Security** (deny-by-default origin on EVERY replayed navigate; read grants never widen a write job) · **Tool** (`capture_page` step).

## 1. Files

| File | Change |
|---|---|
| `src-tauri/src/jobs/capture.rs` | **new**: `FILENAME_MAX_CHARS = 200`, `is_bare_filename`, `check_filename(index, step)` (`step_<i>_filename`) + 2 tests |
| `src-tauri/src/jobs.rs` | `pub mod capture;`, `RECORDED_ACTIONS += "capture_page"` (schema order), `validate_recorded_steps` calls `capture::check_filename`. Code LOC 787 = ceiling. |
| `src-tauri/src/web_scope.rs` (+ `web_scope_tests.rs`, 7 tests) | **new**: `WebScope {read, navigates: Vec<Option<String>>}`, `scope_of(job)`, `allowed(pack, origin, request)`, `origin_allowed_for(pack, origin, read)`, `origin_allowed` (moved from enforcer, re-exported there), `web_origin(url)`, `${X}` resolver |
| `src-tauri/src/enforcer.rs` | `JobRequest.web: WebScope` (default empty); browser arm calls `web_scope::allowed` instead of `origin_allowed`; `origin_allowed` re-exported from `web_scope`. Code LOC 499 → 490. |
| `src-tauri/src/job_kinds.rs` | `job_request` sets `request.web = web_scope::scope_of(job)` (+1 line) |
| `src-tauri/src/ipc_site_grant.rs` (+ `ipc_site_grant_tests.rs`, 6 tests) | **new**: commands `site_grant_review`, `site_grant_decide_native`; `normalise_origin`, `ask`/`take` (pending questions, max 16), `grant(core, bearer, origin)` |
| `src-tauri/src/lib.rs` | `pub mod ipc_site_grant; pub mod web_scope;` + 2 handler entries (code LOC 507 ≤ 520) |
| `src-tauri/src/ipc.rs` | `IPC_COMMANDS` += both; `MAIN_WINDOW_COMMANDS` += `site_grant_review`; `APPROVAL_WINDOW_COMMANDS` += `site_grant_decide_native`; unit test updated (code LOC 591 ≤ 601) |
| `src-tauri/build.rs` | both commands in `AppManifest::commands` (permissions `allow-site-grant-review` / `allow-site-grant-decide-native` generated) |
| `src-tauri/capabilities/{main,approval}.json` | main + `allow-site-grant-review`; approval + `allow-site-grant-decide-native` (descriptions updated) |
| `src-tauri/tests/{native_bridge,ipc_surface}.rs` | pin: schema `filename.maxLength` == `FILENAME_MAX_CHARS`; decision set now 3 commands |
| `src/ipc.ts` | `IPC_COMMANDS` += `site_grant_review`, `site_grant_decide_native` (only the list) |
| `src/ipcSiteGrant.ts` (+ `.test.ts`, 4 tests) | **new** — see §2 |
| `src/ui/SiteGrantDecision.tsx` (+ `.test.tsx`, 6 tests) | **new** — the approval-window view |
| `src/ui/DecisionView.tsx` | routes `cowork://review-site-grant` to `SiteGrantDecision` (last emitted question wins, like approval/write) |

## 2. Contracts (as built)

### IPC
- `site_grant_review({requestId, origin}) -> null` — MAIN window. Needs a signed-in session (bearer fetched first). `requestId` = `http::safe_id` charset; `origin` normalised like `site_grants.normalise_origin` (http/https, host lower + punycode, trailing `.` and default port dropped, trailing `/` ok; path/query/fragment/user-info/whitespace ⇒ `invalid_request:origin_*`). Host remembers `(requestId, origin)` and emits **`cowork://review-site-grant` `{requestId, origin}`** to the `approval` window, then shows + focuses it.
- `site_grant_decide_native({requestId, origin, allow}) -> {requestId, origin, granted}` — APPROVAL window only (capability + `assert_decision_window`). Must match a question the host asked (same id + same normalised origin), consumed once ⇒ else `invalid_request:site_grant_not_pending:<id>`. `allow:true` ⇒ host `POST /devices/site-grants {"origin": …}` via `CoreClient` + bearer (label `site_grants.grant`); the answer must carry `grant.grant_id` else `host:site_grant_answer_without_grant`. On a failed POST the question is put back (window shows the error, person can retry or press Không). Then emits **`cowork://site-grant-decided` `{requestId, origin, granted}`** to `main`. `allow:false` ⇒ no call, `granted:false`.
- Errors are the usual `IpcError` `code:detail` strings (`status_409` = >100 live grants, `not_authenticated`, …).

### Webview (`src/ipcSiteGrant.ts`) — for agent I
```ts
siteGrantReview(input: {requestId: string; origin: string}): Promise<void>
onSiteGrantDecided(cb: (e: {requestId: string; origin: string; granted: boolean}) => void): Promise<() => void>
```
`onSiteGrantDecided` drops payloads not of that exact shape (origin must match `^https?://[^/\s]+$`). Also exported (decision window only): `onSiteGrantReviewPayload`, `siteGrantDecisionFromHostWindow`, `SITE_GRANT_REVIEW_EVENT`, `SITE_GRANT_DECIDED_EVENT`, `toPrompt`, `toDecided`. NOT re-exported from `ipc.ts` (only its `IPC_COMMANDS` list was mine) — import from `../ipcSiteGrant`.
- `permission_request.origin` (C2 card) is already the server's normalised form, so the `origin` the main window sends and the one it hears back are equal strings; the grant takes effect on the machine's next `hello` (pack re-sign, `applies_on_reconnect`).

### Enforcer (host H9)
For `replay_web` / `replay_test` (the kinds that replay steps):
- **Every replayed `navigate`** (steps after the first `__login_phase_end`, like `steps.ts::replayStartIndex`) is resolved like `resolveValue` (`${name}` from string `dynamic_params`; missing/non-string ⇒ unresolvable) and must be an http(s) origin that is allowed; otherwise `deny allowlist_miss`. `payload.origin` is still checked as before. Fixed cross-origin hops are fine when listed (F1 §7).
- **allowed** = origin ∈ `allowlist.origins`, OR ∈ `allowlist.read_origins` **only when** `web.read`.
- `web.read` = `payload.effect == "read"` **AND** no `payload.confirm` **AND** the replayed steps satisfy H2 (no `input`/`select`, no `submits:true`, ≥1 of `download`/`read_text`/`capture_page`). Never derived from `writes`/`download_dir`; the `download_dir` write still goes through grants + `write_effects` unchanged.
- `decision_hash` input unchanged (navigate origins / read flag not added — keeps existing evidence hashes stable).

### capture_page
- `RECORDED_ACTIONS` gains `capture_page`; a step's `filename` (any action, like the schema's top-level property) must be 1–200 chars, no `/` `\`, no leading dot. The capture's outcome is the extension's ordinary `download` report ⇒ `browser_job::upload_download` (verify in Downloads → move into `download_dir` via write grant → presigned PUT) — no host change was needed there; the host uses the reported `path`, not the name (Chrome may uniquify).

## 3. Not done / for others (needs files outside my list)

1. **[must, server — H / orchestrator] `payload.effect` is not sent.** `activities/edge_dispatch.py:169` (`effect = material.pop("effect")`) and `devices/replay_test.py:201` pop it from the machine payload. Until the server keeps `payload["effect"] = effect` (`"read"`/`"write"`) in the job payload, the host treats every job as not-read (fail-closed) and **`read_origins` never applies** — a granted site still gets `allowlist_miss`. The host change is ready and tested; one line on each server path (plus their tests) is needed. Host ignores the key for anything else (not forwarded to the extension).
2. **[server] probe rule (deliverable 5).** The host has no pre-replay probe: `session_probe` is a separate job kind queued by the server (`services/runtime/devices/session_probe.py::targets`, ~l.212 — every `edge_dispatch replay_web` step's recording site), and its payload carries no steps, so the host cannot tell it is for a capture-only recording. The replay itself no longer stops on login for capture-only (extension, stage-1A). Fix belongs in `session_probe.targets`: skip a step whose recording's replayed steps are capture-only (≥1 `capture_page`, all ∈ navigate/wait/capture_page — same predicate as `steps.ts::isCaptureOnly`). Host side: no change; documented.
3. **`Decision::Ask` → prompt (deliverable 3, second half): kept degrade, documented.** An unlisted origin is `Deny allowlist_miss`, never `Ask` (the enforcer only asks for write effects), and the job runner (`runtime::execute`) has no `AppHandle` to open a window from a background job; opening the decision window unprompted from a scheduled job would also show a question nobody asked for. The intended path is the server's `permission_request` card → main window `siteGrantReview` (agent I) → this window. Whether `allowlist_miss` should become a resolvable degrade (`POST /devices/jobs/{id}/retry` after the grant) is a server decision (`devices/jobs.py::RESOLVABLE_DEGRADE_REASONS`).
4. `apps/cowork/README.md` security invariants: add the third decision command (`site_grant_decide_native`, approval window only) next to approvals / write confirmations — not in my file list.

## 4. Exit gate — real output

```
$ export PATH=$HOME/.cargo/bin:$PATH; cd apps/cowork/src-tauri
$ cargo test --locked --test native_bridge          (baseline before edits)
test the_recorded_step_format_is_the_servers ... FAILED   (enum pin red since Stage 0)
test result: FAILED. 8 passed; 1 failed
$ cargo test --locked --lib -- web_scope jobs:: enforcer:: job_kinds ipc_site_grant ipc::
test result: ok. 99 passed; 0 failed; 0 ignored; 0 measured; 366 filtered out
$ cargo test --locked --test native_bridge --test ipc_surface
     Running tests/ipc_surface.rs     test result: ok. 20 passed; 0 failed
     Running tests/native_bridge.rs   test result: ok. 9 passed; 0 failed
$ cargo test --locked --lib          (whole crate lib, because the enforcer change is cross-cutting)
test result: ok. 465 passed; 0 failed
$ cargo clippy --all-targets --locked -- -D warnings
    Finished `dev` profile [unoptimized + debuginfo] target(s)
$ cargo fmt -- --check                → clean

$ export PATH=$HOME/.nvm/versions/node/v24.15.0/bin:$PATH; cd apps/cowork
$ npx tsc --noEmit                    → exit 0
$ npx vitest run src/ipcSiteGrant.test.ts src/ui/SiteGrantDecision.test.tsx src/ui/writeConfirm.test.tsx
 Test Files  3 passed (3)
      Tests  19 passed (19)
$ scripts/secret-scan.sh <12 new/changed files>   → BLOCK=0 WARN=0 INFO=0 CLEAN
```
`writeConfirm.test.tsx` is included because `DecisionView` now also listens for the site question; outside the host that `listen` rejects and is caught.

Red-when-removed (each mutation applied, run, restored, `cmp`-verified):
| Mutation | Red |
|---|---|
| `read_origins` never counted | 3 (`a_read_job_may_open…`, `every_replayed_navigate…`, `the_sign_in_steps…`) |
| only `payload.origin` checked (navigates ignored) | 1 (`every_replayed_navigate_must_be_allowed…`) |
| `web.read` ignores the effect claim / steps / confirm | 1 (`a_write_job_never_uses_a_read_grant`) |
| `take` ignores the origin | 1 (`an_answer_must_be_to_the_question…`) |
| `filename` not checked | 1 (`a_filename_that_is_not_a_bare_name_is_refused`) |
| `capture_page` out of `RECORDED_ACTIONS` | `native_bridge` pin + `a_capture_step_is_a_recorded_step…` (baseline run above) |

Sizes (code LOC, `scripts/rs-code-loc.awk`): jobs 787/787 · enforcer 490/500 · lib 507/520 · ipc 591/601 · job_kinds 438 · web_scope 188 · ipc_site_grant 210 · capture 37. TS: `ipc.ts` 493 · `ipcSiteGrant.ts` 86 · `SiteGrantDecision.tsx` 81 · `DecisionView.tsx` 99.

## 5. Not verified
- No run in the real Tauri app (opening/focusing the approval window, event delivery to `main`) — HUMAN at Stage 3. No live call to `/devices/site-grants` (fake loopback core only; request shape `POST /api/devices/site-grants {"origin": …}` + bearer pinned by test, response field `grant.grant_id` matches F1 §2).
- `jobs.rs` is exactly at its ratchet ceiling (787): the next change there must split something out first.
