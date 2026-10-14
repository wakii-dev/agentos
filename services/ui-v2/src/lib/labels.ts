/**
 * Nhãn tiếng Việt cho trạng thái (zero-jargon — spec R-3). Trả về text + token class
 * (semantic token, không raw palette — rules.md §3.7).
 */
export interface StatusLabel {
  text: string;
  /** class nền + chữ theo semantic token */
  cls: string;
}

const RUN_STATUS: Record<string, StatusLabel> = {
  queued: { text: "Đang chờ", cls: "bg-status-info-bg text-status-info" },
  running: { text: "Đang chạy", cls: "bg-status-info-bg text-status-info" },
  succeeded: { text: "Hoàn thành", cls: "bg-status-ok-bg text-status-ok" },
  success: { text: "Hoàn thành", cls: "bg-status-ok-bg text-status-ok" },
  failed: { text: "Lỗi", cls: "bg-status-err-bg text-status-err" },
  cancelled: { text: "Đã hủy", cls: "bg-status-warn-bg text-status-warn" },
};

export function runStatusLabel(status: string | null | undefined): StatusLabel {
  if (!status) return { text: "—", cls: "bg-line-soft text-muted" };
  return RUN_STATUS[status] ?? { text: status, cls: "bg-line-soft text-muted" };
}

const WORKFLOW_STATUS: Record<string, string> = {
  active: "Đang hoạt động",
  draft: "Bản nháp",
  archived: "Đã lưu trữ",
  inactive: "Tạm dừng",
};
export function workflowStatusLabel(status: string | null | undefined): string {
  if (!status) return "—";
  return WORKFLOW_STATUS[status] ?? status;
}
