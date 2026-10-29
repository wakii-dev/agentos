/**
 * Nhãn tiếng Việt cho trạng thái (zero-jargon — spec R-3). Trả về text + token class
 * (semantic token, không raw palette — rules.md §3.7).
 */
export interface StatusLabel {
  text: string;
  /** class nền + chữ theo semantic token */
  cls: string;
}

/**
 * Nhãn trạng thái ca làm. Phủ ĐỦ vốn từ `runs.status` của hợp đồng
 * (`contracts/openapi/agentos-core.yaml` → `RunStatus`, sinh từ
 * `migrations/_status_vocab.py`) — thiếu một giá trị thì Badge hiện nguyên chuỗi
 * máy (`awaiting_login`) cho người dùng cuối. `labels.test.ts` đọc client sinh ra
 * và đỏ nếu hợp đồng thêm trạng thái mà bảng này không học theo.
 *
 * `queued` / `success` là giá trị v2 còn sót trong dữ liệu cũ — giữ để hàng ETL
 * không hiện chuỗi thô, KHÔNG phải vốn từ v3.
 */
const RUN_STATUS: Record<string, StatusLabel> = {
  queued: { text: "Đang chờ", cls: "bg-status-info-bg text-status-info" },
  pending: { text: "Chờ khởi động", cls: "bg-status-info-bg text-status-info" },
  running: { text: "Đang chạy", cls: "bg-status-info-bg text-status-info" },
  awaiting_approval: { text: "Chờ duyệt", cls: "bg-status-warn-bg text-status-warn" },
  awaiting_login: { text: "Chờ đăng nhập", cls: "bg-status-warn-bg text-status-warn" },
  degraded: { text: "Dừng có lý do", cls: "bg-status-warn-bg text-status-warn" },
  succeeded: { text: "Hoàn thành", cls: "bg-status-ok-bg text-status-ok" },
  // Xong việc nhưng có dòng chưa làm được (map `on_item_error=collect`) — cảnh
  // báo, không phải lỗi: kết quả vẫn có, từng dòng lỗi có lý do.
  partially_failed: { text: "Xong một phần", cls: "bg-status-warn-bg text-status-warn" },
  success: { text: "Hoàn thành", cls: "bg-status-ok-bg text-status-ok" },
  failed: { text: "Lỗi", cls: "bg-status-err-bg text-status-err" },
  cancelled: { text: "Đã hủy", cls: "bg-status-warn-bg text-status-warn" },
};

/**
 * Ca làm đã ĐỖ chờ một người — chưa xong, và tự chạy tiếp khi người đó hành động.
 * Phản chiếu `ai/chat_card_schema.py::PARKED_RUN_PHASES`: `awaiting_approval` chờ
 * quản lý duyệt, `awaiting_login` chờ chính người mà ca làm chạy hộ đăng nhập
 * (v3-teach-byot O-5). Là một TẬP, không phải so một giá trị, nên một trạng thái
 * đỗ mới chỉ cần thêm ở đúng một chỗ.
 */
export const PARKED_RUN_STATUSES: readonly string[] = ["awaiting_approval", "awaiting_login"];

/** Chưa khởi động (`pending`/`queued`) HOẶC đã đỗ chờ người ⇒ thuộc tab "Đang chờ". */
export const WAITING_RUN_STATUSES: readonly string[] = ["pending", "queued", ...PARKED_RUN_STATUSES];

/** `true` khi ca làm đang chờ (chưa khởi động hoặc đỗ chờ người). */
export function isWaitingRunStatus(status: string | null | undefined): boolean {
  return !!status && WAITING_RUN_STATUSES.includes(status);
}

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
const INPUT_TYPE: Record<string, string> = {
  "": "Chữ",
  text: "Chữ",
  string: "Chữ",
  number: "Số",
  integer: "Số nguyên",
  date: "Ngày",
  datetime: "Ngày giờ",
  enum: "Danh sách chọn",
  boolean: "Có/Không",
  file: "Tệp",
  "file[]": "Nhiều tệp",
  table: "Bảng dữ liệu",
  array: "Danh sách",
  object: "Đối tượng",
};

/**
 * Nhãn kiểu dữ liệu của một input quy trình (spec run-form-options-datepicker R-5) — một
 * bảng dùng chung cho trang chi tiết và form chạy, không in chuỗi máy (`file[]`). Có nguồn
 * lựa chọn (`hasChoices`) ⇒ "Danh sách chọn" bất kể `type`; kiểu lạ ⇒ "Dữ liệu".
 */
export function inputTypeLabel(type: string | null | undefined, opts?: { hasChoices?: boolean }): string {
  if (opts?.hasChoices === true) return "Danh sách chọn";
  return INPUT_TYPE[(type ?? "").trim().toLowerCase()] ?? "Dữ liệu";
}

/**
 * Câu cho thẻ "Tóm tắt kết quả" khi quy trình không có bảng số (vd phân quyền Jira /
 * Confluence — spec mcp-aegis-jira-confluence R-13): trạng thái + số bước đã xong, đếm từ
 * chính `steps` của ca làm (không suy đoán kết quả nghiệp vụ).
 */
export function runProgressNote(statusText: string, steps: readonly { status: string | null }[]): string {
  const done = steps.filter((s) => s.status === "succeeded").length;
  const progress = steps.length > 0 ? ` — ${done}/${steps.length} bước đã xong` : "";
  return `${statusText}${progress}. Quy trình này không có bảng số liệu; diễn biến từng bước ở mục Nhật ký bên dưới.`;
}

export function workflowStatusLabel(status: string | null | undefined): string {
  if (!status) return "—";
  return WORKFLOW_STATUS[status] ?? status;
}

/**
 * Tiền tố MÁY mà runtime gắn vào thông điệp lỗi để truy vết, không dành cho người đọc:
 * `[<op>:<kind>] ` (`services/runtime/operation_errors.py`, vd `[?:fetch] `) và tên lớp
 * ngoại lệ Python (`McpCallActivityError: `).
 */
const MACHINE_PREFIX = /^\s*(?:\[[^\]\s]*:[^\]\s]*\]|[A-Za-z_][\w.]*(?:Error|Exception):)\s*/;

/**
 * Câu cho người đọc từ thông điệp lỗi / trạng thái của ca làm hay của một bước: bỏ các
 * tiền tố máy ở đầu, GIỮ nguyên văn phần còn lại (không viết lại nghĩa — câu do backend
 * soạn). Bỏ xong mà rỗng ⇒ trả lại nguyên văn (không nuốt thông điệp).
 */
export function readableRunMessage(text: string | null | undefined): string {
  const raw = (text ?? "").trim();
  let out = raw;
  for (let prev = ""; prev !== out; ) {
    prev = out;
    out = out.replace(MACHINE_PREFIX, "");
  }
  return out || raw;
}

/**
 * Nhãn của một trường người dùng nhập (việc chờ, biểu mẫu): `label` nếu có, lùi về `name`.
 * Producer gửi JSON tự do nên cả hai có thể vắng hoặc không phải chuỗi ⇒ trả `""` (nơi gọi
 * coi đó là "không phải ô nhập"), KHÔNG BAO GIỜ in ra `undefined` / `null`.
 */
export function fieldLabel(field: { name?: unknown; label?: unknown }): string {
  for (const v of [field.label, field.name]) {
    if (typeof v === "string" && v.trim()) return v.trim();
  }
  return "";
}
