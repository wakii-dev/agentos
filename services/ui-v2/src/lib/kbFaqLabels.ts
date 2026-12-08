/**
 * Nhãn tiếng Việt cho các TỪ VỰNG ĐÓNG của backend (trạng thái / thao tác / verdict
 * cổng / lý do / loại mâu thuẫn) + chữ cột "Nguồn" — tách khỏi `lib/kbFaqApi.ts`
 * (rules.md §6.2 budget). Không đổi hành vi: `kbFaqApi.ts` re-export mọi helper ở
 * đây nên caller import `@/lib/kbFaqApi` vẫn thấy đúng các hàm này.
 *
 * MỘT chỗ ánh xạ mã → nhãn cho mọi màn FAQ (rules.md §13.1.5): mã lạ hiện NGUYÊN
 * TRẠNG thay vì ẩn đi, để một thao tác/verdict backend mới không âm thầm biến mất.
 */
import { withoutCellCoords } from "@/lib/kbCellCoords";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { translatedTable } from "@/lib/kbI18n";
import {
  CONFLICT_KIND_MSG, DOC_LIFECYCLE_MSG, ERROR_CODE_MSG, FAQ_ACTION_MSG, FAQ_CANCEL_BY_MSG, FAQ_CANCEL_LEVEL_MSG,
  FAQ_LABEL_MSG, FAQ_LIFECYCLE_MSG, FAQ_ORIGIN_KIND_MSG, FAQ_REMOVAL_CODE_MSG, FAQ_STATUS_MSG, GATE_DECISION_MSG,
  GATE_LOG_TAB_MSG, GATE_ORIGIN_MSG, GATE_REASON_MSG, KB_LEVEL_MSG,
} from "@/lib/kbFaqLabels.messages";
import type { KbFaqCancelBy, KbGateLogOrigin } from "@/lib/kbFaqTypes";
import type {
  KbDepartmentLevel, KbFaqReviewState, KbLifecycleSetting,
} from "@/lib/kbLifecycleTypes";

/**
 * Nhãn trạng thái FAQ theo R-6 (#9) — chữ người duyệt dùng, không phải chữ của
 * cổng tự động: `candidate` là hàng CHỜ DUYỆT (dù do cổng sinh hay người sửa lại
 * gửi lên), `published` là ĐÃ DUYỆT.
 */
const FAQ_STATUS_LABELS: Record<string, string> = translatedTable(FAQ_STATUS_MSG);

/** Tông màu theo trạng thái — semantic token (rules.md §3.7), một chỗ duy nhất. */
const FAQ_STATUS_TONE: Record<string, string> = {
  published: "bg-status-ok-bg text-status-ok",
  rejected: "bg-status-err-bg text-status-err",
  changes_requested: "bg-status-warn-bg text-status-warn",
  retracted: "bg-status-warn-bg text-status-warn",
  candidate: "bg-status-info-bg text-status-info",
  archived: "bg-line-soft text-muted",
  deleted: "bg-status-err-bg text-status-err",
};

const GATE_DECISION_LABELS: Record<string, string> = translatedTable(GATE_DECISION_MSG);

/**
 * Tên nút tiếng Việt cho từng thao tác trong `faq_store.FAQ_ACTIONS` (R-25). FE ánh
 * xạ TỪ VỰNG của server sang nhãn ở MỘT chỗ; mã thao tác lạ hiện nguyên trạng thay
 * vì ẩn đi (để một thao tác backend mới không âm thầm biến mất khỏi màn).
 */
const FAQ_ACTION_LABELS: Record<string, string> = translatedTable(FAQ_ACTION_MSG);

/** `faq_gate.REASONS` → tiếng Việt. Mã lạ được hiện nguyên trạng, không ẩn đi. */
const GATE_REASON_LABELS: Record<string, string> = translatedTable(GATE_REASON_MSG);

const CONFLICT_KIND_LABELS: Record<string, string> = translatedTable(CONFLICT_KIND_MSG);

/** `kb_faq.origin_kind` (R-18) → nguồn sinh hiển thị. */
const FAQ_ORIGIN_KIND_LABELS: Record<string, string> = translatedTable(FAQ_ORIGIN_KIND_MSG);

/** `kb_faq.removal_code` (R-8, §6.2) → vì sao FAQ rời tra cứu. */
const FAQ_REMOVAL_CODE_LABELS: Record<string, string> = translatedTable(FAQ_REMOVAL_CODE_MSG);

