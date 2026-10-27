/**
 * Dữ liệu + luật lọc của cây "Văn bản → FAQ" (spec kb-doc-faq-lifecycle R-2, R-20).
 *
 * Mọi SỰ THẬT đến từ server (S4c-BE): trạng thái FAQ = `review_state`, mã = `display_code`,
 * số FAQ theo trạng thái = `faq_counts` của dòng văn bản, nút = `allowed_actions`. Ở đây
 * chỉ còn hai việc ĐỌC:
 *  1. `serverDocFilters` — trục lọc mà `GET /kb/documents` lọc được (trạng thái văn bản,
 *     đang tra cứu, phòng ban, cần tôi duyệt, thiếu FAQ) ⇒ `total` khớp bộ lọc.
 *  2. Trục backend CHƯA lọc được: ẩn trạng thái cuối (văn bản trước vòng đời có
 *     `lifecycle_status = null`, server không biểu diễn được "≠ cuối HOẶC null") và "AI không
 *     sinh FAQ" lọc trên trang đang hiện; trục mức FAQ (trạng thái, nguồn sinh, mã huỷ, nghi
 *     trùng, vượt cổng) lọc trên FAQ của văn bản — FAQ chỉ được tải khi văn bản được mở
 *     (hoặc khi người dùng bật một bộ lọc mức FAQ), KHÔNG tải để đếm.
 */
import { useQueries } from "@tanstack/react-query";
import { kbFaqApi } from "@/lib/kbFaqApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import type { KbDocumentFilters, KbLifecycleDocument } from "@/lib/kbDocTypes";
import { KB_DOCUMENT_TERMINAL_STATES } from "@/lib/kbDocTypes";
import type { FaqLifecycleState } from "@/lib/kbFaqLabels";

/** Trần FAQ đọc cho MỘT văn bản (backend kẹp `limit` ≤ 500). */
export const FAQ_PER_DOC = 500;

export interface DocFaqs {
  rows: KbFaq[];
  loading: boolean;
  error: unknown;
  /** Văn bản có nhiều FAQ hơn trần đọc — danh sách mở ra là CHƯA ĐỦ. */
  truncated: boolean;
}

/** Khoá truy vấn FAQ của một văn bản — dùng chung giữa cây và chỗ làm mới. */
export const docFaqKey = (documentId: number) =>
  ["kb", "faq", "list", { document_id: documentId, limit: FAQ_PER_DOC }] as const;

/** FAQ của các văn bản ĐANG MỞ (không phải mọi văn bản của trang). */
export function useDocTreeFaqs(documentIds: number[]): Map<number, DocFaqs> {
  const results = useQueries({
    queries: documentIds.map((id) => ({
      queryKey: docFaqKey(id),
      queryFn: () => kbFaqApi.listFaq({ document_id: id, limit: FAQ_PER_DOC }),
    })),
  });
  const out = new Map<number, DocFaqs>();
  documentIds.forEach((id, i) => {
    const r = results[i];
    const rows = r?.data?.faq ?? [];
    out.set(id, {
      rows, loading: !!r?.isLoading, error: r?.error ?? null,
      truncated: rows.length >= FAQ_PER_DOC,
    });
  });
  return out;
}

export type QuickId = "mine" | "serving" | "empty" | "dup" | "override" | "noai";

export const QUICK_CHIPS: { id: QuickId; label: string }[] = [
  { id: "mine", label: "Cần tôi duyệt" },
  { id: "serving", label: "Đang tra cứu" },
  { id: "empty", label: "Thiếu FAQ" },
  { id: "dup", label: "Nghi trùng" },
  { id: "override", label: "Đã vượt cổng" },
  { id: "noai", label: "AI không sinh FAQ" },
];

export interface DocTreeFilter {
  lifecycle: string;
  faqState: "" | FaqLifecycleState;
  serving: "" | "yes" | "no";
  department: string;
  originKind: string;
  reasonCode: string;
  hideTerminal: boolean;
  quick: QuickId[];
}

export const EMPTY_TREE_FILTER: DocTreeFilter = {
  lifecycle: "", faqState: "", serving: "", department: "", originKind: "", reasonCode: "",
  hideTerminal: true, quick: [],
};

/** Phần bộ lọc cây mà `GET /kb/documents` lọc được (ghép vào `KbDocumentFilters`). */
export function serverDocFilters(f: DocTreeFilter): KbDocumentFilters {
  const serving = f.quick.includes("serving") || f.serving === "yes" ? true
    : f.serving === "no" ? false : undefined;
  return {
    lifecycle_status: f.lifecycle || undefined,
    serving,
    department: f.department || undefined,
    needs_my_review: f.quick.includes("mine") || undefined,
    empty_faq_warning: f.quick.includes("empty") || undefined,
  };
}

const isTerminalDoc = (d: KbLifecycleDocument) =>
  !!d.lifecycle_status && KB_DOCUMENT_TERMINAL_STATES.includes(d.lifecycle_status);

/** Hàng chờ chính người đang xem duyệt được — đúng tập của server. */
export const needsMyApproval = (row: KbFaq) => (row.allowed_actions ?? []).includes("approve");

/** Bộ lọc ở mức FAQ đang bật ⇒ cây tự mở văn bản có FAQ và chỉ hiện FAQ khớp. */
export function faqFilterActive(f: DocTreeFilter): boolean {
  return !!(f.faqState || f.originKind || f.reasonCode)
    || f.quick.some((q) => q === "mine" || q === "dup" || q === "override");
}

export function faqMatches(row: KbFaq, f: DocTreeFilter): boolean {
  if (f.faqState && row.review_state !== f.faqState) return false;
  if (f.originKind && row.origin_kind !== f.originKind) return false;
  if (f.reasonCode && row.cancel_reason_code !== f.reasonCode) return false;
  if (f.quick.includes("mine") && !needsMyApproval(row)) return false;
  if (f.quick.includes("dup") && !row.needs_dup_review) return false;
  if (f.quick.includes("override") && !row.gate_override) return false;
  return true;
}

/**
 * Văn bản có hiện không — CHỈ các trục server chưa lọc. `faqs` = FAQ đã tải của văn bản
 * (khi bộ lọc mức FAQ bật); chưa tải xong ⇒ vẫn hiện (không ẩn khi chưa biết).
 */
export function docMatches(d: KbLifecycleDocument, f: DocTreeFilter, faqs?: DocFaqs): boolean {
  if (f.hideTerminal && !f.lifecycle && isTerminalDoc(d)) return false;
  if (f.quick.includes("noai") && !d.ai_no_faq) return false;
  if (f.faqState && (d.faq_counts?.[f.faqState] ?? 0) === 0) return false;
  if (faqFilterActive(f)) {
    if ((d.faq_counts?.total ?? 0) === 0) return false;
    if (faqs && !faqs.loading && !faqs.error && !faqs.rows.some((r) => faqMatches(r, f))) return false;
  }
  return true;
}
