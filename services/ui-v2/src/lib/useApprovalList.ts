/**
 * Nạp danh sách phiếu của một tab (spec approvals-pagination-expiry R-4…R-6).
 *
 * - Tab **Chờ duyệt**: cả danh sách một lần (`approvalsApi.list`) — ít phiếu, cần thấy hết; server
 *   đã đưa phiếu sắp hết hạn lên đầu.
 * - Tab **Đã duyệt / Đã từ chối / Tất cả**: từng trang 10 phiếu (`approvalsPageApi.page`,
 *   `useInfiniteQuery`), nút "Xem thêm" nạp trang kế; bộ lọc/ô tìm cũng trả theo trang.
 * - Tab **Tất cả** có thêm lọc trạng thái (`?state=` trên URL): Đã duyệt / Đã từ chối / Đã huỷ.
 *
 * Trả cùng một hình cho trang (items + cờ tải), để `pages/Approvals.tsx` không biết hai cách nạp.
 */
import { useCallback, useMemo } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { approvalsApi, type Approval } from "@/lib/approvalsApi";
import type { ApprovalFilters, ApprovalSort, ApprovalTabId } from "@/lib/approvalFilters";
import {
  APPROVAL_STATE_FILTERS, approvalsPageApi, type ApprovalStateFilter,
} from "@/lib/approvalsPageApi";
import { isWaitingForActor } from "@/lib/approvalActorReadiness";

/** Nhịp đọc lại danh sách khi có phiếu chờ người phụ trách đăng ký PAT (#2156). */
const ACTOR_WAIT_POLL_MS = 15_000;
const STATE_PARAM = "state";

/** `?state=` của tab Tất cả — chỉ giữ giá trị hợp lệ (link cũ / gõ tay không làm vỡ trang). */
export function useApprovalStateFilter() {
  const [params, setParams] = useSearchParams();
  const states = useMemo(
    () => params.getAll(STATE_PARAM).filter((s): s is ApprovalStateFilter =>
      (APPROVAL_STATE_FILTERS as readonly string[]).includes(s)),
    [params],
  );
  const setStates = useCallback((next: readonly ApprovalStateFilter[]) => {
    setParams((prev) => {
      const out = new URLSearchParams(prev);
      out.delete(STATE_PARAM);
      next.forEach((s) => out.append(STATE_PARAM, s));
      return out;
    }, { replace: true });
  }, [setParams]);
  return { states, setStates };
}

export interface ApprovalListState {
  items: Approval[];
  /** `undefined` khi chưa có dữ liệu THẬT của tab (đang tải / dữ liệu giữ chỗ). */
  settled: Approval[] | undefined;
  isLoading: boolean;
  isPlaceholderData: boolean;
  isError: boolean;
  error: unknown;
  hasMore: boolean;
  loadingMore: boolean;
  loadMore: () => void;
}

export function useApprovalList({ tab, filters, sort, states, enabled }: {
  tab: ApprovalTabId;
  filters: ApprovalFilters;
  sort: ApprovalSort;
  states: readonly ApprovalStateFilter[];
  enabled: boolean;
}): ApprovalListState {
  const pendingTab = tab === "pending";
  const status = tab === "all" ? undefined : tab;
  const tabStates = tab === "all" ? states : [];

  const whole = useQuery({
    queryKey: ["approvals", tab, filters, sort],
    queryFn: () => approvalsApi.list(status, filters, sort),
    // Đổi bộ lọc: giữ danh sách cũ tới khi có dữ liệu mới (không nhấp nháy); ĐỔI TAB thì không giữ.
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === tab ? prev : undefined),
    enabled: enabled && pendingTab,
    // #2156: đọc lại định kỳ để khung vàng tự tắt khi người phụ trách đăng ký PAT xong.
    refetchInterval: (query) => (query.state.data ?? []).some(isWaitingForActor)
      ? ACTOR_WAIT_POLL_MS : false,
  });

  const paged = useInfiniteQuery({
    queryKey: ["approvals", "page", tab, filters, sort, tabStates],
    queryFn: ({ pageParam }) => approvalsPageApi.page({
      status, states: tabStates, filters, sort, cursor: pageParam,
    }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[2] === tab ? prev : undefined),
    enabled: enabled && !pendingTab,
  });

  if (pendingTab) {
    const items = whole.data ?? [];
    return {
      items, settled: whole.isPlaceholderData ? undefined : whole.data,
      isLoading: whole.isLoading, isPlaceholderData: whole.isPlaceholderData,
      isError: whole.isError, error: whole.error,
      hasMore: false, loadingMore: false, loadMore: () => undefined,
    };
  }
  const items = (paged.data?.pages ?? []).flatMap((p) => p.items);
  return {
    items, settled: paged.isPlaceholderData || !paged.data ? undefined : items,
    isLoading: paged.isLoading, isPlaceholderData: paged.isPlaceholderData,
    isError: paged.isError, error: paged.error,
    hasMore: Boolean(paged.hasNextPage), loadingMore: paged.isFetchingNextPage,
    loadMore: () => { void paged.fetchNextPage(); },
  };
}
