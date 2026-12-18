/**
 * Tab FAQ v2 — luật lọc / nhóm THUẦN (không gọi mạng) của spec kb-doc-faq-lifecycle
 * **R-50** (tab con Cấp 1 / Cấp 2 / Tất cả, nhóm theo văn bản gốc, bộ lọc mới). Nhãn tab
 * con + nhãn vai (R-27) ở `kbFaqLabels.ts`.
 *
 * Mọi điều kiện đọc trường SERVER đã tính trên hàng (`review_state`, `origin_kind`,
 * `document_serving`, `document_lifecycle`, `cancel_by`, `gate_override`) — FE không
 * suy quyền: nút vẫn chỉ đến từ `allowed_actions`. Mọi bộ lọc do SERVER áp trước khi
 * cắt trang (`serverFaqFilters`, #3102 · #3112), trừ "quá hạn duyệt" (id lấy từ
 * `/kb/warnings`) chạy trên trang đã tải. `matchesViewFilters` áp lại cùng luật trên
 * hàng đang hiện, để hàng cũ giữ tạm lúc tải lại không lọt bộ lọc mới.
 */
import type { KbFaq, KbFaqCancelBy } from "@/lib/kbFaqTypes";
import type { KbFaqFilters } from "@/lib/kbFaqApi";
import type { FaqLifecycleState, FaqSubTab } from "@/lib/kbFaqLabels";
import type { KbWarningItem } from "@/lib/kbLifecycleTypes";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  docN: { id: "kb.faq-filters-lib.doc-n", defaultMessage: "Văn bản #{id}", description: "Tên thay thế khi văn bản không có tiêu đề; {id} = số văn bản" },
  noDoc: { id: "kb.faq-filters-lib.no-doc", defaultMessage: "Không có văn bản gốc", description: "Nhóm FAQ không có văn bản gốc" },
});

/** Trần `limit` của `GET /kb/faq` (`_kb_db.MAX_LIST_LIMIT`). */
export const FAQ_PAGE_LIMIT = 500;

/** Văn bản ở trạng thái cuối — FAQ của nó không còn ở hàng chờ nào. */
const TERMINAL_DOC_STATES = new Set([
  "removed", "expired", "superseded", "replace_rejected", "ocr_rejected",
]);

const isTerminalDoc = (row: KbFaq) => TERMINAL_DOC_STATES.has(row.document_lifecycle ?? "");

/**
 * Trạng thái R-2 của hàng: `review_state` của server; `null` (chuỗi mơ hồ / tenant chưa
 * có chuỗi) ⇒ ánh xạ thô từ `status` để bộ lọc không làm mất hàng.
 */
export function faqStateOf(row: KbFaq): FaqLifecycleState {
  if (row.review_state) return row.review_state;
  switch (row.status) {
    case "published": return "approved";
    case "rejected": return "cancelled";
    case "retracted": case "archived": case "deleted": return "removed";
    default: return "pending";
  }
}

/** Hàng Cấp 1 (mockup `inC1`): AI sinh, ở Mở, văn bản chưa tra cứu và chưa ở trạng thái cuối. */
export function inLevel1(row: KbFaq): boolean {
  return faqStateOf(row) === "open" && row.origin_kind === "AI"
    && !row.document_serving && !isTerminalDoc(row);
}

/**
 * Hàng Cấp 2 (mockup `inC2`, khớp owner-lock D-4): Chờ duyệt, hoặc Mở mà nguồn sinh là
 * `LEAD` hay văn bản đang tra cứu.
 */
export function inLevel2(row: KbFaq): boolean {
  if (isTerminalDoc(row)) return false;
  const state = faqStateOf(row);
  return state === "pending"
    || (state === "open" && (row.origin_kind === "LEAD" || !!row.document_serving));
}

export function inSubTab(sub: FaqSubTab, row: KbFaq): boolean {
  return sub === "c1" ? inLevel1(row) : sub === "c2" ? inLevel2(row) : true;
}

// ── Bộ lọc ───────────────────────────────────────────────────────────────────

/** "Còn hoạt động" = Mở + Chờ duyệt (spec R-50 — spec thắng mockup); "" = mọi trạng thái. */
export type FaqStateFilter = "active" | "" | FaqLifecycleState;
export const DEFAULT_FAQ_STATE_FILTER: FaqStateFilter = "active";

export interface FaqViewFilters {
  /** Mã FAQ (`VB-…-Fnnn`, gửi `display_code`) hoặc từ khoá / id (gửi `q`) — server lọc cả hai. */
  q?: string;
  state?: FaqStateFilter;
  category_id?: number;
  document_id?: number;
  needs_dup_review?: boolean;
  overridden?: boolean;
  /** #2769 — chỉ FAQ cổng đề xuất huỷ (`cancel_proposal`), chờ HR quyết. */
  proposed_cancel?: boolean;
  origin_kind?: string;
  cancel_by?: KbFaqCancelBy;
  cancel_reason_code?: string;
  over_sla?: boolean;
}

