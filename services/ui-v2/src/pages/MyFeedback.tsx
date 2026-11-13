/**
 * "Báo cáo của tôi" (`/feedback`, `/feedback/:feedbackId`) — spec platform-feedback R-9…R-11, AD-11.
 * Danh sách báo cáo của chính người dùng (mã, loại, trạng thái, cập nhật), mới nhất trước, "Xem thêm"
 * theo cursor; `:feedbackId` mở chi tiết trong Modal trên trang này.
 *
 * IA: không có mục sidebar (không ở `NAV_ITEMS`) — vào từ panel "Báo lỗi" (link "Báo cáo của tôi" và
 * link mã FB-xxxx sau khi gửi). Không gọi `navLabel()` cho route này. Backend chặn bằng `feedback.submit`.
 */
import { useInfiniteQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Button, EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { enumLabel } from "@/lib/enumLabel";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { feedbackApi } from "@/lib/feedbackApi";
import { CATEGORY_LABELS, FEEDBACK_MSG } from "@/components/feedback/feedbackMessages";
import { FeedbackStatusBadge } from "@/components/feedback/FeedbackStatusBadge";
import { FeedbackDetailModal } from "@/components/feedback/FeedbackDetailModal";
import { FEEDBACK_KEYS } from "@/components/feedback/useFeedbackSettings";

const MSG = defineMessages({
  desc: { id: "feedback.page.desc", defaultMessage: "Các lỗi và góp ý bạn đã gửi cho team AI. Mở một báo cáo để xem tiến độ, tải tệp và trả lời khi team cần thêm thông tin.", description: "Mô tả trang Báo cáo của tôi" },
  loading: { id: "feedback.page.loading", defaultMessage: "Đang tải báo cáo…", description: "Spinner tải danh sách" },
  loadError: { id: "feedback.page.load-error", defaultMessage: "Không tải được danh sách báo cáo.", description: "Lỗi tải danh sách" },
  emptyTitle: { id: "feedback.page.empty-title", defaultMessage: "Bạn chưa gửi báo cáo nào", description: "Tiêu đề trạng thái trống" },
  emptyHint: { id: "feedback.page.empty-hint", defaultMessage: "Bấm nút \"Báo lỗi\" ở góc phải dưới màn hình để gửi lỗi hoặc góp ý.", description: "Gợi ý trạng thái trống" },
  table: { id: "feedback.page.table", defaultMessage: "Danh sách báo cáo của tôi", description: "aria-label bảng báo cáo" },
  colCode: { id: "feedback.page.col-code", defaultMessage: "Mã", description: "Cột mã báo cáo" },
  colCategory: { id: "feedback.page.col-category", defaultMessage: "Loại", description: "Cột loại" },
  colStatus: { id: "feedback.page.col-status", defaultMessage: "Trạng thái", description: "Cột trạng thái" },
  colUpdated: { id: "feedback.page.col-updated", defaultMessage: "Cập nhật", description: "Cột thời điểm cập nhật gần nhất" },
  more: { id: "feedback.page.more", defaultMessage: "Xem thêm", description: "Nút tải trang kế (cursor)" },
  moreLoading: { id: "feedback.page.more-loading", defaultMessage: "Đang tải thêm…", description: "Nút Xem thêm khi đang tải" },
  moreError: { id: "feedback.page.more-error", defaultMessage: "Không tải thêm được — thử lại.", description: "Lỗi tải trang kế" },
});

export function MyFeedbackPage() {
  const { feedbackId } = useParams<{ feedbackId?: string }>();
  const navigate = useNavigate();
  const list = useInfiniteQuery({
    queryKey: FEEDBACK_KEYS.mine,
    queryFn: ({ pageParam }) => feedbackApi.listMine({ cursor: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor ?? undefined : undefined),
  });
  const items = (list.data?.pages ?? []).flatMap((page) => page.items);

  return (
    <div className="ao-rise">
      <PageHeader title={t(FEEDBACK_MSG.myReports)} desc={t(MSG.desc)} />
      {list.isLoading && <Spinner label={t(MSG.loading)} />}
      {list.isError && !list.isFetchNextPageError && (
        <ErrorNote message={formatApiError(list.error, t(MSG.loadError))} />
      )}
      {list.isSuccess && items.length === 0 && <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />}
      {items.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line bg-card">
          <table className="w-full text-left text-sm" aria-label={t(MSG.table)}>
            <thead className="border-b border-line text-xs text-muted">
              <tr>
                <th scope="col" className="px-4 py-2.5 font-medium">{t(MSG.colCode)}</th>
                <th scope="col" className="px-4 py-2.5 font-medium">{t(MSG.colCategory)}</th>
                <th scope="col" className="px-4 py-2.5 font-medium">{t(MSG.colStatus)}</th>
                <th scope="col" className="px-4 py-2.5 font-medium">{t(MSG.colUpdated)}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((fb) => (
                <tr key={fb.feedback_id} className="border-b border-line last:border-b-0">
                  <td className="px-4 py-2.5">
                    <Link to={`/feedback/${encodeURIComponent(fb.feedback_id)}`} className="font-semibold text-accent hover:underline">
                      {fb.code}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 text-ink">{enumLabel(CATEGORY_LABELS, fb.category, "feedback.category")}</td>
                  <td className="px-4 py-2.5"><FeedbackStatusBadge status={fb.status} /></td>
                  <td className="px-4 py-2.5 text-muted">{fmtDateTime(fb.updated_at)}</td>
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
      {feedbackId && <FeedbackDetailModal key={feedbackId} feedbackId={feedbackId} onClose={() => navigate("/feedback")} />}
    </div>
  );
}
