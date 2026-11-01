/**
 * Danh sách hội thoại của CHÍNH người dùng (R-09 — backend lọc theo chủ sở hữu).
 * Mỗi hội thoại là một URL riêng để refresh/Back-Forward giữ đúng lịch sử.
 *
 * Danh sách PHÂN TRANG theo con trỏ (api-contract §3): cột này chỉ giữ các trang
 * đã tải trong một vùng cuộn có giới hạn chiều cao, còn lại nằm sau nút "Xem
 * thêm hội thoại" — tài khoản dùng lâu có hàng trăm hội thoại, trước đây đổ hết
 * ra một cột dài vô tận. Thành phần này KHÔNG tự gọi API: trang chủ quản
 * `useKbChat` nạp trang kế (`fetchNextPage`) và truyền trạng thái xuống.
 */
import { useEffect, useId, useState } from "react";
import { MessageSquare, Plus, Search } from "lucide-react";
import { cn, fmtDateTime } from "@/lib/format";
import type { KbConversationBrief } from "@/lib/kbTypes";
import { Button, ErrorNote, Spinner, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  aside: { id: "kb.conversation-list.aside", defaultMessage: "Hội thoại của bạn", description: "aria-label danh sách hội thoại" },
  new: { id: "kb.conversation-list.new", defaultMessage: "Câu hỏi mới", description: "Nút tạo hội thoại mới" },
  search: { id: "kb.conversation-list.search", defaultMessage: "Tìm hội thoại", description: "Nhãn ô tìm" },
  searchPh: { id: "kb.conversation-list.search-ph", defaultMessage: "Theo tiêu đề hoặc câu đã hỏi (gõ không dấu cũng được)…", description: "Placeholder" },
  loading: { id: "kb.conversation-list.loading", defaultMessage: "Đang tải hội thoại…", description: "Spinner" },
  noMatch: { id: "kb.conversation-list.no-match", defaultMessage: "Không có hội thoại nào khớp “{q}”.", description: "Không có kết quả" },
  none: { id: "kb.conversation-list.none", defaultMessage: "Chưa có hội thoại nào.", description: "Danh sách rỗng" },
  untitled: { id: "kb.conversation-list.untitled", defaultMessage: "Hội thoại", description: "Tiêu đề mặc định" },
  more: { id: "kb.conversation-list.more", defaultMessage: "Xem thêm hội thoại", description: "Nút xem thêm" },
  loadingMore: { id: "kb.conversation-list.loading-more", defaultMessage: "Đang tải thêm…", description: "Spinner" },
  moreError: { id: "kb.conversation-list.more-error", defaultMessage: "Không tải được thêm hội thoại.", description: "Lỗi" },
  retryAria: { id: "kb.conversation-list.retry-aria", defaultMessage: "Thử tải lại hội thoại", description: "aria-label" },
  retry: { id: "kb.conversation-list.retry", defaultMessage: "Thử lại", description: "Nút" },
  loadError: { id: "kb.conversation-list.load-error", defaultMessage: "Không tải được lịch sử hội thoại.", description: "Lỗi tải trang đầu — khác với danh sách rỗng" },
});

/** Chờ gõ xong mới đổi query (mỗi phím một request là tự DDoS) — như DocumentFilters. */
const DEBOUNCE_MS = 300;

export interface ConversationListProps {
  /** Các trang đã tải, ghép lại theo thứ tự server (updated_at giảm dần). */
  items: KbConversationBrief[];
  activeId: string | undefined;
  /** Đang nạp TRANG ĐẦU (chưa có gì để hiện). */
  loading: boolean;
  /**
   * Tải TRANG ĐẦU lỗi (5xx/mạng) — hiện lỗi + "Thử lại", TUYỆT ĐỐI không nói
   * "Chưa có hội thoại nào" (lỗi ≠ rỗng). Lỗi trang kế dùng `loadMoreError`.
   */
  loadError: boolean;
  /** Còn trang sau (`has_more` của trang cuối đã tải). */
  hasMore: boolean;
  /** Đang nạp trang kế sau khi bấm "Xem thêm". */
  loadingMore: boolean;
  /** Trang kế vừa lỗi — hiện lời nhắc + "Thử lại", không xoá các trang đã có. */
  loadMoreError: boolean;
  /**
   * Từ khoá ĐANG áp (R-28) — đã debounce, do trang giữ. Dùng để nói đúng câu khi
   * không có kết quả: "chưa có hội thoại" và "tìm không ra" là hai chuyện khác.
   */
  query: string;
  onSelect: (id: string) => void;
  onCreate: () => void;
  onLoadMore: () => void;
  /** Nạp lại trang đầu sau khi lỗi. */
  onRetry: () => void;
  /** Người dùng gõ xong (đã debounce + trim). Chuỗi rỗng = bỏ lọc. */
  onSearch: (q: string) => void;
}

