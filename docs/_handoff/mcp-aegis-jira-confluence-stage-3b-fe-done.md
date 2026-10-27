# mcp-aegis-jira-confluence — Stage 3b FE done (R-13 polish, Portal `services/ui-v2`)

> Spec `docs/specs/mcp-aegis-jira-confluence.html` R-13 · reads `…-stage-3-done.md` §7 (P2/P3 findings)
> 2026-10-27 · branch `docs/mcp-aegis-jira-confluence` · not committed · FE only (no backend, packs, e2e, team-test guide).

## §13.1 position

- Harness: **Validation/UX** — the run page and the inbox show the platform's own sentence and one action, not machine codes.
- Canonical paths reused: `lib/approvalsApi.ts` (typed task model), `lib/mcpCredentialsApi.ts` + `credentialKeys.mine()` (the same query as
  "Kết nối của tôi", so the cache is shared), `lib/nav.ts` `NAV_ITEMS` (button label for a non-PAT in-app target), `useNavigate`,
  `lib/labels.ts` (zero-jargon helpers), `RunSummaryNumbers`/`RunSummaryCard`, `AuditTimeline` + `lib/auditApi.ts`.
- No new page, nav item, endpoint or flag. Semantic tokens only. All `.tsx` ≤ 300 LOC (Tasks 180, TaskActionCard 75, RunResult 123, CredentialRegisterForm 118).

## Items

| # | Before | After | Files |
|---|---|---|---|
| 1 (P2) | `/tasks` "Cần đăng ký PAT Jira" card showed an input "Đăng nhập hệ thống *", a raw chip `login_required` and a "Gửi" button | **Action card**: title + the platform's sentence + chip "Cần đăng nhập / kết nối" + ONE primary button **"Đăng ký PAT Jira"** → `navigate("/my-connections?system=jira")`. No input, no "Gửi", no raw code. Generic rule (data-driven, no system name in code): a task with a `session_login` field whose `target_url` is an in-app path (`/…`, not `//…`) is an action task; `source_system = mcp-pat:<system>` ⇒ label "Đăng ký PAT <display_name>" (display name from `GET /mcp/credentials` `servers[]`, matched by `credential_system`/`server_key`; fallback = the system key) and `?system=<system>`. No `source_system` ⇒ "Mở Kết nối của tôi" (nav label) to the bare path. External target (portal login) keeps today's form. **Kết nối của tôi** now reads `?system=`: preselects the matching system in "Hệ thống" and focuses the PAT field (focus management) | `lib/approvalsApi.ts` (`taskAction`, `PAT_WAIT_PREFIX`, `TaskAction`, `HumanTask.source_system?`, `HumanTaskField.target_url?`, label `login_required`), NEW `components/approvals/TaskActionCard.tsx` (`TaskHeader` shared with the form card, `TaskActionCard`, `taskActionLabel`), `pages/Tasks.tsx`, `pages/MyConnections.tsx`, `components/connections/CredentialRegisterForm.tsx` (`initialSystem`) |
| 2 (P2) | "Tóm tắt kết quả" was an empty card on SR-10.1 runs (`counts: {}`, `narrative_status: none`); log lines were `run_result narrative_status=none`, `error=[?:fetch] Anh/chị …`, and most v3 run events had no label (raw `step.succeeded`, `tool.call.succeeded`, …); the failed note showed `McpCallActivityError: …` | Empty summary ⇒ the card says the status + steps done, e.g. "Hoàn thành — 9/9 bước đã xong. Quy trình này không có bảng số liệu; diễn biến từng bước ở mục Nhật ký bên dưới." (counted from `run.steps`, no business inference); a summary with content is unchanged. Timeline: Vietnamese labels for the v3 run lifecycle (`run.succeeded/running/degraded/partially_failed/awaiting_approval/awaiting_login/login_resolved/handoff`, `run_result`, `step.started/succeeded/failed`, `tool.call.succeeded/failed`, `approval.created`, `artifact.created/downloaded`); an event whose payload has a string `error` shows that sentence (plain text, wrapped) instead of `k=v`; `narrative_status` is no longer printed. The run page's failed / awaiting_login / degraded notes drop the machine prefix (`[op:kind] `, `XxxError: `) via one helper `readableRunMessage` | `lib/labels.ts` (`readableRunMessage`, `runProgressNote`), `lib/teachRunResultApi.ts` (`summaryHasContent`), `components/runs/RunSummaryCard.tsx` (`emptyNote`), `pages/RunResult.tsx`, `lib/auditApi.ts` (labels, `payloadSentence`, noise key), `components/audit/AuditTimeline.tsx` |
| 3 (P3) | Chat reply "em cần thêm: issue_key, project_key, …" | **NOT an FE change — needs backend.** The sentence is server text: `services/api/_intent_chat.py::_missing_inputs` builds `f"… em cần thêm: {', '.join(plan.missing)}. …"`; the FE only prints `done.reply`. Fix home (backend owner): map each key through `context["definition"]["inputs"]` (`definition_of` already loaded there) → `label or name`. No FE file touched for this item | — |

