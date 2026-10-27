/**
 * The DOM facts the KB Playwright lanes rely on — ONE place, no Playwright import.
 *
 * Why a separate module: the lanes run against a live cluster, so a selector that
 * drifted from the app only shows up there (kb-v2-port S4: six wave-2 tests waited
 * 4 min for the v2 persona label "trợ lý tra quy định", which the v3 codemod renamed).
 * Keeping these constants free of `@playwright/test` lets the vitest suite import
 * them and pin each one against the real component (`src/test/kbE2eDomContract.test.tsx`),
 * so drift turns `npm run test` red instead of a lane.
 */

/** Role line under Tím's name on every answer bubble — `src/lib/kbLabels.ts` `TIM.role`. */
export const TIM_ROLE = "nhân viên số tra quy định";

/**
 * Stable tab ids of the KB admin page (`src/pages/KbAdmin.tsx` `TABS`), keyed by the
 * visible label. Tabs are clicked by `#kb-tab-<id>`, never by accessible name: R-27
 * folds the worklist badge into the name ("FAQ 50 việc cần xử lý"), so an exact-name
 * match breaks whenever the tenant has pending work.
 */
export const KB_ADMIN_TAB_ID: Readonly<Record<string, string>> = {
  "Văn bản": "documents",
  FAQ: "faq",
  // spec kb-doc-faq-lifecycle R-15 / R-19 / D-7.
  "Cảnh báo": "warnings",
  "Chỉ số AI": "quality",
  "Cấu hình vòng đời": "lifecycle-config",
  "Đánh giá": "feedback",
  "Từ điển": "dictionary",
  "Danh mục": "categories",
  "Chuỗi duyệt": "approval-stages",
  "Bảng bị giữ": "quarantine",
  "Nguồn đồng bộ": "sources",
  "Nhật ký cổng": "gate",
  "Phạm vi": "scopes",
  "Câu chưa trả lời được": "unanswered",
};

/** "Open the source document" button of a citation — `CitationList` aria-label prefix. */
export const CITATION_OPEN_ORIGINAL = /^Xem văn bản gốc/;

/** Tier label of a T0 out-of-scope refusal — `kbLabels.ts` `TIER_VERDICT[T0_out_of_scope]`. */
export const OUT_OF_SCOPE_LABEL = "Ngoài phạm vi kho văn bản";

/** FAQ status label of a row waiting in the approval chain — `kbFaqLabels.ts` `candidate`. */
export const FAQ_PENDING_LABEL = "Chờ duyệt";

/** Search box label of the FAQ tab — `FaqFilters.tsx`. */
export const FAQ_SEARCH_LABEL = "Tìm theo mã, câu hỏi hoặc đáp án";

/** Row action "edit" of a FAQ row — `FaqRowActions.tsx` aria-label `Sửa FAQ #<id>`. */
export const FAQ_EDIT_BUTTON = /^Sửa FAQ #\d+$/;

/**
 * `allowed_actions` verbs that are NOT a row button (`FaqRowActions.tsx`): `override_gate`
 * opens "Vượt cổng" inside the gate dialog; `request_changes` (send-back, R-3) and `delete`
 * (R-2) are retired. Lanes compare DOM buttons to `allowed_actions` MINUS these.
 */
export const FAQ_NON_BUTTON_ACTIONS: readonly string[] = ["override_gate", "request_changes", "delete"];

/** Deep link into the Văn bản tab — `DocLifecycleShared.ts::kbDocumentSearch`. */
export const kbAdminDocumentPath = (documentId: number): string =>
  `/kb-admin?tab=documents&doc=${documentId}`;

/** Read-only "Quyền của tôi" card (ADR-0097) — `MyPermissionsCard.tsx` test id. */
export const KB_MY_PERMISSIONS_TESTID = "kb-my-permissions";
