# mcp-aegis-jira-confluence — Stage 4 FE done (R-13 leftovers, Portal `services/ui-v2`)

> Spec `docs/specs/mcp-aegis-jira-confluence.html` R-13 · reads `…-stage-3b-done.md` §P3 (FE owner items) + `…-stage-3b-fe-done.md`
> 2026-10-27 · branch `docs/mcp-aegis-jira-confluence` · not committed · FE only (no backend, packs, e2e, team-test guide).

## §13.1 position

- Harness: **Validation/UX** — inbox and approval list show readable text, never a machine key.
- Canonical paths reused: `lib/labels.ts` (new `fieldLabel`), `lib/approvalsApi.ts` (typed task/approval model), typed `api.getRun`
  + TanStack Query under the SAME key `["run", id]` as `pages/RunResult.tsx` (shared cache). No new page, nav, endpoint, flag.
- Semantic tokens only (no new classes). `.tsx` LOC: Tasks 184, ApprovalList 93, ApprovalDecisionDialog 189; `approvalsApi.ts` 472 (≤ 500).

## Items

| # | Root cause (verified) | Fix | Files |
|---|---|---|---|
| 1 | **Payload shape, not a missing label.** `runtime/ai/chat_confirm._payload` stores the whole plan in `human_tasks.input_fields` as `[{plan_hash, turn_id, kind, target, params, principal_sub}]` — no `name`, no `label`. `Tasks.tsx` rendered every entry as an input with `${field.label \|\| field.name}` ⇒ "undefined" (kind DB: 3 stale pending `chat_confirm` rows, `kind=sheet_page_read`, same shape). | Generic rule: only entries with a non-empty string `name` (the `response_data` key) are inputs — `approvalsApi.taskInputFields(task)`; nameless entries are producer data and get no input. Label = `labels.fieldLabel(field)` (trimmed `label`, else `name`, else `""` — never `undefined`/`null`). Task-type chip: `chat_confirm` → "Xác nhận trong trò chuyện" (was raw `chat_confirm`). | `lib/labels.ts`, `lib/approvalsApi.ts`, `pages/Tasks.tsx` |
| 2 | `ApprovalList.approvalTitle` fell back to the step id ("S03 approval"). The approval view (`store._approval_view`) carries no workflow name. | `approvalsApi.approvalTitle(approval, workflowName)`: `payload.title` → `payload.summary` → `<workflow_name> — cần anh/chị duyệt` → "Một ca làm cần anh/chị duyệt". Never a step id. New hook `components/approvals/useApprovalTitle.ts` fetches `api.getRun(run_id)` ONLY for approvals with no title/summary (`retry:false`, `staleTime 60s`); 403/err ⇒ generic sentence. Used by the list row (incl. `aria-label "Mở phiếu duyệt: <title>"`) and the decision dialog title; the dialog no longer repeats the summary when it is the title. | `lib/approvalsApi.ts`, NEW `components/approvals/useApprovalTitle.ts`, `components/approvals/ApprovalList.tsx` (old `approvalTitle` removed), `components/approvals/ApprovalDecisionDialog.tsx` |

Kind data check (DB, pending approvals): `s03_approval` has `payload.summary` "AMS xác nhận phản hồi trước khi gửi requester" ⇒ that is now its title; `manager_approval` rows (no title/summary) ⇒ "<workflow name> — cần anh/chị duyệt".

## ⚠ For the e2e owner (backend agent) — e2e mirrors the OLD fallback

`e2e/aegis-access-grant.spec.ts:172` and `e2e/team-guide-sample.spec.ts:122` rebuild the button name as
`payload.title || step_id.replace(/_/g," ")…`. SR-10.1 approvals have a title, so `aegis-access-grant` is unaffected; any approval
WITHOUT a title (team-guide-sample flows, e.g. `manager_approval`) now has name `Mở phiếu duyệt: <payload.summary>` or
`Mở phiếu duyệt: <workflow_name> — cần anh/chị duyệt` (workflow name from `GET /v2/runs/{run_id}`). Suggested: same order
(`title || summary || \`${run.workflow_name} — cần anh/chị duyệt\``), or match `/^Mở phiếu duyệt: /` and open by run.

## Observations (not changed — backend/product)

- A `chat_confirm` task is consumed in chat (`plan_hash` gate). On `/tasks` it now shows title + description + chip + "Gửi" (no input);
  pressing "Gửi" completes the row via `/tasks/{id}/complete`, which makes the chat confirm later fail as not-pending. Consider
  filtering `task_type='chat_confirm'` out of `GET /tasks/pending` or expiring stale rows (backend decision) — candidate ledger row.
- `taskAction` still reads `task.input_fields ?? []` without an array guard (pre-existing; not touched).

## Tests (exit gate)

```
cd services/ui-v2 && npx vitest run src/lib/labels.test.ts src/pages/Tasks.test.tsx src/pages/Approvals.test.tsx \
  src/components/approvals/EgressBindingsPanel.test.tsx
→ Test Files 4 passed · Tests 52 passed
npm run check:ts → ok
npx eslint --quiet <9 changed/added src files> → ok
./scripts/deploy-fast.sh ui-v2 → agentos-ui-v2 Running, 0 restarts; served bundle contains "cần anh/chị duyệt" + "Xác nhận trong trò chuyện"
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/ → 200 · /api/healthz → 200
```

New cases: Tasks +2 (`chat_confirm` producer shape → no textbox, no "undefined", chip VN; blank label → name fallback) ·
Approvals +3 (summary as title, not repeated in dialog, no getRun; no title/summary → "Cấp quyền Jira — cần anh/chị duyệt", no "S03";
getRun rejects → "Một ca làm cần anh/chị duyệt") · labels +1 (`fieldLabel`). Playwright not run (e2e is the backend agent's).

## Docs

- `docs/guide/user-guide.html` (VN): `#approvals` control table — new row "Tiêu đề phiếu"; Human Tasks steps — field label rule +
  "Xác nhận trong trò chuyện" has no input.
- `docs/guide/agentops-user-guide.html` (EN): `#s5-approvals` paragraph on the title fallback; `#s5-inbox` paragraph on labels + chat confirm.

## Files

```
M services/ui-v2/src/lib/labels.ts                 M services/ui-v2/src/lib/labels.test.ts
M services/ui-v2/src/lib/approvalsApi.ts           M services/ui-v2/src/pages/Tasks.tsx        M services/ui-v2/src/pages/Tasks.test.tsx
A services/ui-v2/src/components/approvals/useApprovalTitle.ts
M services/ui-v2/src/components/approvals/ApprovalList.tsx
M services/ui-v2/src/components/approvals/ApprovalDecisionDialog.tsx
M services/ui-v2/src/pages/Approvals.test.tsx
M docs/guide/user-guide.html                       M docs/guide/agentops-user-guide.html
```
