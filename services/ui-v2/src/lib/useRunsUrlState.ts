/**
 * Tab / khoảng thời gian / quy trình của trang Ca làm ↔ URL (`?tab=&range=&workflow=`), spec
 * portal-topbar-dashboard-overview R-6: bấm một số ở tab Tổng quan mở đúng danh sách đã lọc. URL là nguồn
 * duy nhất; vắng tham số ⇒ mặc định cũ (Của tôi · 7 ngày · tất cả quy trình), giá trị lạ bị bỏ.
 * Đổi tab = một mục lịch sử mới (Back quay lại tab trước); đổi khoảng / quy trình = thay mục hiện tại.
 */
import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";

export const RUNS_TABS = ["mine", "team", "pending", "errors"] as const;
export type RunsTab = (typeof RUNS_TABS)[number];
export const RUNS_RANGES = ["7d", "30d", "90d", "month"] as const;
export type RunsRange = (typeof RUNS_RANGES)[number];

/** `?status=` chỉ nhận "succeeded" (ô Thành công ở tab Tổng quan); áp ở tab Của tôi / Cả nhóm. */
export const RUNS_STATUSES = ["succeeded"] as const;
export type RunsStatus = (typeof RUNS_STATUSES)[number];

export const DEFAULT_RUNS_TAB: RunsTab = "mine";
export const DEFAULT_RUNS_RANGE: RunsRange = "7d";
export const ALL_WORKFLOWS = "__all__";

const oneOf = <T extends string>(allowed: readonly T[], raw: string | null, fallback: T): T =>
  raw !== null && (allowed as readonly string[]).includes(raw) ? (raw as T) : fallback;

export function useRunsUrlState() {
  const [params, setParams] = useSearchParams();
  const tab = oneOf(RUNS_TABS, params.get("tab"), DEFAULT_RUNS_TAB);
  const range = oneOf(RUNS_RANGES, params.get("range"), DEFAULT_RUNS_RANGE);
  const workflow = params.get("workflow") || ALL_WORKFLOWS;
  const rawStatus = params.get("status");
  const status: RunsStatus | null = rawStatus !== null && (RUNS_STATUSES as readonly string[]).includes(rawStatus)
    ? (rawStatus as RunsStatus) : null;

  /** Ghi một khoá; giá trị mặc định bị bỏ khỏi URL để link sạch. Giữ mọi khoá khác. */
  const write = useCallback((key: string, value: string, fallback: string, replace: boolean) => {
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value === fallback) next.delete(key);
      else next.set(key, value);
      return next;
    }, { replace });
  }, [setParams]);

  return {
    tab, range, workflow, status,
    // Đổi tab bỏ lọc trạng thái (tab Đang chờ / Lỗi tự có tập trạng thái riêng).
    setTab: useCallback((v: RunsTab) => {
      setParams((prev) => {
        const next = new URLSearchParams(prev);
        if (v === DEFAULT_RUNS_TAB) next.delete("tab"); else next.set("tab", v);
        next.delete("status");
        return next;
      });
    }, [setParams]),
    clearStatus: useCallback(() => write("status", "", "", true), [write]),
    setRange: useCallback((v: RunsRange) => write("range", v, DEFAULT_RUNS_RANGE, true), [write]),
    setWorkflow: useCallback((v: string) => write("workflow", v, ALL_WORKFLOWS, true), [write]),
  };
}
