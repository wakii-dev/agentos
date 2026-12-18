import { approvalsApi, type Approval } from "@/lib/approvalsApi";
import { blobSource, type PreviewSource } from "@/lib/artifactPreview/source";

/** Một tệp sẽ đính kèm khi duyệt — xem trước qua `approvalsApi.approvalFileBlob` (R-6). */
export interface PlannedPreviewFile {
  file_id: string;
  filename: string;
  content_type: string | null;
}

/** Một việc sẽ chạy sau khi duyệt (`payload.planned_actions`, approval_preview.py). */
export interface PlannedAction {
  step_id: string;
  server: string;
  tool: string;
  conditional: boolean;
  arguments: Record<string, string>;
  /** `item`: người đứng tên của TỪNG mục (vd Monitor của ticket, `item_actor_pat`). */
  actor: "owner" | "approver" | "runner" | "service" | "item" | "unknown";
  actor_name: string;
  ticket: string;
  ticket_url: string;
  /** Tệp sẽ đính kèm (vd ảnh bằng chứng gửi lên Jira); vắng ⇒ việc không đính tệp. */
  preview_files?: PlannedPreviewFile[];
  /** Tên việc và các câu người duyệt đọc (approval_labels.json); vắng ⇒ việc chưa có nhãn. */
  label?: string;
  lines?: string[];
  /** Câu chính của việc (approval_text của bước → tiêu đề bước → câu của công cụ); "" hoặc vắng ⇒ phiếu cũ / chưa khai. */
  action_text?: string;
  /** Câu điều kiện của bước (approval_condition) khi bước có `conditional`; "" hoặc vắng ⇒ chưa khai. */
  condition_text?: string;
  /** Việc chưa khai nhãn: hiện hàng kỹ thuật cũ (có chủ ý, không im lặng). */
  unlabeled?: boolean;
  /** Việc chỉ chạy khi TỪ CHỐI phiếu này (on_reject_steps của bước duyệt): không thuộc danh sách khi Duyệt. */
  on_reject?: boolean;
}

/** Các câu người duyệt đọc của một việc (bỏ phần tử sai shape — dữ liệu từ payload phiếu). */
export function readerLinesOf(action: PlannedAction): string[] {
  return Array.isArray(action.lines) ? action.lines.filter((l): l is string => typeof l === "string" && l !== "") : [];
}

/** Câu chính của một việc: action_text → câu đọc được đầu tiên (phiếu cũ) → tên việc; "" ⇒ chưa có gì. */
export function actionTextOf(action: PlannedAction): string {
  const own = typeof action.action_text === "string" ? action.action_text.trim() : "";
  return own || readerLinesOf(action)[0] || (typeof action.label === "string" ? action.label : "");
}

/** Câu điều kiện đã khai của một việc ("" ⇒ chưa khai; panel tự chọn câu chung khi `conditional`). */
export function conditionTextOf(action: PlannedAction): string {
  return typeof action.condition_text === "string" ? action.condition_text.trim() : "";
}

/** Các dòng chi tiết đọc được dưới câu chính (bỏ dòng đã được dùng làm câu chính ở phiếu cũ). */
export function detailLinesOf(action: PlannedAction): string[] {
  const lines = readerLinesOf(action);
  const own = typeof action.action_text === "string" && action.action_text.trim() !== "";
  return !own && lines.length > 0 ? lines.slice(1) : lines;
}

export function plannedActionsOf(approval: Approval): PlannedAction[] {
  const raw = (approval.payload as { planned_actions?: unknown } | null | undefined)?.planned_actions;
  return Array.isArray(raw) ? (raw as PlannedAction[]) : [];
}

/** Tệp xem trước hợp lệ của một việc (bỏ phần tử sai shape — dữ liệu từ payload phiếu). */
export function previewFilesOf(action: PlannedAction): PlannedPreviewFile[] {
  const raw = action.preview_files;
  if (!Array.isArray(raw)) return [];
  return raw.filter((f): f is PlannedPreviewFile => !!f && typeof f === "object"
    && typeof f.file_id === "string" && f.file_id !== "" && typeof f.filename === "string");
}

/** Tệp của phiếu duyệt → nguồn xem trước / tải về chung (`FilePreviewButton`). */
export function approvalFileSource(approvalId: string, file: PlannedPreviewFile): PreviewSource {
  return blobSource(`approval-file:${approvalId}:${file.file_id}`, file.filename || file.file_id, file.content_type,
    (signal) => approvalsApi.approvalFileBlob(approvalId, file.file_id, signal));
}
