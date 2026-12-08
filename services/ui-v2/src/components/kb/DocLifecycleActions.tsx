/**
 * Thao tác vòng đời của MỘT văn bản ở trang chi tiết (spec kb-doc-faq-lifecycle R-11, R-13,
 * R-22, v2 R-30, R-49 — UC5/6/8/11/12).
 *
 * Tập nút = `allowed_actions` của hàng (`doc_actions.DOC_ACTIONS`) — server tính bằng ĐÚNG
 * luật của endpoint ghi; FE không suy luật nào: `dates` ⇒ Sửa ngày hiệu lực · `reupload` ⇒
 * Tải lại file · `remove` ⇒ Gỡ văn bản · `replacement_confirm|_reject` ⇒ Xác nhận / Từ chối
 * thay thế · `add_faq` ⇒ "+ Thêm FAQ" (nơi gắn mở hộp thêm).
 *
 * v2 R-30: KHÔNG có nút duyệt / từ chối OCR ở đây — chỉ "Đọc nội dung để duyệt OCR"
 * (`onReadOcr`, mở tab "Nội dung đã trích" nơi đặt bộ duyệt). v2: không có "Ngừng hiệu lực"
 * (dùng Gỡ văn bản hoặc Sửa ngày hiệu lực).
 * Ngoài nút: banner cutover hoãn + `duplicate_warnings`.
 */
import { useState } from "react";
import { CalendarClock, Plus, RefreshCw, ScanSearch, Trash2 } from "lucide-react";
import {
  KB_DOCUMENT_TERMINAL_STATES, type KbDocumentAction, type KbLifecycleDocumentDetail,
} from "@/lib/kbDocTypes";
import { canReviewOcr } from "@/lib/kbDocLabels";
import { Button } from "@/components/ui";
import { DocDatesDialog } from "@/components/kb/DocDatesDialog";
import { DocDuplicateWarnings } from "@/components/kb/DocDuplicateWarnings";
import { DocReplacementActions } from "@/components/kb/DocReplacementActions";
import { DocReplacementBanner } from "@/components/kb/DocReplacementBanner";
import { DocReuploadDialog } from "@/components/kb/DocReuploadDialog";
import { DocumentRetireDialog } from "@/components/kb/DocumentRetireDialog";
import { useDocLifecycleRefresh } from "@/components/kb/DocLifecycleShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  ocr: { id: "kb.doc-lifecycle-actions.ocr", defaultMessage: "Đọc nội dung để duyệt OCR", description: "Nút thao tác văn bản" },
  ocrAria: { id: "kb.doc-lifecycle-actions.ocr-aria", defaultMessage: "Đọc nội dung để duyệt OCR: {title}", description: "aria-label" },
  addFaq: { id: "kb.doc-lifecycle-actions.add-faq", defaultMessage: "Thêm FAQ", description: "Nút thao tác văn bản" },
  addFaqAria: { id: "kb.doc-lifecycle-actions.add-faq-aria", defaultMessage: "Thêm FAQ vào văn bản: {title}", description: "aria-label" },
  dates: { id: "kb.doc-lifecycle-actions.dates", defaultMessage: "Sửa ngày hiệu lực", description: "Nút thao tác văn bản" },
  endDate: { id: "kb.doc-lifecycle-actions.end-date", defaultMessage: "Sửa ngày hết hiệu lực", description: "Nút: sửa ngày hết hiệu lực của văn bản bị thay thế" },
  endDateAria: { id: "kb.doc-lifecycle-actions.end-date-aria", defaultMessage: "Sửa ngày hết hiệu lực: {title}", description: "aria-label" },
  datesAria: { id: "kb.doc-lifecycle-actions.dates-aria", defaultMessage: "Sửa ngày hiệu lực: {title}", description: "aria-label" },
  reupload: { id: "kb.doc-lifecycle-actions.reupload", defaultMessage: "Tải lại file", description: "Nút thao tác văn bản" },
  reuploadAria: { id: "kb.doc-lifecycle-actions.reupload-aria", defaultMessage: "Tải lại tệp: {title}", description: "aria-label" },
  remove: { id: "kb.doc-lifecycle-actions.remove", defaultMessage: "Gỡ văn bản", description: "Nút thao tác văn bản" },
  removeAria: { id: "kb.doc-lifecycle-actions.remove-aria", defaultMessage: "Gỡ văn bản: {title}", description: "aria-label" },
});

