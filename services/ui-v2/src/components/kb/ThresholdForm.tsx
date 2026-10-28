/**
 * Biểu mẫu ngưỡng cảnh báo §11.3 (D-7). Tỷ lệ nhập theo % (0–100) cho dễ đọc, gửi server
 * dạng 0..1. Sửa một ngưỡng riêng chỉ đổi được tỷ lệ + cỡ mẫu tối thiểu (khoá
 * chỉ số/kỳ/phòng ban); ngưỡng dùng chung ⇒ "Tạo bản riêng" (POST cùng khoá).
 *
 * `locked` (R-48, vai không có `kb.config`): biểu mẫu vẫn hiện, mọi ô + nút bị khoá, không gửi.
 */
import { useId, useState } from "react";
import type { KbQualityPeriod, KbQualityThreshold } from "@/lib/kbLifecycleTypes";
import { metricLabel, PERIOD_LABELS } from "@/lib/kbQualityLabels";
import { Button, Field, TextInput } from "@/components/ui";
import { ConfigLock, DEPT_RE, SelectInput } from "@/components/kb/LifecycleConfigShared";

/** Cùng mẫu với server (`METRIC_PATTERN`). */
export const THRESHOLD_METRICS = [
  "M1", "M2", "M3", "M3a", "M4", "M5", "M6", "M7", "M8", "M9", "REASON_SHARE",
] as const;

export interface ThresholdDraft {
  metric: string;
  period: KbQualityPeriod;
  percent: string;
  min_count: string;
  department: string;
}

export type ThresholdMode =
  | { kind: "new" }
  | { kind: "override"; from: KbQualityThreshold }
  | { kind: "edit"; row: KbQualityThreshold };

export function thresholdDraftFor(mode: ThresholdMode): ThresholdDraft {
  const src = mode.kind === "new" ? null : mode.kind === "override" ? mode.from : mode.row;
  return {
    metric: src?.metric ?? "M1", period: src?.period ?? "week",
    percent: src ? String(Math.round(src.max_ratio * 1000) / 10) : "",
    min_count: src ? String(src.min_count) : "0",
    department: src?.department_slug ?? "",
  };
}

export function thresholdError(d: ThresholdDraft): string {
  const pct = Number(d.percent.replace(",", "."));
  if (!d.percent.trim() || Number.isNaN(pct) || pct < 0 || pct > 100) return "Ngưỡng tỷ lệ phải từ 0 đến 100 %.";
  if (!/^\d{1,6}$/.test(d.min_count.trim())) return "Cỡ mẫu tối thiểu là số nguyên không âm.";
  if (d.department.trim() && !DEPT_RE.test(d.department.trim())) {
    return "Mã phòng ban là chữ thường không dấu, nối bằng “-” (để trống = toàn đơn vị).";
  }
  return "";
}

export function ThresholdForm({
  mode, departments, pending, serverError, onSubmit, onCancel, locked = false,
}: {
  mode: ThresholdMode;
  locked?: boolean;
  departments: string[];
  pending: boolean;
  serverError: string;
  onSubmit: (d: ThresholdDraft) => void;
  onCancel: () => void;
}) {
  const ids = useId();
  const [d, setD] = useState<ThresholdDraft>(() => thresholdDraftFor(mode));
  const [error, setError] = useState("");
  const set = <K extends keyof ThresholdDraft>(k: K, v: ThresholdDraft[K]) => setD({ ...d, [k]: v });
  const keyLocked = mode.kind !== "new";
  const title = mode.kind === "new" ? "Thêm ngưỡng" : mode.kind === "override"
    ? `Tạo bản riêng của ngưỡng ${mode.from.metric}` : `Sửa ngưỡng ${mode.row.metric}`;

  return (
    <form
      aria-label={title} className="flex flex-col gap-3 rounded-xl border border-line bg-card-2 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (locked) return;
        const msg = thresholdError(d);
        setError(msg);
        if (!msg) onSubmit(d);
      }}
    >
      <p className="text-sm font-semibold text-ink">{title}</p>
      <ConfigLock locked={locked} className="flex flex-col gap-3">
        <div className="grid gap-3 sm:grid-cols-5">
          <Field label="Chỉ số" id={`${ids}-metric`}>
            <SelectInput id={`${ids}-metric`} value={d.metric} disabled={keyLocked} onChange={(e) => set("metric", e.target.value)}>
              {THRESHOLD_METRICS.map((m) => <option key={m} value={m}>{metricLabel(m)}</option>)}
            </SelectInput>
          </Field>
          <Field label="Kỳ" id={`${ids}-period`}>
            <SelectInput
              id={`${ids}-period`} value={d.period} disabled={keyLocked}
              onChange={(e) => set("period", e.target.value as KbQualityPeriod)}
            >
              {(["week", "document"] as const).map((p) => <option key={p} value={p}>{PERIOD_LABELS[p]}</option>)}
            </SelectInput>
          </Field>
          <Field label="Ngưỡng tối đa (%)" id={`${ids}-pct`}>
            <TextInput id={`${ids}-pct`} inputMode="decimal" value={d.percent} onChange={(e) => set("percent", e.target.value)} placeholder="25" />
          </Field>
          <Field label="Cỡ mẫu tối thiểu" id={`${ids}-min`}>
            <TextInput id={`${ids}-min`} inputMode="numeric" value={d.min_count} onChange={(e) => set("min_count", e.target.value)} />
          </Field>
          <Field label="Phòng ban (trống = toàn đơn vị)" id={`${ids}-dept`}>
            <TextInput
              id={`${ids}-dept`} list={`${ids}-dept-list`} value={d.department} readOnly={keyLocked}
              onChange={(e) => set("department", e.target.value)}
            />
            <datalist id={`${ids}-dept-list`}>{departments.map((x) => <option key={x} value={x} />)}</datalist>
          </Field>
        </div>
        {(error || serverError) && <p className="text-sm text-status-err" role="alert">{error || serverError}</p>}
        <div className="flex gap-2">
          <Button type="submit" disabled={pending}>Lưu ngưỡng</Button>
          <Button type="button" variant="ghost" onClick={onCancel}>Đóng</Button>
        </div>
      </ConfigLock>
    </form>
  );
}
