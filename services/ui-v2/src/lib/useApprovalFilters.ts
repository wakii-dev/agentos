/**
 * Trạng thái bộ lọc trang Phiếu duyệt ↔ URL (spec approvals-filter R-9, OQ-5): một nguồn sự thật là
 * `?tab=&q=&priority=&project=&from=&to=&by=&sort=`. Tải lại / gửi link giữ nguyên tab + lọc; tham số sai bị bỏ
 * (xem `filtersFromParams`). Gõ chữ ghi URL bằng `replace` (không làm đầy lịch sử); đổi tab thì `push`.
 *
 * `filters` đổi ngay theo từng phím (đưa vào ô nhập); `applied` giống `filters` nhưng `q` trễ 250ms —
 * dùng làm khoá query để gõ cả mã ticket chỉ tốn MỘT lần gọi API (R-10).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  filtersFromParams,
  filtersToParams,
  sortFromParams,
  sortToParams,
  type ApprovalFilters,
  type ApprovalSort,
  type ApprovalTabId,
} from "@/lib/approvalFilters";

const TAB_PARAM = "tab";
const DEFAULT_TAB: ApprovalTabId = "pending";
const TAB_IDS: readonly string[] = ["pending", "approved", "rejected", "all", "failed"];
const FILTER_PARAMS = ["q", "priority", "project", "from", "to", "by"] as const;
const Q_DEBOUNCE_MS = 250;

function tabOf(p: URLSearchParams): ApprovalTabId {
  const raw = p.get(TAB_PARAM);
  return raw !== null && TAB_IDS.includes(raw) ? (raw as ApprovalTabId) : DEFAULT_TAB;
}

/** Giữ mọi tham số lạ của URL; chỉ thay các khoá bộ lọc bằng `filters` (đã chuẩn hoá theo `tab`). */
function withFilters(prev: URLSearchParams, filters: ApprovalFilters, tab: ApprovalTabId): URLSearchParams {
  const next = new URLSearchParams(prev);
  for (const key of FILTER_PARAMS) next.delete(key);
  filtersToParams(filters, tab).forEach((value, key) => next.set(key, value));
  return next;
}

export function useApprovalFilters() {
  const [params, setParams] = useSearchParams();
  const tab = tabOf(params);
  const filters = useMemo(() => filtersFromParams(params, tab), [params, tab]);

  // Debounce `q`. Xoá trắng áp NGAY (cùng lượt render với nhóm lọc khác, nên "Xoá bộ lọc" chỉ gọi một lần
  // và không còn `q` cũ treo lại nếu người dùng gõ tiếp ngay sau đó).
  const [appliedQ, setAppliedQ] = useState(filters.q);
  if (filters.q === "" && appliedQ !== "") setAppliedQ("");
  useEffect(() => {
    if (filters.q === "" || filters.q === appliedQ) return undefined;
    const timer = setTimeout(() => setAppliedQ(filters.q), Q_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [filters.q, appliedQ]);
  const q = filters.q === "" ? "" : appliedQ;
  const applied = useMemo(() => ({ ...filters, q }), [filters, q]);

  /** Đổi tab: giữ bộ lọc dùng chung, bỏ `by` nếu tab đích không có người duyệt. */
  const setTab = useCallback((next: ApprovalTabId) => {
    setParams((prev) => {
      const out = withFilters(prev, filtersFromParams(prev, next), next);
      out.set(TAB_PARAM, next);
      return out;
    });
  }, [setParams]);

  /** Sửa một phần bộ lọc (gõ chữ ⇒ không thêm mục lịch sử). */
  const patch = useCallback((partial: Partial<ApprovalFilters>) => {
    setParams((prev) => {
      const current = tabOf(prev);
      return withFilters(prev, { ...filtersFromParams(prev, current), ...partial }, current);
    }, { replace: true });
  }, [setParams]);

  /** Xoá mọi bộ lọc (kể cả ô tìm); tab giữ nguyên. */
  const clear = useCallback(() => {
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      for (const key of FILTER_PARAMS) next.delete(key);
      return next;
    }, { replace: true });
  }, [setParams]);

  const sort = sortFromParams(params);

  /** Đổi thứ tự (replace). Mặc định bị bỏ khỏi URL; `clear`/`setTab`/`patch` không đụng khoá này. */
  const setSort = useCallback((next: ApprovalSort) => {
    setParams((prev) => {
      const out = new URLSearchParams(prev);
      const value = sortToParams(next);
      if (value === null) out.delete("sort");
      else out.set("sort", value);
      return out;
    }, { replace: true });
  }, [setParams]);

  return { tab, setTab, filters, applied, patch, clear, sort, setSort };
}
