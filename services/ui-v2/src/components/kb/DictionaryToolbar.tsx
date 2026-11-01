/**
 * Tìm và lọc của tab "Từ điển" (R-51, §10.5): tìm theo từ bất kỳ (viết tắt, nghĩa, hoặc
 * BẤT KỲ từ nào của một bộ), lọc loại (Viết tắt / Bộ đồng nghĩa) và trạng thái
 * (Tất cả / Đang dùng / Đề xuất / Đã bỏ). Thuần controlled — state nằm ở `DictionaryTab`.
 */
import { SearchBox } from "@/components/SearchBox";
import { DICTIONARY_STATUS_FILTERS, DICTIONARY_TYPES } from "@/lib/kbShorthandApi";
import type { KbShorthandKind, KbShorthandStatus } from "@/lib/kbShorthandTypes";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  search: { id: "kb.dictionary-toolbar.search", defaultMessage: "Tìm trong từ điển", description: "Nhãn ô tìm" },
  searchPh: { id: "kb.dictionary-toolbar.search-ph", defaultMessage: "Gõ một từ bất kỳ…", description: "Placeholder" },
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
      <SearchBox className="w-64" label={t(MSG.search)} value={query} onChange={onQueryChange} placeholder={t(MSG.searchPh)} />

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
