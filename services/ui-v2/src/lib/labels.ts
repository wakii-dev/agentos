/**
 * Nhãn tiếng Việt cho trạng thái (zero-jargon — spec R-3). Trả về text + token class
 * (semantic token, không raw palette — rules.md §3.7).
 */
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { enumLabel } from "@/lib/enumLabel";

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
const MSG = defineMessages({
  runQueued: { id: "misc.run-status.queued", defaultMessage: "Đang chờ", description: "Trạng thái ca làm: đang chờ (giá trị v2 queued)" },
  runPending: { id: "misc.run-status.pending", defaultMessage: "Chờ khởi động", description: "Trạng thái ca làm: chưa khởi động" },
  runRunning: { id: "misc.run-status.running", defaultMessage: "Đang chạy", description: "Trạng thái ca làm: đang chạy" },
  runAwaitingApproval: { id: "misc.run-status.awaiting-approval", defaultMessage: "Chờ duyệt", description: "Trạng thái ca làm: chờ quản lý duyệt" },
  runAwaitingLogin: { id: "misc.run-status.awaiting-login", defaultMessage: "Chờ đăng nhập", description: "Trạng thái ca làm: chờ người dùng đăng nhập" },
  runDegraded: { id: "misc.run-status.degraded", defaultMessage: "Dừng có lý do", description: "Trạng thái ca làm: dừng có lý do (degraded)" },
  runSucceeded: { id: "misc.run-status.succeeded", defaultMessage: "Hoàn thành", description: "Trạng thái ca làm: hoàn thành" },
  runPartial: { id: "misc.run-status.partially-failed", defaultMessage: "Xong một phần", description: "Trạng thái ca làm: xong nhưng có dòng chưa làm được" },
  runFailed: { id: "misc.run-status.failed", defaultMessage: "Lỗi", description: "Trạng thái ca làm: lỗi" },
  runCancelled: { id: "misc.run-status.cancelled", defaultMessage: "Đã hủy", description: "Trạng thái ca làm: đã hủy" },
  wfActive: { id: "misc.workflow-status.active", defaultMessage: "Đang hoạt động", description: "Trạng thái quy trình: đang hoạt động" },
  wfDraft: { id: "misc.workflow-status.draft", defaultMessage: "Bản nháp", description: "Trạng thái quy trình: bản nháp" },
  wfArchived: { id: "misc.workflow-status.archived", defaultMessage: "Đã lưu trữ", description: "Trạng thái quy trình: đã lưu trữ" },
  wfTested: { id: "misc.workflow-status.tested", defaultMessage: "Đã chạy thử", description: "Trạng thái quy trình: đã chạy thử, chưa phát hành" },
  wfPublished: { id: "misc.workflow-status.published", defaultMessage: "Đã phát hành", description: "Trạng thái quy trình: đã phát hành" },
  wfDeprecated: { id: "misc.workflow-status.deprecated", defaultMessage: "Ngừng sử dụng", description: "Trạng thái quy trình: ngừng sử dụng" },
  wfInactive: { id: "misc.workflow-status.inactive", defaultMessage: "Tạm dừng", description: "Trạng thái quy trình: tạm dừng" },
  typeText: { id: "misc.input-type.text", defaultMessage: "Chữ", description: "Kiểu dữ liệu input quy trình: chữ" },
  typeNumber: { id: "misc.input-type.number", defaultMessage: "Số", description: "Kiểu dữ liệu input: số" },
  typeInteger: { id: "misc.input-type.integer", defaultMessage: "Số nguyên", description: "Kiểu dữ liệu input: số nguyên" },
  typeDate: { id: "misc.input-type.date", defaultMessage: "Ngày", description: "Kiểu dữ liệu input: ngày" },
  typeDatetime: { id: "misc.input-type.datetime", defaultMessage: "Ngày giờ", description: "Kiểu dữ liệu input: ngày giờ" },
  typeEnum: { id: "misc.input-type.enum", defaultMessage: "Danh sách chọn", description: "Kiểu dữ liệu input: danh sách chọn" },
  typeBoolean: { id: "misc.input-type.boolean", defaultMessage: "Có/Không", description: "Kiểu dữ liệu input: có/không" },
  typeFile: { id: "misc.input-type.file", defaultMessage: "Tệp", description: "Kiểu dữ liệu input: một tệp" },
  typeFiles: { id: "misc.input-type.files", defaultMessage: "Nhiều tệp", description: "Kiểu dữ liệu input: nhiều tệp" },
  typeTable: { id: "misc.input-type.table", defaultMessage: "Bảng dữ liệu", description: "Kiểu dữ liệu input: bảng dữ liệu" },
  typeArray: { id: "misc.input-type.array", defaultMessage: "Danh sách", description: "Kiểu dữ liệu input: danh sách" },
  typeObject: { id: "misc.input-type.object", defaultMessage: "Đối tượng", description: "Kiểu dữ liệu input: đối tượng" },
  typeUnknown: { id: "misc.input-type.unknown", defaultMessage: "Dữ liệu", description: "Kiểu dữ liệu input không nhận ra" },
  progressSteps: {
    id: "misc.run-progress.with-steps",
    defaultMessage: "{status} — {done}/{total} bước đã xong. Quy trình này không có bảng số liệu; diễn biến từng bước ở mục Nhật ký bên dưới.",
    description: "Tóm tắt ca làm không có bảng số; {status} = nhãn trạng thái, {done}/{total} = số bước xong / tổng",
  },
  progressNoSteps: {
    id: "misc.run-progress.no-steps",
    defaultMessage: "{status}. Quy trình này không có bảng số liệu; diễn biến từng bước ở mục Nhật ký bên dưới.",
    description: "Tóm tắt ca làm không có bảng số và chưa có bước; {status} = nhãn trạng thái",
  },
});