export function ConversationList({
  items, activeId, loading, loadError, hasMore, loadingMore, loadMoreError, query,
  onSelect, onCreate, onLoadMore, onRetry, onSearch,
}: ConversationListProps) {
  const ids = useId();
  const [term, setTerm] = useState(query);

  useEffect(() => {
    const t = setTimeout(() => {
      const next = term.trim();
      if (next !== query) onSearch(next);
    }, DEBOUNCE_MS);
    return () => clearTimeout(t);
    // `query`/`onSearch` cố tình không nằm trong deps: effect này chỉ phản ứng
    // với chữ người dùng gõ (cùng khuôn `DocumentFilters`).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [term]);

  return (
    <aside className="flex min-w-0 flex-col gap-3" aria-label={t(MSG.aside)}>
      <Button type="button" variant="ghost" onClick={onCreate} className="w-full justify-start">
        <Plus className="h-4 w-4" aria-hidden="true" />
        {t(MSG.new)}
      </Button>

      {/* R-28: tìm lại hội thoại cũ. Khớp tiêu đề + chữ trong câu hỏi của chính
          mình; việc bỏ dấu do backend làm (`kb_unaccent`), FE KHÔNG tự xử lý
          chuỗi — gõ "cong tac phi" vẫn ra "công tác phí". */}
      <div>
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
            type="search"
            className="w-full pl-9"
            value={term}
            onChange={(e) => setTerm(e.target.value)}
            placeholder={t(MSG.searchPh)}
          />
        </div>
      </div>

      {loading && <Spinner label={t(MSG.loading)} />}
      {!loading && loadError && (
        <div className="flex flex-col gap-2">
          <ErrorNote message={t(MSG.loadError)} />
          <Button
            type="button"
            variant="ghost"
            onClick={onRetry}
            aria-label={t(MSG.retryAria)}
            className="w-full justify-center text-xs"
          >
            {t(MSG.retry)}
          </Button>
        </div>
      )}
      {!loading && !loadError && items.length === 0 && (
        <p className="rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs text-muted">
          {query
            ? t(MSG.noMatch, { q: query })
            : t(MSG.none)}
        </p>
      )}

      {/* Vùng cuộn có giới hạn: cột lịch sử không đẩy dài cả trang nữa. Chiều cao
          neo theo viewport để cột cao bằng khung chat, phần dư thì cuộn trong đây. */}
      <div className="flex max-h-[calc(100vh-22rem)] min-h-0 flex-col gap-1 scrollbar-ui overflow-y-auto pr-0.5">
        <ul className="flex flex-col gap-1">
          {items.map((c) => (
            <li key={c.id} className="min-w-0">
              <button
                type="button"
                onClick={() => onSelect(c.id)}
                aria-current={c.id === activeId ? "true" : undefined}
                className={cn(
                  "w-full rounded-xl px-3 py-2 text-left transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                  c.id === activeId ? "bg-accent/10 text-ink" : "text-muted hover:bg-card-2 hover:text-ink",
                )}
              >
                <span className="flex min-w-0 items-center gap-1.5">
                  <MessageSquare className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="truncate text-sm font-medium" data-i18n="user-content">{c.title || t(MSG.untitled)}</span>
                </span>
                <span className="mt-0.5 block truncate text-xs text-muted">
                  {c.scope_label ? `${c.scope_label} · ` : ""}
                  {fmtDateTime(c.updated_at)}
                </span>
              </button>
            </li>
          ))}
        </ul>

        {hasMore && !loadMoreError && (
          <Button
            type="button"
            variant="ghost"
            onClick={onLoadMore}
            disabled={loadingMore}
            aria-label={t(MSG.more)}
            className="w-full justify-center border-dashed text-xs"
          >
            {loadingMore ? <Spinner label={t(MSG.loadingMore)} /> : t(MSG.more)}
          </Button>
        )}

        {loadMoreError && (
          <div className="flex flex-col gap-2">
            <ErrorNote message={t(MSG.moreError)} />
            <Button
              type="button"
              variant="ghost"
              onClick={onLoadMore}
              disabled={loadingMore}
              aria-label={t(MSG.retryAria)}
              className="w-full justify-center text-xs"
            >
              {loadingMore ? <Spinner label={t(MSG.loadingMore)} /> : t(MSG.retry)}
            </Button>
          </div>
        )}
      </div>
    </aside>
  );
}
