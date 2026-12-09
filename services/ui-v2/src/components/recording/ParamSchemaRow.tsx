/**
 * Một dòng của bảng tham số có kiểu (spec D-5): khoá, nhãn, kiểu, định dạng, danh sách
 * chọn, bắt buộc, nguồn giá trị (cố định / nhập khi chạy / ngày tương đối / theo danh
 * sách của bước lặp), mặc định, min/max, và kiểm tài khoản. Chỉ hiển thị + phát `patch`.
 */
import { inputTypeLabel } from "@/lib/labels";
import { Trash2 } from "lucide-react";
import {
  PARAM_MODES, PARAM_TYPES, type RecordingParam, type RecordingParamMode,
} from "@/lib/recordingStepsApi";
import {
  DATE_FORMATS, LAST_MONTH_START, RELATIVE_PRESETS, TIME_FORMATS, htmlInputType,
} from "@/components/recording/paramRules";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const CTRL = "rounded-lg border border-line bg-card-2 px-2 py-1.5 text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60";

const MSG = defineMessages({
  modeFixed: { id: "teach.param-schema-row.mode-fixed", defaultMessage: "Cố định", description: "Nguồn giá trị tham số: cố định" },
  modeRuntime: { id: "teach.param-schema-row.mode-runtime", defaultMessage: "Nhập khi chạy", description: "Nguồn giá trị tham số: người dùng nhập khi chạy ca làm" },
  modeRelative: { id: "teach.param-schema-row.mode-relative", defaultMessage: "Ngày tương đối", description: "Nguồn giá trị tham số: ngày tương đối" },
  modeIterate: { id: "teach.param-schema-row.mode-iterate", defaultMessage: "Theo danh sách (lặp)", description: "Nguồn giá trị tham số: lặp theo danh sách của bước lặp" },
  boundStep: { id: "teach.param-schema-row.bound-step", defaultMessage: "gắn bước #{seq} ({field})", description: "Ghi chú tham số gắn vào bước; {seq} = số bước, {field} = trường được gắn" },
  fieldUrl: { id: "teach.param-schema-row.field-url", defaultMessage: "địa chỉ trang", description: "Trường được gắn: địa chỉ trang (URL)" },
  fieldValue: { id: "teach.param-schema-row.field-value", defaultMessage: "giá trị", description: "Trường được gắn: giá trị ô nhập" },
  remove: { id: "teach.param-schema-row.remove", defaultMessage: "Bỏ tham số {key}", description: "aria-label nút xoá tham số; {key} = khoá tham số" },
  key: { id: "teach.param-schema-row.key", defaultMessage: "Khoá", description: "Nhãn ô khoá tham số" },
  label: { id: "teach.param-schema-row.label", defaultMessage: "Nhãn", description: "Nhãn ô nhãn hiển thị của tham số" },
  type: { id: "teach.param-schema-row.type", defaultMessage: "Kiểu", description: "Nhãn ô kiểu tham số" },
  source: { id: "teach.param-schema-row.source", defaultMessage: "Nguồn giá trị", description: "Nhãn ô nguồn giá trị tham số" },
  pageFormat: { id: "teach.param-schema-row.page-format", defaultMessage: "Định dạng trên trang", description: "Nhãn ô định dạng ngày như trang web hiển thị" },
  isoDefault: { id: "teach.param-schema-row.iso-default", defaultMessage: "ISO (mặc định)", description: "Lựa chọn định dạng ngày ISO mặc định" },
  enumValues: { id: "teach.param-schema-row.enum-values", defaultMessage: "Các giá trị (mỗi dòng một giá trị)", description: "Nhãn ô nhập danh sách chọn" },
  min: { id: "teach.param-schema-row.min", defaultMessage: "Nhỏ nhất", description: "Nhãn ô giá trị nhỏ nhất" },
  max: { id: "teach.param-schema-row.max", defaultMessage: "Lớn nhất", description: "Nhãn ô giá trị lớn nhất" },
  anchor: { id: "teach.param-schema-row.anchor", defaultMessage: "Mốc ngày", description: "Nhãn ô chọn mốc ngày tương đối" },
  value: { id: "teach.param-schema-row.value", defaultMessage: "Giá trị", description: "Nhãn ô giá trị (tham số cố định)" },
  defaultValue: { id: "teach.param-schema-row.default", defaultMessage: "Mặc định", description: "Nhãn ô giá trị mặc định" },
  yes: { id: "teach.param-schema-row.yes", defaultMessage: "Có", description: "Lựa chọn có (đúng)" },
  no: { id: "teach.param-schema-row.no", defaultMessage: "Không", description: "Lựa chọn không (sai)" },
  required: { id: "teach.param-schema-row.required", defaultMessage: "Bắt buộc", description: "Ô đánh dấu tham số bắt buộc" },
  checkAt: { id: "teach.param-schema-row.check-at", defaultMessage: "Kiểm tài khoản tại bước", description: "Nhãn ô chọn bước để kiểm tài khoản" },
  noCheck: { id: "teach.param-schema-row.no-check", defaultMessage: "Không kiểm", description: "Lựa chọn không kiểm tài khoản" },
  compare: { id: "teach.param-schema-row.compare", defaultMessage: "Cách so", description: "Nhãn ô cách so sánh tài khoản" },
  equals: { id: "teach.param-schema-row.equals", defaultMessage: "Trùng khớp", description: "Cách so: trùng khớp" },
  contains: { id: "teach.param-schema-row.contains", defaultMessage: "Có chứa", description: "Cách so: có chứa" },
});

