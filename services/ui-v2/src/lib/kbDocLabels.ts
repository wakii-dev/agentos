/**
 * Nhãn + luật hiển thị của tab **Văn bản** v2 (spec kb-doc-faq-lifecycle R-28, R-29, R-30,
 * R-49, R-52, D-24) — dòng ⚠, cột Trạng thái, số FAQ, tab con chi tiết, liên kết tab Bảng
 * bị giữ, biểu mẫu tải lên. Tách khỏi `kbLabels.ts` (rules.md §6.2 budget).
 *
 * Mọi thứ ở đây CHỈ ĐỌC cột của hàng mà server trả (`lifecycle_status`, `status`,
 * `serving`, `faq_counts`, `processing_warning`, `allowed_actions`…) — không suy luật
 * chuyển trạng thái hay quyền ở FE.
 */
import { ApiError, isPermissionDenied, NO_PERMISSION_MESSAGE } from "@/lib/http";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import {
  KB_DOCUMENT_TERMINAL_STATES, type KbCategory, type KbDocumentFaqCounts,
  type KbDocumentProcessingWarning, type KbLifecycleDocument,
} from "@/lib/kbDocTypes";
import type { KbMyPermissions } from "@/lib/kbLifecycleTypes";

// ── Dòng ⚠ dưới tên văn bản (R-49) ────────────────────────────────────────────

export type DocWarnTone = "warn" | "err";

export interface DocWarning {
  tone: DocWarnTone;
  text: string;
}

const isTerminal = (d: KbLifecycleDocument) =>
  !!d.lifecycle_status && KB_DOCUMENT_TERMINAL_STATES.includes(d.lifecycle_status);

/**
 * Cảnh báo cần xử lý của MỘT văn bản, theo thứ tự ưu tiên của mockup (`todos`). Văn bản ở
 * trạng thái cuối không có cảnh báo. "Xử lý một phần" KHÔNG ở đây — nó có dòng ⚠ riêng
 * (`partialWarningText`). Không cái nào là trạng thái: cột Trạng thái không chứa chúng.
 */
export function docWarnings(d: KbLifecycleDocument): DocWarning[] {
  if (isTerminal(d)) return [];
  const out: DocWarning[] = [];
  const counts = d.faq_counts;
  if (d.lifecycle_status === "ocr_review") out.push({ tone: "warn", text: "Chờ duyệt OCR" });
  if (d.status === "failed") {
    out.push({
      tone: "err",
      text: "Lỗi xử lý sau 3 lần thử lại — người tải lên hoặc Trưởng bộ phận gỡ rồi tải lại",
    });
  }
  if (d.serving && (counts?.approved ?? 0) === 0) {
    out.push({ tone: "err", text: "Đang tra cứu nhưng 0 FAQ Đã duyệt" });
  }
  if (d.ai_no_faq) out.push({ tone: "warn", text: "AI không sinh được FAQ — cần thêm FAQ thủ công" });
  if (d.supersedes_id != null && d.replace_confirmed === false) {
    out.push({ tone: "warn", text: "Chờ Trưởng bộ phận xác nhận thay thế" });
  }
  return out;
}

/** "Xử lý một phần" (R-29, D-24): `null` khi không thiếu gì hoặc văn bản đã ở trạng thái cuối. */
export function partialWarningText(d: KbLifecycleDocument): string | null {
  const pw: KbDocumentProcessingWarning | null | undefined = d.processing_warning;
  if (!pw || isTerminal(d)) return null;
  const parts: string[] = [];
  if (pw.tables_quarantined > 0) parts.push(`${pw.tables_quarantined} bảng bị giữ`);
  if (pw.pages_unextracted > 0) parts.push(`${pw.pages_unextracted} trang không trích được chữ`);
  if (parts.length === 0) return null;
  return `Xử lý một phần — ${parts.join(" · ")}`;
}

export const PARTIAL_NOTE =
  "Văn bản vẫn được coi là xử lý Hoàn tất; phần bị bỏ qua không dùng để trả lời.";

// ── Cột Trạng thái: trạng thái văn bản + trạng thái tra cứu (2 dòng riêng) ───────

export type ServingView = { kind: "none" } | { kind: "off" } | { kind: "on"; faq: number };

/** Không hiện gì cho văn bản ở trạng thái cuối / Chờ duyệt OCR (mockup `servLine`). */
export function servingView(d: KbLifecycleDocument): ServingView {
  if (isTerminal(d) || d.lifecycle_status === "ocr_review") return { kind: "none" };
  if (!d.serving) return { kind: "off" };
  return { kind: "on", faq: d.faq_counts?.served ?? 0 };
}

