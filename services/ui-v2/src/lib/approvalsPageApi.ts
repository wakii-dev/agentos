/**
 * Một TRANG phiếu duyệt (spec approvals-pagination-expiry R-4…R-6).
 *
 * `GET /approvals?limit=&cursor=` trả `{items, next_cursor}` (cursor mờ, `null` = hết). Không có
 * `limit` server vẫn trả mảng phẳng như cũ (`approvalsApi.list` — tab Chờ duyệt, badge, Cowork).
 * Tách khỏi `approvalsApi.ts` vì file đó đã sát budget 500 LOC.
 */
import { call, qs } from "@/lib/http";
import { filtersToQuery, type ApprovalFilters, type ApprovalSort } from "@/lib/approvalFilters";
import type { Approval, ApprovalStatus } from "@/lib/approvalsApi";

/** Số phiếu mỗi trang ở các tab lịch sử (B 2026-11-23: tối đa 10, có "Xem thêm"). */
export const APPROVALS_PAGE_SIZE = 10;

/** Lọc trạng thái trong tab "Tất cả" (`state=`) — phiếu Đã huỷ chỉ hiện ở tab này (R-6). */
export type ApprovalStateFilter = "approved" | "rejected" | "cancelled";
export const APPROVAL_STATE_FILTERS: readonly ApprovalStateFilter[] = ["approved", "rejected", "cancelled"];

/** Một trang của `GET /approvals?limit=`. */
export interface ApprovalPage {
  items: Approval[];
  next_cursor: string | null;
}

/** Phiếu với các trường hạn duyệt server thêm khi đọc (R-3/R-4): `expires_at`, `expiring_soon`
 * (còn dưới 24 giờ ⇒ lên đầu + tô vàng), `cancel_reason` (Đã huỷ vì hết hạn hay vì ca làm kết thúc). */
export type ApprovalWithExpiry = Approval;

export const approvalsPageApi = {
  /** `GET /approvals?status=&state=&…bộ lọc&limit=&cursor=` — một trang, đã lọc + sắp ở server. */
  page(args: {
    status?: ApprovalStatus | string;
    states?: readonly ApprovalStateFilter[];
    filters?: ApprovalFilters;
    sort?: ApprovalSort;
    cursor?: string | null;
  }): Promise<ApprovalPage> {
    const { status, states, filters, sort, cursor } = args;
    return call(`/approvals${qs({
      status, state: states && states.length ? [...states] : undefined,
      ...(filters ? filtersToQuery(filters) : {}), sort,
      limit: APPROVALS_PAGE_SIZE, cursor: cursor ?? undefined,
    })}`);
  },
};

/** Số giờ còn lại tới hạn duyệt (làm tròn lên, tối thiểu 0); `null` khi phiếu không có hạn. */
export function hoursLeft(approval: ApprovalWithExpiry, now: number = Date.now()): number | null {
  if (!approval.expires_at) return null;
  const due = Date.parse(approval.expires_at);
  if (Number.isNaN(due)) return null;
  return Math.max(0, Math.ceil((due - now) / 3_600_000));
}
