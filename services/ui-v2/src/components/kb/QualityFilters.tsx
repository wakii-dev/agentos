/**
 * Bộ lọc tab "Dashboard AI" (R-19; v2 R-38, R-52: ô Phòng ban CHỈ Quản trị có — Cấp 1 /
 * Cấp 2 cố định phòng của mình, server chốt phạm vi; tài liệu nghiệp vụ §11.2: "Mọi chỉ số đều cắt được theo
 * model, prompt, loại nguồn, đơn vị sở hữu và khoảng thời gian").
 *
 * Giá trị của ô model / prompt / loại nguồn / phòng ban = `GET /kb/quality/facets`
 * (`qualityFacets`): các giá trị THẬT đã xuất hiện trong phạm vi phòng ban người xem —
 * chọn từ danh sách, không gõ tự do (gõ sai = "0 FAQ" im lặng).
 */
import { useId } from "react";
import { useQuery } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbQualityFilters } from "@/lib/kbLifecycleTypes";
import { SOURCE_KIND_LABELS } from "@/lib/kbQualityLabels";
import { Button, Field, TextInput } from "@/components/ui";
import { SelectInput } from "@/components/kb/LifecycleConfigShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  dateOrder: { id: "kb.quality-filters.date-order", defaultMessage: "Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.", description: "Lỗi khoảng ngày" },
  form: { id: "kb.quality-filters.form", defaultMessage: "Lọc Dashboard AI", description: "aria-label" },
  from: { id: "kb.quality-filters.from", defaultMessage: "Từ ngày", description: "Nhãn ô lọc" },
  to: { id: "kb.quality-filters.to", defaultMessage: "Đến ngày", description: "Nhãn ô lọc" },
  model: { id: "kb.quality-filters.model", defaultMessage: "Phiên bản model", description: "Nhãn ô lọc" },
  prompt: { id: "kb.quality-filters.prompt", defaultMessage: "Phiên bản prompt", description: "Nhãn ô lọc" },
  source: { id: "kb.quality-filters.source", defaultMessage: "Loại nguồn", description: "Nhãn ô lọc" },
  dept: { id: "kb.quality-filters.dept", defaultMessage: "Phòng ban", description: "Nhãn ô lọc" },
  all: { id: "kb.quality-filters.all", defaultMessage: "Tất cả", description: "Lựa chọn tất cả" },
  allDept: { id: "kb.quality-filters.all-dept", defaultMessage: "Tất cả phòng ban", description: "Lựa chọn" },
  optionsError: { id: "kb.quality-filters.options-error", defaultMessage: "Không tải được danh sách giá trị lọc — vẫn xem được chỉ số với “Tất cả”.", description: "Lỗi" },
  apply: { id: "kb.quality-filters.apply", defaultMessage: "Xem chỉ số", description: "Nút" },
});

const KNOWN_SOURCE_KINDS = ["TEXT", "OCR"] as const;

export interface QualityFilterDraft {
  /** `YYYY-MM-DD` (ngày bắt đầu, gồm). */
  from: string;
  /** `YYYY-MM-DD` (ngày kết thúc, gồm). */
  to: string;
  model_version: string;
  prompt_version: string;
  source_kind: "" | "TEXT" | "OCR";
  department: string;
}

export const EMPTY_FILTER: QualityFilterDraft = {
  from: "", to: "", model_version: "", prompt_version: "", source_kind: "", department: "",
};

/** Lỗi kiểm ở FE (server vẫn kiểm lại: since ≥ until ⇒ 422). */
export function filterError(d: QualityFilterDraft): string {
  if (d.from && d.to && d.from > d.to) return t(MSG.dateOrder);
  return "";
}

/** Nháp ⇒ tham số API. `to` là ngày gồm ⇒ `until` = 00:00 ngày hôm sau. */
export function toApiFilters(d: QualityFilterDraft): KbQualityFilters {
  const nextDay = (day: string): string => {
    const t = new Date(`${day}T00:00:00Z`);
    t.setUTCDate(t.getUTCDate() + 1);
    return t.toISOString();
  };
  return {
    since: d.from ? `${d.from}T00:00:00Z` : undefined,
    until: d.to ? nextDay(d.to) : undefined,
    model_version: d.model_version.trim() || undefined,
    prompt_version: d.prompt_version.trim() || undefined,
    source_kind: d.source_kind || undefined,
    department: d.department || undefined,
  };
}

