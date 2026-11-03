import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import { navLabel, TEACH_PATH } from "@/lib/nav";
import { Button, Card, PageHeader, Spinner, EmptyState, ErrorNote, Badge } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { runStatusLabel, workflowStatusLabel } from "@/lib/labels";
import { ArrowRight, CalendarClock, Layers3 } from "lucide-react";
import { SearchBox } from "@/components/SearchBox";
import { useDebouncedCommit } from "@/lib/kbDebounce";
import { defineMessages, t } from "@/lib/i18n";
import { enumTitle } from "@/lib/enumLabel";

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
  searchLabel: { id: "work.workflows.list.search-label", defaultMessage: "Tìm quy trình", description: "Nhãn ô tìm quy trình" },
  searchPlaceholder: { id: "work.workflows.list.search-placeholder", defaultMessage: "Tìm theo tên hoặc mô tả quy trình…", description: "Placeholder ô tìm quy trình (máy chủ tìm theo tên và mô tả)" },
  count: { id: "work.workflows.list.count", defaultMessage: "{n, plural, other {# quy trình}}", description: "Số quy trình theo tổng của máy chủ; {n} = tổng" },
  countMatching: { id: "work.workflows.list.count-matching", defaultMessage: "{n, plural, other {# quy trình}} khớp “{q}”", description: "Số quy trình khớp từ khoá tìm; {n} = tổng khớp, {q} = từ khoá" },
  noMatchTitle: { id: "work.workflows.list.no-match-title", defaultMessage: "Không có quy trình nào khớp “{q}”", description: "Tiêu đề khi tìm không ra quy trình; {q} = từ khoá" },
  noMatchHint: { id: "work.workflows.list.no-match-hint", defaultMessage: "Thử từ khoá ngắn hơn, hoặc xoá tìm kiếm để xem tất cả quy trình.", description: "Gợi ý khi tìm không ra quy trình" },
  clearSearch: { id: "work.workflows.list.clear-search", defaultMessage: "Xoá tìm kiếm", description: "Nút xoá từ khoá khi tìm không ra" },
  retry: { id: "work.workflows.list.retry", defaultMessage: "Thử lại", description: "Nút tải lại danh sách quy trình khi lỗi" },
  details: { id: "work.workflows.list.details", defaultMessage: "Xem chi tiết", description: "Liên kết mở chi tiết quy trình" },
});

const PAGE_SIZE = 100;

/** Tham số URL của ô tìm: chia sẻ được, Back/Forward giữ nguyên (#1678). */
const SEARCH_PARAM = "q";

export function WorkflowsPage() {
  const [params, setParams] = useSearchParams();
  const q = (params.get(SEARCH_PARAM) ?? "").trim();
  const [term, setTerm] = useState(q);
  // Giá trị `q` mà CHÍNH trang này vừa ghi lên URL. `q` khác giá trị đó ⇒ URL đổi từ ngoài (sidebar, Back/Forward,
  // link) trong khi trang không remount ⇒ đồng bộ ngược vào ô, kẻo ô ghi từ khoá cũ còn danh sách + đếm đã đổi (#1678).
  const committed = useRef(q);
  useEffect(() => {
    if (q !== committed.current) {
      committed.current = q;
      setTerm(q);
    }
  }, [q]);
  // Gõ xong mới đẩy lên URL (replace: mỗi lần dừng gõ KHÔNG thêm một mục lịch sử); đổi từ khoá ⇒ queryKey đổi ⇒ về trang 1.
  useDebouncedCommit(term.trim(), (next) => {
    if (next === q) return;
    committed.current = next;
    setParams((prev) => {
      const sp = new URLSearchParams(prev);
      if (next) sp.set(SEARCH_PARAM, next); else sp.delete(SEARCH_PARAM);
      return sp;
    }, { replace: true });
  });
  const clearSearch = () => { committed.current = ""; setTerm(""); setParams((prev) => { const sp = new URLSearchParams(prev); sp.delete(SEARCH_PARAM); return sp; }, { replace: true }); };

  // API phân trang theo số trang: {items, page, page_size, total}. Còn tải tiếp khi
  // số mục đã nạp < total của trang cuối; trang rỗng chặn vòng lặp nếu total lệch.
  const list = useInfiniteQuery({
    queryKey: ["workflows", { q }],
    queryFn: ({ pageParam }) => api.listWorkflows({ page: pageParam, page_size: PAGE_SIZE, q: q || undefined }),
    initialPageParam: 1,
    // Đổi từ khoá: giữ danh sách cũ trên màn tới khi kết quả mới về (không nhấp nháy về spinner).
    placeholderData: keepPreviousData,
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
      <SearchBox
        className="mb-4 max-w-xl"
        label={t(MSG.searchLabel)}
        value={term}
        onChange={setTerm}
        placeholder={t(MSG.searchPlaceholder)}
      />
      {list.data && (
        <p className="mb-4 text-sm text-muted" role="status" aria-live="polite">
          {q ? t(MSG.countMatching, { n: total, q }) : t(MSG.count, { n: total })}
        </p>
      )}
      {list.isLoading && <Spinner />}
      {list.isError && !list.data && (
        <div className="flex flex-col items-start gap-3">
          <ErrorNote message={t(MSG.loadError)} />
          <Button variant="ghost" onClick={() => void list.refetch()}>{t(MSG.retry)}</Button>
        </div>
      )}
      {list.data && items.length === 0 && (q ? (
        <div className="flex flex-col items-center gap-4">
          <EmptyState title={t(MSG.noMatchTitle, { q })} hint={t(MSG.noMatchHint)} />
          <Button variant="ghost" onClick={clearSearch}>{t(MSG.clearSearch)}</Button>
        </div>
      ) : (
        <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint, { tab: navLabel(TEACH_PATH) })} />
      ))}
      <div className="grid gap-4 md:grid-cols-2" aria-busy={list.isPlaceholderData}>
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
                      <Badge className="bg-line-soft text-muted" title={enumTitle(w.status)}>{workflowStatusLabel(w.status)}</Badge>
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
            <span className="text-xs text-muted">{t(MSG.showing, { n: items.length, total: Math.max(total, items.length) })}</span>
          </div>
        </div>
      )}
    </div>
  );
}
