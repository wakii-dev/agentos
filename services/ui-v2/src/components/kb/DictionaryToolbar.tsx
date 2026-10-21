/**
 * Thanh công cụ của tab "Từ điển": ô tìm (R-24), lọc theo loại + trạng thái, chọn
 * policy nhập (R-24) và các nút hành động (nhập hàng loạt · gợi ý đồng nghĩa · tìm
 * từ mới). Tách khỏi `DictionaryTab` để giữ ngân sách 300 LOC (rules.md §6.2).
 *
 * Thuần controlled: mọi state nằm ở `DictionaryTab`, component này chỉ render +
 * gọi callback — KHÔNG đổi hành vi so với khối JSX cũ.
 */
import { FileUp, Search, Sparkles, X } from "lucide-react";
import { Button } from "@/components/ui";
import { SHORTHAND_SELECT_CLS } from "@/components/kb/ShorthandForm";
import { SHORTHAND_IMPORT_CONFLICTS, SHORTHAND_KINDS } from "@/lib/kbShorthandApi";
import type { KbShorthandImportConflict } from "@/lib/kbShorthandApi";
import type { KbShorthandKind, KbShorthandStatus } from "@/lib/kbShorthandTypes";

const STATUS_FILTERS: { id: "" | KbShorthandStatus; label: string }[] = [
  { id: "", label: "Tất cả" },
  { id: "active", label: "Đang dùng" },
  { id: "proposed", label: "Đề xuất" },
  { id: "rejected", label: "Đã bỏ" },
];

export interface DictionaryToolbarProps {
  query: string;
  onQueryChange: (v: string) => void;
  kind: "" | KbShorthandKind;
  onKindChange: (v: "" | KbShorthandKind) => void;
  status: "" | KbShorthandStatus;
  onStatusChange: (v: "" | KbShorthandStatus) => void;
  importConflict: KbShorthandImportConflict;
  onImportConflictChange: (v: KbShorthandImportConflict) => void;
  onOpenImport: () => void;
  onMineSynonyms: () => void;
  mineSynonymsPending: boolean;
  onMine: () => void;
  minePending: boolean;
}

export function DictionaryToolbar(props: DictionaryToolbarProps) {
  const {
    query, onQueryChange, kind, onKindChange, status, onStatusChange,
    importConflict, onImportConflictChange, onOpenImport,
    onMineSynonyms, mineSynonymsPending, onMine, minePending,
  } = props;

  return (
    <div className="flex flex-wrap items-end gap-3">
      {/* R-24 — ô tìm theo TỪ hoặc NGHĨA (debounce rồi mới gọi `?q=`). */}
      <div className="flex flex-col gap-1">
        <label htmlFor="kb-sh-search" className="text-xs font-medium text-ink">
          Tìm trong từ điển
        </label>
        <div className="relative">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
            aria-hidden="true"
          />
          <input
            id="kb-sh-search"
            type="search"
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
            placeholder="Gõ từ viết tắt hoặc nghĩa…"
            className="w-64 rounded-xl border border-line bg-card-2 py-2 pl-9 pr-9 text-sm text-ink transition placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          />
          {query && (
            <button
              type="button"
              onClick={() => onQueryChange("")}
              aria-label="Xoá ô tìm"
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted transition hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor="kb-sh-filter-kind" className="text-xs font-medium text-ink">
          Lọc theo loại
        </label>
        <select
          id="kb-sh-filter-kind"
          className={SHORTHAND_SELECT_CLS}
          value={kind}
          onChange={(e) => onKindChange(e.target.value as "" | KbShorthandKind)}
        >
          <option value="">Cả hai loại</option>
          {SHORTHAND_KINDS.map((k) => (
            <option key={k.id} value={k.id}>{k.label}</option>
          ))}
        </select>
      </div>

      <div role="tablist" aria-label="Lọc theo trạng thái" className="flex gap-1">
        {STATUS_FILTERS.map((f) => (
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

      <div className="ml-auto flex flex-wrap items-end gap-2">
        {/* R-24 — chọn POLICY nhập ngay cạnh nút; mô tả đứng kèm vì nó quyết định
            nghĩa đang dùng có bị ghi đè không. Mở hộp xem trước với policy này. */}
        <div className="flex flex-col gap-1">
          <label htmlFor="kb-sh-import-conflict" className="text-xs font-medium text-ink">
            Khi trùng nghĩa đang dùng
          </label>
          <select
            id="kb-sh-import-conflict"
            className={SHORTHAND_SELECT_CLS}
            value={importConflict}
            onChange={(e) => onImportConflictChange(e.target.value as KbShorthandImportConflict)}
            aria-describedby="kb-sh-import-conflict-hint"
          >
            {SHORTHAND_IMPORT_CONFLICTS.map((c) => (
              <option key={c.id} value={c.id}>{c.label}</option>
            ))}
          </select>
        </div>
        <Button
          variant="ghost"
          className="px-3 py-1.5 text-xs"
          onClick={onOpenImport}
        >
          <FileUp className="h-3.5 w-3.5" aria-hidden="true" />
          Nhập hàng loạt từ tệp
        </Button>
        <Button
          variant="ghost"
          className="px-3 py-1.5 text-xs"
          disabled={mineSynonymsPending}
          onClick={onMineSynonyms}
        >
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          {mineSynonymsPending ? "Đang đọc kho văn bản…" : "Gợi ý đồng nghĩa từ kho"}
        </Button>
        <Button
          variant="ghost"
          className="px-3 py-1.5 text-xs"
          disabled={minePending}
          onClick={onMine}
        >
          <Search className="h-3.5 w-3.5" aria-hidden="true" />
          {minePending ? "Đang quét…" : "Tìm từ mới từ câu chưa trả lời được"}
        </Button>
      </div>
    </div>
  );
}