export function QualityFilters({
  value, onChange, onApply, showDepartment = true,
}: {
  value: QualityFilterDraft;
  onChange: (next: QualityFilterDraft) => void;
  /** Gửi bộ lọc (nút "Xem chỉ số" / Enter) — không gọi API mỗi lần gõ. */
  onApply: () => void;
  /** v2 R-38 — `false` (vai không phải Quản trị) ⇒ không có ô Phòng ban. */
  showDepartment?: boolean;
}) {
  const ids = useId();
  const facets = useQuery({
    queryKey: ["kb", "quality", "facets"],
    queryFn: () => kbLifecycleApi.qualityFacets(),
    staleTime: 5 * 60_000,
  });
  const f = facets.data;
  const sourceKinds = KNOWN_SOURCE_KINDS.filter((k) => !f || f.source_kinds.includes(k));
  const set = <K extends keyof QualityFilterDraft>(k: K, v: QualityFilterDraft[K]) =>
    onChange({ ...value, [k]: v });
  const error = filterError(value);

  return (
    <form
      className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6" aria-label={t(MSG.form)}
      onSubmit={(e) => { e.preventDefault(); if (!error) onApply(); }}
    >
      <Field label={t(MSG.from)} id={`${ids}-from`}>
        <TextInput id={`${ids}-from`} type="date" value={value.from} onChange={(e) => set("from", e.target.value)} />
      </Field>
      <Field label={t(MSG.to)} id={`${ids}-to`}>
        <TextInput id={`${ids}-to`} type="date" value={value.to} onChange={(e) => set("to", e.target.value)} />
      </Field>
      <Field label={t(MSG.model)} id={`${ids}-model`}>
        <SelectInput id={`${ids}-model`} value={value.model_version}
          onChange={(e) => set("model_version", e.target.value)}>
          <option value="">{t(MSG.all)}</option>
          {(f?.model_versions ?? []).map((m) => <option key={m} value={m}>{m}</option>)}
        </SelectInput>
      </Field>
      <Field label={t(MSG.prompt)} id={`${ids}-prompt`}>
        <SelectInput id={`${ids}-prompt`} value={value.prompt_version}
          onChange={(e) => set("prompt_version", e.target.value)}>
          <option value="">{t(MSG.all)}</option>
          {(f?.prompt_versions ?? []).map((m) => <option key={m} value={m}>{m}</option>)}
        </SelectInput>
      </Field>
      <Field label={t(MSG.source)} id={`${ids}-source`}>
        <SelectInput
          id={`${ids}-source`} value={value.source_kind}
          onChange={(e) => set("source_kind", e.target.value as QualityFilterDraft["source_kind"])}
        >
          <option value="">{t(MSG.all)}</option>
          {sourceKinds.map((k) => <option key={k} value={k}>{SOURCE_KIND_LABELS[k]}</option>)}
        </SelectInput>
      </Field>
      {showDepartment && (
        <Field label={t(MSG.dept)} id={`${ids}-dept`}>
          <SelectInput id={`${ids}-dept`} value={value.department} onChange={(e) => set("department", e.target.value)}>
            <option value="">{t(MSG.allDept)}</option>
            {(f?.departments ?? []).map((d) => <option key={d} value={d}>{d}</option>)}
          </SelectInput>
        </Field>
      )}
      {facets.isError && (
        <p className="text-xs text-status-err sm:col-span-3 lg:col-span-6" role="alert">
          {t(MSG.optionsError)}
        </p>
      )}
      <div className="flex items-center gap-3 sm:col-span-3 lg:col-span-6">
        <Button type="submit" disabled={Boolean(error)}>{t(MSG.apply)}</Button>
        {error && <p className="text-sm text-status-err" role="alert">{error}</p>}
      </div>
    </form>
  );
}
