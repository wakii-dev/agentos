/**
 * Tab "Đánh giá" — màn quản lý feedback cho `kb.admin` (spec kb-feedback-wave **R-9**, #5).
 *
 * Trước đây 👍/👎 chỉ nằm trong DB: không ai đọc được, nên góp ý của nhân viên
 * không thành việc. Màn này là chỗ đọc chúng: lọc theo giá trị / lý do / khoảng
 * ngày, mở từng lượt ra xem câu hỏi + câu trả lời + trích dẫn.
 *
 * Phân trang **cursor** (api-contract §3) — `?offset=`/`?page=` bị backend trả 400,
 * nên nút "Tải thêm" đi theo `next_cursor`, không nhảy số trang.
 *
 * v2 (R-37, R-39, R-52): server đã lọc theo phòng ban của người xem (Quản trị: mọi phòng);
 * cột "Nguồn trả lời" đọc `answer_source` (mã FAQ mở được / văn bản / không có căn cứ) và
 * cột "Phòng ban" đọc `department_slug` (null = chưa phân loại).
 */
import { useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { kbFeedbackApi } from "@/lib/kbFeedbackApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { fmtDateTime } from "@/lib/format";
import { feedbackReasonLabel, type KbFeedbackFilters, type KbFeedbackRow } from "@/lib/kbFeedbackTypes";
import { departmentLabel } from "@/lib/kbQualityLabels";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { FeedbackAnswerSource } from "@/components/kb/FeedbackAnswerSource";
import { FeedbackDetailDialog } from "@/components/kb/FeedbackDetailDialog";
import { FeedbackFilters } from "@/components/kb/FeedbackFilters";
import { FeedbackSummaryCards } from "@/components/kb/FeedbackSummaryCards";
import { FaqHistoryDialog } from "@/components/kb/FaqHistoryDialog";

export function FeedbackTab() {
  const [filters, setFilters] = useState<KbFeedbackFilters>({});
  const [opened, setOpened] = useState<KbFeedbackRow | null>(null);
  const [faq, setFaq] = useState<{ id: number; code: string } | null>(null);

  const summary = useQuery({
    queryKey: ["kb", "feedback", "summary", filters],
    queryFn: () => kbFeedbackApi.feedbackSummary(filters),
  });

  const list = useInfiniteQuery({
    queryKey: ["kb", "feedback", "list", filters],
    queryFn: ({ pageParam }) =>
      kbFeedbackApi.listFeedback({ ...filters, cursor: pageParam as string | null }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor : null),
  });

  const rows = (list.data?.pages ?? []).flatMap((p) => p.feedback);

  return (
    <div className="flex flex-col gap-4">
      <FeedbackFilters value={filters} onChange={setFilters} />

      {summary.data && <FeedbackSummaryCards summary={summary.data} />}
      {summary.isError && (
        <ErrorNote message={faqErrorMessage(summary.error, "Không tải được số tổng hợp đánh giá.")} />
      )}

      {list.isLoading && <Spinner label="Đang tải đánh giá…" />}
      {list.isError && (
        <ErrorNote message={faqErrorMessage(list.error, "Không tải được danh sách đánh giá — có thể bạn thiếu quyền kb.admin.")} />
      )}

      {!list.isLoading && !list.isError && rows.length === 0 && (
        <EmptyState
          title="Chưa có lượt nào được đánh giá"
          hint="Khi nhân viên bấm 👍/👎 dưới câu trả lời của Tím, lượt đó hiện ở đây kèm lý do."
        />
      )}

      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[76rem] text-left text-sm">
            <caption className="sr-only">Các lượt hỏi đã được đánh giá</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">Câu hỏi</th>
                <th scope="col" className="px-4 py-3">Câu trả lời</th>
                <th scope="col" className="px-4 py-3">Đánh giá</th>
                <th scope="col" className="px-4 py-3">Lý do / ghi chú</th>
                <th scope="col" className="px-4 py-3">Nguồn trả lời</th>
                <th scope="col" className="px-4 py-3">Phòng ban</th>
                <th scope="col" className="px-4 py-3">Người gửi</th>
                <th scope="col" className="px-4 py-3">Thời điểm</th>
                <th scope="col" className="px-4 py-3">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className="border-t border-line-soft align-top">
                  <td className="max-w-xs px-4 py-3">
                    <p className="line-clamp-2 text-ink">{row.question || "—"}</p>
                  </td>
                  <td className="max-w-md px-4 py-3">
                    <p className="line-clamp-2 text-xs text-muted">{row.answer}</p>
                  </td>
                  <td className="px-4 py-3">
                    <Badge
                      className={row.feedback === 1
                        ? "bg-status-ok-bg text-status-ok"
                        : "bg-status-err-bg text-status-err"}
                    >
                      {row.feedback === 1 ? "👍" : "👎"}
                    </Badge>
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <p className="text-ink">{feedbackReasonLabel(row.feedback_reason)}</p>
                    {row.feedback_note && <p className="line-clamp-2 text-muted">{row.feedback_note}</p>}
                  </td>
                  <td className="px-4 py-3">
                    <FeedbackAnswerSource source={row.answer_source}
                      onOpenFaq={(id, code) => setFaq({ id, code })} />
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{departmentLabel(row.department_slug)}</td>
                  <td className="px-4 py-3 text-xs text-muted">{row.user_sub || "—"}</td>
                  <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
                  <td className="px-4 py-3">
                    <Button
                      variant="ghost"
                      className="px-2 py-1 text-xs"
                      onClick={() => setOpened(row)}
                      aria-label={`Xem chi tiết lượt đánh giá ${row.id}`}
                    >
                      Xem chi tiết
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {list.hasNextPage && (
        <Button
          variant="ghost"
          className="self-start px-3 py-1.5 text-xs"
          disabled={list.isFetchingNextPage}
          onClick={() => void list.fetchNextPage()}
        >
          {list.isFetchingNextPage ? "Đang tải…" : "Tải thêm"}
        </Button>
      )}

      {opened && <FeedbackDetailDialog row={opened} onClose={() => setOpened(null)} />}
      {faq && <FaqHistoryDialog faqId={faq.id} code={faq.code} onClose={() => setFaq(null)} />}
    </div>
  );
}