/** FAQ còn hoạt động = Mở + Chờ duyệt + Đã duyệt. */
export function activeFaqCount(c: KbDocumentFaqCounts | undefined): number {
  return c ? c.open + c.pending + c.approved : 0;
}

/** Danh sách có "Đọc nội dung để duyệt OCR" — bộ duyệt OCR chỉ nằm ở tab "Nội dung đã trích". */
export function canReviewOcr(d: KbLifecycleDocument): boolean {
  const a = d.allowed_actions ?? [];
  return d.lifecycle_status === "ocr_review"
    && (a.includes("ocr_approve") || a.includes("ocr_reject") || a.includes("ocr_edit"));
}

// ── Ngày ───────────────────────────────────────────────────────────────────────

/** `YYYY-MM-DD…` → `dd/mm/yyyy`; giá trị lạ hiện nguyên. */
export function formatDay(iso: string | null | undefined): string {
  if (!iso) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso;
}

/** Hiệu lực của văn bản v2 (R-28: luôn có ngày hiệu lực) — "dd/mm/yyyy → vô thời hạn". */
export function effectText(from: string | null, to: string | null): string {
  return `${formatDay(from)} → ${to ? formatDay(to) : "vô thời hạn"}`;
}

// ── Số FAQ theo trạng thái ở trang chi tiết (R-49) ───────────────────────────────

export interface DocFaqStats {
  open: number;
  pending: number;
  approved: number;
  cancelledCap1: number;
  cancelledCap2: number;
  /** Huỷ nhưng server không trả cấp (dữ liệu cũ) — vẫn đếm, không gán bừa cấp. */
  cancelledOther: number;
  removed: number;
  /** FAQ thêm lẻ (`origin_kind` MANUAL_AUTHOR / MANUAL_LEAD). */
  manual: number;
  /** Huỷ / (Đã duyệt + Huỷ), làm tròn %; `null` khi chưa có quyết định. */
  cancelRate: number | null;
}

/** Đếm từ FAQ của văn bản (cấp huỷ + thêm lẻ chỉ có trên từng dòng FAQ). */
export function docFaqStats(rows: KbFaq[]): DocFaqStats {
  const s: DocFaqStats = {
    open: 0, pending: 0, approved: 0, cancelledCap1: 0, cancelledCap2: 0, cancelledOther: 0,
    removed: 0, manual: 0, cancelRate: null,
  };
  for (const r of rows) {
    const st = r.review_state;
    if (st === "open") s.open += 1;
    else if (st === "pending") s.pending += 1;
    else if (st === "approved") s.approved += 1;
    else if (st === "removed") s.removed += 1;
    else if (st === "cancelled") {
      if (r.cancel_level === "CAP_1") s.cancelledCap1 += 1;
      else if (r.cancel_level === "CAP_2") s.cancelledCap2 += 1;
      else s.cancelledOther += 1;
    }
    if ((r.origin_kind ?? "").startsWith("MANUAL")) s.manual += 1;
  }
  const cancelled = s.cancelledCap1 + s.cancelledCap2 + s.cancelledOther;
  const decided = s.approved + cancelled;
  s.cancelRate = decided > 0 ? Math.round((cancelled / decided) * 100) : null;
  return s;
}

// ── Liên kết trong màn quản trị ─────────────────────────────────────────────────

/** Tab con của trang chi tiết văn bản — đi trên URL (`?doc_view=`), giá trị tiếng Anh. */
export type DocView = "info" | "source" | "content";
export const DOC_VIEWS: { id: DocView; label: string }[] = [
  { id: "info", label: "Thông tin" },
  { id: "source", label: "Bản gốc" },
  { id: "content", label: "Nội dung đã trích" },
];
export const KB_DOC_VIEW_PARAM = "doc_view";

export function parseDocView(raw: string | null): DocView {
  return DOC_VIEWS.some((v) => v.id === raw) ? (raw as DocView) : "info";
}

// ── Bảng bị giữ — lọc theo văn bản (R-29, R-52) ─────────────────────────────────

/** Tham số URL của tab Bảng bị giữ: chỉ bảng của một văn bản (cùng tên tham số API). */
export const KB_QUARANTINE_DOC_PARAM = "document_id";
/** Id tab Bảng bị giữ (khớp `TABS` của `pages/KbAdmin.tsx`). */
export const KB_QUARANTINE_TAB = "quarantine";