/** Ô tìm có dạng mã hiển thị FAQ / văn bản (`VB-2026-…`) ⇒ gửi `display_code` thay cho `q`. */
export const isDisplayCodeTerm = (term: string) => /^vb-/i.test(term.trim());

/** Các trạng thái R-2 của một lựa chọn lọc: "Còn hoạt động" = Mở + Chờ duyệt; "" = mọi trạng thái. */
function statesOf(filter: FaqStateFilter | undefined): readonly FaqLifecycleState[] {
  return !filter ? [] : filter === "active" ? ["open", "pending"] : [filter];
}

/** Bộ lọc gửi cho `GET /kb/faq` — server lọc trước khi cắt `limit`. */
export function serverFaqFilters(f: FaqViewFilters): KbFaqFilters {
  const term = (f.q ?? "").trim();
  const states = statesOf(f.state);
  return {
    q: term && !isDisplayCodeTerm(term) ? term : undefined,
    display_code: term && isDisplayCodeTerm(term) ? term : undefined,
    review_state: states.length ? states : undefined,
    origin_kind: f.origin_kind || undefined,
    cancel_by: f.cancel_by || undefined,
    cancel_reason_code: f.cancel_reason_code || undefined,
    gate_overridden: f.overridden ? true : undefined,
    proposed_cancel: f.proposed_cancel ? true : undefined,
    category_id: f.category_id,
    document_id: f.document_id,
    needs_dup_review: f.needs_dup_review ? true : undefined,
    limit: FAQ_PAGE_LIMIT,
  };
}

function stateMatches(filter: FaqStateFilter | undefined, state: FaqLifecycleState): boolean {
  return !filter || statesOf(filter).includes(state);
}

/** Id các FAQ đang quá SLA duyệt (`/kb/warnings?kind=faq_over_sla`, R-32). */
export function overSlaIds(items: readonly KbWarningItem[] | undefined): Set<number> {
  const out = new Set<number>();
  for (const it of items ?? []) {
    if (it.kind !== "faq_over_sla") continue;
    for (const f of it.faq ?? []) out.add(f.faq_id);
  }
  return out;
}

export function matchesViewFilters(row: KbFaq, f: FaqViewFilters, overSla: Set<number>): boolean {
  const term = (f.q ?? "").trim().toLowerCase();
  if (term && isDisplayCodeTerm(term)
    && !`${row.display_code ?? ""} ${row.document_display_code ?? ""}`.toLowerCase().includes(term)) {
    return false;
  }
  if (!stateMatches(f.state, faqStateOf(row))) return false;
  if (f.overridden && !row.gate_override) return false;
  if (f.proposed_cancel && row.cancel_proposal?.kind !== "proposed") return false;
  if (f.origin_kind && row.origin_kind !== f.origin_kind) return false;
  if (f.cancel_by && row.cancel_by !== f.cancel_by) return false;
  if (f.cancel_reason_code && row.cancel_reason_code !== f.cancel_reason_code) return false;
  if (f.over_sla && !overSla.has(row.id)) return false;
  return true;
}

// ── Nhóm theo văn bản gốc ────────────────────────────────────────────────────

export interface FaqDocGroup {
  /** Khoá ổn định của nhóm (`doc-<id>` hoặc `doc-none`). */
  key: string;
  documentId: number | null;
  code: string;
  title: string;
  serving: boolean;
  /** Văn bản đã ở trạng thái cuối ⇒ không mời thêm FAQ. */
  terminal: boolean;
  departmentSlug: string | null;
  rows: KbFaq[];
}

/** Nhóm giữ thứ tự xuất hiện của hàng (server sắp mới nhất trước). */
export function groupByDocument(rows: readonly KbFaq[]): FaqDocGroup[] {
  const groups = new Map<string, FaqDocGroup>();
  for (const row of rows) {
    const key = row.source_document_id != null ? `doc-${row.source_document_id}` : "doc-none";
    let g = groups.get(key);
    if (!g) {
      g = {
        key, documentId: row.source_document_id ?? null,
        code: row.document_display_code || row.doc_code || "",
        title: row.document_title || (row.source_document_id != null
          ? t(MSG.docN, { id: row.source_document_id }) : t(MSG.noDoc)),
        serving: !!row.document_serving, terminal: isTerminalDoc(row),
        departmentSlug: row.department_slug ?? null, rows: [],
      };
      groups.set(key, g);
    }
    g.rows.push(row);
  }
  return [...groups.values()];
}

/** Số câu "Cách hỏi cùng ý" hiện sẵn; phần còn lại sau "+n câu nữa". */
export const PARAPHRASES_SHOWN = 3;
