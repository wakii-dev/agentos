/**
 * Ngăn nguồn dữ liệu bên phải (spec insights-ticket-dashboard R-4, R-5, R-6, R-8): tên số, cách tính, kỳ, tổng số
 * dòng và bảng dòng gốc, tải thêm theo cursor, "Xuất Excel" cho đúng danh sách này. Số trên ô và `total` ra từ cùng
 * một hàm backend; nếu dữ liệu đổi giữa hai lần gọi thì ngăn hiện số mới kèm "Số vừa thay đổi từ X thành Y".
 *
 * Hành vi overlay theo `sessions/Modal.tsx` (rules P4): focus trap Tab/Shift+Tab, Esc đóng, focus trả về nút đã mở,
 * portal ra `document.body`. Ngăn mở/đóng qua URL (`overviewUrl.ts`) nên F5/Back giữ đúng danh sách.
 */
import { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { useInfiniteQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { cn, fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { ExportButton } from "@/components/insights/ExportButton";
import { EmptyLine } from "@/components/insights/OverviewCard";
import { SourceRows } from "@/components/insights/SourceRows";
import { describeDrawer } from "@/components/insights/drawerMeta";
import {
  insightsTicketsApi, type TicketListTarget, type TicketScope, type TicketSummary,
} from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  close: { id: "misc.insights.tickets.drawer.close", defaultMessage: "Đóng", description: "aria-label nút đóng ngăn nguồn" },
  how: { id: "misc.insights.tickets.drawer.how", defaultMessage: "Cách tính", description: "Nhãn phần cách tính" },
  period: { id: "misc.insights.tickets.drawer.period", defaultMessage: "Kỳ", description: "Nhãn kỳ của danh sách" },
  total: { id: "misc.insights.tickets.drawer.total", defaultMessage: "{n} dòng", description: "Tổng số dòng của danh sách" },
  changed: { id: "misc.insights.tickets.drawer.changed", defaultMessage: "Số vừa thay đổi từ {from} thành {to}.", description: "Số trên ô khác tổng dòng vì dữ liệu vừa đổi" },
  empty: { id: "misc.insights.tickets.drawer.empty", defaultMessage: "Không có dòng nào trong danh sách này.", description: "Ngăn nguồn trống" },
  more: { id: "misc.insights.tickets.drawer.more", defaultMessage: "Tải thêm", description: "Nút tải trang tiếp theo" },
  loading: { id: "misc.insights.tickets.drawer.loading", defaultMessage: "Đang tải danh sách…", description: "Spinner khi tải dòng nguồn" },
  error: { id: "misc.insights.tickets.drawer.error", defaultMessage: "Không tải được danh sách — vui lòng thử lại.", description: "Lỗi tải dòng nguồn" },
  choices: { id: "misc.insights.tickets.drawer.choices", defaultMessage: "Chọn danh sách", description: "Nhãn a11y nhóm nút chuyển danh sách trong ngăn" },
});

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Focus trap + Esc + trả focus — cùng hành vi `sessions/Modal.tsx`, cho một ngăn bên phải thay vì hộp giữa màn. */
function useDrawerFocus(onClose: () => void) {
  const panelRef = useRef<HTMLDivElement | null>(null);
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);
  useEffect(() => {
    const panel = panelRef.current;
    const prevActive = document.activeElement as HTMLElement | null;
    const focusables = () => Array.from(panel?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    focusables()[0]?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (e.key !== "Tab") return;
      const items = focusables();
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      prevActive?.focus?.();
    };
  }, []);
  return panelRef;
}

export function SourceDrawer({ target, scope, summary, onClose, onChange }: {
  target: TicketListTarget;
  scope: TicketScope;
  summary: TicketSummary;
  onClose: () => void;
  onChange: (target: TicketListTarget) => void;
}) {
  const panelRef = useDrawerFocus(onClose);
  const titleId = useId();
  const meta = describeDrawer(target, summary);
  const q = useInfiniteQuery({
    queryKey: ["insights", "tickets", "items", scope.department ?? "", scope.window ?? "", scope.from ?? "", scope.to ?? "", target.metric, target.value, target.period],
    queryFn: ({ pageParam }) => insightsTicketsApi.items({ ...scope, ...target, cursor: pageParam || undefined }),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const total = q.data?.pages[0]?.total;
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  const changed = total !== undefined && meta.expected !== null && total !== meta.expected;

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex justify-end bg-ink/40"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        data-testid="source-drawer"
        className="flex h-full w-full max-w-4xl flex-col border-l border-line bg-card shadow-2xl"
      >
        <div className="flex shrink-0 items-start justify-between gap-4 border-b border-line px-5 py-4">
          <div className="min-w-0">
            <h2 id={titleId} className="text-lg font-semibold text-ink break-words [overflow-wrap:anywhere]">{meta.title}</h2>
            <p className="mt-1 text-xs text-muted">{t(MSG.period)}: {meta.period}</p>
          </div>
          <Button variant="ghost" aria-label={t(MSG.close)} onClick={onClose} className="px-2 py-1">
            <X className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>
        <div className="min-h-0 flex-1 scrollbar-ui overflow-auto px-5 py-4">
          <p className="text-sm text-ink"><span className="font-semibold">{t(MSG.how)}:</span> {meta.how}</p>
          {meta.choices.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1" role="group" aria-label={t(MSG.choices)}>
              {meta.choices.map((c) => {
                const on = c.target.metric === target.metric && c.target.value === target.value && c.target.period === target.period;
                return (
                  <button
                    key={`${c.target.metric}-${c.target.value}-${c.target.period}`}
                    type="button"
                    aria-pressed={on}
                    onClick={() => onChange(c.target)}
                    className={cn(
                      "rounded-xl px-3 py-1.5 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                      on ? "bg-accent/10 text-accent" : "bg-card-2 text-muted hover:text-ink",
                    )}
                  >
                    {c.label}
                  </button>
                );
              })}
            </div>
          )}
          <div className="mt-3 flex flex-wrap items-start justify-between gap-3">
            <div>
              {total !== undefined && <p className="text-sm font-semibold text-ink" data-testid="source-total">{t(MSG.total, { n: fmtNumber(total) })}</p>}
              {changed && (
                <p className="mt-1 rounded-lg bg-status-warn-bg px-2 py-1 text-xs text-status-warn" role="status" data-testid="source-changed">
                  {t(MSG.changed, { from: fmtNumber(meta.expected), to: fmtNumber(total) })}
                </p>
              )}
            </div>
            <ExportButton scope={scope} summary={summary} target={target} testId="source-export" />
          </div>
          <div className="mt-3">
            {q.isLoading ? (
              <Spinner label={t(MSG.loading)} />
            ) : q.isError ? (
              <ErrorNote message={formatApiError(q.error, t(MSG.error))} onRetry={() => { void q.refetch(); }} />
            ) : items.length === 0 ? (
              <EmptyLine text={t(MSG.empty)} />
            ) : (
              <SourceRows items={items} metric={target.metric} />
            )}
            {q.hasNextPage && (
              <div className="mt-3 flex justify-center">
                <Button variant="ghost" disabled={q.isFetchingNextPage} onClick={() => { void q.fetchNextPage(); }}>
                  {t(MSG.more)}
                </Button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