export const faqOriginKindLabel = (v: string): string => FAQ_ORIGIN_KIND_LABELS[v] ?? v;
export const faqRemovalCodeLabel = (v: string): string => FAQ_REMOVAL_CODE_LABELS[v] ?? v;
export const faqStatusLabel = (v: string): string => FAQ_STATUS_LABELS[v] ?? v;
export const faqStatusTone = (v: string): string => FAQ_STATUS_TONE[v] ?? "bg-line-soft text-muted";
/** Nhãn nút cho một mã thao tác của server (R-25). Mã lạ ⇒ hiện nguyên trạng. */
export const faqActionLabel = (v: string): string => FAQ_ACTION_LABELS[v] ?? v;
export const gateDecisionLabel = (v: string): string => GATE_DECISION_LABELS[v] ?? v;
export const gateReasonLabel = (v: string): string =>
  GATE_REASON_LABELS[v] ?? FAQ_REMOVAL_CODE_LABELS[v] ?? (v || "—");
export const conflictKindLabel = (v: string): string => CONFLICT_KIND_LABELS[v] ?? v;

/**
 * Chữ hiện ở cột "Nguồn" của mọi màn FAQ (tab FAQ · hàng chờ duyệt · Sửa FAQ) —
 * MỘT chỗ cho cả ba, R-5.
 *
 * Nhãn là của BACKEND (`section_label` / `source_section_label`, dựng bằng
 * `kb_citation_compact.section_label` — đúng luật chip trích dẫn trong chat). FE
 * **không** tự cắt `· dòng N` ra khỏi thang mục: đó là bề mặt nhãn thứ hai mà
 * rules.md §13.1 cấm, và là cách hai màn gọi một mục bằng hai tên.
 *
 * Ba trạng thái, phân biệt bằng `??` (KHÔNG phải `||`) — y như `CitationList`:
 *  - có nhãn ⇒ hiện nhãn;
 *  - nhãn `""` ⇒ backend đã kết luận "không có lá đọc được" ⇒ trả `""` để nơi gọi
 *    hiện dấu "—", KHÔNG rơi về thang mục thô (rơi về chính là in ra "dòng 154");
 *  - THIẾU khoá (backend trước đợt này) ⇒ rơi về `section_path`, qua `withoutCellCoords`
 *    (chắn hiển thị dùng chung, mirror `kb_cell_coords.without_coords`) để không rò toạ độ.
 */
export function faqSectionLabel(
  label: string | null | undefined, path: string | null | undefined,
): string {
  return withoutCellCoords(label ?? path).trim();
}

/**
 * Câu tiếng Việt gắn với mã lỗi — chỉ dùng khi backend KHÔNG kèm `message_vi`.
 *
 * `FORBIDDEN_FAQ_EDIT` (#10) là lỗi hay gặp nhất của HR: trước đây màn chỉ hiện
 * "Không lưu được FAQ", nên người dùng tưởng dữ liệu sai trong khi gốc là thiếu
 * quyền `kb.faq.edit`.
 */
export const ERROR_CODE_MESSAGES: Record<string, string> = translatedTable(ERROR_CODE_MSG);

// ── spec kb-doc-faq-lifecycle (R-1, R-2, R-7, R-17, R-21) ────────────────────

/**
 * 5 trạng thái FAQ của tài liệu nghiệp vụ (R-2) — SERVER tính (`review_state` trên hàng
 * `GET /kb/faq` / hàng chờ duyệt, `faq_review_state.review_state`); màn KHÔNG tự suy
 * Mở / Chờ duyệt. `null` (chuỗi duyệt không xác định) ⇒ màn hiện nhãn thô của `status`.
 */
export type FaqLifecycleState = KbFaqReviewState;

export const FAQ_LIFECYCLE_STATES: readonly FaqLifecycleState[] = [
  "open", "pending", "approved", "cancelled", "removed", "blocked",
];

const FAQ_LIFECYCLE_LABELS: Record<FaqLifecycleState, string> = translatedTable(FAQ_LIFECYCLE_MSG);

const FAQ_LIFECYCLE_TONE: Record<FaqLifecycleState, string> = {
  open: "bg-status-info-bg text-status-info",
  pending: "bg-status-warn-bg text-status-warn",
  approved: "bg-status-ok-bg text-status-ok",
  cancelled: "bg-status-err-bg text-status-err",
  removed: "bg-line-soft text-muted",
  blocked: "bg-status-warn-bg text-status-warn",
};

