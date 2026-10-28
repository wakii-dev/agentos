/**
 * Typed API cho màn quản lý đánh giá (spec kb-feedback-wave R-9).
 *
 * Cùng quy ước với `lib/kbApi.ts`: route KB đăng ký THẲNG trên API app không có
 * prefix `/api` (ingress strip — rules.md §5.6), nên FE gọi `<BASE=/api>` + `/kb/...`.
 * Tách file theo bề mặt (giống `kbFaqApi` / `kbLifecycleApi`) để màn feedback và màn
 * FAQ không tranh một module.
 *
 * Mọi page/component gọi qua đây (rules.md §3.7: cấm raw fetch ngoài lib).
 */
import { call, qs } from "@/lib/http";
import type {
  KbFeedbackFilters, KbFeedbackPage, KbFeedbackSummary,
} from "@/lib/kbFeedbackTypes";

/**
 * Số dòng mỗi trang. Bằng mặc định của server (`kb_feedback_store.LIST_LIMIT`);
 * khai tường minh ở đây để test chốt được con số đi trên URL.
 */
export const FEEDBACK_PAGE_SIZE = 50;

export const kbFeedbackApi = {
  /**
   * MỘT TRANG lượt đã đánh giá, mới nhất trước.
   *
   * Phân trang **cursor** (api-contract §3): không truyền `cursor` ⇒ trang đầu,
   * trang sau truyền `next_cursor` của trang trước. Trả nguyên envelope để
   * `useInfiniteQuery` biết còn trang không.
   */
  listFeedback(
    params: KbFeedbackFilters & { cursor?: string | null; limit?: number } = {},
  ): Promise<KbFeedbackPage> {
    const { cursor = null, limit = FEEDBACK_PAGE_SIZE, ...filters } = params;
    return call(`/kb/feedback${qs({ ...filters, limit, cursor })}`);
  },

  /** Thẻ tổng hợp 👍/👎 + đếm theo lý do, trên CÙNG bộ lọc với danh sách. */
  feedbackSummary(filters: KbFeedbackFilters = {}): Promise<KbFeedbackSummary> {
    return call(`/kb/feedback/summary${qs({ ...filters })}`);
  },
};
