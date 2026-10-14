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
  ACTION_LABELS, CATEGORY_LABELS, DIRECTION_LABELS, categoryLabel, guardApi,
} from "@/lib/guardApi";
import type { GuardAction, GuardDirection } from "@/lib/guardTypes";
import { fmtDateTime } from "@/lib/format";
import { Badge, EmptyState, ErrorNote, Spinner } from "@/components/ui";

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
      <h2 id="guard-events-heading" className="text-base font-semibold text-ink">Nhật ký quyết định</h2>

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-sm text-muted">
          Hướng
          <select
            aria-label="Lọc theo hướng"
            value={filters.direction}
            onChange={(e) => patchFilter({ direction: e.target.value })}
            className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <option value="">Tất cả</option>
            {DIRECTION_OPTIONS.map((d) => <option key={d} value={d}>{DIRECTION_LABELS[d]}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted">
          Nhóm
          <select
            aria-label="Lọc theo nhóm"
            value={filters.category}
            onChange={(e) => patchFilter({ category: e.target.value })}
            className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <option value="">Tất cả</option>
            {CATEGORY_OPTIONS.map((c) => <option key={c} value={c}>{categoryLabel(c)}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted">
          Hành động
          <select
            aria-label="Lọc theo hành động"
            value={filters.action}
            onChange={(e) => patchFilter({ action: e.target.value })}
            className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <option value="">Tất cả</option>
            {ACTION_OPTIONS.map((a) => <option key={a} value={a}>{ACTION_LABELS[a]}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted">
          Khoảng
          <select
            aria-label="Khoảng thời gian"
            value={filters.days}
            onChange={(e) => patchFilter({ days: Number(e.target.value) })}
            className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {DAY_OPTIONS.map((d) => <option key={d} value={d}>{d} ngày</option>)}
          </select>
        </label>
      </div>

      {query.isLoading && <Spinner label="Đang tải nhật ký…" />}
      {query.isError && (
        <ErrorNote message="Không tải được nhật ký — có thể bạn thiếu quyền guard.admin." />
      )}
      {!query.isLoading && !query.isError && events.length === 0 && (
        <EmptyState
          title="Không có sự kiện nào khớp bộ lọc"
          hint="Guard chỉ ghi khi một câu bị chặn hoặc chuyển hỗ trợ. Thử nới bộ lọc hoặc khoảng thời gian."
        />
      )}

      {events.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[52rem] text-left text-sm">
            <caption className="sr-only">Nhật ký quyết định guard (chữ đã che danh tính)</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">Thời điểm</th>
                <th scope="col" className="px-4 py-3">Hướng</th>
                <th scope="col" className="px-4 py-3">Nhóm</th>
                <th scope="col" className="px-4 py-3">Hành động</th>
                <th scope="col" className="px-4 py-3">Câu (đã che)</th>
              </tr>
            </thead>
            <tbody>
              {events.map((ev) => (
                <tr key={ev.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-2.5 text-xs text-muted">{fmtDateTime(ev.created_at)}</td>
                  <td className="px-4 py-2.5 text-muted">{DIRECTION_LABELS[ev.direction] ?? ev.direction}</td>
                  <td className="px-4 py-2.5 text-ink">{categoryLabel(ev.category)}</td>
                  <td className="px-4 py-2.5">
                    <Badge className={ev.action === "block" ? "bg-status-err-bg text-status-err" : ev.action === "escalate" ? "bg-status-warn-bg text-status-warn" : "bg-status-ok-bg text-status-ok"}>
                      {ACTION_LABELS[ev.action] ?? ev.action}
                    </Badge>
                  </td>
                  <td className="px-4 py-2.5 text-xs text-muted">{ev.text_redacted || "—"}</td>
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
          ← Trang trước
        </button>
        <button
          type="button"
          onClick={nextPage}
          disabled={!query.data?.next_cursor || query.isFetching}
          className="rounded-lg px-3 py-1.5 text-sm font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-40"
        >
          Trang sau →
        </button>
      </div>
    </section>
  );
}
