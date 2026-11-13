/**
 * Trạng thái + truy vấn của danh sách `/workflows` (#1678): ô tìm `q` (debounce, ghi URL bằng replace),
 * bộ lọc phòng ban / cách chạy / thời gian + sắp xếp (ghi URL, mỗi lựa chọn là một mục lịch sử để Back
 * quay lại), và `useInfiniteQuery` theo số trang. Mọi khoá lọc nằm trong `queryKey` ⇒ đổi bộ lọc là một
 * truy vấn mới bắt đầu từ trang 1, danh sách cũ ở lại trên màn tới khi kết quả mới về (không nhấp nháy).
 * Mô hình thuần (parse URL, tên tham số API) ở `lib/workflowFilters.ts`.
 */
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import { departmentsApi } from "@/lib/departmentsApi";
import { useDebouncedCommit } from "@/lib/kbDebounce";
import {
  WF_PARAM, activeDepartment, activeFilterKeys, parseWorkflowFilters, toApiParams, withWorkflowFilter,
  type WorkflowFilterState,
} from "@/lib/workflowFilters";

const PAGE_SIZE = 100;

export function useWorkflowList() {
  const [params, setParams] = useSearchParams();
  const q = (params.get(WF_PARAM.q) ?? "").trim();
  const filters = useMemo(() => parseWorkflowFilters(params), [params]);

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
  // Gõ xong mới đẩy lên URL (replace: mỗi lần dừng gõ KHÔNG thêm một mục lịch sử).
  useDebouncedCommit(term.trim(), (next) => {
    if (next === q) return;
    committed.current = next;
    setParams((prev) => {
      const sp = new URLSearchParams(prev);
      if (next) sp.set(WF_PARAM.q, next); else sp.delete(WF_PARAM.q);
      return sp;
    }, { replace: true });
  });

  const departmentsQuery = useQuery({ queryKey: ["departments"], queryFn: () => departmentsApi.list(), staleTime: 300_000, retry: false });
  const departments = useMemo(() => (departmentsQuery.data ?? []).filter((d) => d.enabled !== false), [departmentsQuery.data]);
  const department = activeDepartment(filters, departments);
  const activeKeys = activeFilterKeys(filters);
  const domains = toApiParams(filters, department).domains;
  // URL có `dept` mà không áp được ⇒ KHÔNG hiện danh sách giả vờ đã lọc (G0 inv.4): `load-error` = danh mục lỗi
  // (không có dữ liệu cũ để dùng), `unknown` = slug không có trong danh mục. Trang báo rõ + cho bỏ bộ lọc đó (#1776).
  const deptProblem: "load-error" | "unknown" | null = !filters.dept || departmentsQuery.isPending ? null
    : department ? null
      : departmentsQuery.data ? "unknown" : "load-error";

  const list = useInfiniteQuery({
    queryKey: ["workflows", { q, domains, trigger: filters.trigger, days: filters.days, sort: filters.sort }],
    // URL có `dept` ⇒ chờ danh mục phòng ban cho ra `domains`; không áp được (lỗi / slug lạ) ⇒ không gọi, xem `deptProblem`.
    enabled: !filters.dept || department !== null,
    queryFn: ({ pageParam }) => api.listWorkflows({
      page: pageParam, page_size: PAGE_SIZE, q: q || undefined, ...toApiParams(filters, department),
    }),
    initialPageParam: 1,
    placeholderData: keepPreviousData,
    getNextPageParam: (last, all) => {
      const loaded = all.reduce((n, p) => n + p.items.length, 0);
      return last.items.length > 0 && loaded < last.total ? all.length + 1 : undefined;
    },
  });
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const total = list.data?.pages.at(-1)?.total ?? items.length;

  const setFilter = (key: keyof WorkflowFilterState, value: string | number) =>
    setParams((prev) => withWorkflowFilter(prev, key, value));
  const dropParams = (names: string[]) => setParams((prev) => {
    const sp = new URLSearchParams(prev);
    names.forEach((n) => sp.delete(n));
    return sp;
  }, { replace: true });
  const clearSearch = () => { committed.current = ""; setTerm(""); dropParams([WF_PARAM.q]); };
  const dropDept = () => setParams((prev) => withWorkflowFilter(prev, "dept", ""));
  const clearFilters = () => setParams((prev) => {
    const sp = new URLSearchParams(prev);
    [WF_PARAM.dept, WF_PARAM.trigger, WF_PARAM.days].forEach((n) => sp.delete(n));
    return sp;
  });
  const clearAll = () => {
    committed.current = ""; setTerm("");
    dropParams([WF_PARAM.q, WF_PARAM.dept, WF_PARAM.trigger, WF_PARAM.days]);
  };

  return {
    q, term, setTerm, filters, departments, department, activeKeys, deptProblem,
    catalogFailed: departmentsQuery.isError && !departmentsQuery.data,
    list, items, total, setFilter, clearSearch, clearFilters, clearAll, dropDept,
    retryDepartments: () => void departmentsQuery.refetch(),
  };
}
