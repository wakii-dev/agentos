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
import { FileSpreadsheet, Upload } from "lucide-react";
import { Spinner } from "@/components/ui";
import type { TeachSamplePreview } from "@/lib/teachApi";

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
    <section aria-label="File mẫu" className="flex flex-col gap-3">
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
        className={`rounded-2xl border border-dashed px-4 py-4 transition ${
          dragging ? "border-accent bg-card-2" : "border-line bg-card"
        }`}
      >
        <div className="flex items-start gap-3">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent/10 text-accent">
            <Upload className="h-4 w-4" aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold text-ink">Kéo file mẫu vào đây</p>
            <p className="mt-0.5 text-xs leading-5 text-muted">
              File bạn vẫn làm hằng ngày (.xlsx, .csv). Hệ thống đọc tên cột để hiểu đúng dữ liệu của bạn.
            </p>
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="mt-2 rounded-xl border border-line bg-card-2 px-3 py-1.5 text-xs font-semibold text-ink transition hover:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              Chọn file từ máy
            </button>
            <label htmlFor="teach-sample-files" className="sr-only">Chọn file mẫu</label>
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
        </div>
        {busy && <div className="mt-3"><Spinner label="Đang đọc file mẫu…" /></div>}
      </div>

      {samples.map((sample) => (
        <article key={sample.slot} className="rounded-2xl border border-line bg-card-2 px-4 py-3">
          <div className="flex items-center gap-2">
            <FileSpreadsheet className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
            <h3 className="truncate text-sm font-semibold text-ink">{sample.filename}</h3>
            <span className="ml-auto shrink-0 text-xs text-muted">{sample.columns.length} cột</span>
          </div>
          {sample.columns.length > 0 && (
            <div className="mt-2 overflow-x-auto">
              <table className="w-full min-w-max text-left text-xs">
                <caption className="sr-only">
                  {sample.rows.length > 0
                    ? `Xem trước dữ liệu của ${sample.filename}`
                    : `Các cột đã đọc được từ ${sample.filename}`}
                </caption>
                <thead>
                  <tr>
                    {sample.columns.slice(0, 6).map((column) => (
                      <th key={column} scope="col" className="whitespace-nowrap px-2 py-1 font-semibold text-ink">
                        {column}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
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
              Các cột trên đọc từ file bạn đã nạp. Nạp lại file này nếu muốn xem vài dòng đầu.
            </p>
          )}
          {sample.columns.length > 6 && (
            <p className="mt-1 text-xs text-muted">… và {sample.columns.length - 6} cột nữa.</p>
          )}
        </article>
      ))}
    </section>
  );
}

/** Ô dữ liệu xem trước — không định dạng lại số/ngày để khỏi làm sai lệch dữ liệu gốc. */
function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
