/**
 * Dòng thời gian nhật ký — dùng ở HAI chỗ (parity v2 `pages-next/AuditTimeline.tsx`,
 * v2 mount cùng component cho `/audit` và `/runs/:id/audit`):
 *   • trang "Nhật ký" (`pages/Audit.tsx`) — toàn hệ thống, hoặc lọc theo `?run_id=`
 *   • tab "Nhật ký" trong chi tiết ca làm — truyền prop `runId` (xem INTEGRATION
 *     REQUEST trong handoff; trang chi tiết ca làm ngoài lát việc này)
 *
 * `runId` là bộ lọc **server-side** (`GET /audit?run_id=`) nên nó scope cả `total`
 * của phân trang. Các bộ lọc còn lại (loại sự kiện / người làm / tìm chữ / khoảng
 * ngày) chạy **trên trang hiện tại** — vì vậy khi có bộ lọc đang bật thì pager bị
 * ẩn và hiện lời nhắc, nếu không người dùng sẽ tưởng kết quả ở trang khác bị "mất".
 */
import { useMemo, useState } from "react";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { Download } from "lucide-react";
import {
  KNOWN_EVENT_TYPES,
  SEVERITY_DOT,
  auditApi,
  auditErrorMessage,
  auditEventLabel,
  auditEventSeverity,
  payloadSentence,
  summarizePayload,
  type AuditEvent,
} from "@/lib/auditApi";
import { EmptyState, ErrorNote, Spinner, TextInput } from "@/components/ui";
import { cn, csvCell, fmtDateTime } from "@/lib/format";

const PAGE_SIZE = 50;
const SELECT_CLS =
  "rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

interface Filters {
  eventType: string;
  actor: string;
  search: string;
  from: string;
  to: string;
}

const EMPTY_FILTERS: Filters = { eventType: "", actor: "", search: "", from: "", to: "" };

/** Lọc trên trang hiện tại (xem ghi chú đầu file về phạm vi). */
function applyFilters(events: AuditEvent[], f: Filters): AuditEvent[] {
  const fromMs = f.from ? new Date(`${f.from}T00:00:00`).getTime() : null;
  const toMs = f.to ? new Date(`${f.to}T23:59:59`).getTime() : null;
  const needle = f.search.trim().toLowerCase();
  return events.filter((e) => {
    if (f.eventType && e.event_type !== f.eventType) return false;
    if (f.actor && (e.actor ?? "") !== f.actor) return false;
    if (fromMs !== null || toMs !== null) {
      const ts = new Date(e.created_at).getTime();
      if (!Number.isNaN(ts)) {
        if (fromMs !== null && ts < fromMs) return false;
        if (toMs !== null && ts > toMs) return false;
      }
    }
    if (needle) {
      const hay = [e.event_type, e.actor ?? "", e.run_id ?? "", JSON.stringify(e.payload ?? {})]
        .join(" ")
        .toLowerCase();
      if (!hay.includes(needle)) return false;
    }
    return true;
  });
}

