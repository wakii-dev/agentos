# living-enterprise — Stage R3-1 "live" done (T-11: Live feed from runs + approvals + SSE, assumption table in Settings)

> Spec: docs/specs/living-enterprise.html (Round 3, approved 2026-11-08) · Orchestrator prompt: docs/_handoff/living-enterprise-r3.md · Reads: living-enterprise-stage-r3-0-done.md, living-enterprise-stage-r3-1-core-done.md
> Date: 2026-11-08 · Machine: Windows, Intel UHD 630 · No commit, no push.
> File name follows the dispatch (`living-enterprise-stage-r3-1-<row>-done.md`).

Harness component (G0): Context (one grounded WorkFeed from the platform's own read endpoints, nothing simulated in Live) and Validation (every field that is not read, or failed, is `missing` ⇒ N/A; the assumption table is parsed cell by cell and a bad cell can never be saved). Governance is untouched: Live stays GET-only and the table never leaves the browser.

## Gates (run in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` | First full run after my last edit: 113 files, 1774 passed, 2 failed: `src/engine/ambient.test.ts` "never involves the mission's people…" (m_today, m_incident) timed out at 5 s while other workers were running, the same test R3-0 reported. That file alone: 31/31 in 12.8 s; full rerun: **114 files / 1813 tests passed**. `ambient.test.ts` imports none of my files. An earlier full run in this stage was 112 / 1758 green with no timeout. The file count grows because other R3-1 rows are adding tests in parallel. My 8 files alone: 211/211 in 2.6 s |
| `npx playwright test e2e/live-feed.spec.ts e2e/assumptions.spec.ts --workers=1` | 5/5 passed in 1.5 min, GPU lane (ANGLE D3D11, Intel UHD 630) |
| `npx playwright test e2e/smoke-display.spec.ts --workers=1` (Settings regression) | 5/5 passed |

First e2e run had 1 red: `assumptions.spec.ts` asserted every request is GET, and the app's own `HEAD /models/worker.glb` probe is not. Root: the assertion was wider than the rule (R-32 says the table is never sent; R-28 says the platform is only read). Fix: the platform requests (`/bff/`) must be GET, every other request GET or HEAD, none with a body, none carrying the table. Rerun green.

## Files (exactly the T-11 FILES TO WRITE)

| File | Change | Tests |
|---|---|---|
| `src/adapters/liveRuns.ts` | new: `PortalRunBrief`, `PortalRunPage`, `RUNS_PAGE_SIZE` 100, `RUNS_MAX_PAGES` 10, `isRunPage`, `workStatusOfRun`, `parseTime`, `mapRun`, `readRuns`, `RunsRead`, `GetJson` | `liveRuns.test.ts` new, 32 |
| `src/adapters/liveApprovals.ts` | new: `PortalApproval`, `APPROVALS_PATH`, `isApprovalList`, `readApprovals`, `withApprovals` | `liveApprovals.test.ts` new, 9 |
| `src/adapters/liveFeed.ts` | new: `LIVE_REFRESH_MS` 30 000, `ALWAYS_MISSING`, `LiveReads`, `missingOf`, `buildLiveFeed`, `applyRunEvent`, `startLiveFeed` → `LiveFeedSession` | `liveFeed.test.ts` new, 32 (incl. one test per row of the §Design field table) |
| `src/adapters/liveAdapter.ts` | starts the feed after the roster + summary, forwards every SSE frame to it, marks the stream open/dropped, `LIVE_ENDPOINTS` (one list for Settings) | `liveAdapter.test.ts` 5 → 8 |
| `src/adapters/liveMapping.ts` | add `RunGroup`, `RunGroupIndex`, `runGroupIndex`; `mapSummary` comment corrected (no code changed) | `liveMapping.test.ts` 53 → 57 |
| `src/domain/assumptions.ts` | extend (no signature changed): `ASSUMPTION_COLUMNS`, `AssumptionColumn`, `AssumptionForm`, `FormCell`, `FormCheck`, `ROLE_MAX` 80, `parseMoneyInput`, `parseSlaInput`, `formOf`, `draftOf` | `assumptions.test.ts` 29 → 57 |
| `src/ui/settings/AssumptionsSection.tsx` | new, 178 lines | `AssumptionsSection.test.tsx` new, 8 |
| `src/ui/settings/messages.ts` | new: `ASSUME` (vi + en) | covered by `codeHealth.test.ts` |
| `src/ui/SettingsPanel.tsx` | mount `<AssumptionsSection />` after the mode section; the endpoint list now reads `LIVE_ENDPOINTS` (adds `/bff/api/v2/runs`, `/bff/api/approvals`, so the list says what Live really reads) | `ui/charts/panels.test.tsx` unchanged, green |
| `e2e/live-feed.spec.ts` | new, 2 tests (fake BFF via `page.route`) | |
| `e2e/assumptions.spec.ts` | new, 3 tests | |

Test count added: +116 unit (28 + 4 + 3 + 32 + 9 + 32 + 8) and 5 e2e. `AssumptionsSection.test.tsx` sits beside its component (the row lists the folder's two source files; the test follows the repo's "+ tests" convention).

## Contracts (shapes)

```ts
// src/adapters/liveRuns.ts — GET /v2/runs (services/api/routes_v2_runs.py, envelope { items, page, page_size, total }, newest started_at first)
readRuns(getJson, groups: RunGroupIndex, now) → Promise<RunsRead>
  // pages 1..10 of 100; stops when a page is short or page × 100 ≥ total. Page 1 failing (HTTP/network/shape) throws;
  // a later page failing keeps what was read.
RunsRead { items: WorkItem[]; historyFrom: number | null /* null = whole list read */; unknownStatuses: Record<string, number> }
workStatusOfRun(status) → WorkStatus | null
  // pending|queued → queued · running → running · awaiting_approval → waiting_approval · awaiting_login → waiting_login
  // succeeded|success → done · failed|partially_failed|cancelled|degraded → failed · anything else → null (run left out, counted)
mapRun(run, groups) → WorkItem | null
  // id run_id · workflowId · groupId/workerIds via the workflow · createdAt = created_at ?? started_at · finishedAt only when done/failed
parseTime(v) → ms | null   // ISO 8601 with Z or ±hh:mm only; a time without a zone is null, never read as local time

// src/adapters/liveApprovals.ts — GET /approvals?status=pending (services/api/routes_approvals.py, flat array)
readApprovals(getJson) → Promise<PortalApproval[]>   // throws on bad shape; keeps status === "pending"
withApprovals(items, approvals) → WorkItem[]
  // run not finished ⇒ status waiting_approval, waitingSince = oldest pending created_at (null ⇒ wait N/A),
  // approverRole = { vi: role, en: role } | null (role only, never a name); run not read ⇒ own item, groupId null;
  // done/failed run ⇒ unchanged

// src/adapters/liveFeed.ts
ALWAYS_MISSING = ["slaTargets", "delayRates", "teamCost", "setupCost", "waitData"]
missingOf({ runs, approvals, summary, stream }) → Set<FeedField>   // ALWAYS_MISSING + each field not read / failed / stream not open
buildLiveFeed(reads, asOf) → WorkFeed   // mode "live", assumptions null (selectFeed applies the table)
applyRunEvent(items, env, groups, receivedAt) → items (same array when nothing changes)
  // only run.*: created / login_resolved / resumed → running; run.<status> → workStatusOfRun(status);
  // time = env.ts (parseTime) ?? receivedAt; done/failed set finishedAt; waiting_* set waitingSince; a never-seen run is
  // only added on run.created
startLiveFeed({ getJson, groups, now, publish, summary, onUnknownStatus? }) → { refresh(), onEvent(env), setStream(open), dispose() }
  // reads at once, then 30 s after each read ends (never overlapping); events seen during a read are applied again on its
  // result; asOf = time of the last change; a failed read ⇒ that field missing and its items gone (no stale numbers)

// src/adapters/liveMapping.ts
runGroupIndex(workers: Pick<Worker, "id" | "department">[], index: WorkflowIndex) → Map<workflowId, { workerIds; groupId: DepartmentId | null }>
  // workers of different departments on one workflow ⇒ groupId null

// src/adapters/liveAdapter.ts
LIVE_ENDPOINTS = ["/bff/api/workers", "/bff/api/metrics/value/summary", "/bff/api/runs/stream", "/bff/api/v2/runs", "/bff/api/approvals"]
// session: workers → summary → startLiveFeed (→ useStore.getState().setLiveFeed) → SSE; stream "open" when its response is ok,
// "dropped" on retry or a fatal 4xx. Feed read errors never change live.state.

// src/domain/assumptions.ts (added, pure)
ASSUMPTION_COLUMNS = ["slaTarget", "delayRatePerHourUsd", "teamCostUsdPerMonth"]
AssumptionForm { enteredByRole: string; cells: Record<AssumptionColumn, Partial<Record<DepartmentId, string>>>; setupCostUsdPerWorker: string }
parseMoneyInput(raw) → number | null | "invalid"   // /^\d{1,12}(\.\d{1,2})?$/ ; "" ⇒ null ; "42,5", "1.000", "-5", "$40", "1e3" ⇒ invalid
parseSlaInput(raw) → "HH:mm" | null | "invalid"
formOf(set | null) → AssumptionForm
draftOf(form) → { draft: AssumptionDraft | null; invalid: FormCell[] }   // FormCell = "<column>.<dept>" | "setupCostUsdPerWorker" | "enteredByRole"
```

Settings UI (`data-testid`): `assumptions-section`, `assumptions-demo-note` (Demo only), `assumptions-corrupt`, `assumptions-current` / `assumptions-current-label` (the shared `assumedLabel`), `assumptions-saved`, `assumptions-editor` (a `<details>`, closed by default), `assumptions-form`, `assumption-<column>-<dept>`, `assumption-setupCostUsdPerWorker`, `assumption-enteredByRole`, `assumptions-invalid`, `assumptions-save`, `assumptions-history`, `assumptions-version-<n>`; picking a version is the button named "Dùng bản n".

## Formulas with a worked example

Live at 10:00 Vietnam time, roster: worker `w-fin` (org unit "Tài chính" → finance) owns `wf_fin`. The platform returns run `run-b` (`wf_fin`, `awaiting_approval`, started 09:20+07:00) and a pending approval on it created 09:30+07:00 with `approver_role` "Kế toán trưởng".
- `mapRun` ⇒ `{ id: "run-b", groupId: "finance", status: "waiting_approval", createdAt: 09:20, startedAt: 09:20 }`; `withApprovals` ⇒ `waitingSince` 09:30, approver "Kế toán trưởng".
- `waitsOf(feed, 10:00)` (T-9) ⇒ one approval wait of 30 min.
- No table: `delayRates` is in `missing`, `delayRateOf` ⇒ null ⇒ cost of waiting **N/A**.
- Table version 1 with finance $42.50/h: `selectFeed` ⇒ `applyAssumptions` takes `delayRates` out of `missing`; cost of waiting = 0.5 h × $42.50 = **$21.25**, provenance "assumed", tag "theo giả định · bản 1 · 2026-11-08".

Arrival rate: history complete (`historyFrom` null), 3 runs with `started_at` in the last 60 min ⇒ λ = 3 / 1 h = **3 /h**. A platform with 1,005 runs ⇒ 10 pages read, `historyFrom` = `started_at` of the 1,000th run read; if that is 40 min ago, signals shorten W to 40 min, so 3 arrivals ⇒ 3 / (40/60) h = **4.5 /h** (never counted over time that was not read).

Run event between reads: `run.succeeded` for `run-a` with `ts` 10:01 ⇒ `status` done, `finishedAt` 10:01, `asOf` the time it arrived; the next 30 s read replaces the items with the platform's, and an event seen during that read is applied again on top.

Money cell: "1250.00" ⇒ $1,250; "1.000" ⇒ invalid (three decimals: the Vietnamese way of writing one thousand, never read as $1); "42,5" ⇒ invalid (comma). Save stays disabled until every cell reads.

## Autonomous decisions (G1; for the orchestrator to copy into spec §Design, I did not edit §Design)

1. **Arrival time = `created_at`, else `started_at`.** `run_brief` returns `created_at` from the row, but `runs` has no such column today; `services/runtime/store.py::create_run` is the only writer of `runs` and stamps `started_at` at insert (status "running"). So `started_at` is the arrival, not a guess; neither ⇒ null, left out of λ.
2. **Times need a zone.** An ISO time without `Z`/offset is null (the platform writes tz-aware times in Asia/Ho_Chi_Minh); reading it as browser-local time could shift by hours silently.
3. **Unknown run status ⇒ left out and reported** (`unknownStatuses`, one `console.warn` per value per session), never mapped to a near status. `degraded` and `cancelled` count as failed (terminal, not a success; `degraded` is "Dừng có lý do" on the portal), the same as the worker animation's `stateForEvent`.
4. **A workflow shared by workers of different departments ⇒ department not known** (groupId null; the company row still counts it), never the first worker's.
5. **Approvals read as `?status=pending` only.** The feed has no field for decided approvals, so reading them would be unused data; approval capacity stays N/A in Live as the field table says. Several pending on one run ⇒ the oldest `created_at`; a stale pending approval on a finished run changes nothing; one on a run not read becomes its own item with no department.
6. **A failed read is N/A, not stale.** The field goes to `missing` and its items are dropped until the next good read; the connection state does not change (the spec's "lỗi ⇒ N/A" per field). Page 1 of runs failing marks `runs` missing; a later page failing keeps the pages read and cuts the history there (`historyFrom`).
7. **Stream open = its response arrived ok;** dropped on retry or a fatal 4xx. A frame arriving also marks it open. Keep-alive comments do not count, so an idle but connected stream stays open.
8. **SSE events update items between reads;** `run.created` is the only event that adds a run (later events of an unseen run wait for the next read, which has its real times). Events seen during a read are replayed on its result (capped at 1,000) so a finish is not lost to a read that started before it.
9. **Money input:** plain digits, a dot, at most 2 decimals. This rejects "1.000" and "42,5", the two ways a Vietnamese reader writes 1,000 and 42.5, instead of silently reading them as $1 and invalid. SLA uses a native time input (the browser only gives "HH:mm" or ""); a half-typed time is empty, i.e. N/A, visible in the table.
10. **The form sits in a closed `<details>`** ("Nhập bảng") so the Settings panel does not grow by nine rows; the current version's tag, the Demo note and the corrupt line stay outside it, always visible. In Demo the section is the same (saving works and changes nothing on screen, R-32), with the note "Demo dùng số kịch bản".
11. **The Settings endpoint list** now comes from `LIVE_ENDPOINTS`, so adding a read cannot leave the disclosure stale. Permissions are unchanged: `/v2/runs` and `/approvals` need only a signed-in user (`current_principal`, no `require_permission`).

## Cross-row notes (not changed)

| What | Where | Owner |
|---|---|---|
| The R-32 e2e "Live empty table ⇒ N/A in cost of waiting, Cost lens, payback, SLA risk" needs those screens; T-11 proves the feed side (`missing`, `delayRateOf`/`slaTargetsOf` null, unit + e2e on `liveFeed`). Each R3-2 row should add its own N/A assertion with `e2e/live-feed.spec.ts`'s fake BFF pattern. | `e2e/{xray,whatif,watch,ask}.spec.ts` | T-13, T-14, T-16, T-17 |
| `live.state` goes to "connecting / reconnecting" while the SSE loop retries and only returns to "connected" on the next frame (existing behaviour); an idle stream that reconnected shows "Đang kết nối" until an event arrives. The feed's `stream` field is exact; the header chip is not. | `liveAdapter.ts` `onConnection` | a later Live pass (T-18) |

`liveMapping.ts`: the `mapSummary` comment still said a platform null "maps to 0" although the code keeps null; comment corrected (doc drift in a file of this row, G1.10).

## Freshness (G3)
No dependency added or changed. Playwright 1.64.1 `page.route` / `route.fulfill` and `request.postData()` are the current, non-deprecated APIs.


---

# LIVEFIX — Live degrades per source, never fails the whole session (P1)

> Date: 2026-11-08 · Machine: Windows, Intel UHD 630 · No commit, no push. Rules: G0 invariant 4 (fail-loud or degrade-to-resolvable), G4.3 (bug procedure).

## Bug (G4.3)

| | |
|---|---|
| Failure | A signed-in user without a finance role opens Live and gets `live.state = "error"` / `forbidden`: no office at all. |
| Root | `liveAdapter.ts` read the summary inline and threw on any non-2xx (`GET /metrics/value/summary` needs `metrics.read`, finance roles only: `services/api/routes_metrics.py:129-144`, `permissions.py:164`). The stream's 4xx was `onFatal` → `fail()` too (`/runs/stream` needs `sse.run`: `routes_streams.py:113-123`, `permissions.py:201`). Roster: `limit=50`, first page only (`next_cursor` ignored). |
| Why not caught before | R3-1 tests only covered 403 on runs / approvals (already N/A); the 403 on the summary was asserted as the *expected* error (`liveAdapter.test.ts` "403 on the summary ⇒ error"), i.e. the test encoded the bug. The office is about to be opened to every logged-in user, so non-finance users are now the normal case. |
| Layer / fix | Context (Live adapter) + Validation (boundary failure classes): one place classifies a failure and every source applies the same policy. Not a per-endpoint `if`. |

## Policy (one table, `src/adapters/liveSources.ts`)

| Failure | Class (`failureOf`) | Effect |
|---|---|---|
| 401 on any source | `unauthorized` | Session ends as `live.state = "error"`, code `unauthorized` (the existing login flow); every read and timer stops. |
| 403 | `forbidden` | That source is N/A with the reason "Không có quyền xem …" / "No permission to view …"; **not asked again this session**; the other sources keep working. |
| network, 5xx, 408, 429 | `transient` | N/A + retry with exponential backoff and jitter: 1 s, 2 s, 4 s … (summary ≤ 60 s, roster ≤ 15 s, runs/approvals ≤ the 30 s period). A success clears the reason. |
| other 4xx, body not JSON, wrong shape | `permanent` | N/A ("Chưa đọc được …"), no fast retry (runs/approvals still follow the 30 s period). A malformed **roster** stays fail-loud (`bad_payload`). |

Never fabricated: a source that is not read leaves its fields in `feed.missing` / `liveSummary` null; there is no stale value and no zero.

| Source | 403 | 5xx / network |
|---|---|---|
| roster `/workers` | empty office (`workers = []`), runs/approvals/summary/stream still read, reason "danh sách nhân sự" | `live.state = "error"` (`http_503`/`network`) while it retries; the office comes up when it reads |
| summary | `liveSummary` null, `summary` ∈ `missing`, KPI cost reads N/A | N/A, retried until it reads (independent of the feed: the feed no longer waits for it) |
| runs / approvals | field in `missing`; the other keeps its period; not asked again | field in `missing`; retried after 0.5–1 s, 1–2 s … |
| stream | `stream` ∈ `missing`, no live events, the 30 s reads carry the office; not retried | `subscribeSse` backoff (existing), reason shown while it retries |

## Roster paging

`/workers?limit=50`, then `&cursor=<next_cursor>` (URL-encoded) until `next_cursor` is null: at most `WORKERS_MAX_PAGES = 10` pages (500 people). Page 1 is retried while the platform is down; a later page gets 3 attempts, then the people already read are kept. Hitting the cap, a failing later page, or a cursor that does not advance ⇒ issue `workers: "partial"` ("Chỉ đọc được một phần danh sách nhân sự"), never a silent cut. Duplicate `worker_id`s across pages are dropped.

## Files

| File | Change | Tests |
|---|---|---|
| `src/adapters/liveSources.ts` | new: `LiveSource`, `SourceIssue`, `useLiveSources` (zustand: `issues`, `report`, `reset`), `issueText` / `issueRows` / `SOURCE_MSG` (vi + en), `failureOf`, `issueOf`, `retryDelayMs`, `sleep`, `retryTransient` | `liveSources.test.ts` new, 24 |
| `src/adapters/liveFeed.ts` | per-source `readSource` (403 ⇒ refused set, 401 ⇒ `onUnauthorized` + stop, transient ⇒ backoff delay), `setSummary`, deps `onHealth` / `onUnauthorized` / `jitter` | `liveFeed.test.ts` 32 → 49 |
| `src/adapters/liveAdapter.ts` | `readRoster` (cursor paging, `WORKERS_PAGE_SIZE`, `WORKERS_MAX_PAGES`), `readSummary` (own retry loop, no longer blocks), stream `onFatal` 401 ⇒ session error / other ⇒ N/A, `fail()` now stops every read, reasons reported to `useLiveSources` and reset on dispose | `liveAdapter.test.ts` 8 → 28 (the "403 on the summary ⇒ error" test is replaced by its opposite, G4.3 step 4: it asserted the bug) |
| `src/ui/shell/LiveSourceNotice.tsx` | new: `LiveSourceNotice` (header chip: the reason, or "Một số số liệu chưa xem được (n)"), `LiveSourceList` (Settings, one line per reason) | e2e |
| `src/ui/shell/Header.tsx` | mounts `<LiveSourceNotice />` beside the live badge (3 lines) | e2e |
| `src/ui/SettingsPanel.tsx` | mounts `<LiveSourceList />` under the connection line; "Quyền cần có" → "Quyền để xem đầy đủ (thiếu quyền nào, phần đó hiện N/A)" (the permissions are no longer all required) | e2e |
| `README.md` | Live Mode paragraph: pages, per-source degradation | |
| `e2e/live-feed.spec.ts` | `fakeBff` gains `flaky` (503 for the first N calls); +2 tests (below) | |

The two files outside the stated list (`Header.tsx`, `SettingsPanel.tsx`, one new `LiveSourceNotice.tsx`) are the smallest place a "visible, calm reason" can live; no existing logic in them changed.

## Tests (red without the fix)

Mutation check, each reverted after: summary failure fatal again ⇒ 3 red; stream 4xx fatal again ⇒ 2 red; `WORKERS_MAX_PAGES = 1` ⇒ 3 red; refused source re-read ⇒ 2 red; no fast retry ⇒ 6 red.
- Unit per source × status: summary 403 / 401 / 503 / network / 404; roster 403 / 401 / 503 / malformed / paging / cap / non-advancing cursor / later page failing; runs 403 / 401 / 5xx; approvals 403 / 401 / 502; stream 403 / 401 / 503; a user with 403 on summary and stream; `failureOf` for 12 inputs; backoff numbers; abort during a wait; vi + en reason text.
- e2e (fake BFF): "a user without the finance rights (403 on summary and event stream) still sees the office": roster in, `run-a` running, `run-b` waiting for approval with its wait time and approver role, `liveSummary` null, `missing` = the five always-missing + `stream` + `summary`, `kpi-cost-value` reads N/A, the badge is not an error, header chip says "(2)", Settings lists both reasons in vi and en (language switch), summary and stream each asked **once**, GET only, no page error. "the summary being down (503)": N/A + reason, then retried (3 calls) and the figure arrives without a reload and the reason goes away.

## Gates (in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 (e2e is outside the eslint config, as before) |
| `npx vitest run --maxWorkers=4` | 143 files, 2234 passed. With the default worker count, other workers' parallel runs on this machine caused V8 out-of-memory crashes in some workers and one 5 s timeout in `rosterRenders.test.tsx` (passes alone in 2 s; unrelated to these files); the capped run is clean |
| `npx playwright test e2e/live-feed.spec.ts e2e/assumptions.spec.ts --workers=1` | 7/7 (GPU lane). One earlier run had 2 reds (`app-shell` not found after switching to Live, and a refused connection to the dev server): the dev server on port 5290 is shared with the other workers' e2e runs; both tests pass on rerun and in the next full run |

## Autonomous decisions

1. **A 403 source is not asked again in the session.** Permissions change with a new login, not within a session; re-asking every 30 s only adds noisy 403s to the audit log. Reload/re-enter Live to re-check.
2. **Roster 403 ⇒ an empty office** rather than an error: runs and approvals are still useful (department just unknown) and nothing is invented. A 5xx/network roster keeps `live.state = "error"` while retrying, because without a roster there is no office.
3. **401 stays the existing behaviour** (`live.state = "error"`, `unauthorized`; the portal gate at boot sends to login). I did not add a mid-session redirect: that is a change to the gate (`session.ts`), outside this row. Now, though, a 401 on *any* source ends the session cleanly (before, a 401 on the feed or stream left timers running).
4. **The reason is shown in the header chip and Settings, not in the KPI tile hint:** `KpiBar.tsx` is another slice's file and already reads N/A for a null summary.
5. **A stream that closes cleanly shows "Chưa đọc được luồng sự kiện trực tiếp" until the next connection answers.** True to what the user sees (no live events in that moment); it clears when the response arrives.

## Not changed / for other rows

| What | Where |
|---|---|
| `live.state` still reads "Đang kết nối" after a stream reconnect until the next frame (existing cross-row note) | `liveAdapter.ts` `onConnection` |
| `summary` is read once per session (as before); a transient failure now retries, but a value that changed later is not re-read | a later Live pass |
| Mid-session 401 does not redirect to the login | `session.ts` / App |

---

## LIVEFIX-2 — a mid-session 401 goes to the login redirect (supersedes decision 3 and the last "Not changed" row above)

- **Behaviour:** a 401 from any Live source (roster, summary, runs, approvals, stream), after boot, now calls `redirectToLogin()` (new, `src/adapters/session.ts`): `location.replace("/login?next=<current path>")`, through the same `returnPath` / `loginUrl` as the boot gate. `returnPath` keeps `next` an internal path under the app base (anything else, including `//host/…`, returns to the app root); the BFF re-checks it with `safeNextPath`. It is not the error state: `live.state` is no longer set to `error`/`unauthorized` for a 401. All reads and timers stop first. Other fatal causes (malformed roster) keep the error state. Demo Mode never reads the platform, so it never redirects.
- **Wiring:** `liveAdapter.ts` `fail()` classifies with `failureOf`; `LiveSessionDeps.onUnauthorized` (default `redirectToLogin`) is the seam tests use.
- **Tests:** `session.test.ts` +3 (`redirectToLogin`: target, open-redirect guard incl. `//evil.example/…`, same URL as the boot gate); `liveAdapter.test.ts` 28 → 31 (the five 401 tests now expect the redirect and no error state; new: 401 on the second 30 s read lands on `/login?next=%2Fliving-enterprise%2Feconomy%3Fa%3D1` once and the reads stop; default handler is `redirectToLogin`; Demo never calls it). Reverting `fail()` to the old behaviour turns 7 of them red.
- **e2e (`live-feed.spec.ts`, fake BFF `expire`):** `/v2/runs` answers 401 after its first read ⇒ the page ends on `/login?next=%2Fsettings` (the portal login is stubbed with `page.route`) with exactly 2 reads; Demo Mode on the same fake BFF stays on `/settings` and sends no `/bff/` request.
- **Gates:** `tsc` 0 · `eslint src --max-warnings=0` 0 · `vitest run --maxWorkers=4` 144 files, 2242 passed · `playwright e2e/live-feed.spec.ts e2e/assumptions.spec.ts --workers=1` 9/9.
- **Note:** in `npm run dev` the Vite server has no portal `/login`, so a 401 there lands on the SPA fallback; in the portal build `/login` is the portal's.
