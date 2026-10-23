# teach-compose-v2 — Stage 7 · p7 (T-23 Portal lesson UI)

> Spec `docs/specs/teach-compose-v2.html` (R-17…R-23, R-26, R-28, R-31, R-33; D-22, D-26, D-29,
> D-32, D-35, D-36). Worktree `tmp/wt-golden`. **Not committed. No kind.** Coded against the
> T-16/T-29 contract (`teach-skill-loop.schema.json` → generated TS). T-22 routes do not exist yet.

## Files (all inside the p7 FILES TO WRITE row)

| File | LOC | Role |
|---|---|---|
| `services/ui-v2/src/lib/teachLessonApi.ts` (new) | 297 | Hand copy of the LoopView contract + client for `/teach/{id}/lesson…`, `lessonErrorCode`, `isLessonStale` |
| `components/teach/teachLessonReducer.ts` (new) | 97 | Sub-reducer `LESSON_*` (pure) |
| `components/teach/teachReducer.ts` (composed) | 417 → 442 | `lesson` field; `LESSON_*` delegated; `HYDRATE` newer `draft_version` ⇒ lesson reload; `LIVE_DRAFT_STALE` ⇒ lesson reload; `TURN_DONE`/`ASK_USER` on a lesson session ⇒ lesson reload |
| `components/teach/teachLessonModel.ts` (new) | 257 | Pure: copy for every contract enum + error codes, `lockKind`, `canAdvance`, `irEdges`, `layoutGraph` (layered, deterministic), `wiringUnlocks`, `routeReplyText`, formatters |
| `TeachLessonPanel.tsx` | 179 | Container: `useQuery(["teach","lesson",sid])` → `LESSON_HYDRATE`; one `useMutation`, result → `setQueryData` (same hydrate path); 409 stale ⇒ `LESSON_STALE` |
| `TeachSkillCard.tsx` · `TeachSkillTestTable.tsx` · `TeachWiringPanel.tsx` · `TeachProcessGraph.tsx` · `TeachExamPanel.tsx` · `TeachRouteConfirm.tsx` | 109 · 74 · 87 · 118 · 112 · 73 | Presentational (all ≤ 300) |
| 9 test files (`*.test.ts(x)` next to each) | — | see Tests |
| `docs/guide/user-guide.html` (VN) · `docs/guide/agentops-user-guide.html` (EN) | — | New subsection `#teach-lesson` / `#s3-teach-lesson` (+ VN TOC link) |

## Contract used by the FE (T-22 must match; request R1)

All routes have no `/api` prefix and the FE calls them via `call()` (`/bff/api` base). **Every route
returns the full LoopView** (`TeachSkillLoop`), flat or in `{data}`. A wrong shape is rejected by
`asLoopView`, which fails loud.

| FE call | Route | Body |
|---|---|---|
| `get` | `GET /teach/{id}/lesson` | — ; **404 ⇒ "not a lesson session"** (v1/v2): the panel renders nothing |
| `next` | `POST /teach/{id}/lesson/next` | `{expect_version}` |
| `test` | `POST …/lesson/skills/{element_id}/test` | `{}` |
| `lock` | `POST …/skills/{element_id}/lock` | `{test_digest, expect_version}` |
| `unlock` | `POST …/skills/{element_id}/unlock` | `{expect_version}` (also used for `pending_unlock` confirm) |
| `proposeWiring` | `POST …/lesson/wiring` | `{text: string \| null}` (null = Tím proposes); returns LoopView with `wiring` |
| `confirmWiring` | `POST …/lesson/wiring/confirm` | `{proposal_digest, expect_version}` |
| `exam` | `POST /v2/setup/uploads` (file only, **no session_id**, so the file is not bound as a sample) then `POST …/lesson/exam` | `{expected_upload_id, keys: string[]}` |