/** Xuất CSV đúng những dòng đang hiện. `csvCell` (lib/format) đã chặn formula injection. */
function exportCsv(rows: AuditEvent[], runId?: string): void {
  const header = ["id", "created_at", "event_type", "actor", "run_id"];
  const body = rows.map((e) =>
    [
      csvCell(String(e.id)),
      csvCell(e.created_at ?? ""),
      csvCell(e.event_type ?? ""),
      csvCell(e.actor ?? ""),
      csvCell(e.run_id ?? ""),
    ].join(","),
  );
  // BOM để Excel đọc đúng tiếng Việt.
  const csv = `\uFEFF${[header.join(","), ...body].join("\n")}`;
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `nhat-ky-${runId ?? "tat-ca"}-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

function TimelineItem({ event }: { event: AuditEvent }) {
  const severity = auditEventSeverity(event.event_type);
  const label = auditEventLabel(event.event_type);
  const who = event.actor || "Hệ thống";
  const sentence = payloadSentence(event.payload);
  const payloadLine = sentence ? "" : summarizePayload(event.payload);

  return (
    <li className="relative">
      <span
        aria-hidden="true"
        className={cn(
          "absolute top-1.5 -left-[25px] h-3 w-3 rounded-full border-2 border-card",
          SEVERITY_DOT[severity],
        )}
      />
      <p className="text-xs text-muted">{fmtDateTime(event.created_at)}</p>
      <p className="text-sm font-semibold text-ink">{label}</p>
      <p className="text-xs text-muted">
        {who}
        {event.run_id ? ` · Ca làm ${event.run_id}` : ""}
      </p>
      {sentence && <p className="mt-0.5 text-xs leading-5 text-ink">{sentence}</p>}
      {payloadLine && <p className="mt-0.5 truncate font-mono text-xs text-muted">{payloadLine}</p>}
    </li>
  );
}

export function AuditTimeline({ runId }: { runId?: string }) {
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);

  const query = useQuery({
    queryKey: ["audit", { runId, page, page_size: PAGE_SIZE }],
    queryFn: () => auditApi.list({ run_id: runId, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });

  // `?? []` tạo mảng MỚI mỗi render ⇒ hai useMemo dưới sẽ tính lại liên tục.
  // Gói lại theo chính `query.data` (v2 cũng làm vậy).
  const events = useMemo(() => query.data?.items ?? [], [query.data]);
  const total = query.data?.total ?? 0;
  const actors = useMemo(
    () => Array.from(new Set(events.map((e) => e.actor).filter((a): a is string => !!a))).sort(),
    [events],
  );
  const filtered = useMemo(() => applyFilters(events, filters), [events, filters]);
  const filterActive = Object.values(filters).some((v) => String(v).trim() !== "");
  const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const patch = (p: Partial<Filters>) => {
    setFilters((f) => ({ ...f, ...p }));
    setPage(1);
  };

  return (
    <section className="flex flex-col gap-4" aria-labelledby="audit-timeline-heading">
      <h2 id="audit-timeline-heading" className="sr-only">
        Dòng thời gian nhật ký
      </h2>

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-sm text-muted" htmlFor="audit-from">
          Từ ngày
          <TextInput
            id="audit-from"
            type="date"
            value={filters.from}
            onChange={(e) => patch({ from: e.target.value })}
            className="py-1"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted" htmlFor="audit-to">
          Đến ngày
          <TextInput
            id="audit-to"
            type="date"
            value={filters.to}
            onChange={(e) => patch({ to: e.target.value })}
            className="py-1"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted" htmlFor="audit-search">
          Tìm trong trang
          <TextInput
            id="audit-search"
            type="search"
            value={filters.search}
            onChange={(e) => patch({ search: e.target.value })}
            placeholder="người làm, mã ca làm, nội dung…"
            className="py-1"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted" htmlFor="audit-event-type">
          Loại sự kiện
          <select
            id="audit-event-type"
            value={filters.eventType}
            onChange={(e) => patch({ eventType: e.target.value })}
            className={SELECT_CLS}
          >
            <option value="">Tất cả</option>
            {KNOWN_EVENT_TYPES.map((t) => (
              <option key={t} value={t}>
                {auditEventLabel(t)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted" htmlFor="audit-actor">
          Người làm
          <select
            id="audit-actor"
            value={filters.actor}
            onChange={(e) => patch({ actor: e.target.value })}
            className={SELECT_CLS}
          >
            <option value="">Tất cả</option>
            {actors.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={() => exportCsv(filtered, runId)}
          disabled={filtered.length === 0}
          className="ml-auto inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-40"
        >
          <Download className="h-4 w-4" aria-hidden="true" />
          Xuất CSV
        </button>
      </div>

      {query.isLoading && <Spinner label="Đang tải nhật ký…" />}
      {query.isError && <ErrorNote message={auditErrorMessage(query.error)} />}
      {!query.isLoading && !query.isError && filtered.length === 0 && (
        <EmptyState
          title="Không có sự kiện nào khớp"
          hint={
            filterActive
              ? "Bộ lọc chỉ áp cho trang đang xem. Thử nới bộ lọc hoặc sang trang khác."
              : "Nhật ký ghi lại mọi thao tác quan trọng: đăng nhập, chạy quy trình, duyệt phiếu, tải dữ liệu."
          }
        />
      )}

      {filtered.length > 0 && (
        <ol className="ml-3 flex flex-col gap-5 border-l-2 border-line-soft pl-6">
          {filtered.map((e) => (
            <TimelineItem key={e.id} event={e} />
          ))}
        </ol>
      )}

      {!query.isError && total > PAGE_SIZE && (
        <div className="flex items-center justify-between gap-3 border-t border-line pt-3">
          <button
            type="button"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page <= 1 || query.isFetching}
            className="rounded-lg px-3 py-1.5 text-sm font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-40"
          >
            ← Trang trước
          </button>
          <p className="text-xs text-muted">
            Trang {page}/{lastPage} · {total} sự kiện
            {filterActive && " · bộ lọc chỉ áp cho trang đang xem"}
          </p>
          <button
            type="button"
            onClick={() => setPage((p) => Math.min(lastPage, p + 1))}
            disabled={page >= lastPage || query.isFetching}
            className="rounded-lg px-3 py-1.5 text-sm font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-40"
          >
            Trang sau →
          </button>
        </div>
      )}
    </section>
  );
}
