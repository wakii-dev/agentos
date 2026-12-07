/**
 * Chọn **nguồn nội dung** của văn bản: tệp tải lên hay liên kết QMS (R-17).
 *
 * Tách khỏi `DocumentUploadForm` vì ngân sách 300 LOC của `.tsx` (rules.md §6.2);
 * đây là một khối liền mạch — "nội dung đến từ đâu" — còn metadata (tiêu đề, hiệu
 * lực, phạm vi, quyền xem) dùng CHUNG cho cả hai nguồn nên vẫn ở biểu mẫu.
 *
 * Presentational: không state, không gọi API. Biểu mẫu sở hữu dữ liệu và quyết
 * định gọi endpoint nào (rules.md §13.1: không mở đường thứ hai).
 */
import { qmsLinkHint } from "@/lib/kbDocLabels";
import { Field, TextInput, fieldErrorProps } from "@/components/ui";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  file: { id: "kb.document-source-fields.file", defaultMessage: "Tệp tải lên", description: "Nguồn: tệp" },
  fileHint: { id: "kb.document-source-fields.file-hint", defaultMessage: "PDF, DOCX, XLSX, PPTX, HTML, MD hoặc TXT.", description: "Gợi ý nguồn tệp" },
  link: { id: "kb.document-source-fields.link", defaultMessage: "Liên kết QMS", description: "Nguồn: liên kết" },
  legend: { id: "kb.document-source-fields.legend", defaultMessage: "Nguồn văn bản", description: "Tiêu đề nhóm" },
  fileLabel: { id: "kb.document-source-fields.file-label", defaultMessage: "Tệp văn bản", description: "Nhãn" },
  fileFieldHint: { id: "kb.document-source-fields.file-field-hint", defaultMessage: "PDF, DOCX, XLSX, PPTX, HTML, MD hoặc TXT. Định dạng Office cũ (.doc/.ppt/.xls) cần lưu lại thành bản mới.", description: "Gợi ý" },
  url: { id: "kb.document-source-fields.url", defaultMessage: "Liên kết văn bản", description: "Nhãn" },
  urlHint: { id: "kb.document-source-fields.url-hint", defaultMessage: "Dán link trên QMS. Không đọc được nội dung (cần đăng nhập, chuyển hướng, quá lớn…) thì văn bản không được tạo — hãy tải tệp lên thay vì dán link.", description: "Gợi ý" },
});

export type KbDocSource = "file" | "link";

/** Nguồn nội dung. Mặc định `file` — đường đang dùng hằng ngày. */
const SOURCES: { id: KbDocSource; label: string; hint: string }[] = [
  { id: "file", get label() { return t(MSG.file); }, get hint() { return t(MSG.fileHint); } },
  // v2 R-33 / OQ-12: đọc MỘT lần lúc tải lên; không đọc được ⇒ từ chối (422 QMS_UNREADABLE).
  { id: "link", get label() { return t(MSG.link); }, get hint() { return qmsLinkHint(); } },
];

export function DocumentSourceFields({
  source, onSource, onFile, url, onUrl, fileError, urlError,
}: {
  source: KbDocSource;
  onSource: (next: KbDocSource) => void;
  onFile: (next: File | null) => void;
  url: string;
  onUrl: (next: string) => void;
  /** Lỗi của ô tệp / ô liên kết (spec kb-upload-form-errors R-2); hiện dưới ô. */
  fileError?: string;
  urlError?: string;
}) {
  return (
    <>
      <fieldset className="flex flex-wrap gap-5">
        <legend className="text-xs font-medium text-ink">{t(MSG.legend)}</legend>
        {SOURCES.map((s) => (
          <label key={s.id} className="mt-1 flex max-w-sm items-start gap-2 text-sm text-ink">
            <input
              type="radio"
              name="kb-doc-source"
              value={s.id}
              checked={source === s.id}
              onChange={() => onSource(s.id)}
              className="mt-1 h-4 w-4 border-line text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
            <span>
              {s.label}
              <span className="block text-xs text-muted">{s.hint}</span>
            </span>
          </label>
        ))}
      </fieldset>

      {source === "file" ? (
        <Field
          label={t(MSG.fileLabel)}
          id="kb-file"
          hint={t(MSG.fileFieldHint)}
          error={fileError}
        >
          <input
            id="kb-file"
            type="file"
            accept=".pdf,.docx,.xlsx,.pptx,.html,.md,.txt"
            onChange={(e) => onFile(e.target.files?.[0] ?? null)}
            aria-required="true"
            {...fieldErrorProps("kb-file", fileError)}
            className={cn(
              "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              fileError && "border-status-err",
            )}
          />
        </Field>
      ) : (
        <Field
          label={t(MSG.url)}
          id="kb-url"
          hint={t(MSG.urlHint)}
          error={urlError}
        >
          <TextInput
            id="kb-url"
            {...fieldErrorProps("kb-url", urlError)}
            value={url}
            onChange={(e) => onUrl(e.target.value)}
            placeholder="https://qms.example.com/van-ban/QD-2026-015.pdf"
          />
        </Field>
      )}
    </>
  );
}