export const faqLifecycleLabel = (v: FaqLifecycleState): string => FAQ_LIFECYCLE_LABELS[v];
export const faqLifecycleTone = (v: FaqLifecycleState): string => FAQ_LIFECYCLE_TONE[v];

/** 8 trạng thái văn bản (R-1, `kb_document.lifecycle_status`). */
const DOC_LIFECYCLE_LABELS: Record<string, string> = translatedTable(DOC_LIFECYCLE_MSG);

const DOC_LIFECYCLE_TONE: Record<string, string> = {
  ocr_review: "bg-status-warn-bg text-status-warn",
  pending_effective: "bg-status-info-bg text-status-info",
  effective: "bg-status-ok-bg text-status-ok",
};

export const DOC_LIFECYCLE_STATES: readonly string[] = Object.keys(DOC_LIFECYCLE_LABELS);
/** Mã lạ hiện nguyên trạng; `null` (văn bản trước vòng đời) ⇒ "Chưa theo vòng đời". */
export const docLifecycleLabel = (v: string | null | undefined): string =>
  (v ? DOC_LIFECYCLE_LABELS[v] ?? v : t(FAQ_LABEL_MSG.docNoLifecycle));
export const docLifecycleTone = (v: string | null | undefined): string =>
  (v ? DOC_LIFECYCLE_TONE[v] ?? "bg-line-soft text-muted" : "bg-line-soft text-muted");

/** v2 R-36 / D-22 — `cancel_by` trên dây: AI huỷ (thay cho số `cancel_by_level`). */
const FAQ_CANCEL_BY_LABELS: Record<string, string> = translatedTable(FAQ_CANCEL_BY_MSG);

/** v2 R-36 / D-22 — `cancel_level`: FAQ đang ở cấp nào khi bị huỷ. */
const FAQ_CANCEL_LEVEL_LABELS: Record<string, string> = translatedTable(FAQ_CANCEL_LEVEL_MSG);

/** Mã lạ hiện nguyên trạng; `null` (chưa huỷ) ⇒ "—". */
export const faqCancelByLabel = (v: string | null | undefined): string =>
  (v ? FAQ_CANCEL_BY_LABELS[v] ?? v : "—");
export const faqCancelLevelCodeLabel = (v: string | null | undefined): string =>
  (v ? FAQ_CANCEL_LEVEL_LABELS[v] ?? v : "—");

/** v2 R-52 — `origin` của dòng nhật ký cổng: người quyết hay cổng tự động. */
const GATE_ORIGIN_LABELS: Record<string, string> = translatedTable(GATE_ORIGIN_MSG);

export const gateOriginLabel = (v: string | null | undefined): string =>
  (v ? GATE_ORIGIN_LABELS[v] ?? v : "—");

/** `cancel_by_level` (R-7): ai huỷ. */
export const faqCancelLevelLabel = (level: number | null | undefined): string =>
  (level === 2 ? KB_LEVEL_LABELS.lead : level === 1 ? KB_LEVEL_LABELS.author : "—");

/**
 * Mã hiển thị FAQ `<VB>-Fnnn` (R-21) — SERVER ghép (`display_code`). Hàng chưa được cấp
 * số (FAQ trước vòng đời) ⇒ nói rõ "chưa có mã", không bịa số và không lộ id nội bộ.
 */
export function faqCodeOf(row: { display_code?: string | null }): string {
  return row.display_code || t(FAQ_LABEL_MSG.noCode);
}

/** Cấp trong phòng ban (ADR-0097, `GET /kb/me/permissions`). */
export const KB_LEVEL_LABELS: Record<KbDepartmentLevel, string> = translatedTable(KB_LEVEL_MSG);

/** Câu R-17 / BR-19 khi bản ghi đã được người khác xử lý (409 `STALE_VERSION`). */
export function staleVersionText(by: string | null | undefined, at: string | null | undefined): string {
  const who = (by || "").trim() || t(FAQ_LABEL_MSG.someoneElse);
  const when = at ? fmtDateTime(at) : "";
  return when ? t(FAQ_LABEL_MSG.staleAt, { who, when }) : t(FAQ_LABEL_MSG.stale, { who });
}

// ── Tab FAQ v2 — tab con (R-50) + nhãn vai theo phòng ban (R-27) ─────────────

