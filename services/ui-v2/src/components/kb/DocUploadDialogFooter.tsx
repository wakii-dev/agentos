/**
 * Chân hộp thoại "Thêm văn bản" (#3123): nút gửi luôn nằm trong tầm mắt dù biểu mẫu dài, và
 * đóng hộp thoại khi đã nhập dở thì hỏi lại ngay tại đây thay vì bỏ dữ liệu trong im lặng.
 */
import { Link2, UploadCloud } from "lucide-react";
import { Button } from "@/components/ui";
import type { KbDocSource } from "@/components/kb/DocumentSourceFields";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  cancel: { id: "kb.doc-upload-dialog-footer.cancel", defaultMessage: "Huỷ", description: "Nút đóng hộp thoại" },
  ask: { id: "kb.doc-upload-dialog-footer.ask", defaultMessage: "Bỏ thông tin đã nhập?", description: "Câu hỏi khi đóng hộp thoại đang nhập dở" },
  keep: { id: "kb.doc-upload-dialog-footer.keep", defaultMessage: "Nhập tiếp", description: "Nút ở lại hộp thoại" },
  checking: { id: "kb.document-upload-form.checking", defaultMessage: "Đang kiểm trùng…", description: "Đang chạy" },
  readingLink: { id: "kb.document-upload-form.reading-link", defaultMessage: "Đang đọc liên kết…", description: "Đang chạy" },
  addLink: { id: "kb.document-upload-form.add-link", defaultMessage: "Thêm bằng liên kết", description: "Nút" },
  uploading: { id: "kb.document-upload-form.uploading", defaultMessage: "Đang tải lên…", description: "Đang chạy" },
  upload: { id: "kb.document-upload-form.upload", defaultMessage: "Tải lên", description: "Nút" },
  discard: { id: "kb.doc-upload-dialog-footer.discard", defaultMessage: "Bỏ và đóng", description: "Nút bỏ dữ liệu đã nhập" },
});

export function DocUploadDialogFooter({ formId, pending, confirming, source, checking, onCancel, onKeep, onDiscard }: {
  /** `id` của `<form>` trong thân hộp thoại — nút gửi nằm ngoài form. */
  formId: string;
  pending: boolean;
  /** Người dùng vừa đóng hộp thoại đang nhập dở ⇒ hỏi lại. */
  confirming: boolean;
  /** Nguồn đang chọn + đang kiểm trùng ⇒ biểu tượng và chữ của nút gửi. */
  source: KbDocSource;
  checking: boolean;
  onCancel: () => void;
  onKeep: () => void;
  onDiscard: () => void;
}) {
  if (confirming) {
    return (
      <div role="group" aria-label={t(MSG.ask)} className="flex w-full flex-wrap items-center justify-end gap-2">
        <p className="mr-auto text-sm font-medium text-ink">{t(MSG.ask)}</p>
        <Button variant="ghost" autoFocus onClick={onKeep}>{t(MSG.keep)}</Button>
        <Button variant="danger" onClick={onDiscard}>{t(MSG.discard)}</Button>
      </div>
    );
  }
  return (
    <>
      <Button variant="ghost" disabled={pending} onClick={onCancel}>{t(MSG.cancel)}</Button>
      <Button type="submit" form={formId} disabled={pending}>
        {source === "link"
          ? <Link2 className="h-4 w-4" aria-hidden="true" />
          : <UploadCloud className="h-4 w-4" aria-hidden="true" />}
        {checking ? t(MSG.checking)
          : source === "link" ? (pending ? t(MSG.readingLink) : t(MSG.addLink))
            : (pending ? t(MSG.uploading) : t(MSG.upload))}
      </Button>
    </>
  );
}
