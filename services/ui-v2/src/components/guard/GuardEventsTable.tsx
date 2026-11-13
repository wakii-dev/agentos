/**
 * "An toàn nội dung" — nhật ký quyết định guard (spec llm-guardrails R-10).
 *
 * Danh sách câu bị chặn/chuyển hỗ trợ trong N ngày (CHỈ chữ đã redact), lọc theo
 * hướng/nhóm/hành động, phân trang keyset (con trỏ tiến/lùi). Tenant-scoped ở
 * backend; FE chỉ hiển thị.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CATEGORY_LABELS, actionLabel, categoryLabel, directionLabel, guardApi,
} from "@/lib/guardApi";
import { defineMessages, t } from "@/lib/i18n";
import type { GuardAction, GuardDirection } from "@/lib/guardTypes";
import { fmtDateTime } from "@/lib/format";
import { Badge, EmptyState, ErrorNote, Spinner } from "@/components/ui";

const MSG = defineMessages({
  heading: { id: "admin.guard.events.heading", defaultMessage: "Nhật ký quyết định", description: "Tiêu đề khối nhật ký guard" },
  direction: { id: "admin.guard.events.direction", defaultMessage: "Hướng", description: "Nhãn bộ lọc / cột hướng kiểm" },
  directionAria: { id: "admin.guard.events.direction-aria", defaultMessage: "Lọc theo hướng", description: "aria-label bộ lọc hướng" },
  all: { id: "admin.guard.events.all", defaultMessage: "Tất cả", description: "Lựa chọn không lọc" },
  category: { id: "admin.guard.events.category", defaultMessage: "Nhóm", description: "Nhãn bộ lọc / cột nhóm nội dung" },
  categoryAria: { id: "admin.guard.events.category-aria", defaultMessage: "Lọc theo nhóm", description: "aria-label bộ lọc nhóm" },
  action: { id: "admin.guard.events.action", defaultMessage: "Hành động", description: "Nhãn bộ lọc / cột hành động" },
  actionAria: { id: "admin.guard.events.action-aria", defaultMessage: "Lọc theo hành động", description: "aria-label bộ lọc hành động" },
  range: { id: "admin.guard.events.range", defaultMessage: "Khoảng", description: "Nhãn bộ lọc khoảng thời gian (ngắn)" },
  rangeAria: { id: "admin.guard.events.range-aria", defaultMessage: "Khoảng thời gian", description: "aria-label bộ lọc khoảng thời gian" },
  days: { id: "admin.guard.events.days-option", defaultMessage: "{days} ngày", description: "Lựa chọn số ngày" },
  loading: { id: "admin.guard.events.loading", defaultMessage: "Đang tải nhật ký…", description: "Spinner tải nhật ký" },
  loadError: { id: "admin.guard.events.load-error", defaultMessage: "Không tải được nhật ký — có thể bạn thiếu quyền guard.admin.", description: "Lỗi tải nhật ký" },
  emptyTitle: { id: "admin.guard.events.empty-title", defaultMessage: "Không có sự kiện nào khớp bộ lọc", description: "Trạng thái trống" },
  emptyHint: { id: "admin.guard.events.empty-hint", defaultMessage: "Guard chỉ ghi khi một câu bị chặn hoặc chuyển hỗ trợ. Thử nới bộ lọc hoặc khoảng thời gian.", description: "Gợi ý trạng thái trống" },
  caption: { id: "admin.guard.events.caption", defaultMessage: "Nhật ký quyết định guard (chữ đã che danh tính)", description: "Caption ẩn của bảng nhật ký" },
  colTime: { id: "admin.guard.events.col-time", defaultMessage: "Thời điểm", description: "Cột thời điểm" },
  colText: { id: "admin.guard.events.col-text", defaultMessage: "Câu (đã che)", description: "Cột câu đã redact" },
  prev: { id: "admin.guard.events.prev", defaultMessage: "← Trang trước", description: "Nút trang trước" },
  next: { id: "admin.guard.events.next", defaultMessage: "Trang sau →", description: "Nút trang sau" },
});

const DAY_OPTIONS = [7, 30, 90] as const;
const ACTION_OPTIONS: GuardAction[] = ["block", "escalate", "allow"];
const DIRECTION_OPTIONS: GuardDirection[] = ["input", "output"];
const CATEGORY_OPTIONS = Object.keys(CATEGORY_LABELS);
const PAGE_SIZE = 20;

interface Filters {
  direction: string;
  category: string;
  action: string;
  days: number;
}

export function GuardEventsTable() {
  const [filters, setFilters] = useState<Filters>({ direction: "", category: "", action: "", days: 7 });
  const [cursor, setCursor] = useState<string | undefined>(undefined);
  const [history, setHistory] = useState<(string | undefined)[]>([]);

  const query = useQuery({
    queryKey: ["guard", "events", filters, cursor],
    queryFn: () => guardApi.listEvents({
      direction: (filters.direction || undefined) as GuardDirection | undefined,
      category: filters.category || undefined,
      action: (filters.action || undefined) as GuardAction | undefined,
      days: filters.days,
      limit: PAGE_SIZE,
      cursor,
    }),
  });

  // Changing a filter resets paging to page 1.
  const patchFilter = (patch: Partial<Filters>) => {
    setFilters((f) => ({ ...f, ...patch }));
    setCursor(undefined);
    setHistory([]);
  };
  const nextPage = () => {
    const next = query.data?.next_cursor;
    if (!next) return;
    setHistory((h) => [...h, cursor]);
    setCursor(next);
  };
  const prevPage = () => {
    setHistory((h) => {
      if (h.length === 0) return h;
      const copy = [...h];
      const prev = copy.pop();
      setCursor(prev);
      return copy;
    });
  };

  const events = query.data?.events ?? [];

  return (
    <section className="flex flex-col gap-4" aria-labelledby="guard-events-heading">
      <h2 id="guard-events-heading" className="text-base font-semibold text-ink">{t(MSG.heading)}</h2>

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-sm text-muted">
          {t(MSG.direction)}
          <select
            aria-label={t(MSG.directionAria)}
            value={filters.direction}
            onChange={(e) => patchFilter({ direction: e.target.value })}
            className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <option value="">{t(MSG.all)}</option>
            {DIRECTION_OPTIONS.map((d) => <option key={d} value={d}>{directionLabel(d)}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted">
          {t(MSG.category)}
          <select
            aria-label={t(MSG.categoryAria)}
            value={filters.category}
            onChange={(e) => patchFilter({ category: e.target.value })}
            className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <option value="">{t(MSG.all)}</option>
            {CATEGORY_OPTIONS.map((c) => <option key={c} value={c}>{categoryLabel(c)}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted">
          {t(MSG.action)}
          <select
            aria-label={t(MSG.actionAria)}
            value={filters.action}
            onChange={(e) => patchFilter({ action: e.target.value })}
            className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <option value="">{t(MSG.all)}</option>
            {ACTION_OPTIONS.map((a) => <option key={a} value={a}>{actionLabel(a)}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted">
          {t(MSG.range)}
          <select
            aria-label={t(MSG.rangeAria)}
            value={filters.days}
            onChange={(e) => patchFilter({ days: Number(e.target.value) })}
            className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {DAY_OPTIONS.map((d) => <option key={d} value={d}>{t(MSG.days, { days: d })}</option>)}
          </select>
        </label>
      </div>

      {query.isLoading && <Spinner label={t(MSG.loading)} />}
      {query.isError && (
        <ErrorNote message={t(MSG.loadError)} />
      )}
      {!query.isLoading && !query.isError && events.length === 0 && (
        <EmptyState
          title={t(MSG.emptyTitle)}
          hint={t(MSG.emptyHint)}
        />
      )}

      {events.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[52rem] text-left text-sm">
            <caption className="sr-only">{t(MSG.caption)}</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">{t(MSG.colTime)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.direction)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.category)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.action)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.colText)}</th>
              </tr>
            </thead>
            <tbody>
              {events.map((ev) => (
                <tr key={ev.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-2.5 text-xs text-muted">{fmtDateTime(ev.created_at)}</td>
                  <td className="px-4 py-2.5 text-muted">{directionLabel(ev.direction)}</td>
                  <td className="px-4 py-2.5 text-ink">{categoryLabel(ev.category)}</td>
                  <td className="px-4 py-2.5">
                    <Badge className={ev.action === "block" ? "bg-status-err-bg text-status-err" : ev.action === "escalate" ? "bg-status-warn-bg text-status-warn" : "bg-status-ok-bg text-status-ok"}>
                      {actionLabel(ev.action)}
                    </Badge>
                  </td>
                  <td className="px-4 py-2.5 text-xs text-muted" data-i18n="user-content">{ev.text_redacted || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="flex items-center justify-between gap-3">
        <button
          type="button"
          onClick={prevPage}
          disabled={history.length === 0 || query.isFetching}
          className="rounded-lg px-3 py-1.5 text-sm font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-40"
        >
          {t(MSG.prev)}
        </button>
        <button
          type="button"
          onClick={nextPage}
          disabled={!query.data?.next_cursor || query.isFetching}
          className="rounded-lg px-3 py-1.5 text-sm font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-40"
        >
          {t(MSG.next)}
        </button>
      </div>
    </section>
  );
}