- The error code is read by structure from `code`, `errors[].code`, `detail.code` or `detail.error`.
- `DRAFT_VERSION_STALE` (409) ⇒ reload + message.
- `SKILL_TEST_STALE` ⇒ copy + reload.
- These codes have Vietnamese copy in `teachLessonModel.LESSON_ERROR_COPY`: `SKILL_LOCKED`, `LOCKED_ELEMENT_TOUCHED`, `SKILL_NOT_LOCKABLE`, `IR_UNGROUNDED`, `CONTEXT_BUDGET_EXCEEDED`, `EXAM_DAG_NOT_RUNNABLE`, `EXAM_OUTPUT_AMBIGUOUS`, `EXAM_REQUIRED`.
- Any other error goes through `formatApiError`.

## Decisions (AD-P7-*)

- **AD-P7-1:** ui-v2 does not import `contracts/generated/ts`, because the Docker image builds only `services/ui-v2`.
  - The types are therefore a hand copy, guarded by `teachLessonApi.test.ts`. It parses the generated `schemas.ts`, then checks 9 enums and the field names of 11 interfaces. This follows the same pattern as `teachPendingModel.test.tsx` / `labels.test.ts`.
- **AD-P7-2:** a single hydrate path. Every action result is written to the query cache (`setQueryData`), and an effect sends it to `LESSON_HYDRATE`.
  - The reducer drops a LoopView whose `draft_version` is older than the one it already holds, so a slow GET never overwrites a newer result.
  - `isPending` comes from TanStack Query (data-fetch state). It is not a new `useState`.
- **AD-P7-3:** the lesson reloads on four triggers:
  - `TURN_DONE`/`ASK_USER`, because corrections go through chat (R-21) and `chat_worker_v2` edits the loop server-side;
  - a draft `HYDRATE` with a newer `draft_version`;
  - `LIVE_DRAFT_STALE`;
  - a 409 from any lesson door.
- **AD-P7-4:** `pending_route` confirmation **sends a chat message `"Bước <letter>"`** through `onSay`. A deterministic letter reference is `explicit` for `refs.resolve`. D-29 has no route-confirm endpoint, so T-22/T-34 must treat this turn as confirming the pending route (request R2).
  - `pending_unlock` confirmation = the Portal `unlock` click (D-35). The server then applies the waiting correction.
- **AD-P7-5:** "Sang bước kế tiếp" (`next`) is shown only when the cursor skill is `locked` (or the phase is `plan`). The FE works whether or not T-22's `lock` auto-advances.
- **AD-P7-6:** `no_effect` is locked through an explicit button, "Xác nhận mẫu không có dòng bị ảnh hưởng — khoá" (R-20). It uses the same `lock` route; the click is the teacher's confirmation.
- **AD-P7-7:** wiring/exam forms are uncontrolled (`FormData` / `input.files` on submit), so INV-1 is unchanged and no `useState` is added (`teachInv1.test.ts` is untouched and green).
  - The exam file input carries no `required`: jsdom constraint validation blocks the submit. The handler guards an empty file.
- **AD-P7-8:** the wiring panel shows when phase ∈ {wiring, exam, ready} or every skill is locked.
  - The exam panel shows when phase ∈ {exam, ready} or the wiring is confirmed.
  - `wiringUnlocks` compares the proposed inputs per locked skill against the current IR edges (the explanation inputs) and names the letters on the confirm button.
- **AD-P7-9:** the "Xem lại D" exam suspect button only selects the card. It never unlocks (OQ-12 proposal).

## Tests (real numbers)

- `cd services/ui-v2 && npm run check:fe`: lint, tokens (violations=0), `tsc`, `check:e2e`. **All pass.**
- `npm run test`: **150 files, 1325 tests passed** (new: 9 files, 106 tests).
- Lesson + teach dir only: 31 files / 313 passed.
- Red-when-reverted, run by hand:
  - removing `setQueryData` ⇒ the lock test goes red;
  - removing `lessonAfterTurn` ⇒ the turn-reload test goes red.
