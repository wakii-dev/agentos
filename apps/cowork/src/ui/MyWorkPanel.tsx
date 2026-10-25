/**
 * "Việc của tôi" tab (spec cowork-chat-sessions R-7): the caller's own runs and
 * teach sessions (`GET /cowork/my-work`, merged and scoped by the server like
 * `GET /runs` + `/teach?mine=1`), filtered Đang chạy / Cần tôi / Xong / Lỗi on
 * the server, newest first, "Xem thêm" by cursor.
 *
 * A row says what the work is in plain words (`title` is never an id), its
 * status and time. Opening it reuses what exists: a run → the "Lượt chạy" tab
 * (`onOpenRun`), a teach session → "Dạy việc" by id (as `TeachSessionList`),
 * and "Mở hội thoại" when the work came from a chat. No id on screen.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ListChecks, MessageSquare } from "lucide-react";

import { Badge, Button, Card, ErrorNote, Spinner } from "@/components/ui";

import type { Transport } from "../api";
import type { CoworkMyWorkFilter, CoworkMyWorkItem } from "../conversationsTransport";
import { KIND_LABEL, MY_WORK_FILTERS, MY_WORK_STATUS, myWorkTime } from "./myWorkModel";

export const MY_WORK_PAGE = 30;

export function MyWorkPanel({ transport, onOpenRun, onOpenTeach, onOpenConversation }: {
  transport: Transport;
  /** Desktop only: the "Lượt chạy" tab needs the host. */
  onOpenRun?: (runId: string) => void;
  /** Desktop only: "Dạy việc" needs the host. */
  onOpenTeach?: (sessionId: string) => void;
  onOpenConversation: (conversationId: string) => void;
}) {
  const [filter, setFilter] = useState<CoworkMyWorkFilter | null>(null);
  const [items, setItems] = useState<CoworkMyWorkItem[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const ticket = useRef(0);

  useEffect(() => {
    const mine = ++ticket.current;
    setItems(null);
    setError("");
    void transport
      .myWork({ limit: MY_WORK_PAGE, ...(filter ? { filter } : {}) })
      .then((page) => {
        if (mine !== ticket.current) return;
        setItems(Array.isArray(page.items) ? page.items : []);
        setCursor(page.next_cursor ?? null);
        setHasMore(Boolean(page.has_more));
      })
      .catch((e: unknown) => {
        if (mine !== ticket.current) return;
        setItems([]);
        setError(`Không tải được Việc của tôi (${String(e)}).`);
      });
  }, [filter, transport]);

  const more = useCallback(() => {
    if (!cursor) return;
    const mine = ticket.current;
    setLoadingMore(true);
    void transport
      .myWork({ limit: MY_WORK_PAGE, cursor, ...(filter ? { filter } : {}) })
      .then((page) => {
        if (mine !== ticket.current) return;
        setItems((all) => [...(all ?? []), ...(Array.isArray(page.items) ? page.items : [])]);
        setCursor(page.next_cursor ?? null);
        setHasMore(Boolean(page.has_more));
      })
      .catch((e: unknown) => setError(`Không tải được thêm việc (${String(e)}).`))
      .finally(() => setLoadingMore(false));
  }, [cursor, filter, transport]);

  const openItem = (item: CoworkMyWorkItem) =>
    item.kind === "run" ? onOpenRun?.(item.id) : onOpenTeach?.(item.id);
  const canOpen = (item: CoworkMyWorkItem) => (item.kind === "run" ? onOpenRun : onOpenTeach) !== undefined;

  return (
    <div data-testid="my-work"><Card>
      <div className="flex items-center gap-2">
        <ListChecks className="h-4 w-4 text-accent" aria-hidden="true" />
        <h3 className="text-sm font-semibold text-ink">Việc của tôi</h3>
      </div>
      <div role="group" aria-label="Lọc theo trạng thái" className="mt-3 flex flex-wrap gap-1.5">
        {MY_WORK_FILTERS.map((chip) => (
          <button key={chip.id} type="button" data-testid={`my-work-filter-${chip.id}`} aria-pressed={filter === chip.id}
            onClick={() => setFilter(filter === chip.id ? null : chip.id)}
            className={`rounded-full border px-2.5 py-1 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
              filter === chip.id ? "border-accent bg-accent/10 text-ink" : "border-line text-muted hover:text-ink"}`}>
            {chip.label}
          </button>
        ))}
      </div>
      {error && <div className="mt-2"><ErrorNote message={error} /></div>}
      {items === null && <div className="mt-3"><Spinner label="Đang tải việc…" /></div>}
      {items !== null && items.length === 0 && !error && (
        <p data-testid="my-work-empty" className="mt-3 text-xs text-muted">
          {filter ? "Không có việc nào ở mục này." : "Anh chị chưa có lượt chạy hay phiên dạy việc nào."}
        </p>
      )}
      {items !== null && items.length > 0 && (
        <ul className="mt-3 flex flex-col gap-1.5" data-testid="my-work-list">
          {items.map((item) => {
            const status = MY_WORK_STATUS[item.status];
            return (
              <li key={`${item.kind}:${item.id}`} data-testid="my-work-item" data-kind={item.kind}
                className="flex flex-col gap-1.5 rounded-xl border border-line bg-card-2 px-3 py-2">
                <div className="flex items-start justify-between gap-2">
                  <span className="min-w-0 text-sm font-medium text-ink" data-testid="my-work-title">{item.title}</span>
                  <Badge className={status.cls}><span data-testid="my-work-status">{status.label}</span></Badge>
                </div>
                <p className="text-xs text-muted">{KIND_LABEL[item.kind]} · {myWorkTime(item)}</p>
                <div className="flex flex-wrap justify-end gap-1.5">
                  {item.conversation_id && (
                    <Button variant="ghost" className="px-2.5 py-1 text-xs" data-testid="my-work-conversation"
                      onClick={() => item.conversation_id && onOpenConversation(item.conversation_id)}>
                      <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />Mở hội thoại
                    </Button>
                  )}
                  {canOpen(item) && (
                    <Button variant="ghost" className="px-2.5 py-1 text-xs" data-testid="my-work-open" onClick={() => openItem(item)}>
                      {item.kind === "run" ? "Xem lượt chạy" : "Mở phiên dạy"}
                    </Button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {hasMore && (
        <Button variant="ghost" data-testid="my-work-more" className="mt-2 w-full justify-center text-xs"
          disabled={loadingMore} onClick={more}>
          {loadingMore ? "Đang tải thêm…" : "Xem thêm"}
        </Button>
      )}
    </Card></div>
  );
}
