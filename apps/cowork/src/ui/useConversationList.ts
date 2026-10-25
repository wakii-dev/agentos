/**
 * The sidebar's data (spec cowork-chat-sessions R-6): the caller's stored
 * conversations, cursor-paged and searched on the server (`GET
 * /cowork/conversations`, through the one `Transport`), plus rename and hide.
 *
 * Same shape as the portal's KB list (`ConversationList` + `useKbChat`): pages
 * are appended behind "Xem thêm"; a failed next page keeps what is shown.
 * `refreshKey` changing (a chat turn finished) re-reads the FIRST page only and
 * puts it on top, so the conversation just used moves up without reloading the
 * whole list.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import type { Transport } from "../api";
import type { CoworkConversationBrief, CoworkConversationPage } from "../conversationsTransport";

export const CONVERSATION_PAGE = 30;
/** The server's `?q=` bound (`MAX_QUERY_CHARS`; the host refuses a longer one). */
export const SEARCH_MAX = 100;

export interface ConversationList {
  readonly items: readonly CoworkConversationBrief[];
  readonly loading: boolean;
  readonly loadingMore: boolean;
  readonly hasMore: boolean;
  readonly error: string;
  /** The search applied (trimmed); "" = no filter. */
  readonly query: string;
  search(q: string): void;
  loadMore(): void;
  rename(id: string, title: string): Promise<void>;
  hide(id: string): Promise<void>;
}

/** The page's rows, tolerating a body without the list (an old/fake core). */
function rowsOf(page: CoworkConversationPage): CoworkConversationBrief[] {
  return Array.isArray(page.conversations) ? page.conversations : [];
}

export function useConversationList(transport: Transport, enabled: boolean, refreshKey: number): ConversationList {
  const [items, setItems] = useState<CoworkConversationBrief[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  /** Drops answers to a request a newer one replaced (fast typing, quick turns). */
  const ticket = useRef(0);

  useEffect(() => {
    if (!enabled) return;
    const mine = ++ticket.current;
    setLoading(true);
    void transport
      .conversations({ limit: CONVERSATION_PAGE, ...(query ? { q: query } : {}) })
      .then((page) => {
        if (mine !== ticket.current) return;
        setItems(rowsOf(page));
        setCursor(page.next_cursor ?? null);
        setHasMore(Boolean(page.has_more));
        setError("");
      })
      .catch((e: unknown) => mine === ticket.current && setError(`Không tải được danh sách hội thoại (${String(e)}).`))
      .finally(() => mine === ticket.current && setLoading(false));
  }, [enabled, query, transport]);

  // After a turn: the first page again, merged on top of what is loaded.
  const firstRefresh = useRef(true);
  useEffect(() => {
    if (firstRefresh.current) {
      firstRefresh.current = false;
      return;
    }
    if (!enabled) return;
    const mine = ++ticket.current;
    void transport
      .conversations({ limit: CONVERSATION_PAGE, ...(query ? { q: query } : {}) })
      .then((page) => {
        if (mine !== ticket.current) return;
        const top = rowsOf(page);
        const seen = new Set(top.map((c) => c.conversation_id));
        setItems((all) => [...top, ...all.filter((c) => !seen.has(c.conversation_id))]);
      })
      .catch(() => {
        /* a missed refresh is harmless: the next turn or a search re-reads the list */
      });
    // Only a finished turn triggers this; `query`/`enabled` changes run the effect above.
  }, [refreshKey]);

  const loadMore = useCallback(() => {
    if (!cursor || loadingMore) return;
    const mine = ticket.current;
    setLoadingMore(true);
    void transport
      .conversations({ limit: CONVERSATION_PAGE, cursor, ...(query ? { q: query } : {}) })
      .then((page) => {
        if (mine !== ticket.current) return;
        const seen = new Set(items.map((c) => c.conversation_id));
        setItems((all) => [...all, ...rowsOf(page).filter((c) => !seen.has(c.conversation_id))]);
        setCursor(page.next_cursor ?? null);
        setHasMore(Boolean(page.has_more));
      })
      .catch((e: unknown) => setError(`Không tải được thêm hội thoại (${String(e)}).`))
      .finally(() => setLoadingMore(false));
  }, [cursor, items, loadingMore, query, transport]);

  const rename = useCallback(async (id: string, title: string) => {
    const done = await transport.renameConversation(id, title);
    setItems((all) => all.map((c) => (c.conversation_id === id ? { ...c, title: done.conversation.title } : c)));
  }, [transport]);

  const hide = useCallback(async (id: string) => {
    await transport.hideConversation(id);
    setItems((all) => all.filter((c) => c.conversation_id !== id));
  }, [transport]);

  const search = useCallback((q: string) => setQuery(q.trim().slice(0, SEARCH_MAX)), []);

  return { items, loading, loadingMore, hasMore, error, query, search, loadMore, rename, hide };
}
