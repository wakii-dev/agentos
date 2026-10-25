# cowork-sheet-row-enrich — Stage 2b done (agent I: Cowork webview cards + Portal `partially_failed` + user guide)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md` (H10) · contracts `stage-2a-done.md` §2.1.
> Date 2026-10-25 · no commit / push / stash · `contracts/**`, `chat_card_schema.py`, src-tauri, `ipc.ts`, `DecisionView`, `ipcSiteGrant.ts` NOT touched.
> Harness components: **Validation** (closed client guards: malformed card ⇒ skipped) · **Governance** (permission decided in the host window, never in the webview; "Chạy" bound to `plan_hash` + Idempotency-Key) · **AgentOps** (progress / result visible to the person).

## 1. Files changed

| File | Change |
|---|---|
| `apps/cowork/src/cards.ts` | types from the generated contract (`Extract<ContractChatCard,…>`): `WorkPlanCard`/`WorkPlanStep`, `SheetPreviewCard`, `PermissionRequestCard`, `ErrorRecoveryCard`/`RecoveryAction`, `RunResultDiffRow`; `ChatCard` union + `CHAT_CARD_KINDS` (14); guards for the 4 kinds + `run_result.diff/summary` (optional; present ⇒ well-formed, else card skipped). Unknown kinds still skipped. 383 LOC. |
| `apps/cowork/src/ui/WorkPlanView.tsx` (new, 166) | TaskPlan: file line, Linear-like step list (badge "Em tự làm" / "Anh chị dạy em 1 lần" / "Cần anh chị cho phép" + host), readiness footer ("Còn N việc trước khi chạy: …"), **Chạy** disabled until ready; sends the existing confirm via `chat.confirm(planConfirm(card), "approve")` ⇒ `{kind:"confirm", of_turn: plan_id, plan_hash, decision:"approve"}` + `idempotencyKey(conversation, plan_hash)`. `onSiteGrantDecided` `granted:true` for a step's `origin` ticks that readiness item locally. Fail-closed: `readiness.ok=false` with empty `missing` stays not ready. Q-level / reader / step_key under "Chi tiết". |
| `apps/cowork/src/ui/SheetPreviewView.tsx` (new, 99) | ExcelPreview: file · sheet · N rows, "Em sẽ dùng cột … làm danh sách link", compact header-scoped table of ≤5 sample rows, kind hint under each header (Đường link/Số/Ngày/Chữ/Trống), link column highlighted (`bg-accent/10`), "… và X dòng nữa", fill counts under "Chi tiết". |
| `apps/cowork/src/ui/PermissionRequestView.tsx` (new, 115) | PermissionRequest: one-sentence what ("Cho phép Cowork đọc <host> trên Chrome của anh chị?") + reason + "Em chỉ đọc, không bấm thích, bình luận hay đăng gì." (scope `write` ⇒ "hỏi lại mỗi lượt" copy); **Xem và cho phép** ⇒ `siteGrantReview({requestId, origin})`; listens `onSiteGrantDecided` (match `requestId` or `origin`) ⇒ "Đã cho phép" / "chưa cho phép"; host errors shown (`ErrorNote`), not swallowed; outside the desktop host the button is disabled with a note. |
| `apps/cowork/src/ui/ErrorRecoveryView.tsx` (new, 86) | ErrorRecovery: title, reason, failed rows; actions by kind — `retry_failed`/`reteach` ⇒ `chat.pickChip(action.id, action.label)` (chip turn, data-driven); `open_login` ⇒ `onOpenRun(run_id)` (live run view = the existing per-row sign-in path) when wired, else disabled + note; `dismiss` hides the card. |
| `apps/cowork/src/ui/RunResultView.tsx` (193) | TaskResult: `summaryLine` ("2/3 dòng đã cập nhật · 1 dòng không đọc được (xem lý do bên dưới)"), compact diff table (Dòng · Cột · Cũ → Mới · Ghi chú; `~` approx; `new:null` ⇒ "(giữ nguyên)"; first 5 rows + "Xem tất cả N thay đổi"); download label "Tải bản đã cập nhật · <name>" when summary/diff present (old label otherwise — existing test unchanged); new `DownloadableRunResult` = the card + the existing host download (`artifactDownloadUrl`, as TeachPanel) on the desktop host. |
| `apps/cowork/src/ui/RunLivePanel.tsx` (124) | TaskProgress `MapProgressLine` above each map's (kept) per-row list: "Đang xử lý dòng x/N · còn khoảng … · k dòng chưa làm được" / "Đã xong N/N dòng" + `role=progressbar`; result card now `DownloadableRunResult`. Nothing removed. |
| `apps/cowork/src/runLive.ts` (247) | `map_item` event keeps envelope `ts` ⇒ `MapView.firstAt/lastAt` (optional); `mapProgress(map)` (done/ok/failed/current/remainingSeconds — estimate only after ≥2 finished rows and a moving server clock) + `remainingLabel(s)` (phút/giờ, never seconds). |
| `apps/cowork/src/ui/CardView.tsx` (180) | registry: `work_plan` → WorkPlanView, `sheet_preview` → SheetPreviewView, `permission_request` → PermissionRequestView, `error_recovery` → ErrorRecoveryView, `run_result` → DownloadableRunResult; new optional prop `onOpenRun`. |
| tests | `src/ui/rowEnrichCards.test.tsx` (new, 21 tests), `src/cards.test.ts` (+4), `src/runLive.test.ts` (+4), `src/ui/liveViews.test.tsx` (`../ipc` mock gains `isDesktopHost: () => false`; +1 progress assertion), `src/test/samples.ts` (shared fixture: one sample per new kind — needed because `cards.test` iterates `CHAT_CARD_KINDS`). |
| `services/ui-v2/src/lib/{labels.ts,types.ts,kbCardTypes.ts,kbLabels.ts}` | `partially_failed`: label "Xong một phần" (warn token), `RunStatus` + `KbRunPhase` unions, `runPhaseCls` ⇒ warn. Not added to the waiting set. |
| `services/ui-v2/src/lib/{labels.test.ts,kbLabels.test.ts}` | +1 / +3 tests; kbLabels reads `KbChatRunStatusCard.phase` from the generated client (same pattern as labels.test — ui-v2 does not import `contracts/generated`) and pins `KbRunPhase` == contract vocabulary. |
| `docs/guide/user-guide.html` + `agentops-user-guide.html` | new `#cowork-chat-sheet` (Devices / Cowork section): thả file → xem trước → kế hoạch → cho phép → chạy (x/N, thời gian còn lại) → tải bản sao; recovery buttons; + "Xong một phần" bullet in the live-run list. |

