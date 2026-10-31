import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { navLabel, TEACH_PATH } from "@/lib/nav";
import { Button, Card, PageHeader, Spinner, EmptyState, ErrorNote, Badge } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { runStatusLabel, workflowStatusLabel } from "@/lib/labels";
import { ArrowRight, CalendarClock, Layers3 } from "lucide-react";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "work.workflows.list.title", defaultMessage: "Chạy quy trình", description: "Tiêu đề trang danh sách quy trình để chạy" },
  desc: { id: "work.workflows.list.desc", defaultMessage: "Các quy trình của bạn. Mở một quy trình để xem cách hoạt động và chạy.", description: "Mô tả trang danh sách quy trình" },
  loadError: { id: "work.workflows.list.load-error", defaultMessage: "Không tải được danh sách quy trình.", description: "Lỗi tải danh sách quy trình" },
  emptyTitle: { id: "work.workflows.list.empty-title", defaultMessage: "Chưa có quy trình nào", description: "Tiêu đề khi chưa có quy trình" },
  emptyHint: { id: "work.workflows.list.empty-hint", defaultMessage: "Sang tab “{tab}” để dựng cái đầu tiên.", description: "Gợi ý khi chưa có quy trình; {tab} = tên tab Dạy việc" },
  auto: { id: "work.workflows.list.auto", defaultMessage: "Tự động", description: "Huy hiệu quy trình chạy theo lịch tự động" },
  lastRun: { id: "work.workflows.list.last-run", defaultMessage: "Chạy gần nhất: {at}", description: "Thời điểm ca làm gần nhất kết thúc; {at} = ngày giờ đã định dạng" },
  steps: { id: "work.workflows.list.steps", defaultMessage: "{n, plural, other {# bước xử lý}}", description: "Số bước xử lý của quy trình; {n} = số bước (plural)" },
  loadMore: { id: "work.workflows.list.load-more", defaultMessage: "Xem thêm", description: "Nút tải trang quy trình kế tiếp" },
  loadingMore: { id: "work.workflows.list.loading-more", defaultMessage: "Đang tải…", description: "Nút xem thêm khi đang tải" },
  loadMoreError: { id: "work.workflows.list.load-more-error", defaultMessage: "Không tải thêm được quy trình. Thử lại.", description: "Lỗi khi tải trang kế tiếp; các quy trình đã tải vẫn giữ nguyên" },
  showing: { id: "work.workflows.list.showing", defaultMessage: "Đang hiện {n} / {total} quy trình", description: "Số quy trình đang hiện trên tổng số; {n} = đã tải, {total} = tổng theo máy chủ" },
  details: { id: "work.workflows.list.details", defaultMessage: "Xem chi tiết", description: "Liên kết mở chi tiết quy trình" },
});

const PAGE_SIZE = 100;

export function WorkflowsPage() {
  // API phân trang theo số trang: {items, page, page_size, total}. Còn tải tiếp khi
  // số mục đã nạp < total của trang cuối; trang rỗng chặn vòng lặp nếu total lệch.
  const list = useInfiniteQuery({
    queryKey: ["workflows"],
    queryFn: ({ pageParam }) => api.listWorkflows({ page: pageParam, page_size: PAGE_SIZE }),
    initialPageParam: 1,
    getNextPageParam: (last, all) => {
      const loaded = all.reduce((n, p) => n + p.items.length, 0);
      return last.items.length > 0 && loaded < last.total ? all.length + 1 : undefined;
    },
  });
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const total = list.data?.pages.at(-1)?.total ?? items.length;

  return (
    <div className="ao-rise">
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
      />
      {list.isLoading && <Spinner />}
      {list.isError && !list.data && <ErrorNote message={t(MSG.loadError)} />}
      {list.data && items.length === 0 && (
        <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint, { tab: navLabel(TEACH_PATH) })} />
      )}
      <div className="grid gap-4 md:grid-cols-2">
        {items.map((w) => {
          const last = w.last_run ? runStatusLabel(w.last_run.status) : null;
          return (
            <Link key={w.id} to={`/workflows/${w.id}`} className="block">
              <Card className="neon-hover group h-full p-6 hover:-translate-y-1 hover:border-accent/45 hover:shadow-[var(--shadow-card-hover)]">
                <div className="flex h-full flex-col">
                  <div className="flex items-start justify-between gap-4">
                    <div className="grid h-11 w-11 place-items-center rounded-xl bg-tab-workflows-bg text-tab-workflows"><Layers3 className="h-5 w-5" aria-hidden="true" /></div>
                    {last && <Badge className={last.cls}>{last.text}</Badge>}
                  </div>
                  <div className="mt-5">
                    <div className="flex items-center gap-2">
                      <h2 className="text-lg font-semibold tracking-tight text-ink" data-i18n="user-content">{w.name}</h2>
                      <Badge className="bg-line-soft text-muted">{workflowStatusLabel(w.status)}</Badge>
                      {w.scheduled && (
                        <Badge className="bg-status-info-bg text-status-info">{t(MSG.auto)}</Badge>
                      )}
                    </div>
                    {w.description && <p className="mt-2 line-clamp-2 text-sm leading-6 text-muted" data-i18n="user-content">{w.description}</p>}
                  </div>
                <div className="mt-auto flex items-end justify-between gap-4 border-t border-line-soft pt-4 text-xs text-muted">
                  <div className="space-y-1.5">
                    {w.last_run?.finished_at && <span className="flex items-center gap-1.5"><CalendarClock className="h-3.5 w-3.5"/>{t(MSG.lastRun, { at: fmtDateTime(w.last_run.finished_at) })}</span>}
                    {w.step_count != null && <span className="block">{t(MSG.steps, { n: w.step_count })}</span>}
                  </div>
                  <span className="inline-flex items-center gap-1 font-semibold text-accent">{t(MSG.details)} <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5"/></span>
                </div>
                </div>
              </Card>
            </Link>
          );
        })}
      </div>
      {items.length > 0 && (
        <div className="mt-6 flex flex-col items-center gap-3">
          {list.isFetchNextPageError && <ErrorNote message={t(MSG.loadMoreError)} />}
          <div className="flex items-center justify-center gap-3">
            {list.hasNextPage && (
              <Button variant="ghost" disabled={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>
                {list.isFetchingNextPage ? t(MSG.loadingMore) : t(MSG.loadMore)}
              </Button>
            )}
            <span className="text-xs text-muted" role="status">{t(MSG.showing, { n: items.length, total: Math.max(total, items.length) })}</span>
          </div>
        </div>
      )}
    </div>
  );
}