const BTN = "px-2 py-1 text-xs";

type Dialog = "dates" | "reupload" | "remove";

export interface DocumentLifecycleActionsProps {
  /** Hàng văn bản như `GET /kb/documents/{id}` trả. */
  doc: KbLifecycleDocumentDetail;
  /** Gọi sau mỗi lần ghi thành công và khi 409 `STALE_VERSION` — nơi gắn tải lại hàng. */
  onChanged?: () => void;
  /** Có ⇒ hiện "Đọc nội dung để duyệt OCR" khi người xem duyệt được OCR. */
  onReadOcr?: () => void;
  /** Có ⇒ hiện "+ Thêm FAQ" khi server trao `add_faq`. */
  onAddFaq?: () => void;
}

export function DocumentLifecycleActions({ doc, onChanged, onReadOcr, onAddFaq }: DocumentLifecycleActionsProps) {
  const refresh = useDocLifecycleRefresh();
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const status = doc.lifecycle_status;
  const has = (a: KbDocumentAction) => (doc.allowed_actions ?? []).includes(a);
  // Trạng thái cuối không có lối ra; riêng "Bị thay thế" còn sửa ngày hết hiệu lực khi
  // server trao `dates` (#2778) — và chỉ nút đó.
  const terminal = !!status && KB_DOCUMENT_TERMINAL_STATES.includes(status);
  if (!status || (terminal && !(status === "superseded" && has("dates")))) return null;
  if (terminal) {
    return (
      <div className="flex flex-wrap items-start gap-1" data-testid={`doc-lifecycle-actions-${doc.id}`}>
        <Button variant="ghost" className={BTN} onClick={() => setDialog("dates")}
          aria-label={t(MSG.endDateAria, { title: doc.title })}>
          <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
          {t(MSG.endDate)}
        </Button>
        {dialog === "dates" && (
          <DocDatesDialog doc={doc} onClose={() => setDialog(null)}
            onChanged={() => { refresh(); onChanged?.(); }} />
        )}
      </div>
    );
  }

  const changed = () => {
    refresh();
    onChanged?.();
  };
  const close = () => setDialog(null);

  return (
    <div className="flex flex-col gap-2" data-testid={`doc-lifecycle-actions-${doc.id}`}>
      <DocReplacementBanner doc={doc} />
      <DocDuplicateWarnings warnings={doc.duplicate_warnings} />
      <div className="flex flex-wrap items-start gap-1">
        {onReadOcr && canReviewOcr(doc) && (
          <Button className={BTN} onClick={onReadOcr} aria-label={t(MSG.ocrAria, { title: doc.title })}>
            <ScanSearch className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.ocr)}
          </Button>
        )}
        <DocReplacementActions doc={doc} onChanged={changed} buttonCls={BTN} />
        {onAddFaq && has("add_faq") && (
          <Button variant="ghost" className={BTN} onClick={onAddFaq} aria-label={t(MSG.addFaqAria, { title: doc.title })}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.addFaq)}
          </Button>
        )}
        {has("dates") && (
          <Button variant="ghost" className={BTN} onClick={() => setDialog("dates")}
            aria-label={t(MSG.datesAria, { title: doc.title })}>
            <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.dates)}
          </Button>
        )}
        {has("reupload") && (
          <Button variant="ghost" className={BTN} onClick={() => setDialog("reupload")}
            aria-label={t(MSG.reuploadAria, { title: doc.title })}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.reupload)}
          </Button>
        )}
        {has("remove") && (
          <Button variant="ghost" className={BTN} onClick={() => setDialog("remove")}
            aria-label={t(MSG.removeAria, { title: doc.title })}>
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.remove)}
          </Button>
        )}
      </div>
      {dialog === "dates" && <DocDatesDialog doc={doc} onClose={close} onChanged={changed} />}
      {dialog === "reupload" && <DocReuploadDialog doc={doc} onClose={close} onChanged={changed} />}
      {dialog === "remove" && <DocumentRetireDialog doc={doc} onClose={close} onChanged={changed} />}
    </div>
  );
}