export type FaqSubTab = "c1" | "c2" | "all";
export const FAQ_SUB_TABS: readonly FaqSubTab[] = ["c1", "c2", "all"];

export interface FaqRoleLabels { author: string; lead: string }

const DEFAULT_ROLE_LABELS: FaqRoleLabels = {
  author: faqCancelByLabel("AUTHOR"),
  lead: faqCancelByLabel("LEAD"),
};

/**
 * Nhãn Cấp 1 / Cấp 2 của MỘT phòng ban: dòng riêng của phòng → dòng dùng chung → mặc
 * định ("Nhân viên soạn" / "Trưởng bộ phận"). `department` rỗng ⇒ dòng dùng chung.
 */
export function roleLabelsFor(
  settings: readonly KbLifecycleSetting[] | undefined, department?: string | null,
): FaqRoleLabels {
  const pick = (key: "role_label_author" | "role_label_lead", fallback: string): string => {
    const rows = (settings ?? []).filter((s) => s.key === key && typeof s.value === "string");
    const own = department ? rows.find((s) => s.department_slug === department) : undefined;
    const shared = rows.find((s) => !s.department_slug);
    const value = (own ?? shared)?.value;
    return typeof value === "string" && value.trim() ? value.trim() : fallback;
  };
  return {
    author: pick("role_label_author", DEFAULT_ROLE_LABELS.author),
    lead: pick("role_label_lead", DEFAULT_ROLE_LABELS.lead),
  };
}

/** "Huỷ bởi" hiển thị theo nhãn vai của phòng ban. */
export function cancelByText(by: KbFaqCancelBy | null | undefined, labels: FaqRoleLabels): string {
  if (by === "AUTHOR") return labels.author;
  if (by === "LEAD") return labels.lead;
  return faqCancelByLabel(by);
}

/** Nhãn + mô tả của 3 tab con (mockup §7), theo nhãn vai. */
export function subTabText(sub: FaqSubTab, labels: FaqRoleLabels): { label: string; desc: string } {
  const v = { author: labels.author, lead: labels.lead };
  switch (sub) {
    case "c1": return { label: t(FAQ_LABEL_MSG.c1Label, v), desc: t(FAQ_LABEL_MSG.c1Desc, v) };
    case "c2": return { label: t(FAQ_LABEL_MSG.c2Label, v), desc: t(FAQ_LABEL_MSG.c2Desc, v) };
    default: return { label: t(FAQ_LABEL_MSG.allLabel), desc: t(FAQ_LABEL_MSG.allDesc) };
  }
}

// ── Nhật ký cổng — tab con (R-52, v2 Autonomous Decisions, handoff S7-F) ─────────

export type GateLogTabId =
  | "all" | "stage-1" | "stage-2" | "cancel" | "removed" | "gate-blocked" | "override";

export interface GateLogTab {
  id: GateLogTabId;
  label: string;
  decision?: string;
  origin?: KbGateLogOrigin;
}

/**
 * Tab con → tham số `GET /kb/gate-log`. "Duyệt cấp 2" chỉ lấy lần NGƯỜI duyệt
 * (`origin=human`) — không lẫn lần cổng tự đăng khi danh mục không có chuỗi duyệt.
 */
/** Tab con kèm nhãn dịch lúc đọc (getter). */
function logTab(id: GateLogTabId, decision?: string, origin?: KbGateLogOrigin): GateLogTab {
  return { id, get label() { return t(GATE_LOG_TAB_MSG[id]); }, decision, origin };
}

export const GATE_LOG_TABS: readonly GateLogTab[] = [
  logTab("all"),
  logTab("stage-1", "stage_approved"),
  logTab("stage-2", "published", "human"),
  logTab("cancel", "rejected", "human"),
  logTab("removed", "retracted"),
  logTab("gate-blocked", "rejected", "system"),
  logTab("override", "overridden"),
];

/**
 * Nhãn quyết định của MỘT dòng nhật ký theo đúng tab con chứa nó (vd `rejected` + `human` ⇒
 * "Huỷ", `rejected` + `system` ⇒ "Cổng chặn"); không thuộc tab con nào ⇒ `null` (nơi gọi
 * dùng nhãn quyết định chung).
 */
export function gateLogRowLabel(decision: string, origin: string | null | undefined): string | null {
  const hit = GATE_LOG_TABS.find((t) => t.decision === decision && (!t.origin || t.origin === origin));
  return hit ? hit.label : null;
}
