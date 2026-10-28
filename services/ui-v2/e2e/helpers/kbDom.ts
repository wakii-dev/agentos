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
 * Stable tab ids of the KB admin page (`src/pages/KbAdminTabs.ts` `KB_TABS`), keyed by the
 * visible label, in the R-48 order. Tabs are clicked by `#kb-tab-<id>`, never by accessible
 * name: R-27 folds the worklist badge into the name ("FAQ 50 việc cần xử lý"), so an
 * exact-name match breaks whenever the tenant has pending work.
 *
 * v2 (spec kb-doc-faq-lifecycle R-48 / R-36): "Cảnh báo" and "Nguồn đồng bộ" are gone (warnings
 * are the "Cần xử lý · n" chip of Văn bản); Danh mục / Phạm vi / Chuỗi duyệt / cấu hình vòng đời
 * are sub-tabs of "Cấu hình" (`KB_CONFIG_SECTION_ID`); "Chỉ số AI" is "Dashboard AI".
 */
export const KB_ADMIN_TAB_ID: Readonly<Record<string, string>> = {
  "Văn bản": "documents",
  FAQ: "faq",
  "Đánh giá": "feedback",
  "Dashboard AI": "ai-dashboard",
  "Từ điển": "dictionary",
  "Câu chưa trả lời được": "unanswered",
  "Bảng bị giữ": "quarantine",
  "Nhật ký cổng": "gate",
  "Cấu hình": "config",
};

/**
 * Sub-tabs of "Cấu hình" (`LifecycleConfigTab` + the Kill switch entry mounted by `KbAdmin`),
 * keyed by visible label. Clicked by `#kb-config-tab-<id>`; deep link `?tab=config&section=<id>`.
 */
export const KB_CONFIG_SECTION_ID: Readonly<Record<string, string>> = {
  "⏻ Kill switch": "kill-switch",
  "Danh mục": "categories",
  "Phạm vi": "scopes",
  "Chuỗi duyệt": "approval-chain",
  "Mã lý do huỷ": "cancel-reasons",
  "Ngưỡng cảnh báo AI": "thresholds",
  "SLA & lịch job": "sla-schedule",
};

/** Deep link into one Cấu hình sub-tab (`KbAdmin.tsx` `?section=`). */
export const kbAdminConfigPath = (section: string): string => `/kb-admin?tab=config&section=${section}`;

/** "Open the source document" button of a citation — `CitationList` aria-label prefix. */
export const CITATION_OPEN_ORIGINAL = /^Xem văn bản gốc/;

/** Tier label of a T0 out-of-scope refusal — `kbLabels.ts` `TIER_VERDICT[T0_out_of_scope]`. */
export const OUT_OF_SCOPE_LABEL = "Ngoài phạm vi kho văn bản";

/** FAQ status label of a row waiting in the approval chain — `kbFaqLabels.ts` `candidate`. */
export const FAQ_PENDING_LABEL = "Chờ duyệt";

/** R-2 state badge of a fresh AI FAQ (before Cấp 1 approves) — `kbFaqLabels.ts` `open`. */
export const FAQ_OPEN_LABEL = "Mở";

/** Search box label of the FAQ tab — `FaqFilters.tsx`. */
export const FAQ_SEARCH_LABEL = "Tìm theo mã, câu hỏi hoặc đáp án";

/** Row action "edit" of a FAQ row — `FaqRowActions.tsx` aria-label `Sửa FAQ #<id>`. */
export const FAQ_EDIT_BUTTON = /^Sửa FAQ #\d+$/;

/**
 * `allowed_actions` verbs that are NOT a row button (`FaqRowActions.tsx`): `override_gate`
 * opens "Vượt cổng" inside the gate dialog; `request_changes` (send-back, R-3) and `delete`
 * (R-2) are retired; `retract` / `restore` / `acknowledge` are legacy verbs v2 never renders
 * on any screen (R-34, §6 #13). Lanes compare DOM buttons to `allowed_actions` MINUS these.
 */
export const FAQ_NON_BUTTON_ACTIONS: readonly string[] = [
  "override_gate", "request_changes", "delete", "retract", "restore", "acknowledge",
];

/** Deep link into the Văn bản tab — `DocLifecycleShared.ts::kbDocumentSearch`. */
export const kbAdminDocumentPath = (documentId: number): string =>
  `/kb-admin?tab=documents&doc=${documentId}`;

/** Read-only "Quyền của tôi" card (ADR-0097) — `MyPermissionsCard.tsx` test id. */
export const KB_MY_PERMISSIONS_TESTID = "kb-my-permissions";
