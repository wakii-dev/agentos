/**
 * Một dòng của bảng tham số có kiểu (spec D-5): khoá, nhãn, kiểu, định dạng, danh sách
 * chọn, bắt buộc, nguồn giá trị (cố định / nhập khi chạy / ngày tương đối / theo danh
 * sách của bước lặp), mặc định, min/max, và kiểm tài khoản. Chỉ hiển thị + phát `patch`.
 */
import { Trash2 } from "lucide-react";
import {
  PARAM_MODES, PARAM_TYPES, type RecordingParam, type RecordingParamMode,
} from "@/lib/recordingStepsApi";
import {
  DATE_FORMATS, LAST_MONTH_START, PARAM_TYPE_LABELS, RELATIVE_PRESETS, TIME_FORMATS, htmlInputType,
} from "@/components/recording/paramRules";

const CTRL = "rounded-lg border border-line bg-card-2 px-2 py-1.5 text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60";

export const MODE_LABELS: Record<RecordingParamMode, string> = {
  fixed: "Cố định", runtime: "Nhập khi chạy", relative: "Ngày tương đối", iterate: "Theo danh sách (lặp)",
};


export interface StepOption {
  seq: number;
  label: string;
}

export interface ParamSchemaRowProps {
  param: RecordingParam;
  index: number;
  stepOptions: StepOption[];
  errors: string[];
  onChange: (index: number, patch: Partial<RecordingParam>) => void;
  onRemove: (index: number) => void;
  readOnly?: boolean;
}

