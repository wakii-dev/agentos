/**
 * Chọn lịch chạy (spec R-12): cron + múi giờ, xem trước các lần bắn kế tiếp kèm ngày
 * tương đối đã giải (server — `preview-dates`), ghi chú chồng lượt (SKIP).
 *
 * Component ĐIỀU KHIỂN HOÀN TOÀN: không giữ bản nháp riêng — giá trị sống ở chủ (ở Dạy
 * việc là `teachReducer`, INV-1). Ô form được suy lại từ `value.cron` mỗi lần render.
 * Xem trước 3 lần bắn kế tiếp do SERVER tính (một resolver): có quy trình ⇒ route theo workflow;
 * chưa kích hoạt ⇒ `POST /v2/setup/schedule/preview-dates` (không cần mã quy trình, B-2).
 */
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useDebouncedValue } from "@/lib/kbDebounce";
import { formatApiError } from "@/lib/teachErrors";
import {
  KIND_LABELS, TIMEZONES, WEEKDAY_LABELS, cronFromFields, describeSchedule, fieldsFromCron, firingsFromPreview,
  formatFiring, isValidCron, type ScheduleFields, type ScheduleKind, type ScheduleValue,
} from "@/components/wizard/schedule/scheduleModel";

/** Số lần bắn kế tiếp xem trước (server nhận 1..5, B-2). */
export const PREVIEW_COUNT = 3;

const CTRL = "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export interface SchedulePickerProps {
  value: ScheduleValue;
  onChange: (next: ScheduleValue) => void;
  /** Quy trình đã có ⇒ xem trước theo workflow; vắng ⇒ xem trước không cần quy trình (trước kích hoạt). */
  workflowId?: string;
  /** Tham số ngày tương đối cần xem trước, vd `{date_from: {relative: "M-1:SOM"}}`. */
  defaultInputs?: Record<string, unknown>;
  idPrefix?: string;
  disabled?: boolean;
}

export function SchedulePicker({ value, onChange, workflowId, defaultInputs, idPrefix = "schedule", disabled }: SchedulePickerProps) {
  const fields = fieldsFromCron(value.cron);
  const valid = isValidCron(value.cron);
  const setFields = (patch: Partial<ScheduleFields>) => {
    const next = { ...fields, ...patch };
    if (next.kind !== "custom") onChange({ ...value, cron: cronFromFields(next) });
  };
  // Gõ ô cron tay ⇒ một request khi NGỪNG gõ, không một request mỗi phím (review UI-14).
  const cron = useDebouncedValue(value.cron);
  const preview = useQuery({
    queryKey: ["schedule-preview", workflowId ?? null, cron, value.timezone, defaultInputs ?? {}],
    queryFn: () => {
      const body = {
        cron_expression: cron.trim(), timezone: value.timezone, default_inputs: defaultInputs ?? {}, count: PREVIEW_COUNT,
      };
      return workflowId ? api.previewScheduleDates(workflowId, body) : api.previewScheduleDatesDraft(body);
    },
    enabled: valid && isValidCron(cron),
    retry: false,
  });
  const firings = preview.data ? firingsFromPreview(preview.data) : [];
  const id = (s: string) => `${idPrefix}-${s}`;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-3">
        <label htmlFor={id("kind")} className="flex flex-col gap-1.5 text-sm">
          <span className="font-medium text-ink">Lặp lại</span>
          <select id={id("kind")} className={CTRL} disabled={disabled} value={fields.kind}
            onChange={(e) => setFields({ kind: e.target.value as ScheduleKind })}>
            {(Object.keys(KIND_LABELS) as ScheduleKind[])
              .filter((k) => k !== "custom" || fields.kind === "custom")
              .map((k) => <option key={k} value={k}>{KIND_LABELS[k]}</option>)}
          </select>
        </label>
        {fields.kind === "weekly" && (
          <label htmlFor={id("weekday")} className="flex flex-col gap-1.5 text-sm">
            <span className="font-medium text-ink">Thứ</span>
            <select id={id("weekday")} className={CTRL} disabled={disabled} value={fields.weekday}
              onChange={(e) => setFields({ weekday: Number(e.target.value) })}>
              {WEEKDAY_LABELS.map((label, i) => <option key={label} value={i}>{label}</option>)}
            </select>
          </label>
        )}
        {fields.kind === "monthly" && (
          <label htmlFor={id("day")} className="flex flex-col gap-1.5 text-sm">
            <span className="font-medium text-ink">Ngày trong tháng</span>
            <input id={id("day")} className={CTRL} type="number" min={1} max={31} disabled={disabled} value={fields.day}
              onChange={(e) => setFields({ day: Math.min(31, Math.max(1, Number(e.target.value) || 1)) })} />
          </label>
        )}
        {fields.kind !== "custom" && (
          <label htmlFor={id("time")} className="flex flex-col gap-1.5 text-sm">
            <span className="font-medium text-ink">Giờ chạy</span>
            <input id={id("time")} className={CTRL} type="time" disabled={disabled} value={fields.time}
              onChange={(e) => setFields({ time: e.target.value })} />
          </label>
        )}
        <label htmlFor={id("tz")} className="flex flex-col gap-1.5 text-sm">
          <span className="font-medium text-ink">Múi giờ</span>
          <select id={id("tz")} className={CTRL} disabled={disabled} value={value.timezone}
            onChange={(e) => onChange({ ...value, timezone: e.target.value })}>
            {!(TIMEZONES as readonly string[]).includes(value.timezone) && <option value={value.timezone}>{value.timezone}</option>}
            {TIMEZONES.map((tz) => <option key={tz} value={tz}>{tz}</option>)}
          </select>
        </label>
      </div>

      <label htmlFor={id("cron")} className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium text-ink">Biểu thức cron</span>
        <input id={id("cron")} className={`${CTRL} font-mono`} disabled={disabled} value={value.cron}
          aria-invalid={valid ? undefined : true} aria-describedby={id("desc")}
          onChange={(e) => onChange({ ...value, cron: e.target.value })} />
      </label>
      <p id={id("desc")} className={valid ? "text-sm text-ink" : "text-sm text-status-err"}>{describeSchedule(value)}</p>

      <div className="rounded-xl bg-card-2 px-4 py-3" aria-live="polite">
        <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Các lần chạy kế tiếp</div>
        {!valid && <p className="text-sm text-muted">Sửa biểu thức cron để xem trước các lần chạy.</p>}
        {preview.isLoading && valid && <p className="text-sm text-muted">Đang tính…</p>}
        {preview.isError && <p className="text-sm text-status-err">{formatApiError(preview.error, "Không xem trước được lịch.")}</p>}
        {firings.map((f) => (
          <div key={f.at} className="py-0.5 text-sm text-ink">
            <span className="font-medium">{formatFiring(f.at)}</span>
            {Object.entries(f.resolved).map(([k, v]) => <span key={k} className="ml-2 text-xs text-muted">{k} = {String(v)}</span>)}
          </div>
        ))}
        <p className="mt-2 text-xs text-muted">Nếu lượt trước chưa xong khi tới giờ, lần chạy đó được bỏ qua (không chạy chồng).</p>
      </div>
    </div>
  );
}
