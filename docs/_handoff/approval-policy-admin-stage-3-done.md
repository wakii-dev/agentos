# approval-policy-admin — stages 3–4 done (T-3 UI "Tự duyệt", T-4 UI "Nhật ký tự duyệt")

Checks: NOT RUN. Exit gate: `cd services/ui-v2 && npm run i18n:extract && npm run check:fe && npm run test`.

## Files
- NEW `src/lib/adminAutoApprovalApi.ts` (+ `.test.ts`): `adminAutoApprovalApi.steps()`, `.setStep(flowKey, stepId, body)`, `.log(kind, filters, cursor)`; `AUTO_APPROVAL_STEPS_KEY`
- NEW `src/pages/admin/AdminAutoApproval.tsx`, `src/pages/admin/AdminAutoApprovalLog.tsx`
- NEW `src/components/admin/AutoApprovalPanel.tsx` (+ `.test.tsx`), `AutoApprovalStepEditor.tsx`, `AutoApprovalTenantRow.tsx`, `autoApproval.messages.ts`, `AutoApprovalLogPanel.tsx` (+ `.test.tsx`), `autoApprovalLog.messages.ts`
- EDIT `src/components/admin/AdminPage.tsx` (2 sections after `/admin/policies`, capability `auto_approval.admin`), `src/App.tsx` (2 routes in `RequireAuth`), `src/i18n/en/admin.json` (2 section labels + `admin.auto-approval.*` + `admin.auto-approval-log.*`)

## IA
Quản trị hệ thống → thanh nội khu: … Ngưỡng duyệt · **Tự duyệt** · **Nhật ký tự duyệt** · Phòng ban …; no sidebar item (`lib/nav.ts` unchanged).
