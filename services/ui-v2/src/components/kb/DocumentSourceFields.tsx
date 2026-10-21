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
import { Field, TextInput } from "@/components/ui";

export type KbDocSource = "file" | "link";

/** Nguồn nội dung. Mặc định `file` — đường đang dùng hằng ngày. */
const SOURCES: { id: KbDocSource; label: string; hint: string }[] = [
  { id: "file", label: "Tệp tải lên", hint: "PDF, DOCX, XLSX, PPTX, HTML, MD hoặc TXT." },
  {
    id: "link", label: "Liên kết QMS",
    hint: "Hệ thống thử đọc nội dung từ liên kết; không đọc được thì chỉ lưu liên kết và nói rõ.",
  },
];

export function DocumentSourceFields({
  source, onSource, onFile, url, onUrl, linkOnly, onLinkOnly,
}: {
  source: KbDocSource;
  onSource: (next: KbDocSource) => void;
  onFile: (next: File | null) => void;
  url: string;
  onUrl: (next: string) => void;
  /** `mode='link_only'` — không fetch gì, chỉ lưu metadata + liên kết. */
  linkOnly: boolean;
  onLinkOnly: (next: boolean) => void;
}) {
  return (
    <>
      <fieldset className="flex flex-wrap gap-5">
        <legend className="text-xs font-medium text-ink">Nguồn văn bản</legend>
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
          label="Tệp văn bản"
          id="kb-file"
          hint="PDF, DOCX, XLSX, PPTX, HTML, MD hoặc TXT. Định dạng Office cũ (.doc/.ppt/.xls) cần lưu lại thành bản mới."
        >
          <input
            id="kb-file"
            type="file"
            accept=".pdf,.docx,.xlsx,.pptx,.html,.md,.txt"
            onChange={(e) => onFile(e.target.files?.[0] ?? null)}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
        </Field>
      ) : (
        <div className="flex flex-col gap-3">
          <Field
            label="Liên kết văn bản"
            id="kb-url"
            hint="Dán link trên QMS. Liên kết nội bộ chưa được tin cậy sẽ bị chặn — khi đó nhờ vận hành mở, hoặc chọn “chỉ lưu liên kết”."
          >
            <TextInput
              id="kb-url"
              value={url}
              onChange={(e) => onUrl(e.target.value)}
              placeholder="https://qms.example.com/van-ban/QD-2026-015.pdf"
            />
          </Field>
          <div className="flex items-start gap-2">
            <input
              id="kb-link-only"
              type="checkbox"
              checked={linkOnly}
              onChange={(e) => onLinkOnly(e.target.checked)}
              className="mt-1 h-4 w-4 rounded border-line text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
            <label htmlFor="kb-link-only" className="text-sm text-ink">
              Chỉ lưu liên kết, không lấy nội dung
              <span className="block text-xs text-muted">
                Văn bản sẽ nằm trong kho để tra cứu nhưng Tím KHÔNG dùng nó làm căn cứ trả lời.
              </span>
            </label>
          </div>
        </div>
      )}
    </>
  );
}
