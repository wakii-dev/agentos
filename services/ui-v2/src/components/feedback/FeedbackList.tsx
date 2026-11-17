/**
 * Danh sách báo cáo có phân trang cursor ("Xem thêm") — MỘT bảng cho cả tab "Của tôi" (`/feedback/mine`)
 * và "Của mảng" (`/feedback/domain`, spec platform-feedback R-21, AD-37). Tách khỏi `pages/MyFeedback.tsx`
 * (budget 300 LOC). Mã báo cáo là link tới `/feedback/:feedbackId` (+ `linkSearch` để giữ tab khi đóng Modal).
 */
import { useInfiniteQuery, type QueryKey } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { enumLabel } from "@/lib/enumLabel";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import type { FeedbackPage } from "@/lib/feedbackTypes";
import { CATEGORY_LABELS } from "@/components/feedback/feedbackMessages";
import { FeedbackStatusBadge } from "@/components/feedback/FeedbackStatusBadge";

const MSG = defineMessages({
  loading: { id: "feedback.page.loading", defaultMessage: "Đang tải báo cáo…", description: "Spinner tải danh sách" },
  loadError: { id: "feedback.page.load-error", defaultMessage: "Không tải được danh sách báo cáo.", description: "Lỗi tải danh sách" },
  colCode: { id: "feedback.page.col-code", defaultMessage: "Mã", description: "Cột mã báo cáo" },
  colCategory: { id: "feedback.page.col-category", defaultMessage: "Loại", description: "Cột loại" },
  colReporter: { id: "feedback.page.col-reporter", defaultMessage: "Người báo", description: "Cột người gửi báo cáo (tab Của mảng)" },
  colStatus: { id: "feedback.page.col-status", defaultMessage: "Trạng thái", description: "Cột trạng thái" },
  colUpdated: { id: "feedback.page.col-updated", defaultMessage: "Cập nhật", description: "Cột thời điểm cập nhật gần nhất" },
  more: { id: "feedback.page.more", defaultMessage: "Xem thêm", description: "Nút tải trang kế (cursor)" },
  moreLoading: { id: "feedback.page.more-loading", defaultMessage: "Đang tải thêm…", description: "Nút Xem thêm khi đang tải" },
  moreError: { id: "feedback.page.more-error", defaultMessage: "Không tải thêm được — thử lại.", description: "Lỗi tải trang kế" },
});

export interface FeedbackListProps {
  queryKey: QueryKey;
  fetchPage: (cursor: string | null) => Promise<FeedbackPage>;
  tableLabel: string;
  emptyTitle: string;
  emptyHint?: string;
  /** Hiện cột "Người báo" (tab Của mảng — báo cáo của người khác). */
  showReporter?: boolean;
  /** Query string gắn vào link chi tiết (vd `?tab=domain`). */
  linkSearch?: string;
}

const TH = "px-4 py-2.5 font-medium";
const TD = "px-4 py-2.5";

export function FeedbackList({
  queryKey, fetchPage, tableLabel, emptyTitle, emptyHint, showReporter = false, linkSearch = "",
}: FeedbackListProps) {
  const list = useInfiniteQuery({
    queryKey,
    queryFn: ({ pageParam }) => fetchPage(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor ?? undefined : undefined),
  });
  const items = (list.data?.pages ?? []).flatMap((page) => page.items);

  return (
    <>
      {list.isLoading && <Spinner label={t(MSG.loading)} />}
      {list.isError && !list.isFetchNextPageError && (
        <ErrorNote message={formatApiError(list.error, t(MSG.loadError))} />
      )}
      {list.isSuccess && items.length === 0 && <EmptyState title={emptyTitle} hint={emptyHint} />}
      {items.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line bg-card">
          <table className="w-full text-left text-sm" aria-label={tableLabel}>
            <thead className="border-b border-line text-xs text-muted">
              <tr>
                <th scope="col" className={TH}>{t(MSG.colCode)}</th>
                <th scope="col" className={TH}>{t(MSG.colCategory)}</th>
                {showReporter && <th scope="col" className={TH}>{t(MSG.colReporter)}</th>}
                <th scope="col" className={TH}>{t(MSG.colStatus)}</th>
                <th scope="col" className={TH}>{t(MSG.colUpdated)}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((fb) => (
                <tr key={fb.feedback_id} className="border-b border-line last:border-b-0">
                  <td className={TD}>
                    <Link
                      to={`/feedback/${encodeURIComponent(fb.feedback_id)}${linkSearch}`}
                      className="font-semibold text-accent hover:underline"
                    >
                      {fb.code}
                    </Link>
                  </td>
                  <td className={`${TD} text-ink`}>{enumLabel(CATEGORY_LABELS, fb.category, "feedback.category")}</td>
                  {showReporter && <td className={`${TD} text-ink`} data-i18n="user-content">{fb.reporter_sub}</td>}
                  <td className={TD}><FeedbackStatusBadge status={fb.status} /></td>
                  <td className={`${TD} text-muted`}>{fmtDateTime(fb.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {list.isFetchNextPageError && <div className="mt-3"><ErrorNote message={formatApiError(list.error, t(MSG.moreError))} /></div>}
      {list.hasNextPage && (
        <div className="mt-4 flex justify-center">
          <Button variant="ghost" onClick={() => void list.fetchNextPage()} disabled={list.isFetchingNextPage}>
            {list.isFetchingNextPage ? t(MSG.moreLoading) : t(MSG.more)}
          </Button>
        </div>
      )}
    </>
  );
}
