/**
 * Nhật ký cổng › vòng đời VĂN BẢN: nhãn lý do (`reason_code`) + cách đọc cột `detail`.
 *
 * Từ vựng lý do là `DOC_LIFECYCLE_GATE` của `services/runtime/knowledge/doc_lifecycle_journal.py`;
 * test `kbGateLogLabels.test.ts` đọc thẳng bảng đó, nên thêm một động từ vòng đời ở BE mà quên nhãn
 * ở đây ⇒ test đỏ (#1733). Mã lạ vẫn không vỡ: `gateReasonLabel` hiện lại mã nguyên trạng.
 *
 * `detail` của dòng vòng đời là JSON gọn do `journal_event` ghi (`{from,to,row_version,reason,…}`):
 * người đọc thấy câu + vài cặp "nhãn: giá trị" (qua `describePayload`, cùng đường với nhật ký hệ
 * thống), JSON gốc nằm sau "Chi tiết kỹ thuật". `detail` không phải JSON (chữ tự do) giữ nguyên.
 */
import { describePayload, type PayloadView } from "@/lib/auditPayload";
import { docLifecycleLabel } from "@/lib/kbLabels";
import { translatedTable } from "@/lib/kbI18n";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  created: { id: "kb.gate-log-tab.reason-document-created", defaultMessage: "Văn bản được tạo", description: "Lý do vòng đời văn bản `document_created`" },
  reingested: { id: "kb.gate-log-tab.reason-document-reingested", defaultMessage: "Nạp lại nội dung văn bản", description: "Lý do vòng đời văn bản `document_reingested`" },
  recategorized: { id: "kb.gate-log-tab.reason-document-recategorized", defaultMessage: "Đổi danh mục văn bản", description: "Lý do vòng đời văn bản `document_recategorized`" },
  archived: { id: "kb.gate-log-tab.reason-document-archived", defaultMessage: "Gỡ văn bản", description: "Lý do vòng đời văn bản `document_archived`" },
  restored: { id: "kb.gate-log-tab.reason-document-restored", defaultMessage: "Khôi phục văn bản", description: "Lý do vòng đời văn bản `document_restored`" },
  superseded: { id: "kb.gate-log-tab.reason-document-superseded", defaultMessage: "Văn bản bị thay thế", description: "Lý do vòng đời văn bản `document_superseded`" },
  ocrApproved: { id: "kb.gate-log-tab.reason-document-ocr-approved", defaultMessage: "Duyệt bản OCR", description: "Lý do vòng đời văn bản `document_ocr_approved`" },
  ocrRejected: { id: "kb.gate-log-tab.reason-document-ocr-rejected", defaultMessage: "Từ chối bản OCR", description: "Lý do vòng đời văn bản `document_ocr_rejected`" },
  effective: { id: "kb.gate-log-tab.reason-document-effective", defaultMessage: "Văn bản có hiệu lực", description: "Lý do vòng đời văn bản `document_effective`" },
  pendingEffective: { id: "kb.gate-log-tab.reason-document-pending-effective", defaultMessage: "Văn bản chờ hiệu lực", description: "Lý do vòng đời văn bản `document_pending_effective`" },
  removed: { id: "kb.gate-log-tab.reason-document-removed", defaultMessage: "Văn bản bị gỡ khỏi tra cứu", description: "Lý do vòng đời văn bản `document_removed`" },
  expired: { id: "kb.gate-log-tab.reason-document-expired", defaultMessage: "Văn bản hết hiệu lực", description: "Lý do vòng đời văn bản `document_expired`" },
  replaceRejected: { id: "kb.gate-log-tab.reason-document-replace-rejected", defaultMessage: "Từ chối thay thế văn bản", description: "Lý do vòng đời văn bản `document_replace_rejected`" },
  replaceConfirmed: { id: "kb.gate-log-tab.reason-document-replace-confirmed", defaultMessage: "Xác nhận thay thế văn bản", description: "Lý do vòng đời văn bản `document_replace_confirmed`" },
  ocrEdited: { id: "kb.gate-log-tab.reason-document-ocr-edited", defaultMessage: "Sửa nội dung OCR", description: "Lý do vòng đời văn bản `document_ocr_edited`" },
  reuploaded: { id: "kb.gate-log-tab.reason-document-reuploaded", defaultMessage: "Tải lại tệp văn bản", description: "Lý do vòng đời văn bản `document_reuploaded`" },
  datesEdited: { id: "kb.gate-log-tab.reason-document-dates-edited", defaultMessage: "Sửa ngày hiệu lực văn bản", description: "Lý do vòng đời văn bản `document_dates_edited`" },
  technical: { id: "kb.gate-log-tab.detail.technical", defaultMessage: "Chi tiết kỹ thuật", description: "Nút mở rộng chứa JSON gốc của cột chi tiết nhật ký cổng" },
});

/** `kb_gate_log.reason_code` của nhật ký vòng đời văn bản → nhãn. */
export const DOC_REASON_LABELS: Readonly<Record<string, string>> = translatedTable({
  document_created: MSG.created, document_reingested: MSG.reingested, document_recategorized: MSG.recategorized,
  document_archived: MSG.archived, document_restored: MSG.restored, document_superseded: MSG.superseded,
  document_ocr_approved: MSG.ocrApproved, document_ocr_rejected: MSG.ocrRejected,
  document_effective: MSG.effective, document_pending_effective: MSG.pendingEffective,
  document_removed: MSG.removed, document_expired: MSG.expired,
  document_replace_rejected: MSG.replaceRejected, document_replace_confirmed: MSG.replaceConfirmed,
  document_ocr_edited: MSG.ocrEdited, document_reuploaded: MSG.reuploaded, document_dates_edited: MSG.datesEdited,
});

export interface GateDetailView extends PayloadView {
  /** Chuỗi gốc của cột `detail` (cho phần kỹ thuật); `""` khi không có. */
  rawText: string;
  /** `detail` là chữ tự do (không phải JSON object) ⇒ in nguyên văn, không có phần kỹ thuật. */
  freeText: boolean;
}

function parseObject(detail: string): Record<string, unknown> | null {
  if (!detail.trim().startsWith("{")) return null;
  try {
    const v: unknown = JSON.parse(detail);
    return v !== null && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** `detail` của dòng nhật ký cổng → câu + cặp đọc được + phần kỹ thuật (xem đầu file). */
export function describeGateDetail(detail: string | null | undefined): GateDetailView {
  const rawText = detail ?? "";
  const obj = parseObject(rawText);
  if (!obj) {
    return { sentence: "", sentenceRaw: "", facts: [], technical: [], rawText, freeText: rawText !== "" };
  }
  // from/to là trạng thái vòng đời (`effective`…): dịch bằng nhãn trạng thái, không để mã máy lọt ra.
  const payload: Record<string, unknown> = { ...obj };
  for (const k of ["from", "to"] as const) {
    if (typeof payload[k] === "string") payload[k] = docLifecycleLabel(payload[k] as string).text;
  }
  const view = describePayload(payload, 6);
  // Số phiên bản bản ghi chỉ có ích khi truy vết ⇒ xuống phần kỹ thuật.
  for (const f of view.facts.filter((x) => x.key === "row_version")) view.technical.push({ ...f, value: "" });
  view.facts = view.facts.filter((f) => f.key !== "row_version");
  const reason = typeof obj.reason === "string" ? obj.reason : "";
  if (reason) {
    view.facts = view.facts.filter((f) => f.key !== "reason");
    view.sentence = reason;
  }
  return { ...view, rawText, freeText: false };
}

export const gateDetailTechnicalLabel = (): string => t(MSG.technical);
