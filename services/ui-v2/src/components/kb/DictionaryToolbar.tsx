/**
 * Tìm và lọc của tab "Từ điển" (R-51, §10.5): tìm theo từ bất kỳ (viết tắt, nghĩa, hoặc
 * BẤT KỲ từ nào của một bộ), lọc loại (Viết tắt / Bộ đồng nghĩa) và trạng thái
 * (Tất cả / Đang dùng / Đề xuất / Đã bỏ). Thuần controlled — state nằm ở `DictionaryTab`.
 */
import { Search, X } from "lucide-react";
import { DICTIONARY_STATUS_FILTERS, DICTIONARY_TYPES } from "@/lib/kbShorthandApi";
import type { KbShorthandKind, KbShorthandStatus } from "@/lib/kbShorthandTypes";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  search: { id: "kb.dictionary-toolbar.search", defaultMessage: "Tìm trong từ điển", description: "Nhãn ô tìm" },
  searchPh: { id: "kb.dictionary-toolbar.search-ph", defaultMessage: "Gõ một từ bất kỳ…", description: "Placeholder" },
  clear: { id: "kb.dictionary-toolbar.clear", defaultMessage: "Xoá ô tìm", description: "aria-label" },
  byType: { id: "kb.dictionary-toolbar.by-type", defaultMessage: "Lọc theo loại", description: "Nhãn ô lọc" },
  bothTypes: { id: "kb.dictionary-toolbar.both-types", defaultMessage: "Cả hai loại", description: "Lựa chọn" },
  byStatus: { id: "kb.dictionary-toolbar.by-status", defaultMessage: "Lọc theo trạng thái", description: "aria-label" },
});

export const DICTIONARY_SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export interface DictionaryToolbarProps {
  query: string;
  onQueryChange: (v: string) => void;
  type: "" | KbShorthandKind;
  onTypeChange: (v: "" | KbShorthandKind) => void;
  status: "" | KbShorthandStatus;
  onStatusChange: (v: "" | KbShorthandStatus) => void;
}

export function DictionaryToolbar(props: DictionaryToolbarProps) {
  const { query, onQueryChange, type, onTypeChange, status, onStatusChange } = props;
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="flex flex-col gap-1">
        <label htmlFor="kb-dict-search" className="text-xs font-medium text-ink">
          {t(MSG.search)}
        </label>
        <div className="relative">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
            aria-hidden="true"
          />
          <input
            id="kb-dict-search"
            type="search"
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
            placeholder={t(MSG.searchPh)}
            className="w-64 rounded-xl border border-line bg-card-2 py-2 pl-9 pr-9 text-sm text-ink transition placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          />
          {query && (
            <button
              type="button"
              onClick={() => onQueryChange("")}
              aria-label={t(MSG.clear)}
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted transition hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor="kb-dict-filter-type" className="text-xs font-medium text-ink">
          {t(MSG.byType)}
        </label>
        <select
          id="kb-dict-filter-type"
          className={DICTIONARY_SELECT_CLS}
          value={type}
          onChange={(e) => onTypeChange(e.target.value as "" | KbShorthandKind)}
        >
          <option value="">{t(MSG.bothTypes)}</option>
          {DICTIONARY_TYPES.map((t) => (
            <option key={t.id} value={t.id}>{t.label}</option>
          ))}
        </select>
      </div>

      <div role="tablist" aria-label={t(MSG.byStatus)} className="flex gap-1">
        {DICTIONARY_STATUS_FILTERS.map((f) => (
          <button
            key={f.id || "all"}
            type="button"
            role="tab"
            aria-selected={status === f.id}
            onClick={() => onStatusChange(f.id)}
            className={
              "rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none " +
              "focus-visible:ring-2 focus-visible:ring-accent " +
              (status === f.id ? "bg-gradient-ai text-on-ai" : "bg-card text-muted hover:text-ink")
            }
          >
            {f.label}
          </button>
        ))}
      </div>
    </div>
  );
}
