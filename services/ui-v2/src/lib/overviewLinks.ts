/**
 * Liên kết của tab "Tổng quan" tới danh sách đã lọc sẵn (spec portal-topbar-dashboard-overview R-6) +
 * định dạng thời lượng. Hàm thuần: URL là nguồn của bộ lọc ở trang đích (`useApprovalFilters`,
 * `useRunsUrlState`, `FailedRunsPanel`), không có trạng thái song song ở đây.
 */
import { fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { MSG } from "@/components/insights/OverviewPanel.messages";
import type { FailedRunKind } from "@/lib/failedRunsApi";
import type { RunsRange, RunsStatus, RunsTab } from "@/lib/useRunsUrlState";

function href(path: string, params: Record<string, string>): string {
  const q = new URLSearchParams(params).toString();
  return q ? `${path}?${q}` : path;
}

/** Cửa sổ 7/30/90 ngày của tab Tổng quan → giá trị `?range=` của trang Ca làm. */
export function rangeOfDays(days: number): RunsRange {
  return days <= 7 ? "7d" : days <= 30 ? "30d" : "90d";
}

export const overviewLinks = {
  pending: () => href("/approvals", { tab: "pending" }),
  pendingOldest: () => href("/approvals", { tab: "pending", sort: "oldest" }),
  failed: (kind?: FailedRunKind) => href("/approvals", kind ? { tab: "failed", kind } : { tab: "failed" }),
  tasks: () => "/tasks",
  runs: (tab: RunsTab, days: number, workflow?: string, status?: RunsStatus) =>
    href("/runs", { tab, range: rangeOfDays(days), ...(workflow ? { workflow } : {}), ...(status ? { status } : {}) }),
  // `from` = ngày đầu cửa sổ: danh sách lọc "tạo từ ngày đó" — đúng tập backend đã đếm.
  approved: (from: string) => href("/approvals", { tab: "approved", from }),
  rejected: (from: string) => href("/approvals", { tab: "rejected", from }),
  cancelled: (from: string) => href("/approvals", { tab: "all", state: "cancelled", from }),
  decided: (from: string) => href("/approvals", { tab: "all", from }),
};

/** `12000` → "3 giờ 20 phút"; `null` → "—" (chưa có phiếu nào được quyết ≠ 0). */
export function fmtDecideTime(seconds: number | null | undefined): string {
  if (seconds == null || Number.isNaN(seconds)) return "—";
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return t(MSG.durLess);
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h === 0) return t(MSG.durM, { m: fmtNumber(m) });
  if (m === 0) return t(MSG.durH, { h: fmtNumber(h) });
  return t(MSG.durHm, { h: fmtNumber(h), m: fmtNumber(m) });
}