## 2. Boundaries (both sides read)
- **work_plan ↔ confirm (H)**: client sends `of_turn = work_plan.plan_id`, `plan_hash = work_plan.plan_hash`. ⇒ **H must** set `plan_id` to the turn id under which `chat_confirm` stored the plan, and always send `plan_hash` when the plan is runnable (absent ⇒ "Chạy" disabled + note "nói thêm với em trong khung chat").
- **error_recovery ↔ chip (H)**: `retry_failed`/`reteach` post `{kind:"chip", of_turn: <last turn_id seen>, chip_id: action.id}`. `work_plan`/`error_recovery` carry no `turn_id`, so `of_turn` comes from the last card that had one; with none, `useCoworkChat.pickChip` shows "Chưa xác định được lượt trước…". **H**: make sure the turn that emits `error_recovery` also emits a card with `turn_id` (e.g. `next_steps.turn_id`), and handle these chip ids.
- **ipcSiteGrant (F2)**: verified against F2's file (landed during this stage): `siteGrantReview({requestId, origin}): Promise<void>`, `onSiteGrantDecided(cb({requestId, origin, granted})): Promise<() => void>` — match. Tests mock the module.
- **run_result.diff/summary**: consumed exactly as generated TS (`old: number|string|null`, `new: number|null`, `approx`, `note`; `summary{ok,partial,failed,total}`).
- **map_item ts**: envelope `ts` (ISO) from the ADR-0005 envelope; missing/unparsable ⇒ no estimate (never a wrong one).

## 3. Exit gate — real output (Node 24)
```
$ cd apps/cowork && npx tsc --noEmit                                   → exit 0
$ npx vitest run src/ui/rowEnrichCards.test.tsx src/cards.test.ts src/runLive.test.ts src/runStatus.test.ts \
    src/ui/views.test.tsx src/ui/RunResultView.test.tsx src/ui/liveViews.test.tsx src/ui/teachLinks.test.tsx \
    src/ui/TeachConversation.test.tsx src/ui/coworkAppLinks.test.tsx src/ui/panels.test.tsx
  Test Files  11 passed (11)    Tests  121 passed (121)
$ cd services/ui-v2 && npx vitest run src/lib/labels.test.ts src/lib/kbLabels.test.ts
  Test Files  2 passed (2)      Tests  33 passed (33)
$ npx tsc --noEmit                                                      → exit 0
$ npx eslint --quiet src/lib/{labels,types,kbCardTypes,kbLabels}.ts src/lib/{labels,kbLabels}.test.ts → exit 0
$ apps/cowork: no eslint config (TD-0422) — raw-palette grep on the 7 changed/new .tsx → 0 hits
$ scripts/secret-scan.sh <changed files>                                → BLOCK=0 WARN=0 INFO=0 CLEAN
```
Red-when-removed (mutation → named tests FAIL, restored → green): work_plan guard returns false (2 fail) · WorkPlanView ignores `granted` flag (1) · estimate without the ≥2-rows guard (1) · dismiss not hiding (1).
Sizes: all .tsx ≤ 193 (budget 300); cards.ts 383, runLive.ts 247 (500); tests ≤ 300 (800).

## 4. Outside my list — for the orchestrator
1. `apps/cowork/src/ui/ChatPanel.tsx:111` — pass `onOpenRun={onOpenRun}` to `<CardView …/>` (one line) so `error_recovery` "đăng nhập" opens Lượt chạy from the chat; until then the button is disabled with a note (tested both ways).
2. `services/ui-v2/src/pages/RunResult.tsx:15` `TERMINAL` set lacks `partially_failed` ⇒ the Portal run-result page treats a partly-done run as not finished.
3. "Mở file" (spec R-8) not built: the webview has no open-local-file path; the one existing artifact path (`artifact_download_url`, host opens the presigned URL) is the "Tải bản đã cập nhật" action.
4. Copy deviations (autonomous): progress/summary say **"dòng"** (generic) instead of the spec sample "bài" (a Facebook-case word) — §3.2 no per-case. "Em chỉ đọc, không bấm thích, bình luận hay đăng gì." kept verbatim as B wrote it.
5. Spec §Design "Registry thẻ" rows TaskPlan / ExcelPreview / PermissionRequest / TaskProgress / TaskResult / ErrorRecovery ⇒ webview side ✅ (server emission = H).