const INFO = "bg-status-info-bg text-status-info";
const WARN = "bg-status-warn-bg text-status-warn";
const OK = "bg-status-ok-bg text-status-ok";
const ERR = "bg-status-err-bg text-status-err";

/** Bảng giữ DESCRIPTOR — dịch lúc gọi `runStatusLabel` (không gọi `t()` lúc nạp module). */
const RUN_STATUS: Record<string, { text: MessageDescriptor; cls: string }> = {
  queued: { text: MSG.runQueued, cls: INFO },
  pending: { text: MSG.runPending, cls: INFO },
  running: { text: MSG.runRunning, cls: INFO },
  awaiting_approval: { text: MSG.runAwaitingApproval, cls: WARN },
  awaiting_login: { text: MSG.runAwaitingLogin, cls: WARN },
  degraded: { text: MSG.runDegraded, cls: WARN },
  succeeded: { text: MSG.runSucceeded, cls: OK },
  // Xong việc nhưng có dòng chưa làm được (map `on_item_error=collect`) — cảnh
  // báo, không phải lỗi: kết quả vẫn có, từng dòng lỗi có lý do.
  partially_failed: { text: MSG.runPartial, cls: WARN },
  success: { text: MSG.runSucceeded, cls: OK },
  failed: { text: MSG.runFailed, cls: ERR },
  cancelled: { text: MSG.runCancelled, cls: WARN },
};

/**
 * Ca làm đã ĐỖ chờ một người — chưa xong, và tự chạy tiếp khi người đó hành động.
 * Phản chiếu `ai/chat_card_schema.py::PARKED_RUN_PHASES`: `awaiting_approval` chờ
 * quản lý duyệt, `awaiting_login` chờ chính người mà ca làm chạy hộ đăng nhập
 * (v3-teach-byot O-5). Là một TẬP, không phải so một giá trị, nên một trạng thái
 * đỗ mới chỉ cần thêm ở đúng một chỗ.
 */