export const MODE_LABELS: Record<RecordingParamMode, MessageDescriptor> = {
  fixed: MSG.modeFixed, runtime: MSG.modeRuntime, relative: MSG.modeRelative, iterate: MSG.modeIterate,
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
    ? DATE_FORMATS.flatMap((d) => TIME_FORMATS.map((clock) => `${d} ${clock}`)) : [...DATE_FORMATS];

  return (
    <li className="flex flex-col gap-2 py-3" aria-labelledby={`${id}-title`}>
      <div className="flex items-center justify-between gap-2">
        <span id={`${id}-title`} className="text-xs font-semibold text-ink">
          {param.label || param.key}
          {param.bind && <span className="ml-2 font-normal text-muted">{t(MSG.boundStep, { seq: String(param.bind.step_seq), field: t(param.bind.field === "url" ? MSG.fieldUrl : MSG.fieldValue) })}</span>}
        </span>
        <button type="button" disabled={readOnly} onClick={() => onRemove(index)} aria-label={t(MSG.remove, { key: param.key })}
          className="grid h-7 w-7 place-items-center rounded-lg border border-line text-muted hover:text-ink disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      <fieldset disabled={readOnly} className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <label className="flex flex-col gap-1 text-[11px] text-muted">{t(MSG.key)}
          <input className={`${CTRL} font-mono`} value={param.key} onChange={(e) => set({ key: e.target.value })} />
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-muted">{t(MSG.label)}
          <input className={CTRL} value={param.label} onChange={(e) => set({ label: e.target.value })} />
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-muted">{t(MSG.type)}
          <select className={CTRL} value={param.type}
            onChange={(e) => set({ type: e.target.value as RecordingParam["type"], default: param.mode === "relative" ? param.default : null, format: null })}>
            {PARAM_TYPES.map((pt) => <option key={pt} value={pt}>{inputTypeLabel(pt)}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-muted">{t(MSG.source)}
          <select className={CTRL} value={param.mode}
            onChange={(e) => {
              const mode = e.target.value as RecordingParamMode;
              set({ mode, default: mode === "relative" ? { relative: LAST_MONTH_START } : null });
            }}>
            {PARAM_MODES.map((m) => <option key={m} value={m}>{t(MODE_LABELS[m])}</option>)}
          </select>
        </label>

        {isDate && (
          <label className="flex flex-col gap-1 text-[11px] text-muted">{t(MSG.pageFormat)}
            <select className={CTRL} value={param.format ?? ""} onChange={(e) => set({ format: e.target.value || null })}>
              <option value="">{t(MSG.isoDefault)}</option>
              {formats.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
          </label>
        )}
        {param.type === "enum" && (
          <label className="flex flex-col gap-1 text-[11px] text-muted sm:col-span-2">{t(MSG.enumValues)}
            <textarea className={CTRL} rows={2} value={(param.enum_values ?? []).join("\n")}
              onChange={(e) => set({ enum_values: e.target.value.split("\n") })} />
          </label>
        )}
        {isNumber && (["min", "max"] as const).map((bound) => (
          <label key={bound} className="flex flex-col gap-1 text-[11px] text-muted">{t(bound === "min" ? MSG.min : MSG.max)}
            <input className={CTRL} type="number" value={param[bound] ?? ""}
              onChange={(e) => set({ [bound]: e.target.value === "" ? null : Number(e.target.value) })} />
          </label>
        ))}

        {param.mode === "relative" ? (
          <label className="flex flex-col gap-1 text-[11px] text-muted">{t(MSG.anchor)}
            <select className={CTRL} value={relative} onChange={(e) => set({ default: { relative: e.target.value } })}>
              {!RELATIVE_PRESETS.some((p) => p.token === relative) && relative && <option value={relative}>{relative}</option>}
              {RELATIVE_PRESETS.map((p) => <option key={p.token} value={p.token}>{t(p.message)}</option>)}
            </select>
          </label>
        ) : param.mode !== "iterate" && (
          param.type === "boolean" ? (
            <label className="flex flex-col gap-1 text-[11px] text-muted">{t(param.mode === "fixed" ? MSG.value : MSG.defaultValue)}
              <select className={CTRL} value={scalarDefault} onChange={(e) => set({ default: e.target.value === "" ? null : e.target.value === "true" })}>
                <option value="">—</option><option value="true">{t(MSG.yes)}</option><option value="false">{t(MSG.no)}</option>
              </select>
            </label>
          ) : (
            <label className="flex flex-col gap-1 text-[11px] text-muted">{t(param.mode === "fixed" ? MSG.value : MSG.defaultValue)}
              <input className={CTRL} type={htmlInputType(param.type)} value={scalarDefault}
                onChange={(e) => set({ default: e.target.value === "" ? null : e.target.value })} />
            </label>
          )
        )}

        <label className="flex items-center gap-2 text-xs text-ink">
          <input type="checkbox" className="h-4 w-4 accent-accent" checked={param.required} onChange={(e) => set({ required: e.target.checked })} />
          {t(MSG.required)}
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-muted">{t(MSG.checkAt)}
          <select className={CTRL} value={param.check ? String(param.check.step_seq) : ""}
            onChange={(e) => set({ check: e.target.value === "" ? null : { step_seq: Number(e.target.value), op: param.check?.op ?? "equals" } })}>
            <option value="">{t(MSG.noCheck)}</option>
            {stepOptions.map((s) => <option key={s.seq} value={s.seq}>#{s.seq} {s.label}</option>)}
          </select>
        </label>
        {param.check && (
          <label className="flex flex-col gap-1 text-[11px] text-muted">{t(MSG.compare)}
            <select className={CTRL} value={param.check.op}
              onChange={(e) => set({ check: { step_seq: param.check!.step_seq, op: e.target.value as "equals" | "contains" } })}>
              <option value="equals">{t(MSG.equals)}</option>
              <option value="contains">{t(MSG.contains)}</option>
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
