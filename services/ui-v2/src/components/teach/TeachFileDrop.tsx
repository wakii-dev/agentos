/**
 * Kéo thả file mẫu vào phiên dạy (spec v3-teach-byot O-1).
 *
 * Vì sao file mẫu quan trọng: nó là thứ **ground** cái hệ thống hiểu (rules §0 —
 * độ tin cậy đến từ dữ liệu thật + kiểm định, không từ việc mô tả hay hơn). Nạp
 * xong là hiện NGAY tên cột và vài dòng đầu đọc được từ chính file đó, nên người
 * dùng thấy hệ thống đọc đúng file của mình chứ không phải tin lời hứa.
 *
 * PRESENTATIONAL: nhận danh sách đã nạp + callback, không tự gọi API.
 */
import { useRef, useState } from "react";
import { ChevronRight, FileSpreadsheet, Upload } from "lucide-react";
import { Spinner } from "@/components/ui";
import type { TeachSamplePreview } from "@/lib/teachApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  region: { id: "teach.file-drop.region", defaultMessage: "File mẫu", description: "Nhãn vùng file mẫu" },
  drop: { id: "teach.file-drop.drop", defaultMessage: "Kéo file mẫu vào đây", description: "Tiêu đề ô thả file mẫu" },
  dropHint: { id: "teach.file-drop.drop-hint", defaultMessage: "File .xlsx, .csv bạn vẫn làm hằng ngày.", description: "Gợi ý loại file mẫu" },
  choose: { id: "teach.file-drop.choose", defaultMessage: "Chọn file từ máy", description: "Nút chọn file từ máy" },
  chooseLabel: { id: "teach.file-drop.choose-label", defaultMessage: "Chọn file mẫu", description: "Nhãn (ẩn) ô chọn file mẫu" },
  reading: { id: "teach.file-drop.reading", defaultMessage: "Đang đọc file mẫu…", description: "Spinner khi đang đọc file mẫu" },
  columnCount: { id: "teach.file-drop.column-count", defaultMessage: "{count, plural, other {# cột}}", description: "Số cột của file mẫu" },
  previewCaption: { id: "teach.file-drop.preview-caption", defaultMessage: "Xem trước dữ liệu của {filename}", description: "Chú thích (ẩn) bảng xem trước dữ liệu file" },
  columnsCaption: { id: "teach.file-drop.columns-caption", defaultMessage: "Các cột đã đọc được từ {filename}", description: "Chú thích (ẩn) bảng cột khi không có dòng xem trước" },
  columnsOnly: { id: "teach.file-drop.columns-only", defaultMessage: "Các cột trên đọc từ file bạn đã nạp. Nạp lại file này nếu muốn xem vài dòng đầu.", description: "Ghi chú khi mở lại phiên: chỉ còn tên cột" },
  moreColumns: { id: "teach.file-drop.more-columns", defaultMessage: "… và {count, plural, other {# cột}} nữa.", description: "Số cột còn lại không hiện" },
});

export interface TeachFileDropProps {
  samples: TeachSamplePreview[];
  busy: boolean;
  /** Thả/chọn file ⇒ trang nạp lên server rồi đọc cột. */
  onFiles: (files: File[]) => void;
}

const ACCEPT = ".xlsx,.xls,.csv,.tsv";

export function TeachFileDrop({ samples, busy, onFiles }: TeachFileDropProps) {
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const take = (list: FileList | null) => {
    const files = Array.from(list ?? []);
    if (files.length > 0) onFiles(files);
  };

  return (
    <section aria-label={t(MSG.region)} className="flex flex-col gap-3">
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          take(event.dataTransfer?.files ?? null);
        }}
        className={`rounded-2xl border border-dashed px-4 py-2.5 transition ${
          dragging ? "border-accent bg-card-2" : "border-line bg-card"
        }`}
      >
        {/* Một dải mỏng: khung chat phía trên cần chiều cao cho hội thoại hơn là ô thả file. */}
        <div className="flex items-center gap-3">
          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-accent/10 text-accent">
            <Upload className="h-4 w-4" aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold text-ink">{t(MSG.drop)}</p>
            <p className="truncate text-xs text-muted">
              {t(MSG.dropHint)}
            </p>
          </div>
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            className="shrink-0 rounded-xl border border-line bg-card-2 px-3 py-1.5 text-xs font-semibold text-ink transition hover:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {t(MSG.choose)}
          </button>
          <label htmlFor="teach-sample-files" className="sr-only">{t(MSG.chooseLabel)}</label>
          <input
            id="teach-sample-files"
            ref={inputRef}
            type="file"
            multiple
            accept={ACCEPT}
            className="sr-only"
            onChange={(event) => {
              take(event.target.files);
              event.target.value = "";
            }}
          />
        </div>
        {busy && <div className="mt-3"><Spinner label={t(MSG.reading)} /></div>}
      </div>

      {/* Mỗi file một dòng (tên · số cột · vài tên cột đầu), bấm mới mở bảng xem trước:
          để mở sẵn thì 2 file đã đẩy khung chat phía trên còn 1–2 tin nhắn. Vùng vẫn
          giới hạn chiều cao, phòng khi người dùng mở nhiều thẻ cùng lúc. */}
      {samples.length > 0 && (
        <div className="flex flex-col gap-2 lg:max-h-56 scrollbar-ui lg:overflow-y-auto lg:pr-1">
          {samples.map((sample) => (
            <article key={sample.slot} className="rounded-2xl border border-line bg-card-2">
              <details className="group">
                <summary className="flex cursor-pointer list-none items-center gap-2 rounded-2xl px-4 py-2.5 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent [&::-webkit-details-marker]:hidden">
                  <FileSpreadsheet className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
                  <h3 className="max-w-[45%] shrink-0 truncate text-sm font-semibold text-ink" data-i18n="user-content">{sample.filename}</h3>
                  <span className="shrink-0 text-xs text-muted">{t(MSG.columnCount, { count: sample.columns.length })}</span>
                  <span className="min-w-0 flex-1 truncate text-xs text-muted" data-i18n="user-content">{sample.columns.join(", ")}</span>
                  <ChevronRight className="h-4 w-4 shrink-0 text-muted transition group-open:rotate-90" aria-hidden="true" />
                </summary>
                <div className="px-4 pb-3">
                  {sample.columns.length > 0 && (
                    <div className="scrollbar-ui overflow-x-auto">
                      <table className="w-full min-w-max text-left text-xs">
                        <caption className="sr-only">
                          {sample.rows.length > 0
                            ? t(MSG.previewCaption, { filename: sample.filename })
                            : t(MSG.columnsCaption, { filename: sample.filename })}
                        </caption>
                        <thead data-i18n="user-content">
                          <tr>
                            {sample.columns.slice(0, 6).map((column) => (
                              <th key={column} scope="col" className="whitespace-nowrap px-2 py-1 font-semibold text-ink">
                                {column}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody data-i18n="user-content">
                          {sample.rows.map((row, index) => (
                            <tr key={index} className="border-t border-line">
                              {sample.columns.slice(0, 6).map((column) => (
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
                  {sample.columns.length > 0 && sample.rows.length === 0 && (
                    <p className="mt-1 text-xs text-muted">
                      {t(MSG.columnsOnly)}
                    </p>
                  )}
                  {sample.columns.length > 6 && (
                    <p className="mt-1 text-xs text-muted">{t(MSG.moreColumns, { count: sample.columns.length - 6 })}</p>
                  )}
                </div>
              </details>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

/** Ô dữ liệu xem trước — không định dạng lại số/ngày để khỏi làm sai lệch dữ liệu gốc. */
function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