export const PARKED_RUN_STATUSES: readonly string[] = ["awaiting_approval", "awaiting_login"];

/**
 * Chưa khởi động (`pending`) HOẶC đã đỗ chờ người ⇒ thuộc tab "Đang chờ". Gửi thẳng làm `status=` cho
 * `GET /v2/runs`, nên CHỈ chứa giá trị hợp lệ của `runs.status` (`queued` không phải trạng thái của
 * ca làm ⇒ server trả 422 cả tab).
 */
export const WAITING_RUN_STATUSES: readonly string[] = ["pending", ...PARKED_RUN_STATUSES];

/** `true` khi ca làm đang chờ (chưa khởi động hoặc đỗ chờ người). */
export function isWaitingRunStatus(status: string | null | undefined): boolean {
  return !!status && WAITING_RUN_STATUSES.includes(status);
}

export function runStatusLabel(status: string | null | undefined): StatusLabel {
  if (!status) return { text: "—", cls: "bg-line-soft text-muted" };
  const hit = RUN_STATUS[status];
  return hit ? { text: t(hit.text), cls: hit.cls } : { text: status, cls: "bg-line-soft text-muted" };
}

const WORKFLOW_STATUS: Record<string, MessageDescriptor> = {
  active: MSG.wfActive,
  draft: MSG.wfDraft,
  archived: MSG.wfArchived,
  inactive: MSG.wfInactive,
  // Vốn từ vòng đời thật của `workflows.status` (migrations/_status_vocab.py): draft·tested·published·deprecated·archived.
  tested: MSG.wfTested,
  published: MSG.wfPublished,
  deprecated: MSG.wfDeprecated,
};
const INPUT_TYPE: Record<string, MessageDescriptor> = {
  "": MSG.typeText,
  text: MSG.typeText,
  string: MSG.typeText,
  number: MSG.typeNumber,
  integer: MSG.typeInteger,
  date: MSG.typeDate,
  datetime: MSG.typeDatetime,
  enum: MSG.typeEnum,
  boolean: MSG.typeBoolean,
  file: MSG.typeFile,
  "file[]": MSG.typeFiles,
  table: MSG.typeTable,
  array: MSG.typeArray,
  object: MSG.typeObject,
};

/**
 * Nhãn kiểu dữ liệu của một input quy trình (spec run-form-options-datepicker R-5) — một
 * bảng dùng chung cho trang chi tiết và form chạy, không in chuỗi máy (`file[]`). Có nguồn
 * lựa chọn (`hasChoices`) ⇒ "Danh sách chọn" bất kể `type`; kiểu lạ ⇒ "Dữ liệu".
 */
export function inputTypeLabel(type: string | null | undefined, opts?: { hasChoices?: boolean }): string {
  if (opts?.hasChoices === true) return t(MSG.typeEnum);
  return t(INPUT_TYPE[(type ?? "").trim().toLowerCase()] ?? MSG.typeUnknown);
}

/**
 * Câu cho thẻ "Tóm tắt kết quả" khi quy trình không có bảng số (vd phân quyền Jira /
 * Confluence — spec mcp-aegis-jira-confluence R-13): trạng thái + số bước đã xong, đếm từ
 * chính `steps` của ca làm (không suy đoán kết quả nghiệp vụ).
 */
export function runProgressNote(statusText: string, steps: readonly { status: string | null }[]): string {
  const done = steps.filter((s) => s.status === "succeeded").length;
  if (steps.length === 0) return t(MSG.progressNoSteps, { status: statusText });
  return t(MSG.progressSteps, { status: statusText, done, total: steps.length });
}

export function workflowStatusLabel(status: string | null | undefined): string {
  // enumLabel: trạng thái lạ ⇒ mã đã làm đẹp, không in chuỗi máy thô và không ném lỗi.
  return enumLabel(WORKFLOW_STATUS, status, "WORKFLOW_STATUS");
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
