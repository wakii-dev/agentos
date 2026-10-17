/**
 * Thanh lọc danh sách mẫu. Mọi tham số khớp 1:1 query của
 * `GET /api/marketplace/listings` (`vertical · pricing_model · min_rating · search`)
 * — không thêm bộ lọc mà backend không có.
 */
import { Search } from "lucide-react";
import { Field, TextInput } from "@/components/ui";
import { PRICING_LABELS, VERTICAL_LABELS } from "@/lib/templatesApi";

export interface TemplateFilterState {
  search: string;
  vertical: string;
  pricing_model: string;
  min_rating: string;
}

export const EMPTY_TEMPLATE_FILTERS: TemplateFilterState = {
  search: "", vertical: "", pricing_model: "", min_rating: "",
};

const RATING_OPTIONS = ["3", "4", "4.5"] as const;

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function TemplateFilters({
  value, onChange,
}: {
  value: TemplateFilterState;
  onChange: (next: TemplateFilterState) => void;
}) {
  const set = <K extends keyof TemplateFilterState>(key: K, v: TemplateFilterState[K]) =>
    onChange({ ...value, [key]: v });

  return (
    <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Field id="tpl-search" label="Tìm theo tên">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden="true" />
          <TextInput
            id="tpl-search"
            className="w-full pl-9"
            value={value.search}
            placeholder="Ví dụ: đối soát"
            onChange={(e) => set("search", e.target.value)}
          />
        </div>
      </Field>

      <Field id="tpl-vertical" label="Lĩnh vực">
        <select id="tpl-vertical" className={SELECT_CLS} value={value.vertical} onChange={(e) => set("vertical", e.target.value)}>
          <option value="">Tất cả lĩnh vực</option>
          {Object.entries(VERTICAL_LABELS).map(([k, label]) => (
            <option key={k} value={k}>{label}</option>
          ))}
        </select>
      </Field>

      <Field id="tpl-pricing" label="Hình thức">
        <select id="tpl-pricing" className={SELECT_CLS} value={value.pricing_model} onChange={(e) => set("pricing_model", e.target.value)}>
          <option value="">Tất cả hình thức</option>
          {Object.entries(PRICING_LABELS).map(([k, label]) => (
            <option key={k} value={k}>{label}</option>
          ))}
        </select>
      </Field>

      <Field id="tpl-rating" label="Điểm tối thiểu">
        <select id="tpl-rating" className={SELECT_CLS} value={value.min_rating} onChange={(e) => set("min_rating", e.target.value)}>
          <option value="">Không lọc theo điểm</option>
          {RATING_OPTIONS.map((r) => (
            <option key={r} value={r}>{`Từ ${r} sao`}</option>
          ))}
        </select>
      </Field>
    </div>
  );
}