## Backend follow-ups for the backend owner / orchestrator (FE is ready for them)

1. **`services/api/routes_tasks.py::list_pending_tasks`** does not SELECT `source_system` (verified: `SELECT id, task_type, title, description, input_fields, status, skill_id, recording_id, step_seq, created_at, expires_at`). Add `source_system` to that SELECT (one column; the row has it — kind: `login_required | mcp-pat:jira | [{"type":"session_login","target_url":"/my-connections",…}]`). Until then the card on kind shows **"Mở Kết nối của tôi"** (still one button, no input, no raw code) without preselecting the system; with it, it shows **"Đăng ký PAT Jira"** and opens `/my-connections?system=jira`. Unit tests cover both.
2. Item 3 above (`_intent_chat._missing_inputs` → input labels).
3. Optional, for the source: `operation_errors` keeps `[op:kind] ` in the step error and the run error carries the exception class for `failed`; the FE strips them for display only (audit data unchanged).

## Tests (exit gate)

```
cd services/ui-v2 && npx vitest run src/lib/labels.test.ts src/lib/auditApi.test.ts src/components/audit/AuditTimeline.test.tsx \
  src/components/runs/RunSummaryCard.test.tsx src/pages/RunResult.test.tsx src/pages/Tasks.test.tsx src/components/connections/connections.test.tsx
→ Test Files 7 passed · Tests 72 passed
npm run check:ts → ok
npx eslint --quiet <19 changed/added src files> → ok
./scripts/deploy-fast.sh ui-v2 → rolled out (agentos-ui-v2 Running, 0 restarts); new bundle contains "Cần đăng nhập / kết nối"
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/ → 200 · /api/healthz → 200
```

New / changed cases: Tasks +5 (action card has no textbox/"Gửi"/raw `login_required`; click → `/my-connections?system=jira` and no complete call;
another system same path; no `source_system` → "Mở Kết nối của tôi"; external target keeps the form) · connections +2 (`?system=confluence`
preselects + focuses PAT; none → first system, no focus) · RunSummaryCard +2 (empty → note; empty without note → no card) · RunResult +1
(prefix dropped in the failed note) · AuditTimeline +1 (`step.failed` with `[?:fetch] …` → label + sentence, no `error=`) · auditApi +3 · labels +5.
Not run: Playwright (e2e is the backend agent's). Checked by grep that no e2e spec asserts the removed task input/chip; `teach-recorded` still finds
the "Tóm tắt kết quả" heading (its summary has counts).

## Docs

- `docs/guide/user-guide.html` (VN): Việc chờ tôi table row (PAT task = one button), run page "Tóm tắt kết quả" (empty-summary sentence) + new
  "Nhật ký" bullet, Kết nối của tôi PAT subsection (button opens the page preselected, cursor in PAT field).
- `docs/guide/agentops-user-guide.html` (EN): same three places (live view bullets, `#s5-inbox` paragraph, `#s6b-connections-personal`).
- Not touched: `digital-worker-team-test-guide.html` (backend agent). Its §4b says to ignore the task's input — update when convenient.

## Files

```
M services/ui-v2/src/lib/approvalsApi.ts           M services/ui-v2/src/pages/Tasks.tsx            M services/ui-v2/src/pages/Tasks.test.tsx
A services/ui-v2/src/components/approvals/TaskActionCard.tsx
M services/ui-v2/src/pages/MyConnections.tsx       M services/ui-v2/src/components/connections/CredentialRegisterForm.tsx
M services/ui-v2/src/components/connections/connections.test.tsx
M services/ui-v2/src/lib/labels.ts                 M services/ui-v2/src/lib/labels.test.ts
M services/ui-v2/src/lib/teachRunResultApi.ts      M services/ui-v2/src/components/runs/RunSummaryCard.tsx  M …/RunSummaryCard.test.tsx
M services/ui-v2/src/pages/RunResult.tsx           M services/ui-v2/src/pages/RunResult.test.tsx
M services/ui-v2/src/lib/auditApi.ts               M services/ui-v2/src/lib/auditApi.test.ts
M services/ui-v2/src/components/audit/AuditTimeline.tsx  M …/AuditTimeline.test.tsx
M docs/guide/user-guide.html                       M docs/guide/agentops-user-guide.html
```
(`RunResult.tsx`/`.test.tsx` and the guides already carried uncommitted stage-3 edits; `lib/mcpCredentialsApi.ts` shows as modified from stage 1b — not changed here.)