/** Đường dẫn tới tab Bảng bị giữ đã lọc theo một văn bản (link "Xử lý một phần"); `tab` = `KB_TAB_PARAM`. */
export function kbQuarantineSearch(documentId: number): string {
  return `?tab=${KB_QUARANTINE_TAB}&${KB_QUARANTINE_DOC_PARAM}=${encodeURIComponent(String(documentId))}`;
}

/** `?document_id=` hợp lệ (số nguyên ≥ 1) hoặc `undefined` (giá trị lạ ⇒ bỏ lọc, không gửi 422). */
export function parseDocumentIdParam(raw: string | null): number | undefined {
  if (!raw || !/^\d+$/.test(raw)) return undefined;
  const n = Number(raw);
  return n >= 1 ? n : undefined;
}

// ── Biểu mẫu tải lên (R-28, R-31, R-33) ─────────────────────────────────────────

export const QMS_LINK_HINT =
  "Liên kết QMS: hệ thống đọc nội dung một lần lúc tải lên, không tự đồng bộ về sau. " +
  "QMS có bản mới thì tải lên văn bản thay thế.";

/** SHA-256 (hex) của tệp, tính ở trình duyệt bằng Web Crypto — để kiểm trùng trước khi gửi. */
export async function sha256Hex(file: Blob): Promise<string> {
  const buf = typeof file.arrayBuffer === "function"
    ? await file.arrayBuffer()
    : await new Response(file).arrayBuffer();
  const digest = await crypto.subtle.digest("SHA-256", buf);
  return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** Lỗi của `POST /kb/documents`: ưu tiên `message_vi` của server. */
export function uploadErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (isPermissionDenied(error)) return NO_PERMISSION_MESSAGE;
    if (error.status === 403) return faqErrorMessage(error, "Bạn không có quyền tải văn bản lên.");
    if (error.status === 409) return faqErrorMessage(error, "Không chọn được văn bản thay thế này.");
    if (error.status === 422) {
      return faqErrorMessage(error, `Dữ liệu chưa hợp lệ: ${error.body || "kiểm tra lại các trường."}`);
    }
    if (error.status === 413) return "Tệp vượt quá dung lượng cho phép.";
  }
  return "Không tải lên được — vui lòng thử lại.";
}

/**
 * Danh mục được chọn ở biểu mẫu tải lên (R-4, D-15): chỉ danh mục của phòng ban mà người
 * xem có cấp (Nhân viên soạn / Trưởng bộ phận) theo `GET /kb/me/permissions` — quyền đọc từ
 * token, FE không giữ dữ liệu phân quyền (ADR-0097). Chưa biết quyền ⇒ rỗng (fail-closed);
 * server vẫn chặn 403 `FORBIDDEN_DEPARTMENT` / `ADMIN_READ_ONLY`.
 */
export function uploadableCategories<C extends KbCategory>(
  categories: C[], me: KbMyPermissions | undefined,
): C[] {
  const mine = new Set((me?.departments ?? []).map((d) => d.department));
  return categories.filter((c) => !!c.owner_department_slug && mine.has(c.owner_department_slug));
}

/** Câu báo thiếu trường bắt buộc của biểu mẫu (R-28), hoặc `null`. Server kiểm lại. */
export function missingUploadField(f: {
  hasSource: boolean; source: "file" | "link"; docCode: string; effectiveFrom: string;
  categoryId: string; scopeCount: number;
}): string | null {
  if (!f.hasSource) {
    return f.source === "file"
      ? "Chọn tệp văn bản (PDF, DOCX, XLSX, PPTX, HTML, MD hoặc TXT) trước khi tải lên."
      : "Dán liên kết văn bản, bắt đầu bằng http:// hoặc https://";
  }
  if (!f.docCode.trim()) return "Nhập mã văn bản.";
  if (!f.effectiveFrom) return "Ngày hiệu lực bắt buộc.";
  if (!f.categoryId) return "Chọn danh mục nghiệp vụ.";
  if (f.scopeCount === 0) return "Chọn ít nhất một phạm vi áp dụng.";
  return null;
}

// ── Bộ lọc danh sách ────────────────────────────────────────────────────────────

/** Ô "Trạng thái" lọc theo trạng thái văn bản (`lifecycle_status`, R-1). */
export const DOC_LIST_STATES = [
  "ocr_review", "pending_effective", "effective", "removed", "expired", "superseded",
  "replace_rejected", "ocr_rejected",
] as const;
