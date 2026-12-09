/**
 * File mẫu của phiên dạy (spec v3-teach-byot O-1; spec ui-ux-polish-wave-2 R-A5, R-A6).
 *
 * Vì sao file mẫu quan trọng: nó là thứ **ground** cái hệ thống hiểu (rules §0 — độ tin cậy đến từ dữ
 * liệu thật + kiểm định, không từ việc mô tả hay hơn). Nạp xong là hiện NGAY tên cột và vài dòng đầu đọc
 * được từ chính file đó, nên người dùng thấy hệ thống đọc đúng file của mình chứ không phải tin lời hứa.
 *
 * Hai mảnh, dùng chung MỘT `<input id="teach-sample-files">` (nằm ở `TeachFileDrop`):
 *  • `TeachFileDrop` — hàng chip (tên · số cột) đặt ngay trên ô nhập, bấm chip mở bảng xem trước ngay dưới
 *    hàng chip (một chip mở một lúc) + chip "+ Thêm file".
 *  • `TeachFileHero` — vùng kéo lớn lần đầu (chưa tin nhắn, chưa file) trong khung trò chuyện.
 * Kéo thả file vào bất kỳ đâu của cột trái do `TeachDropShell` lo.
 *
 * PRESENTATIONAL: nhận danh sách đã nạp + callback, không tự gọi API.
 */
