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
import { MessageSquare, Plus } from "lucide-react";
import { cn, fmtDateTime } from "@/lib/format";
import type { KbConversationBrief } from "@/lib/kbTypes";
import { Button, ErrorNote, Spinner } from "@/components/ui";

export interface ConversationListProps {
  /** Các trang đã tải, ghép lại theo thứ tự server (updated_at giảm dần). */
  items: KbConversationBrief[];
  activeId: string | undefined;
  /** Đang nạp TRANG ĐẦU (chưa có gì để hiện). */
  loading: boolean;
  /** Còn trang sau (`has_more` của trang cuối đã tải). */
  hasMore: boolean;
  /** Đang nạp trang kế sau khi bấm "Xem thêm". */
  loadingMore: boolean;
  /** Trang kế vừa lỗi — hiện lời nhắc + "Thử lại", không xoá các trang đã có. */
  loadMoreError: boolean;
  onSelect: (id: string) => void;
  onCreate: () => void;
  onLoadMore: () => void;
}

export function ConversationList({
  items, activeId, loading, hasMore, loadingMore, loadMoreError,
  onSelect, onCreate, onLoadMore,
}: ConversationListProps) {
  return (
    <aside className="flex flex-col gap-3" aria-label="Hội thoại của bạn">
      <Button type="button" variant="ghost" onClick={onCreate} className="w-full justify-start">
        <Plus className="h-4 w-4" aria-hidden="true" />
        Câu hỏi mới
      </Button>
      {loading && <Spinner label="Đang tải hội thoại…" />}
      {!loading && items.length === 0 && (
        <p className="rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs text-muted">
          Chưa có hội thoại nào.
        </p>
      )}

      {/* Vùng cuộn có giới hạn: cột lịch sử không đẩy dài cả trang nữa. Chiều cao
          neo theo viewport để cột cao bằng khung chat, phần dư thì cuộn trong đây. */}
      <div className="flex max-h-[calc(100vh-22rem)] min-h-0 flex-col gap-1 overflow-y-auto pr-0.5">
        <ul className="flex flex-col gap-1">
          {items.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                onClick={() => onSelect(c.id)}
                aria-current={c.id === activeId ? "true" : undefined}
                className={cn(
                  "w-full rounded-xl px-3 py-2 text-left transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                  c.id === activeId ? "bg-accent/10 text-ink" : "text-muted hover:bg-card-2 hover:text-ink",
                )}
              >
                <span className="flex items-center gap-1.5">
                  <MessageSquare className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="truncate text-sm font-medium">{c.title || "Hội thoại"}</span>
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
            aria-label="Xem thêm hội thoại"
            className="w-full justify-center border-dashed text-xs"
          >
            {loadingMore ? <Spinner label="Đang tải thêm…" /> : "Xem thêm hội thoại"}
          </Button>
        )}

        {loadMoreError && (
          <div className="flex flex-col gap-2">
            <ErrorNote message="Không tải được thêm hội thoại." />
            <Button
              type="button"
              variant="ghost"
              onClick={onLoadMore}
              disabled={loadingMore}
              aria-label="Thử tải lại hội thoại"
              className="w-full justify-center text-xs"
            >
              {loadingMore ? <Spinner label="Đang tải thêm…" /> : "Thử lại"}
            </Button>
          </div>
        )}
      </div>
    </aside>
  );
}
