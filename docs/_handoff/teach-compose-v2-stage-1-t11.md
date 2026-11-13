# teach-compose-v2 — Stage 1 · T-11 (Portal: node chờ, chạy khô, câu hỏi gắn phần tử)

> 2026-10-22 · agent t11 · R-5 · R-6 · R-9 · hợp đồng D-6 + D-7 + D-20 (code theo spec, không phụ thuộc code T-8)

## Vị trí (§13.1)
Harness: Governance (cổng kích hoạt node chờ) + Validation (hiển thị chạy khô) ở tầng Portal. Canonical path: projection thuần
`teachDraftModel` (chiếu bản nháp) → `TeachDraftPanel` (presentational); state vẫn chỉ ở `teachReducer` (HYDRATE nạp `current_graph`
có node chờ — không action/useState mới). Khuôn: `teachDraftModel.openRuleQuestions` (REV3-7) + `labels.test.ts` (đối chiếu vốn từ client sinh ra).

## Files
| File | Đổi |
|---|---|
| `services/ui-v2/src/lib/teachApi.ts` | + `TeachGraphNode` (D-6/D-7 fields), `TeachRuleQuestion.element_id`, `TeachTrialRow.upstream_pending`; `current_graph.nodes: TeachGraphNode[]`. Gọn vài comment để giữ **500 LOC** (budget). |
| `services/ui-v2/src/components/teach/teachPendingModel.ts` | **mới** — chủ duy nhất của copy lý do chờ (VI), `isPendingNode`, `pendingNodes`, `pendingQuestions`, `elementQuestions`, `pendingView`, `dryRunView`. |
| `services/ui-v2/src/components/teach/teachDraftModel.ts` | `TeachStepView` + `pending?/questions?/dryRun?`; `draftSteps` chèn node chờ đúng chỗ theo thứ tự `current_graph` (`withComposeV2`); `openRuleQuestions` gồm node chờ (dedupe theo `element_id`); `activationReadiness` khoá khi còn node chờ (*Còn N bước đang chờ bạn trả lời …*); câu có `element_id` của node trong sơ đồ không lặp ở "Còn thiếu thông tin"; `trialView` giữ `upstreamPending`. 446 LOC. |
| `services/ui-v2/src/components/teach/TeachStepItem.tsx` | **mới** (93 LOC) — một bước: badge *Đang chờ bạn trả lời*, lý do, *Bạn đã nói: “…”*, *Câu hỏi cho bước này* + nút *Trả lời trong hội thoại* (chỉ focus `#teach-message`, KHÔNG editor — INV-2), dòng chạy khô. |
| `services/ui-v2/src/components/teach/TeachDraftPanel.tsx` | dùng `TeachStepItem`; dòng chạy thử có `upstream_pending`. 236 → 208 LOC. |
| `services/ui-v2/src/components/teach/teachPendingModel.test.tsx` | **mới** — 16 test, fixture dựng theo D-6. |
| `docs/guide/user-guide.html` (#teach-pending-steps) · `docs/guide/agentops-user-guide.html` (#s3-pending-steps) | 2 đoạn: bước chờ + số dòng chạy khô. |

## Hợp đồng Portal đọc (D-6 / D-7 / D-20) — T-8 PHẢI phát đúng
`GET /v2/setup/teach/{id}` → `current_graph.nodes[]`:
- Node chờ: `{id (= ir_element.id), kind: "pending" | status: "pending", reason ∈ ProcessIrPendingReason, question: string | {id,text,reason}, ir_element, evidence: [{turn,quote}|{file,row,column}], expected_kind}` — **không** có thẻ trong `team_proposal.skills`.
- Node thật (chạy khô D-7): **top-level** `rows_before: number`, `rows_after: number`, `dry_run_status: "pass" | "fail" | "unverified_no_rows"`. Có trạng thái mà thiếu số ⇒ Portal hiện "chưa đọc được" (không im lặng).
- `team_proposal.rule_questions[].element_id` (tuỳ chọn) — câu gắn phần tử. Trial `results[].upstream_pending: true`.
- Id node thật = id thẻ kỹ năng (`card.id`/`skill_spec.skill_id`) như v1 (`op_to_skill`) ⇒ chạy khô/câu hỏi gắn đúng bước.

## Tests (số thật)
- `npx vitest run src/components/teach/teachPendingModel.test.tsx` → **16 passed**. Red-when-reverted: bỏ node chờ khỏi `openRuleQuestions` + `activationReadiness` ⇒ **2 failed**.
- Exit gate: `cd services/ui-v2 && npm run check:fe` ✅ (lint 0, tokens 0 violation, tsc, tsc e2e) · `npm run test` → **140 files / 1228 tests passed**.
- INV-1: `teachInv1.test.ts` (grep useState) xanh — không thêm `useState`. INV-2: test render khẳng định bước chờ không có textbox/combobox.
- Mọi `.tsx` ≤ 300; `teachApi.ts` = 500. `secret-scan.sh` 8 file → CLEAN.
- Context7: không thêm thư viện; dùng React/RTL/vitest có sẵn — `unverified` (không truy vấn).

## Decisions
- **AD-T11-1** Node chờ đọc từ `current_graph.nodes` (D-6 "trong đồ thị"), chèn vào danh sách bước sau node đứng trước nó trong sơ đồ; `kind` HOẶC `status` = `pending` đều nhận.
- **AD-T11-2** Tên field chạy khô chọn top-level `rows_before/rows_after/dry_run_status` (spec D-7 nêu `rows_before/rows_after` + trạng thái `unverified_no_rows`; không có tên field trạng thái) — đã ghi ở hợp đồng trên cho T-8.
- **AD-T11-3** Trả lời = hội thoại có sẵn; nút chỉ focus ô chat. Chat không gửi `element_id` (D-20 `answer_v2(element_id: str | None)` — server tự khớp). Nếu cần nhắm phần tử từ Portal ⇒ cần field mới trên body chat = OQ, không làm.
- **AD-T11-4** Copy lý do chờ sống ở `teachPendingModel.ts` (không ở `lib/labels.ts` — ngoài FILES TO WRITE); test đối chiếu khoá với `ProcessIrPendingReason` trong `contracts/generated/ts/schemas.ts`.
- **AD-T11-5** Không hiển thị "≤3 dòng bị ảnh hưởng" (D-7) — task chỉ yêu cầu số dòng; tránh vẽ vời.

## Debt
- none new. (Ghi chú: `teachApi.ts` chạm trần 500 — thêm field lần sau cần tách kiểu ra file riêng.)

## Requests
- **T-8**: phát đúng hợp đồng ở mục trên (đặc biệt `dry_run_status` top-level; node chờ trong `current_graph.nodes` với id = ir_element.id; cạnh không đổi khi node chờ thành thật); `open_rule_questions` server đếm node chờ như Portal (kể cả khi không có `rule_questions` tương ứng).
- **T-12**: lane có quy tắc cố ý chưa biên dịch ⇒ kiểm `data-testid="pending-step"` + lý do khoá kích hoạt *Còn N bước đang chờ bạn trả lời*.
- Ghi chú quan sát: `services/ui-v2/src/lib/adminApi.ts` đang bị sửa trong worktree — KHÔNG phải t11 (có lẽ T-10).
