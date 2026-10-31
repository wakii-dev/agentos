/**
 * Thanh lọc danh sách mẫu. Mọi tham số khớp 1:1 query của
 * `GET /marketplace/listings` (`vertical · pricing_model · min_rating · search`)
 * — không thêm bộ lọc mà backend không có.
 */
import { Search } from "lucide-react";
import { Field, TextInput } from "@/components/ui";
import { PRICING_LABELS, VERTICAL_LABELS } from "@/lib/templatesApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  search: { id: "misc.templates.filters.search.label", defaultMessage: "Tìm theo tên", description: "Nhãn ô tìm mẫu" },
  searchPh: { id: "misc.templates.filters.search.placeholder", defaultMessage: "Ví dụ: đối soát", description: "Gợi ý ô tìm mẫu" },
  vertical: { id: "misc.templates.filters.vertical.label", defaultMessage: "Lĩnh vực", description: "Nhãn ô lọc lĩnh vực" },
  allVerticals: { id: "misc.templates.filters.vertical.all", defaultMessage: "Tất cả lĩnh vực", description: "Lựa chọn không lọc lĩnh vực" },
  pricing: { id: "misc.templates.filters.pricing.label", defaultMessage: "Hình thức", description: "Nhãn ô lọc hình thức giá" },
  allPricing: { id: "misc.templates.filters.pricing.all", defaultMessage: "Tất cả hình thức", description: "Lựa chọn không lọc hình thức" },
  rating: { id: "misc.templates.filters.rating.label", defaultMessage: "Điểm tối thiểu", description: "Nhãn ô lọc điểm" },
  anyRating: { id: "misc.templates.filters.rating.any", defaultMessage: "Không lọc theo điểm", description: "Lựa chọn không lọc theo điểm" },
  fromStars: { id: "misc.templates.filters.rating.from", defaultMessage: "Từ {r} sao", description: "Lựa chọn điểm tối thiểu; {r} = số sao" },
});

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
      <Field id="tpl-search" label={t(MSG.search)}>
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden="true" />
          <TextInput
            id="tpl-search"
            className="w-full pl-9"
            value={value.search}
            placeholder={t(MSG.searchPh)}
            onChange={(e) => set("search", e.target.value)}
          />
        </div>
      </Field>

      <Field id="tpl-vertical" label={t(MSG.vertical)}>
        <select id="tpl-vertical" className={SELECT_CLS} value={value.vertical} onChange={(e) => set("vertical", e.target.value)}>
          <option value="">{t(MSG.allVerticals)}</option>
          {Object.entries(VERTICAL_LABELS).map(([k, label]) => (
            <option key={k} value={k}>{t(label)}</option>
          ))}
        </select>
      </Field>

      <Field id="tpl-pricing" label={t(MSG.pricing)}>
        <select id="tpl-pricing" className={SELECT_CLS} value={value.pricing_model} onChange={(e) => set("pricing_model", e.target.value)}>
          <option value="">{t(MSG.allPricing)}</option>
          {Object.entries(PRICING_LABELS).map(([k, label]) => (
            <option key={k} value={k}>{t(label)}</option>
          ))}
        </select>
      </Field>

      <Field id="tpl-rating" label={t(MSG.rating)}>
        <select id="tpl-rating" className={SELECT_CLS} value={value.min_rating} onChange={(e) => set("min_rating", e.target.value)}>
          <option value="">{t(MSG.anyRating)}</option>
          {RATING_OPTIONS.map((r) => (
            <option key={r} value={r}>{t(MSG.fromStars, { r })}</option>
          ))}
        </select>
      </Field>
    </div>
  );
}
