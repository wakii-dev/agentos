/**
 * Kỳ vọng của lần chạy thử (spec D-6): loại tệp, cột bắt buộc, khoảng số dòng, kiểm tài
 * khoản. Diff kỳ vọng ↔ thực tế là tất định ở server; ở đây chỉ khai báo.
 * Ô trống = không khai = không kiểm (`normalizeExpectations`).
 */
import { FILE_KINDS, type FileKind, type RecordingExpectations } from "@/lib/recordingStepsApi";

const CTRL = "rounded-lg border border-line bg-card-2 px-2 py-1.5 text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60";

export interface ExpectationsEditorProps {
  value: RecordingExpectations | null;
  onChange: (next: RecordingExpectations) => void;
  readOnly?: boolean;
}

function intOrNull(text: string): number | null {
  if (text.trim() === "") return null;
  const n = Number.parseInt(text, 10);
  return Number.isFinite(n) && n >= 0 ? n : null;
}

export function ExpectationsEditor({ value, onChange, readOnly }: ExpectationsEditorProps) {
  const exp: RecordingExpectations = value ?? {};
  const set = (patch: Partial<RecordingExpectations>) => onChange({ ...exp, ...patch });
  const range = exp.row_range ?? {};
  return (
    <fieldset disabled={readOnly} className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
      <legend className="mb-2 text-xs font-semibold text-ink">Kỳ vọng khi chạy thử</legend>
      <label className="flex flex-col gap-1 text-[11px] text-muted">Loại tệp tải về
        <select className={CTRL} value={exp.file_kind ?? ""} onChange={(e) => set({ file_kind: (e.target.value || null) as FileKind | null })}>
          <option value="">Không kiểm</option>
          {FILE_KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-[11px] text-muted sm:col-span-2">Cột bắt buộc (cách nhau dấu phẩy)
        <input className={CTRL} value={(exp.required_columns ?? []).join(", ")}
          onChange={(e) => set({ required_columns: e.target.value.split(",").map((c) => c.trimStart()) })} />
      </label>
      <label className="flex items-center gap-2 text-xs text-ink">
        <input type="checkbox" className="h-4 w-4 accent-accent" checked={!!exp.account_check}
          onChange={(e) => set({ account_check: e.target.checked })} />
        Kiểm đúng tài khoản
      </label>
      <label className="flex flex-col gap-1 text-[11px] text-muted">Số dòng ít nhất
        <input className={CTRL} type="number" min={0} value={range.min ?? ""}
          onChange={(e) => set({ row_range: { ...range, min: intOrNull(e.target.value) } })} />
      </label>
      <label className="flex flex-col gap-1 text-[11px] text-muted">Số dòng nhiều nhất
        <input className={CTRL} type="number" min={0} value={range.max ?? ""}
          onChange={(e) => set({ row_range: { ...range, max: intOrNull(e.target.value) } })} />
      </label>
    </fieldset>
  );
}
