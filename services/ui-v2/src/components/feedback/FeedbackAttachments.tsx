/**
 * Khối đính kèm của panel báo lỗi và form trả lời (spec platform-feedback R-3…R-5): chụp màn hình, quay
 * màn hình (≤ giới hạn của settings), chọn tệp, và "Tải ảnh lên" khi trình duyệt không chụp được hoặc
 * người dùng từ chối. Kiểm số tệp / dung lượng / loại do người gọi làm (`checkFiles`) — khối này chỉ hiện
 * danh sách + lỗi. Chụp/quay do `FeedbackButton` điều khiển (phải ẩn panel và gọi API ngay trong cú bấm).
 */
import { useRef, type ChangeEvent } from "react";
import { Camera, ImageUp, Paperclip, Video, X } from "lucide-react";
import { Button, ErrorNote } from "@/components/ui";
import { fmtBytes } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import type { FeedbackLimits } from "@/lib/feedbackTypes";
import { isScreenCaptureSupported, type CaptureErrorCode } from "@/components/feedback/screenCapture";
import { isScreenRecordingSupported } from "@/components/feedback/screenRecorder";
import { CAPTURE_ERROR_LABELS } from "@/components/feedback/feedbackMessages";
import { fileAccept, totalBytes } from "@/components/feedback/feedbackFiles";

const MSG = defineMessages({
  heading: { id: "feedback.attachments.heading", defaultMessage: "Ảnh, video và tệp đính kèm", description: "Tiêu đề khối đính kèm" },
  screenshot: { id: "feedback.attachments.screenshot", defaultMessage: "Chụp màn hình", description: "Nút chụp 1 khung hình màn hình/tab" },
  record: { id: "feedback.attachments.record", defaultMessage: "Quay màn hình (tối đa {seconds} giây)", description: "Nút quay video màn hình; {seconds} = số giây tối đa" },
  uploadImage: { id: "feedback.attachments.upload-image", defaultMessage: "Tải ảnh lên", description: "Nút chọn ảnh có sẵn khi không chụp được màn hình" },
  attach: { id: "feedback.attachments.attach", defaultMessage: "Đính kèm tệp", description: "Nút chọn tệp (ảnh, video, log, json)" },
  uploadImageInput: { id: "feedback.attachments.upload-image-input", defaultMessage: "Chọn ảnh để tải lên", description: "aria-label ô chọn ảnh (ẩn)" },
  attachInput: { id: "feedback.attachments.attach-input", defaultMessage: "Chọn tệp đính kèm", description: "aria-label ô chọn tệp (ẩn)" },
  remove: { id: "feedback.attachments.remove", defaultMessage: "Bỏ tệp {name}", description: "aria-label nút xoá một tệp khỏi danh sách; {name} = tên tệp" },
  usage: { id: "feedback.attachments.usage", defaultMessage: "{count}/{max} tệp · {size} / {maxSize}", description: "Đã dùng bao nhiêu trong giới hạn tệp; {size}/{maxSize} = dung lượng" },
  list: { id: "feedback.attachments.list", defaultMessage: "Tệp sẽ gửi", description: "aria-label danh sách tệp đã chọn" },
});

export function FeedbackAttachments({
  idPrefix, files, limits, problem, notice, onAddFiles, onRemove, onScreenshot, onRecord, disabled = false,
}: {
  idPrefix: string;
  files: readonly File[];
  limits: FeedbackLimits;
  /** Câu lỗi kiểm tệp (đã dịch), hoặc `null`. */
  problem: string | null;
  /** Mã lỗi chụp/quay gần nhất, hoặc `null`. */
  notice?: CaptureErrorCode | null;
  onAddFiles: (files: File[]) => void;
  onRemove: (index: number) => void;
  /** Có ⇒ hiện nút chụp (panel); không có ⇒ chỉ chọn tệp (form trả lời). */
  onScreenshot?: () => void;
  onRecord?: () => void;
  disabled?: boolean;
}) {
  const imageRef = useRef<HTMLInputElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const canCapture = Boolean(onScreenshot) && isScreenCaptureSupported();
  const canRecord = Boolean(onRecord) && isScreenRecordingSupported();
  const showUploadImage = Boolean(onScreenshot) && (!canCapture || notice === "unsupported" || notice === "denied");
  const imageTypes = limits.allowed_types.filter((type) => type.startsWith("image/"));

  const onPick = (e: ChangeEvent<HTMLInputElement>) => {
    const picked = Array.from(e.target.files ?? []);
    e.target.value = ""; // chọn lại cùng tệp vẫn kích hoạt change
    if (picked.length > 0) onAddFiles(picked);
  };

  return (
    <section aria-labelledby={`${idPrefix}-attachments`} className="flex flex-col gap-2">
      <h3 id={`${idPrefix}-attachments`} className="text-sm font-medium text-ink">{t(MSG.heading)}</h3>
      <div className="flex flex-wrap gap-2">
        {canCapture && (
          <Button type="button" variant="ghost" onClick={onScreenshot} disabled={disabled}>
            <Camera className="h-4 w-4" aria-hidden="true" />
            {t(MSG.screenshot)}
          </Button>
        )}
        {canRecord && (
          <Button type="button" variant="ghost" onClick={onRecord} disabled={disabled}>
            <Video className="h-4 w-4" aria-hidden="true" />
            {t(MSG.record, { seconds: limits.max_recording_seconds })}
          </Button>
        )}
        {showUploadImage && (
          <Button type="button" variant="ghost" onClick={() => imageRef.current?.click()} disabled={disabled}>
            <ImageUp className="h-4 w-4" aria-hidden="true" />
            {t(MSG.uploadImage)}
          </Button>
        )}
        <Button type="button" variant="ghost" onClick={() => fileRef.current?.click()} disabled={disabled}>
          <Paperclip className="h-4 w-4" aria-hidden="true" />
          {t(MSG.attach)}
        </Button>
        <input
          ref={imageRef} type="file" multiple hidden tabIndex={-1} accept={fileAccept(imageTypes)}
          aria-label={t(MSG.uploadImageInput)} data-testid={`${idPrefix}-image-input`} onChange={onPick}
        />
        <input
          ref={fileRef} type="file" multiple hidden tabIndex={-1} accept={fileAccept(limits.allowed_types)}
          aria-label={t(MSG.attachInput)} data-testid={`${idPrefix}-file-input`} onChange={onPick}
        />
      </div>
      {notice && <p className="text-sm text-status-warn" role="status">{t(CAPTURE_ERROR_LABELS[notice])}</p>}
      {problem && <ErrorNote message={problem} />}
      {files.length > 0 && (
        <ul aria-label={t(MSG.list)} className="flex flex-col gap-1">
          {files.map((file, index) => (
            <li key={`${file.name}-${index}`} className="flex items-center justify-between gap-2 rounded-xl border border-line bg-card-2 px-3 py-1.5 text-sm">
              <span className="min-w-0 truncate text-ink" data-i18n="user-content">{file.name}</span>
              <span className="flex shrink-0 items-center gap-2 text-xs text-muted">
                {fmtBytes(file.size)}
                <Button
                  type="button" variant="ghost" className="px-2 py-1" disabled={disabled}
                  aria-label={t(MSG.remove, { name: file.name })} onClick={() => onRemove(index)}
                >
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-xs text-muted">
        {t(MSG.usage, {
          count: files.length, max: limits.max_files,
          size: fmtBytes(totalBytes(files)), maxSize: fmtBytes(limits.max_total_bytes),
        })}
      </p>
    </section>
  );
}
