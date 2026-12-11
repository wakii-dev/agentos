/**
 * Phần dùng chung của các thao tác vòng đời văn bản (spec kb-doc-faq-lifecycle
 * R-11 · R-12 · R-13, BR-07, BR-19): luật ngày BR-07 phía FE, thông điệp lỗi ghi,
 * và việc làm tươi dữ liệu sau một lần ghi.
 *
 * Luật ngày ở đây CHỈ để báo sớm — server kiểm lại và câu `message_vi` của server
 * luôn thắng (`docWriteError`). Không có luật trạng thái nào được suy ra ở FE: nút
 * nào bấm được là do server trả lỗi có mã (`DOCUMENT_SERVING`, `LEAD_ONLY`, …).
 */
import { useCallback } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import { faqErrorCode, faqErrorMessage, staleVersionOf } from "@/lib/kbFaqApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  toAfterToday: { id: "kb.doc-lifecycle-shared.to-after-today", defaultMessage: "Ngày hết hiệu lực phải sau hôm nay.", description: "Lỗi" },
  toAfterFrom: { id: "kb.doc-lifecycle-shared.to-after-from", defaultMessage: "Ngày hết hiệu lực phải sau ngày hiệu lực.", description: "Lỗi" },
  stale: { id: "kb.doc-lifecycle-shared.stale", defaultMessage: "Văn bản vừa được người khác xử lý — đã tải lại.", description: "Lỗi xung đột" },
  lifecycle: { id: "kb.doc-lifecycle-shared.lifecycle", defaultMessage: "Văn bản theo vòng đời — dùng các nút Sửa ngày / Gỡ văn bản.", description: "Lỗi" },
});

export const DOC_TEXTAREA_CLS =
  "mt-1 w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

/** Giới hạn lý do (cùng mức 500 ký tự của mockup / server). */
export const REASON_MAX = 500;

/** `YYYY-MM-DD` theo giờ địa phương của người đang bấm (ngày họ thấy trên màn). */
export function todayLocal(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/**
 * BR-07: ngày hiệu lực ở quá khứ được nhận; ngày hết hiệu lực phải SAU hôm nay và
 * SAU ngày hiệu lực. `checkTo=false` khi sửa ngày mà không đổi ngày hết hiệu lực
 * (server chỉ kiểm lại ngày đã đổi). Trả câu lỗi, hoặc `null` khi hợp lệ.
 */
export function validateDocDates(
  from: string, to: string, today: string = todayLocal(), checkTo = true,
): string | null {
  if (!to || !checkTo) return null;
  if (to <= today) return t(MSG.toAfterToday);
  if (from && to <= from) return t(MSG.toAfterFrom);
  return null;
}

/**
 * Lỗi của một thao tác ghi: `stale` = 409 `STALE_VERSION` (người khác vừa xử lý —
 * nơi gọi tải lại hàng); thông điệp ưu tiên `message_vi` của server.
 */
export function docWriteError(err: unknown, fallback: string): { message: string; stale: boolean } {
  const stale = staleVersionOf(err);
  if (stale) {
    return { message: stale.message_vi || t(MSG.stale), stale: true };
  }
  if (faqErrorCode(err) === "USE_LIFECYCLE_ROUTE") {
    return { message: faqErrorMessage(err, t(MSG.lifecycle)), stale: false };
  }
  return { message: faqErrorMessage(err, fallback), stale: false };
}

/** Làm tươi mọi thứ một thao tác vòng đời văn bản có thể đổi (văn bản, FAQ, cảnh báo, nhật ký). */
export function useDocLifecycleRefresh(): () => void {
  const qc = useQueryClient();
  return useCallback(() => {
    for (const key of [["kb", "documents"], ["kb", "faq"], ["kb", "warnings"], ["kb", "gate-log"], ["kb", "worklist"]]) {
      void qc.invalidateQueries({ queryKey: key });
    }
  }, [qc]);
}

/** Query param mà tab Văn bản đọc để mở thẳng một văn bản (xem handoff S4b-I2). */
export const KB_DOC_PARAM = "doc";
export const KB_TAB_PARAM = "tab";

/** Đường dẫn tới một văn bản trong tab "Văn bản" của màn quản trị (cùng pathname). */
export function kbDocumentSearch(documentId: number): string {
  return `?${KB_TAB_PARAM}=documents&${KB_DOC_PARAM}=${encodeURIComponent(String(documentId))}`;
}

const OPEN_FOR_CUTOVER = new Set(["pending_effective", "effective", "ocr_review"]);

/**
 * Bản thay thế đã được xác nhận nhưng chưa tra cứu ⇒ cutover đang hoãn (bản cũ vẫn
 * phục vụ). Chỉ đọc cột của hàng — không suy luật chuyển trạng thái.
 */
export function isCutoverDeferred(doc: KbLifecycleDocument): boolean {
  return doc.supersedes_id != null && doc.replace_confirmed === true && doc.serving === false
    && OPEN_FOR_CUTOVER.has(doc.lifecycle_status ?? "");
}
