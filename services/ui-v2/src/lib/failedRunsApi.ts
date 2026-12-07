/**
 * Typed API của tab "Chạy lỗi" trên trang Phiếu duyệt (spec approvals-rejected-block-failed-runs
 * R-4, R-5). Hợp đồng đọc từ `services/api/routes_approval_failed_runs.py` (không prefix `/api`,
 * ingress strip — cùng quy ước `lib/approvalsApi.ts`); tên khoá snake_case đúng như backend trả.
 *
 * Mọi chữ hiển thị (câu tóm tắt lỗi, lời lỗi) nằm ở `components/approvals/FailedRunsPanel.messages.ts`:
 * backend chỉ trả MÃ (`summary_code`, `hint_code`), FE ghép câu theo mã — không chép câu của upstream.
 */
import { call } from "@/lib/http";
import type { RunSummaryResultTable } from "@/lib/teachRunResultApi";

/** Vòng đời một dòng lỗi (R-5); danh sách chỉ trả `open`, chi tiết trả mọi trạng thái. */
export type FailedRunStatus =
  | "open" | "superseded" | "rerun_requested" | "resolved_rerun" | "resolved_manual";

/** `GET /approvals/failed-runs` — một dòng, không có `monitor_email`, `tenant_id`, `faults`. */
export interface FailedRunItem {
  id: number;
  item_key: string;
  /** `null` khi môi trường chưa cấu hình đường dẫn xem ticket ⇒ chỉ hiện mã. */
  ticket_url: string | null;
  workflow_id: string;
  workflow_name: string | null;
  run_id: string;
  /** `code` của lỗi đầu tiên, không có thì `reason`; run lỗi không do công cụ ⇒ `run_failed`. */
  summary_code: string;
  summary_step: string | null;
  summary_tool: string | null;
  /** `pat` ⇒ thêm/cập nhật PAT (link «Kết nối của tôi»); `sso` ⇒ đăng nhập lại; `null` ⇒ không có hướng dẫn. */
  hint_code: "pat" | "sso" | null;
  hint_system: string | null;
  hint_person: string | null;
  /** Hiện nút «Chạy lại» / «Đã xử lý tay» chỉ khi `true` (server quyết, R-5g). */
  can_act: boolean;
  created_at: string;
  /** #2489 (spec ams-needs-review-queue): `system` = lỗi công cụ / hệ thống; `needs_review` = quy trình
   *  tự dừng vì AI chưa chắc (`summary_code` là mã ca dừng của pack, vd `read_unconfirmed`). */
  kind: FailedRunKind;
  /** Số lần chạy lại liên tiếp. Phản hồi từ bản API cũ có thể thiếu thông tin này. */
  rerun_count?: number;
  last_rerun_at?: string | null;
  last_rerun_by?: string | null;
}

/** Loại dòng ở tab «Cần xử lý». */
export type FailedRunKind = "system" | "needs_review";

/** Một lỗi bước trong `faults` (JSONB của runtime, nguyên văn: mã có giới hạn, không có chữ của upstream). */
export interface FailedRunFault {
  step: string | null;
  server: string | null;
  tool: string | null;
  reason: string | null;
  code: string | null;
  kind: string | null;
  identity_sub: string | null;
  at: string | null;
}

/** Một dòng KHÔNG còn `open` của cùng (tenant, ticket, trigger) — lịch sử, mới nhất trước, tối đa 50. */
export interface FailedRunHistoryRow {
  id: number;
  status: FailedRunStatus;
  run_id: string;
  summary_code: string;
  created_at: string;
  closed_at: string | null;
  closed_by: string | null;
  close_note: string | null;
  rerun_run_id: string | null;
}

