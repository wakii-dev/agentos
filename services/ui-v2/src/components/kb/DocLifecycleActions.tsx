/**
 * Thao tác vòng đời của MỘT văn bản (spec kb-doc-faq-lifecycle R-1, R-11, R-12, R-13,
 * R-22 — UC3/4/5/6/8/11/12) — một component để cây Văn bản → FAQ và màn chi tiết cùng
 * gắn vào, không mỗi nơi một bộ nút.
 *
 * Tập nút = `allowed_actions` của hàng (S4c-BE, `doc_actions.DOC_ACTIONS`) — server tính
 * bằng ĐÚNG luật của endpoint ghi (trạng thái × cấp × phòng ban × admin chỉ đọc), FE
 * không suy luật nào: `dates` ⇒ Sửa ngày · `reupload` ⇒ Tải lại tệp · `remove` ⇒ Gỡ văn
 * bản · `ocr_approve|ocr_reject|ocr_edit` ⇒ bộ duyệt OCR · `replacement_confirm|_reject`
 * ⇒ Xác nhận / Từ chối thay thế. (`add_faq` là nút "Thêm FAQ" của nơi gắn.)
 * Ngoài nút: banner cutover hoãn + `duplicate_warnings` (chỉ ở chi tiết, dạng đầy đủ).
 * Server vẫn có thể từ chối (409 `STALE_VERSION`…): `message_vi` hiện trong hộp thoại.
 */
import { useState } from "react";
import { CalendarClock, RefreshCw, Trash2 } from "lucide-react";
import {
  KB_DOCUMENT_TERMINAL_STATES, type KbDocumentAction, type KbLifecycleDocumentDetail,
} from "@/lib/kbDocTypes";
import { Button } from "@/components/ui";
import { DocDatesDialog } from "@/components/kb/DocDatesDialog";
import { DocDuplicateWarnings } from "@/components/kb/DocDuplicateWarnings";
import { DocReplacementActions } from "@/components/kb/DocReplacementActions";
import { DocReplacementBanner } from "@/components/kb/DocReplacementBanner";
import { DocReuploadDialog } from "@/components/kb/DocReuploadDialog";
import { DocumentRetireDialog } from "@/components/kb/DocumentRetireDialog";
import { OcrReviewActions } from "@/components/kb/OcrReviewActions";
import { useDocLifecycleRefresh } from "@/components/kb/DocLifecycleShared";

const BTN = "px-2 py-1 text-xs";

type Dialog = "dates" | "reupload" | "remove";

export interface DocumentLifecycleActionsProps {
  /** Hàng văn bản như `GET /kb/documents` (list) hoặc `GET /kb/documents/{id}` (detail) trả. */
  doc: KbLifecycleDocumentDetail;
  /** Gọi sau mỗi lần ghi thành công và khi 409 `STALE_VERSION` — nơi gắn tải lại hàng. */
  onChanged?: () => void;
  /** `compact` = chỉ nút (dòng của cây); mặc định hiện cả banner + cảnh báo trùng. */
  compact?: boolean;
}

export function DocumentLifecycleActions({ doc, onChanged, compact = false }: DocumentLifecycleActionsProps) {
  const refresh = useDocLifecycleRefresh();
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const status = doc.lifecycle_status;
  if (!status || KB_DOCUMENT_TERMINAL_STATES.includes(status)) return null;
  const allowed = doc.allowed_actions ?? [];
  const has = (a: KbDocumentAction) => allowed.includes(a);
  const ocr = { approve: has("ocr_approve"), reject: has("ocr_reject"), edit: has("ocr_edit") };
  const anyButton = ocr.approve || ocr.reject || ocr.edit || has("dates") || has("reupload")
    || has("remove") || has("replacement_confirm") || has("replacement_reject");
  if (compact && !anyButton) return null;

  const changed = () => {
    refresh();
    onChanged?.();
  };
  const close = () => setDialog(null);

  return (
    <div className="flex flex-col gap-2" data-testid={`doc-lifecycle-actions-${doc.id}`}>
      {!compact && <DocReplacementBanner doc={doc} />}
      {!compact && <DocDuplicateWarnings warnings={doc.duplicate_warnings} />}
      <div className="flex flex-wrap items-start gap-1">
        {(ocr.approve || ocr.reject || ocr.edit) && (
          <OcrReviewActions
            documentId={doc.id}
            title={doc.title}
            lifecycle={{
              rowVersion: doc.row_version ?? 0, effectiveTo: doc.effective_to, allowed: ocr, onChanged: changed,
            }}
          />
        )}
        <DocReplacementActions doc={doc} onChanged={changed} buttonCls={BTN} />
        {has("dates") && <Button
          variant="ghost" className={BTN} onClick={() => setDialog("dates")}
          aria-label={`Sửa ngày hiệu lực: ${doc.title}`}
        >
          <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
          Sửa ngày
        </Button>}
        {has("reupload") && (
          <Button
            variant="ghost" className={BTN} onClick={() => setDialog("reupload")}
            aria-label={`Tải lại tệp: ${doc.title}`}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Tải lại tệp
          </Button>
        )}
        {has("remove") && <Button
          variant="ghost" className={BTN} onClick={() => setDialog("remove")}
          aria-label={`Gỡ văn bản: ${doc.title}`}
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          Gỡ văn bản
        </Button>}
      </div>
      {dialog === "dates" && <DocDatesDialog doc={doc} onClose={close} onChanged={changed} />}
      {dialog === "reupload" && <DocReuploadDialog doc={doc} onClose={close} onChanged={changed} />}
      {dialog === "remove" && (
        <DocumentRetireDialog doc={doc} mode="archive" onClose={close} onChanged={changed} />
      )}
    </div>
  );
}
