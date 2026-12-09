/**
 * Hai tab "Trò chuyện" / "Bản nháp · n/4" của trang Dạy việc ở màn hẹp (< lg) — spec ui-ux-polish-wave-2 R-A7.
 * Chỉ một cột hiện một lúc; từ `lg` trở lên tablist ẩn (`lg:hidden`) và hai cột đứng cạnh nhau.
 * Tablist theo mẫu `TeachDraftSteps`: role=tablist/tab, aria-selected, aria-controls, ←/→ vòng quanh, roving tabindex.
 * PRESENTATIONAL: tab đang chọn do trang giữ (hai cột không unmount nên không mất state khi đổi tab).
 */
import { useRef, type KeyboardEvent } from "react";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
const MSG = defineMessages({
  tablist: { id: "teach.teach-workflow-page.columns-tablist", defaultMessage: "Chọn phần hiển thị", description: "aria-label thanh hai tab Trò chuyện / Bản nháp ở màn hẹp" },
  chat: { id: "teach.teach-workflow-page.tab-chat", defaultMessage: "Trò chuyện", description: "Tab cột trò chuyện ở màn hẹp" },
  draft: { id: "teach.teach-workflow-page.tab-draft", defaultMessage: "Bản nháp · {step}/{total}", description: "Tab cột bản nháp ở màn hẹp; {step} = số thứ tự bước đang mở, {total} = tổng số bước" },
});
export type TeachColumn = "chat" | "draft";
const COLUMNS: readonly TeachColumn[] = ["chat", "draft"];
export const teachColumnId = (column: TeachColumn) => `teach-column-${column}`;
const tabId = (column: TeachColumn) => `teach-column-tab-${column}`;
export interface TeachColumnTabsProps {
  active: TeachColumn;
  onChange: (column: TeachColumn) => void;
  /** Số thứ tự (1-based) bước đang mở của cột phải và tổng số bước. */
  step: number;
  total: number;
}
export function TeachColumnTabs({ active, onChange, step, total }: TeachColumnTabsProps) {
  const tabs = useRef(new Map<TeachColumn, HTMLButtonElement>());
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const at = COLUMNS.indexOf(active);
    const next = COLUMNS[(at + (event.key === "ArrowRight" ? 1 : COLUMNS.length - 1)) % COLUMNS.length];
    onChange(next);
    tabs.current.get(next)?.focus();
  };
  const labels: Record<TeachColumn, string> = { chat: t(MSG.chat), draft: t(MSG.draft, { step, total }) };
  return (
    <div role="tablist" aria-label={t(MSG.tablist)} onKeyDown={onKeyDown} className="mb-3 flex shrink-0 gap-1 lg:hidden">
      {COLUMNS.map((column) => {
        const selected = column === active;
        return (
          <button
            key={column}
            ref={(node) => { if (node) tabs.current.set(column, node); else tabs.current.delete(column); }}
            type="button"
            role="tab"
            id={tabId(column)}
            aria-selected={selected}
            aria-controls={teachColumnId(column)}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(column)}
            className={cn(
              "flex min-w-0 flex-1 items-center justify-center rounded-xl border px-3 py-2 text-sm transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              selected ? "border-accent/40 bg-gradient-ai-soft font-semibold text-ink shadow-[var(--shadow-card)]" : "border-transparent bg-card/45 text-muted hover:bg-card-2 hover:text-ink",
            )}
          >
            <span className="truncate">{labels[column]}</span>
          </button>
        );
      })}
    </div>
  );
}