/** `GET /approvals/failed-runs/{id}` — `Item` + phần chi tiết. `can_act` luôn `false` khi `status != "open"`. */
export interface FailedRunDetail extends FailedRunItem {
  status: FailedRunStatus;
  run_status: string;
  faults: FailedRunFault[];
  run_error: string | null;
  history: FailedRunHistoryRow[];
  /** Khối «Đã tra được»: các lời gọi công cụ thành công của ca làm (tối đa 50; `read_results_cut` = còn nữa). */
  read_results: FailedRunReadResult[];
  read_results_cut: boolean;
  /** Khối «Hệ thống đã giữ lại (chưa gửi)»: lệnh ghi / chuyển giao bị giữ (tối đa 50; `held_writes_cut` = còn nữa). */
  held_writes: FailedRunHeldWrite[];
  held_writes_cut: boolean;
  /** #2533: bảng kết quả của lượt (`result_steps` của quy trình — INC-03: từng đơn); vắng khi quy
   *  trình không khai. Cùng shape `GET /runs/{id}/summary`.results. */
  results?: RunSummaryResultTable[];
}

/** Một lời gọi công cụ thành công (#2352): tóm tắt từ kết quả ĐÃ che dữ liệu nhạy cảm, tối đa 500 ký tự. */
export interface FailedRunReadResult {
  step_id: string;
  server: string;
  tool: string;
  status: "succeeded";
  /** `true` ⇒ công cụ ghi (đã gửi ra ngoài trước khi lỗi); `null` ⇒ không xác định được. */
  write: boolean | null;
  summary: string;
  summary_truncated: boolean;
  at: string | null;
}

/** Một lệnh hệ thống đã giữ lại sau lỗi hệ thống (#2352): nội dung đã che dữ liệu nhạy cảm, nguyên văn để làm tay. */
export interface FailedRunHeldWrite {
  step_id: string;
  kind: "mcp_write" | "handoff";
  server: string | null;
  tool: string | null;
  /** Chỉ có với `handoff`: quy trình lẽ ra nhận việc. */
  target_workflow: string | null;
  /** `mcp_write` ⇒ tham số của lệnh ghi (vd `comment_body`); `handoff` ⇒ dữ liệu chuyển giao. */
  payload_redacted: unknown;
  /** Có chuỗi dài bị cắt (đuôi « …[đã cắt]»). */
  payload_truncated: boolean;
  held_at: string;
}

export interface FailedRunRerunResult {
  id: number;
  status: "rerun_requested";
  rerun_run_id: string;
}

export interface FailedRunResolveResult {
  id: number;
  status: "resolved_manual";
  closed_by: string;
  closed_at: string;
}

/** Ghi chú «Đã xử lý tay»: 1–500 ký tự sau `strip` (khớp `NOTE_MAX` của backend; quá ⇒ 422). */
export const FAILED_RUN_NOTE_MAX = 500;

/** Số mục tối đa mỗi khối «Đã tra được» / «Hệ thống đã giữ lại» (khớp `run_held_writes.LIST_MAX`). */
export const FAILED_RUN_LIST_MAX = 50;

/** Khoá query của danh sách (trang dùng cho viên đếm trên tab, panel dùng cho nội dung — một lần gọi). */
export const FAILED_RUNS_KEY = ["approvals", "failed-runs"] as const;

export const failedRunsApi = {
  /** `GET /approvals/failed-runs` — chỉ dòng `open`, mới nhất trước, đã lọc theo quyền xem (R-6). */
  list(): Promise<FailedRunItem[]> {
    return call("/approvals/failed-runs");
  },
  /** `GET /approvals/failed-runs/{id}` — 404 khi không thấy (không phân biệt "không tồn tại" với "không được xem"). */
  detail(id: number): Promise<FailedRunDetail> {
    return call(`/approvals/failed-runs/${id}`);
  },
  /** `POST /approvals/failed-runs/{id}/rerun` — 202; dòng chuyển `rerun_requested` (ẩn khỏi danh sách). */
  rerun(id: number): Promise<FailedRunRerunResult> {
    return call(`/approvals/failed-runs/${id}/rerun`, { method: "POST" });
  },
  /** `POST /approvals/failed-runs/{id}/resolve` — `note` bắt buộc (1–500 ký tự sau trim). */
  resolve(id: number, note: string): Promise<FailedRunResolveResult> {
    return call(`/approvals/failed-runs/${id}/resolve`, { method: "POST", body: { note } });
  },
};
