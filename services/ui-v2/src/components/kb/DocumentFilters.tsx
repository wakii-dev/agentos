/**
 * Thanh tìm + lọc kho văn bản (spec kb-feedback-wave **R-10**, #6).
 *
 * Các bộ lọc đi THẲNG vào `GET /kb/documents` (backend lọc, không lọc ở FE) nên `total`
 * của trang khớp đúng bộ lọc đang áp. v2 (R-49, mockup): ô "Trạng thái" là trạng thái VĂN
 * BẢN (`lifecycle_status`), không còn trạng thái xử lý / "Chỉ có liên kết".
 *
 * Presentational: không tự gọi API, chỉ báo giá trị ra ngoài — một chỗ quyết định
 * query là `DocumentsTab` (rules.md §13.1: không mở đường thứ hai).
 */
import { useId, useState } from "react";
import { useDebouncedCommit } from "@/lib/kbDebounce";
import { Search } from "lucide-react";
import { EFFECTIVE_FILTERS, docLifecycleLabel } from "@/lib/kbLabels";
import { DOC_LIST_STATES } from "@/lib/kbDocLabels";
import type { KbScope } from "@/lib/kbTypes";
import type { KbCategory, KbDocumentFilters, KbEffectiveFilter } from "@/lib/kbDocTypes";
import { TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  search: { id: "kb.document-filters.search", defaultMessage: "Tìm văn bản", description: "Nhãn" },
  searchPh: { id: "kb.document-filters.search-ph", defaultMessage: "ID, mã hiệu hoặc tên (gõ không dấu cũng được)…", description: "Placeholder" },
  status: { id: "kb.document-filters.status", defaultMessage: "Trạng thái", description: "Nhãn ô lọc" },
  scope: { id: "kb.document-filters.scope", defaultMessage: "Phạm vi áp dụng", description: "Nhãn ô lọc" },
  category: { id: "kb.document-filters.category", defaultMessage: "Danh mục", description: "Nhãn ô lọc" },
  effective: { id: "kb.document-filters.effective", defaultMessage: "Hiệu lực", description: "Nhãn ô lọc" },
  anyStatus: { id: "kb.document-filters.any-status", defaultMessage: "Mọi trạng thái", description: "Lựa chọn" },
  anyScope: { id: "kb.document-filters.any-scope", defaultMessage: "Mọi phạm vi", description: "Lựa chọn" },
  anyCategory: { id: "kb.document-filters.any-category", defaultMessage: "Mọi danh mục", description: "Lựa chọn" },
  anyRange: { id: "kb.document-filters.any-range", defaultMessage: "Mọi khoảng", description: "Lựa chọn" },
});


const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export function DocumentFilters({
  value, onChange, scopes, categories,
}: {
  value: KbDocumentFilters;
  onChange: (next: KbDocumentFilters) => void;
  scopes: KbScope[];
  categories: KbCategory[];
}) {
  const ids = useId();
  const [term, setTerm] = useState(value.q ?? "");

  // Chỉ chữ người dùng gõ kích hoạt; áp lên bộ lọc MỚI NHẤT (không giữ offset/lọc cũ).
  useDebouncedCommit(term.trim(), (next) => {
    if (next !== (value.q ?? "")) onChange({ ...value, q: next || undefined, offset: 0 });
  });

  /** Mọi lần đổi bộ lọc đều về trang đầu: `offset` cũ gần như luôn vượt `total` mới. */
  const set = (patch: Partial<KbDocumentFilters>) => onChange({ ...value, ...patch, offset: 0 });

  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="min-w-60 flex-1">
        <label htmlFor={`${ids}-q`} className="text-xs font-medium text-ink">
          {t(MSG.search)}
        </label>
        <div className="relative mt-1">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
            aria-hidden="true"
          />
          <TextInput
            id={`${ids}-q`}
            className="w-full pl-9"
            value={term}
            onChange={(e) => setTerm(e.target.value)}
            placeholder={t(MSG.searchPh)}
          />
        </div>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-status`} className="text-xs font-medium text-ink">{t(MSG.status)}</label>
        <select
          id={`${ids}-status`}
          className={SELECT_CLS}
          value={value.lifecycle_status ?? ""}
          onChange={(e) => set({ lifecycle_status: e.target.value || undefined })}
        >
          <option value="">{t(MSG.anyStatus)}</option>
          {DOC_LIST_STATES.map((s) => (
            <option key={s} value={s}>{docLifecycleLabel(s).text}</option>
          ))}
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-scope`} className="text-xs font-medium text-ink">{t(MSG.scope)}</label>
        <select
          id={`${ids}-scope`}
          className={SELECT_CLS}
          value={value.scope_id ?? ""}
          onChange={(e) => set({ scope_id: e.target.value ? Number(e.target.value) : undefined })}
        >
          <option value="">{t(MSG.anyScope)}</option>
          {scopes.map((s) => (
            <option key={s.id} value={s.id}>{s.label}</option>
          ))}
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-category`} className="text-xs font-medium text-ink">{t(MSG.category)}</label>
        <select
          id={`${ids}-category`}
          className={SELECT_CLS}
          value={value.category_id ?? ""}
          onChange={(e) => set({ category_id: e.target.value ? Number(e.target.value) : undefined })}
        >
          <option value="">{t(MSG.anyCategory)}</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>{c.label}</option>
          ))}
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-effective`} className="text-xs font-medium text-ink">{t(MSG.effective)}</label>
        <select
          id={`${ids}-effective`}
          className={SELECT_CLS}
          value={value.effective ?? ""}
          onChange={(e) =>
            set({ effective: (e.target.value || undefined) as KbEffectiveFilter | undefined })
          }
        >
          <option value="">{t(MSG.anyRange)}</option>
          {EFFECTIVE_FILTERS.map((f) => (
            <option key={f.id} value={f.id}>{f.label}</option>
          ))}
        </select>
      </div>
    </div>
  );
}