export function ParamSchemaRow({ param, index, stepOptions, errors, onChange, onRemove, readOnly }: ParamSchemaRowProps) {
  const id = `param-${index}`;
  const set = (patch: Partial<RecordingParam>) => onChange(index, patch);
  const isDate = param.type === "date" || param.type === "datetime";
  const isNumber = param.type === "number" || param.type === "integer";
  const relative = param.default && typeof param.default === "object" ? param.default.relative : "";
  const scalarDefault = param.default === null || param.default === undefined || typeof param.default === "object" ? "" : String(param.default);
  const formats = param.type === "datetime"
    ? DATE_FORMATS.flatMap((d) => TIME_FORMATS.map((t) => `${d} ${t}`)) : [...DATE_FORMATS];

  return (
    <li className="flex flex-col gap-2 py-3" aria-labelledby={`${id}-title`}>
      <div className="flex items-center justify-between gap-2">
        <span id={`${id}-title`} className="text-xs font-semibold text-ink">
          {param.label || param.key}
          {param.bind && <span className="ml-2 font-normal text-muted">gắn bước #{param.bind.step_seq} ({param.bind.field === "url" ? "địa chỉ trang" : "giá trị"})</span>}
        </span>
        <button type="button" disabled={readOnly} onClick={() => onRemove(index)} aria-label={`Bỏ tham số ${param.key}`}
          className="grid h-7 w-7 place-items-center rounded-lg border border-line text-muted hover:text-ink disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      <fieldset disabled={readOnly} className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <label className="flex flex-col gap-1 text-[11px] text-muted">Khoá
          <input className={`${CTRL} font-mono`} value={param.key} onChange={(e) => set({ key: e.target.value })} />
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-muted">Nhãn
          <input className={CTRL} value={param.label} onChange={(e) => set({ label: e.target.value })} />
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-muted">Kiểu
          <select className={CTRL} value={param.type}
            onChange={(e) => set({ type: e.target.value as RecordingParam["type"], default: param.mode === "relative" ? param.default : null, format: null })}>
            {PARAM_TYPES.map((t) => <option key={t} value={t}>{PARAM_TYPE_LABELS[t]}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-muted">Nguồn giá trị
          <select className={CTRL} value={param.mode}
            onChange={(e) => {
              const mode = e.target.value as RecordingParamMode;
              set({ mode, default: mode === "relative" ? { relative: LAST_MONTH_START } : null });
            }}>
            {PARAM_MODES.map((m) => <option key={m} value={m}>{MODE_LABELS[m]}</option>)}
          </select>
        </label>

        {isDate && (
          <label className="flex flex-col gap-1 text-[11px] text-muted">Định dạng trên trang
            <select className={CTRL} value={param.format ?? ""} onChange={(e) => set({ format: e.target.value || null })}>
              <option value="">ISO (mặc định)</option>
              {formats.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
          </label>
        )}
        {param.type === "enum" && (
          <label className="flex flex-col gap-1 text-[11px] text-muted sm:col-span-2">Các giá trị (mỗi dòng một giá trị)
            <textarea className={CTRL} rows={2} value={(param.enum_values ?? []).join("\n")}
              onChange={(e) => set({ enum_values: e.target.value.split("\n") })} />
          </label>
        )}
        {isNumber && (["min", "max"] as const).map((bound) => (
          <label key={bound} className="flex flex-col gap-1 text-[11px] text-muted">{bound === "min" ? "Nhỏ nhất" : "Lớn nhất"}
            <input className={CTRL} type="number" value={param[bound] ?? ""}
              onChange={(e) => set({ [bound]: e.target.value === "" ? null : Number(e.target.value) })} />
          </label>
        ))}

        {param.mode === "relative" ? (
          <label className="flex flex-col gap-1 text-[11px] text-muted">Mốc ngày
            <select className={CTRL} value={relative} onChange={(e) => set({ default: { relative: e.target.value } })}>
              {!RELATIVE_PRESETS.some((p) => p.token === relative) && relative && <option value={relative}>{relative}</option>}
              {RELATIVE_PRESETS.map((p) => <option key={p.token} value={p.token}>{p.label}</option>)}
            </select>
          </label>
        ) : param.mode !== "iterate" && (
          param.type === "boolean" ? (
            <label className="flex flex-col gap-1 text-[11px] text-muted">{param.mode === "fixed" ? "Giá trị" : "Mặc định"}
              <select className={CTRL} value={scalarDefault} onChange={(e) => set({ default: e.target.value === "" ? null : e.target.value === "true" })}>
                <option value="">—</option><option value="true">Có</option><option value="false">Không</option>
              </select>
            </label>
          ) : (
            <label className="flex flex-col gap-1 text-[11px] text-muted">{param.mode === "fixed" ? "Giá trị" : "Mặc định"}
              <input className={CTRL} type={htmlInputType(param.type)} value={scalarDefault}
                onChange={(e) => set({ default: e.target.value === "" ? null : e.target.value })} />
            </label>
          )
        )}

        <label className="flex items-center gap-2 text-xs text-ink">
          <input type="checkbox" className="h-4 w-4 accent-accent" checked={param.required} onChange={(e) => set({ required: e.target.checked })} />
          Bắt buộc
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-muted">Kiểm tài khoản tại bước
          <select className={CTRL} value={param.check ? String(param.check.step_seq) : ""}
            onChange={(e) => set({ check: e.target.value === "" ? null : { step_seq: Number(e.target.value), op: param.check?.op ?? "equals" } })}>
            <option value="">Không kiểm</option>
            {stepOptions.map((s) => <option key={s.seq} value={s.seq}>#{s.seq} {s.label}</option>)}
          </select>
        </label>
        {param.check && (
          <label className="flex flex-col gap-1 text-[11px] text-muted">Cách so
            <select className={CTRL} value={param.check.op}
              onChange={(e) => set({ check: { step_seq: param.check!.step_seq, op: e.target.value as "equals" | "contains" } })}>
              <option value="equals">Trùng khớp</option>
              <option value="contains">Có chứa</option>
            </select>
          </label>
        )}
      </fieldset>

      {errors.length > 0 && (
        <ul className="text-xs text-status-err" role="alert">
          {errors.map((e, i) => <li key={i}>{e}</li>)}
        </ul>
      )}
    </li>
  );
}