import { useRef, useState } from "react";
import { FileSpreadsheet, Plus, Upload } from "lucide-react";
import { Spinner } from "@/components/ui";
import type { TeachSamplePreview } from "@/lib/teachApi";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
const MSG = defineMessages({
  region: { id: "teach.file-drop.region", defaultMessage: "File mẫu", description: "Nhãn vùng file mẫu" },
  drop: { id: "teach.file-drop.drop", defaultMessage: "Kéo file mẫu vào đây", description: "Tiêu đề ô thả file mẫu" },
  dropHint: { id: "teach.file-drop.drop-hint", defaultMessage: "File .xlsx, .csv bạn vẫn làm hằng ngày.", description: "Gợi ý loại file mẫu" },
  choose: { id: "teach.file-drop.choose", defaultMessage: "Chọn file từ máy", description: "Nút chọn file từ máy" },
  chooseLabel: { id: "teach.file-drop.choose-label", defaultMessage: "Chọn file mẫu", description: "Nhãn (ẩn) ô chọn file mẫu" },
  add: { id: "teach.file-drop.add", defaultMessage: "Thêm file", description: "Chip mở hộp chọn thêm file mẫu (dấu + do icon)" },
  reading: { id: "teach.file-drop.reading", defaultMessage: "Đang đọc file mẫu…", description: "Spinner khi đang đọc file mẫu" },
  columnCount: { id: "teach.file-drop.column-count", defaultMessage: "{count, plural, other {# cột}}", description: "Số cột của file mẫu" },
  previewCaption: { id: "teach.file-drop.preview-caption", defaultMessage: "Xem trước dữ liệu của {filename}", description: "Chú thích (ẩn) bảng xem trước dữ liệu file" },
  columnsCaption: { id: "teach.file-drop.columns-caption", defaultMessage: "Các cột đã đọc được từ {filename}", description: "Chú thích (ẩn) bảng cột khi không có dòng xem trước" },
  columnsOnly: { id: "teach.file-drop.columns-only", defaultMessage: "Các cột trên đọc từ file bạn đã nạp. Nạp lại file này nếu muốn xem vài dòng đầu.", description: "Ghi chú khi mở lại phiên: chỉ còn tên cột" },
  moreColumns: { id: "teach.file-drop.more-columns", defaultMessage: "… và {count, plural, other {# cột}} nữa.", description: "Số cột còn lại không hiện" },
});
/** Id ô chọn file DUY NHẤT của trang (E2E dò theo id này). */
export const SAMPLE_INPUT_ID = "teach-sample-files";
const PREVIEW_ID = "teach-sample-preview";
const ACCEPT = ".xlsx,.xls,.csv,.tsv";
const CHIP = "inline-flex max-w-full items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium text-ink transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
export interface TeachFileDropProps {
  samples: TeachSamplePreview[];
  busy: boolean;
  /** Thả/chọn file ⇒ trang nạp lên server rồi đọc cột. */
  onFiles: (files: File[]) => void;
  /** Hiện chip "+ Thêm file"; tắt khi vùng kéo lớn đang hiện (lần đầu). */
  showAdd?: boolean;
}
export function TeachFileDrop({ samples, busy, onFiles, showAdd = true }: TeachFileDropProps) {
  const [openSlot, setOpenSlot] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const open = samples.find((sample) => sample.slot === openSlot) ?? null;
  return (
    <section aria-label={t(MSG.region)} className="flex flex-col gap-2">
      <label htmlFor={SAMPLE_INPUT_ID} className="sr-only">{t(MSG.chooseLabel)}</label>
      <input
        id={SAMPLE_INPUT_ID}
        ref={inputRef}
        type="file"
        multiple
        accept={ACCEPT}
        className="sr-only"
        onChange={(event) => {
          const files = Array.from(event.target.files ?? []);
          if (files.length > 0) onFiles(files);
          event.target.value = "";
        }}
      />
      {(samples.length > 0 || showAdd) && (
        <div className="flex flex-wrap items-center gap-2">
          {samples.map((sample) => {
            const expanded = sample.slot === openSlot;
            return (
              <article key={sample.slot} className="min-w-0 max-w-full">
                <button
                  type="button"
                  aria-expanded={expanded}
                  aria-controls={expanded ? PREVIEW_ID : undefined}
                  onClick={() => setOpenSlot(expanded ? null : sample.slot)}
                  className={cn(CHIP, expanded ? "border-accent bg-card-2" : "border-line bg-card-2 hover:border-accent")}
                >
                  <FileSpreadsheet className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
                  <span className="min-w-0 max-w-48 truncate" data-i18n="user-content">{sample.filename}</span>
                  <span aria-hidden="true" className="text-muted">·</span>
                  <span className="shrink-0 text-muted">{t(MSG.columnCount, { count: sample.columns.length })}</span>
                </button>
              </article>
            );
          })}
          {showAdd && (
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className={cn(CHIP, "border-dashed border-line bg-card hover:border-accent")}
            >
              <Plus className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              {t(MSG.add)}
            </button>
          )}
        </div>
      )}
      {busy && <Spinner label={t(MSG.reading)} />}
      {open && (
        <div
          id={PREVIEW_ID}
          role="region"
          aria-label={t(MSG.previewCaption, { filename: open.filename })}
          className="rounded-2xl border border-line bg-card-2 px-4 py-3"
        >
          {open.columns.length > 0 && (
            <div className="scrollbar-ui overflow-x-auto">
              <table className="w-full min-w-max text-left text-xs">
                <caption className="sr-only">
                  {open.rows.length > 0
                    ? t(MSG.previewCaption, { filename: open.filename })
                    : t(MSG.columnsCaption, { filename: open.filename })}
                </caption>
                <thead data-i18n="user-content">
                  <tr>
                    {open.columns.slice(0, 6).map((column) => (
                      <th key={column} scope="col" className="whitespace-nowrap px-2 py-1 font-semibold text-ink">
                        {column}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody data-i18n="user-content">
                  {open.rows.map((row, index) => (
                    <tr key={index} className="border-t border-line">
                      {open.columns.slice(0, 6).map((column) => (
                        <td key={column} className="max-w-40 truncate px-2 py-1 text-muted">
                          {formatCell(row[column])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {/* Mở lại phiên (O-5) thì thẻ dựng từ bản nháp: bản nháp giữ slot · tên · cột,
              KHÔNG giữ vài dòng xem trước. Nói thẳng ra, nếu không người dùng thấy bảng
              chỉ có tiêu đề và tưởng file của mình rỗng. */}
          {open.columns.length > 0 && open.rows.length === 0 && (
            <p className="mt-1 text-xs text-muted">{t(MSG.columnsOnly)}</p>
          )}
          {open.columns.length > 6 && (
            <p className="mt-1 text-xs text-muted">{t(MSG.moreColumns, { count: open.columns.length - 6 })}</p>
          )}
        </div>
      )}
    </section>
  );
}
/** Vùng kéo file lớn lần đầu (R-A6) — dùng chung ô chọn file của `TeachFileDrop` (cùng id). */
export function TeachFileHero() {
  return (
    <div className="mt-3 flex flex-col items-center gap-2 rounded-2xl border border-dashed border-line bg-card px-4 py-8 text-center">
      <span className="grid h-11 w-11 place-items-center rounded-xl bg-accent/10 text-accent">
        <Upload className="h-5 w-5" aria-hidden="true" />
      </span>
      <p className="text-sm font-semibold text-ink">{t(MSG.drop)}</p>
      <p className="text-xs text-muted">{t(MSG.dropHint)}</p>
      <button
        type="button"
        onClick={() => document.getElementById(SAMPLE_INPUT_ID)?.click()}
        className="rounded-xl border border-line bg-card-2 px-3 py-1.5 text-xs font-semibold text-ink transition hover:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        {t(MSG.choose)}
      </button>
    </div>
  );
}
/** Ô dữ liệu xem trước — không định dạng lại số/ngày để khỏi làm sai lệch dữ liệu gốc. */
function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