- Each test file header names what goes red.
- What the tests cover:
  - INV-2: a grep test caps the input fields per lesson component (wiring 1, exam 2, others 0) and asserts no `operations|params`.
  - R-28: a grep finds no `localStorage|sessionStorage|indexedDB` access in any lesson file.
  - Resume test: two mounts, each with a fresh QueryClient and a fresh reducer, show the same cursor chip, open question and locked nodes.
  - Two-device test: 409 `DRAFT_VERSION_STALE` ⇒ message + refetch + new view.
- `secret-scan.sh` on every changed file: **CLEAN (0/0/0)**.
- `lint-guardrails.sh`: PASSED WITH WARNINGS (pre-existing), **0 BLOCK**.
- Context7: `/tanstack/query` v5 `useMutation` / `useQuery` (`retry`, `setQueryData`, `invalidateQueries`) matches the installed `@tanstack/react-query ^5.104.5`. Icons were checked against the installed lucide d.ts (`CirclePlay`, not the old `PlayCircle`).

## REQUESTS (orchestrator)

- **R1 (T-22):** implement the routes and bodies in the table above. Every lesson door returns the LoopView, and `GET /lesson` on a non-v3 session returns **404**. Map `LOCKED_ELEMENT_TOUCHED` → 409 `SKILL_LOCKED` (D-35) with the code in `errors[].code`. The FE also accepts `detail.error`.
- **R2 (T-22/T-34):** while `loop.pending_route` is set, a teacher turn that is a lone letter reference ("Bước C") confirms that candidate (`classifier_confirmed`). This is how `TeachRouteConfirm` buttons answer.
- **R3 (mount, file not in my row; `pages/TeachWorkflow.tsx`):** add the panel to the right column above `<TeachDraftPanel>`: `<TeachLessonPanel sessionId={sessionId ?? state.sessionId} lesson={state.lesson} dispatch={teach.dispatch} onSay={teach.sendMessage} chatBusy={state.sending} />`. It renders nothing for v1/v2 sessions (404). Until this lands the panel is **not visible** (scope ❌ "wired" until R3).
- **R4 (T-25):** the Playwright lane can use these hooks: `data-testid` = `lesson-panel` (`data-phase`), `route-chip` (`data-cursor-letter`), `skill-card` (`data-skill-letter`, `data-skill-state`), `skill-test` (`data-test-result`), `wiring-proposal`, `exam-result` (`data-exam-result`, `data-exam-current`), `process-graph` (`[data-node]`, `[data-edge]`), `pending-route`, `pending-unlock`.

## Debt (orchestrator → ledger)

| Sev | Area | Description |
|---|---|---|
| P3 | ui | `focusChat` + `CHAT_INPUT_ID` is now duplicated in `TeachStepItem.tsx` and `TeachSkillCard.tsx`. Extract it to one helper (e.g. export it from `TeachChatPanel`) |
| P3 | ui | Hand-copied LoopView types (AD-P7-1). Revisit if ui-v2 ever builds with `contracts/` in its context |
| P3 | ui | Exam key columns are free text. OQ-13 (Tím proposes unique columns) is not implemented and stays open for B |

## Scope

| Deliverable (T-23) | Status |
|---|---|
| Sub-reducer composed into `teachReducer.ts` (INV-1) | ✅ |
| Skill cards proposed/testing/locked + `stale_reason` | ✅ |
| Before/after table + per-row reasons; `explain_mismatch` withholds them | ✅ |
| Wiring step + unlock list | ✅ |
| SVG layered graph from IR edges | ✅ |
| Exam panel (upload, keys, suspects) | ✅ |
| Route chip + route confirm + unlock confirm | ✅ |
| Resume from server state; 409 ⇒ re-hydrate; no Web Storage | ✅ (unit/integration) |
| VN + EN guides | ✅ |
| Wired into the page | ❌ until R3 (file outside the p7 row) |
| E2E | T-25 (needs T-22) |
