/**
 * Thanh hội thoại (spec cowork-chat-sessions R-6, OQ-1): a collapsible LEFT
 * sidebar — "Hội thoại mới", search (debounced, matched on the server), the
 * caller's conversations grouped Hôm nay / 7 ngày qua / Cũ hơn, "Xem thêm"
 * paging, rename and hide per row.
 *
 * Open by default on a window ≥ 1280 px, collapsed below; the person's own
 * toggle is remembered on this device. Port of the portal's KB
 * `ConversationList` patterns (paging + search), not an import of it: that one
 * is bound to the KB types and routes.
 */
import { useEffect, useId, useState } from "react";
import { PanelLeftClose, PanelLeftOpen, Plus, Search } from "lucide-react";

import { Button, ErrorNote, Spinner, TextInput } from "@/components/ui";

import type { Transport } from "../api";
import { SIDEBAR_FITS, groupConversations, readSidebarOpen, writeSidebarOpen } from "./conversationGroups";
import { ConversationSidebarItem } from "./ConversationSidebarItem";
import { SEARCH_MAX, useConversationList } from "./useConversationList";

/** Wait for the typing to stop before asking the server (same as the portal list). */
export const SEARCH_DEBOUNCE_MS = 300;

export function ConversationSidebar({ transport, activeId, refreshKey, onOpen, onNew, onHidden }: {
  transport: Transport;
  /** The conversation shown in the chat (highlighted). */
  activeId: string;
  /** Bumped when a chat turn finishes — the list re-reads its first page. */
  refreshKey: number;
  onOpen: (id: string) => void;
  onNew: () => void;
  /** A conversation was hidden (the chat leaves it if it is the open one). */
  onHidden: (id: string) => void;
}) {
  const ids = useId();
  const [open, setOpen] = useState(() => readSidebarOpen(window.innerWidth));
  const list = useConversationList(transport, open, refreshKey);
  const [term, setTerm] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => {
      if (term.trim() !== list.query) list.search(term);
    }, SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(timer);
    // Reacts to the typing only; `list` changes every render.
  }, [term]);

  // The window got too narrow for the list, or wide enough again: follow it.
  useEffect(() => {
    let fits = window.innerWidth >= SIDEBAR_FITS;
    const onResize = () => {
      const now = window.innerWidth >= SIDEBAR_FITS;
      if (now !== fits) setOpen(readSidebarOpen(window.innerWidth));
      fits = now;
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const toggle = () => {
    setOpen(!open);
    // Opened for a look in a narrow window: not how the person wants it from now on.
    if (window.innerWidth >= SIDEBAR_FITS) writeSidebarOpen(!open);
  };
  const toggleButton = (
    <button type="button" data-testid="sidebar-toggle" aria-expanded={open} aria-controls={open ? `${ids}-panel` : undefined}
      aria-label={open ? "Thu gọn danh sách hội thoại" : "Mở danh sách hội thoại"} onClick={toggle}
      className="rounded-lg p-1.5 text-muted hover:bg-card-2 hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
      {open ? <PanelLeftClose className="h-4 w-4" aria-hidden="true" /> : <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />}
    </button>
  );

  if (!open) {
    return (
      <nav aria-label="Hội thoại" data-testid="conversation-sidebar" data-open="false"
        className="flex shrink-0 flex-col items-center gap-2 pr-3">
        {toggleButton}
        <button type="button" data-testid="conversation-new" aria-label="Hội thoại mới" onClick={onNew}
          className="rounded-lg p-1.5 text-muted hover:bg-card-2 hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          <Plus className="h-4 w-4" aria-hidden="true" />
        </button>
      </nav>
    );
  }

  const groups = groupConversations(list.items);
  return (
    <nav aria-label="Hội thoại" data-testid="conversation-sidebar" data-open="true"
      className="flex min-h-0 w-64 shrink-0 flex-col gap-3 pr-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-ink">Hội thoại</h2>
        {toggleButton}
      </div>
      <div id={`${ids}-panel`} className="flex min-h-0 flex-1 flex-col gap-3">
        <Button type="button" variant="ghost" data-testid="conversation-new" onClick={onNew} className="w-full justify-start">
          <Plus className="h-4 w-4" aria-hidden="true" />Hội thoại mới
        </Button>
        <div>
          <label htmlFor={`${ids}-q`} className="text-xs font-medium text-ink">Tìm hội thoại</label>
          <div className="relative mt-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden="true" />
            <TextInput id={`${ids}-q`} type="search" data-testid="conversation-search" className="w-full pl-9" maxLength={SEARCH_MAX}
              value={term} onChange={(e) => setTerm(e.target.value)} placeholder="Tên hoặc chữ đã nhắn…" />
          </div>
        </div>
        {list.error && <ErrorNote message={list.error} />}
        <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-0.5" data-testid="conversation-list">
          {list.loading && list.items.length === 0 && <Spinner label="Đang tải hội thoại…" />}
          {!list.loading && list.items.length === 0 && !list.error && (
            <p data-testid="conversation-empty" className="rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs text-muted">
              {list.query
                ? `Không có hội thoại nào khớp “${list.query}”.`
                : "Chưa có hội thoại nào. Anh chị nhắn câu đầu tiên, hội thoại sẽ hiện ở đây."}
            </p>
          )}
          {groups.map((group) => (
            <section key={group.key} aria-labelledby={`${ids}-${group.key}`} data-testid={`conversation-group-${group.key}`}>
              <h3 id={`${ids}-${group.key}`} className="px-1 text-xs font-semibold text-muted">{group.label}</h3>
              <ul className="mt-1 flex flex-col gap-0.5">
                {group.items.map((item) => (
                  <ConversationSidebarItem key={item.conversation_id} item={item} active={item.conversation_id === activeId}
                    onOpen={onOpen} onRename={list.rename}
                    onHide={async (id) => { await list.hide(id); onHidden(id); }} />
                ))}
              </ul>
            </section>
          ))}
          {list.hasMore && (
            <Button type="button" variant="ghost" data-testid="conversation-more" onClick={list.loadMore}
              disabled={list.loadingMore} className="w-full justify-center border-dashed text-xs">
              {list.loadingMore ? "Đang tải thêm…" : "Xem thêm hội thoại"}
            </Button>
          )}
        </div>
      </div>
    </nav>
  );
}
