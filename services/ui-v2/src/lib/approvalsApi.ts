/**
 * Typed API + nhãn tiếng Việt cho hai bề mặt "người làm" của v3:
 *   • **Phiếu duyệt** (`/approvals`, `/approvals/{id}/decide`) — màn `pages/Approvals.tsx`
 *   • **Việc chờ tôi** (`/tasks/pending`, `/tasks/{id}/complete`) — màn `pages/Tasks.tsx`
 *
 * Hai nhóm route này ở cùng một file vì chúng là cùng một miền (việc đang chờ một
 * CON NGƯỜI xử lý — human-in-the-loop), và vì lát việc P-8B chỉ được tạo
 * `lib/approvalsApi.ts` + `lib/auditApi.ts`. Nếu sau này nhóm human-task phình ra
 * (claim/patch/delete của `/inbox/tasks`) thì tách `lib/tasksApi.ts` — xem handoff.
 *
 * Cùng quy ước với `lib/guardApi.ts` / `lib/kbApi.ts`: route đăng ký THẲNG trên API
 * app, KHÔNG có prefix `/api` (ingress strip — rules.md §5.6), nên FE gọi
 * `<BASE>` + `/approvals/...`. Mọi page/component gọi qua đây (rules.md §3.7: cấm
 * raw fetch ngoài lib).
 */
import { ApiError, call, isPermissionDenied, noPermissionMessage, qs } from "@/lib/http";
import { filtersToQuery, type ApprovalFacets, type ApprovalFilters, type ApprovalSort } from "@/lib/approvalFilters";
import { t, type MessageDescriptor } from "@/lib/i18n";
import type { StatusLabel } from "@/lib/labels";
import { APPROVALS_API_MSG as M } from "@/lib/approvalsApi.messages";
import { isPlainObject } from "@/lib/approvalEgress";

// ── Phiếu duyệt ────────────────────────────────────────────────────────────

/** `cancelled` = lượt chạy đã kết thúc trước khi có người quyết định (#2111). */
export type ApprovalStatus = "pending" | "approved" | "rejected" | "cancelled";

/** Phần `payload` tự do của phiếu (do bước workflow sinh ra — mọi field đều optional). */
export interface ApprovalPayload {
  title?: string;
  summary?: string;
  why?: string;
  template?: string;
  submittedBy?: string;
  deadline?: string;
  risk?: "low" | "med" | "high";
  evidence_uri?: string;
  ai_summary?: { text: string; fallback?: boolean; model?: string };
  /** Những lần GHI ra hãng ngoài mà phiếu này cho phép (spec mcp-external-gateway R-6/R-7). */
  egress_bindings?: unknown;
  /** Thông tin ticket chỉ-đọc hiện trên phiếu (spec ams-w1-02-approval-ticket-view R-1). */
  ticket_view?: unknown;
  [key: string]: unknown;
}

/** Ai đọc được nội dung sắp gửi + đọc `payload.egress_bindings`: `lib/approvalEgress.ts`. */
export {
  EGRESS_AUDIENCE_LABELS,
  EXTERNAL_CONTENT_HINT,
  EXTERNAL_CONTENT_LABEL,
  egressBindingsOf,
  isPlainObject,
  shortContentHash,
  type EgressAudience,
  type EgressBinding,
} from "@/lib/approvalEgress";

/**
 * Thời điểm phiếu hiện trước người duyệt: `surfaced_at` (phiếu được giữ và đẩy lên, #2259
 * D-2) ‖ `created_at` — cùng khoá server sắp danh sách.
 */
export function shownAtOf(approval: Pick<Approval, "surfaced_at" | "created_at">): string | null {
  return approval.surfaced_at || approval.created_at || null;
}

/** Một chữ ký đã thu được (quorum nhiều người duyệt). */
export interface ApprovalSignature {
  by?: string;
  status?: string;
  comment?: string | null;
  at?: string;
}

/**
 * Một phiếu duyệt — khớp `store.list_approvals` → `_approval_view`
 * (`services/runtime/store.py:714`, `:796`). `payload` do `_row(json_cols=…)` sinh
 * ra từ cột `payload_json` (key bỏ hậu tố `_json`).
 */
export interface Approval {
  approval_id: string;
  run_id: string;
  step_id: string;
  approver_role?: string | null;
  status: ApprovalStatus | string;
  payload?: ApprovalPayload | null;
  comment?: string | null;
  decided_by?: string | null;
  decided_at?: string | null;
  created_at?: string | null;
  /**
   * Lần cuối phiếu được đưa lại trước người duyệt (cột `approvals.surfaced_at`, #2259 D-2:
   * phiếu được giữ và đẩy lên đầu). `null` ⇒ dùng `created_at`; danh sách server sắp theo
   * `COALESCE(surfaced_at, created_at) DESC`.
   */
  surfaced_at?: string | null;
  /** Số người đã duyệt (phân biệt) — quorum. */
  approvals?: number;
  /** Số người duyệt cần có để phiếu thành terminal (≥1). */
  required?: number;
  required_approvers?: number;
  /** Vượt ngưỡng số tiền ⇒ phải cấp cao xem. */
  escalated?: boolean;
  amount?: number | null;
  signatures?: ApprovalSignature[];
  terminal?: boolean;
  /**
   * R-21 (ams-w1): `false` khi phiếu hiện cho người giữ vai trò được xem (`visible_to_roles`)
   * nhưng KHÔNG phải người duyệt — hộp chỉ xem, không có nút quyết định. Vắng = duyệt
   * được như cũ (backend decide gate vẫn là nguồn chạn cuối cùng).
   */
  can_decide?: boolean;
  /** Lý do backend viết vì sao phiếu này chỉ xem (hiện khi `can_decide === false`). */
  decide_blocked_reason?: string | null;
  /** Chặn quét lại của TICKET sau lần từ chối (spec approvals-rejected-block-failed-runs R-2); vắng ⇒ không hiện gì. */
  scan_block?: ApprovalScanBlock | null;
  expires_at?: string | null; expiring_soon?: boolean; // hạn duyệt (approvals-pagination-expiry)
  cancel_reason?: "expired" | "run_ended" | null;
}

/** `scan_block` của `GET /approvals` — cấp ticket: mọi phiếu bị từ chối của cùng ticket mang cùng nhãn. */
export interface ApprovalScanBlock {
  status: "active" | "released";
  item_key: string;
  blocked_at: string;
  /** Nút «Cho quét lại» chỉ hiện khi `true` (server quyết; luôn `false` khi đã `released`). */
  can_release: boolean;
  released_by?: string;
  released_at?: string;
}

/** Chữ do chính phiếu mang (`payload.title`, rồi `payload.summary`); `null` khi không có. */
export function approvalOwnTitle(approval: Approval): string | null {
  for (const v of [approval.payload?.title, approval.payload?.summary]) {
    if (typeof v === "string" && v.trim()) return v.trim();
  }
  return null;
}

/**
 * Tiêu đề người đọc được của MỌI phiếu (spec mcp-aegis-jira-confluence R-13): chữ của phiếu,
 * else tên quy trình (`workflowName`, do nơi gọi nạp từ ca làm) + "— cần anh/chị duyệt",
 * else một câu chung. KHÔNG BAO GIỜ là mã bước (`s03_approval`) — đó là mã máy.
 */
export function approvalTitle(approval: Approval, workflowName?: string | null): string {
  const own = approvalOwnTitle(approval);
  if (own) return own;
  const name = (workflowName ?? "").trim();
  return name ? t(M.titleWithName, { name }) : t(M.titleGeneric);
}

/**
 * Độ dài tối thiểu của ghi chú khi TỪ CHỐI (ADR-0104, thay một phần ADR-0002): Đồng ý không
 * cần ghi chú; Từ chối phải nói rõ vì sao. Ghi chú chỉ lưu ở nhật ký duyệt, không đăng lên Jira.
 */
export const REASON_NOTE_MIN = 10;

/** Kết quả `POST /approvals/{id}/scan-block/release`. */
export interface ReleaseScanBlockResult {
  status: "released";
  released_by: string;
  released_at: string;
}

/** Ghi chú của «Cho quét lại»: tối đa 500 ký tự sau trim (khớp backend; quá ⇒ 422). */
export const SCAN_BLOCK_NOTE_MAX = 500;

export interface ApprovalDecisionBody {
  status: "approved" | "rejected";
  comment?: string;
  /** Ghi chú của người duyệt — chỉ gửi khi có chữ (ADR-0104). Backend vẫn nhận
   *  `reason_category` (tuỳ chọn) để tương thích, FE không gửi nữa. */
  reason_note?: string;
  /** Ô người duyệt đã sửa (R-10) — chỉ khi Đồng ý; hợp đồng ở `lib/approvalAmendments.ts`. */
  amendments?: Record<string, string>;
  /** Ô điền sẵn để nguyên (approval-card-prefill R-8). */ prefilled?: string[];
}

/**
 * Kết quả `POST /approvals/{id}/decide` — backend trả **hai hình dạng** (xem
 * handoff §2.2): chưa đủ quorum (`status:"pending"` + `approvals`/`required`) hoặc
 * đã terminal (view đầy đủ của phiếu + `terminal:true`, hoặc payload của đường
 * re-delivery). Dùng `isQuorumPending()` để phân biệt — nếu không, một phiếu còn
 * chờ người thứ hai sẽ bị báo nhầm là "đã duyệt".
 */
export interface ApprovalDecisionResult {
  approval_id?: string;
  status?: string;
  approvals?: number;
  required?: number;
  escalated?: boolean;
  /** Cờ CHỐT: lần quyết định này có làm phiếu thành terminal (và resume run) hay không. */
  terminal?: boolean;
  /** Trạng thái hàng (đã xong chưa) — khác `terminal` (cờ gating tín hiệu). */
  settled?: boolean;
  decided_by?: string | null;
  comment?: string | null;
}

/** Quyết định đã ghi nhưng CHƯA đủ quorum ⇒ run chưa chạy tiếp. */
export function isQuorumPending(result: ApprovalDecisionResult): boolean {
  return result.status === "pending";
}

/** Số người duyệt còn thiếu (≥0) khi chưa đủ quorum. */
export function quorumRemaining(result: ApprovalDecisionResult): number {
  return Math.max(0, (result.required ?? 1) - (result.approvals ?? 0));
}

interface LabelDef {
  message: MessageDescriptor;
  cls: string;
}

/** Bảng giữ DESCRIPTOR — dịch lúc gọi (không gọi `t()` lúc nạp module). */
const APPROVAL_STATUS: Record<string, LabelDef> = {
  pending: { message: M.statusPending, cls: "bg-status-warn-bg text-status-warn" },
  approved: { message: M.statusApproved, cls: "bg-status-ok-bg text-status-ok" },
  rejected: { message: M.statusRejected, cls: "bg-status-err-bg text-status-err" },
  cancelled: { message: M.statusCancelled, cls: "bg-line-soft text-muted" },
};

export function approvalStatusLabel(status: string | null | undefined): StatusLabel {
  if (!status) return { text: "—", cls: "bg-line-soft text-muted" };
  const def = APPROVAL_STATUS[status];
  return def ? { text: t(def.message), cls: def.cls } : { text: status, cls: "bg-line-soft text-muted" };
}

const RISK_LABELS: Record<string, LabelDef> = {
  low: { message: M.riskLow, cls: "bg-status-ok-bg text-status-ok" },
  med: { message: M.riskMed, cls: "bg-status-warn-bg text-status-warn" },
  high: { message: M.riskHigh, cls: "bg-status-err-bg text-status-err" },
};

/** Huy hiệu mức rủi ro của phiếu; mức lạ/không có ⇒ `undefined` (không hiện). */
export function riskLabel(risk: string | null | undefined): StatusLabel | undefined {
  const def = risk ? RISK_LABELS[risk] : undefined;
  return def ? { text: t(def.message), cls: def.cls } : undefined;
}

// ── Lỗi: bóc problem detail RFC 9457 ──────────────────────────────────────

/** Thân lỗi canonical của API (`services/api/error_handlers.build_problem_dict`). */
interface ProblemDetail {
  code?: string;
  detail?: string;
  resolution?: { detail?: string } | null;
  /** Extension RFC 9457 §3.1 — vd `reason: "self_approval_forbidden"`. */
  reason?: string;
  title?: string;
}

function problemOf(error: unknown): ProblemDetail | null {
  if (!(error instanceof ApiError)) return null;
  try {
    const body = JSON.parse(error.body) as ProblemDetail & { detail?: unknown };
    // Lỗi legacy (`HTTPException(404, "approval not found")`) có `detail` là chuỗi
    // hoặc object không theo schema — chỉ nhận khi `detail` là chuỗi.
    if (body && typeof body === "object") {
      return { ...body, detail: typeof body.detail === "string" ? body.detail : undefined };
    }
  } catch {
    return null;
  }
  return null;
}

/**
 * Đúng cái lỗi "tự duyệt việc của mình" (TD-0465): 403 + `code` canonical, hoặc
 * extension `reason`. Kiểm CẢ HAI vì `reason` là extension (`setdefault`) nên về
 * nguyên tắc có thể vắng, còn `code` thì luôn có.
 */
export function isSelfApprovalError(error: unknown): boolean {
  if (!(error instanceof ApiError) || error.status !== 403) return false;
  const problem = problemOf(error);
  return problem?.code === "APPROVAL_SELF_DECISION" || problem?.reason === "self_approval_forbidden";
}

/**
 * Chữ do backend viết cho NGƯỜI DÙNG — chỉ lấy từ problem **canonical** (có `code`,
 * tức đã qua `error_registry` nên `detail`/`resolution` là tiếng Việt an toàn).
 *
 * Vì sao chặn ở `code`: lỗi legacy (`HTTPException(403, "run belongs to another
 * user")`) trả `{"detail": …}` với chữ tiếng Anh/nội bộ. Hiện thẳng chuỗi đó là
 * vừa khó hiểu vừa rò chi tiết nội bộ, nên những lỗi ấy dùng câu tiếng Việt của FE.
 */
function serverMessage(problem: ProblemDetail | null): string {
  if (!problem?.code) return "";
  return [problem.detail, problem.resolution?.detail].filter(Boolean).join(" ");
}

/** Lời canonical của backend cho lỗi GHI (rỗng khi lỗi legacy) — cùng luật `serverMessage`; dùng cho tab Chạy lỗi / Cho quét lại. */
export function problemMessageOf(error: unknown): string {
  return serverMessage(problemOf(error));
}

/**
 * Thông điệp tiếng Việt cho lỗi khi quyết định phiếu. Ưu tiên lời backend đã viết
 * (backend là nơi DUY NHẤT biết vì sao bị chặn — FE chỉ hiện lại, không tự diễn
 * giải), fallback khi không bóc được hoặc khi lỗi là legacy.
 */
export function approvalErrorMessage(error: unknown): string {
  // Cổng quyền ⇒ câu chung (R-5/D-6), trước `fromServer` để không hiện `detail` của cổng.
  if (isPermissionDenied(error)) return noPermissionMessage();
  const fromServer = serverMessage(problemOf(error));
  if (isSelfApprovalError(error)) {
    return fromServer || t(M.errSelfApproval);
  }
  if (!(error instanceof ApiError)) return t(M.errRetry);
  if (error.status === 403) return fromServer || t(M.errNoDecide);
  if (error.status === 404) return t(M.errNotFound);
  if (error.status === 503) return fromServer || t(M.errRedelivery);
  return fromServer || t(M.errRetry);
}

/**
 * Thông điệp cho lỗi TẢI danh sách (GET phiếu / việc chờ). Khác `approvalErrorMessage` /
 * `taskErrorMessage` (lỗi khi GHI quyết định / gửi việc): lỗi đọc không được nói về một
 * quyết định hay một lần gửi chưa từng xảy ra (#1657). Lời canonical của backend vẫn được ưu tiên.
 */
export function listLoadErrorMessage(error: unknown): string {
  if (isPermissionDenied(error) || (error instanceof ApiError && error.status === 403)) {
    return noPermissionMessage();
  }
  return serverMessage(problemOf(error)) || t(M.listLoadError);
}

export const approvalsApi = {
  /** `GET /approvals?status=&…bộ lọc` — mảng phẳng, mới nhất trước; lọc ở server (spec approvals-filter). */
  list(status?: ApprovalStatus | string, filters?: ApprovalFilters, sort?: ApprovalSort): Promise<Approval[]> {
    return call(`/approvals${qs({ status, ...(filters ? filtersToQuery(filters) : {}), sort })}`);
  },
  /** `GET /approvals/facets?status=` — giá trị có thật cho option bộ lọc; không áp bộ lọc hiện tại. */
  facets(status?: ApprovalStatus | string): Promise<ApprovalFacets> {
    return call(`/approvals/facets${qs({ status })}`);
  },

  /** `POST /approvals/{id}/decide` — xem `ApprovalDecisionResult` về hai hình dạng trả về. */
  decide(approvalId: string, body: ApprovalDecisionBody): Promise<ApprovalDecisionResult> {
    return call(`/approvals/${encodeURIComponent(approvalId)}/decide`, { method: "POST", body });
  },

  /** `POST /approvals/{id}/scan-block/release` — «Cho quét lại»: chỉ mở chặn của ticket, không chạy ngay (OQ-5); `note` tuỳ chọn. */
  releaseScanBlock(approvalId: string, note?: string): Promise<ReleaseScanBlockResult> {
    const text = (note ?? "").trim();
    return call(`/approvals/${encodeURIComponent(approvalId)}/scan-block/release`, {
      method: "POST",
      body: text ? { note: text } : {},
    });
  },

  /**
   * `GET /approvals/{id}/files/{file_id}` — nội dung một tệp sẽ đính kèm khi duyệt
   * (`PlannedAction.preview_files`, spec run-form-inputs-image-preview R-6). Server chỉ trả tệp
   * thuộc phiếu đó cho người được xem/duyệt phiếu.
   */
  approvalFileBlob(approvalId: string, fileId: string, signal?: AbortSignal): Promise<Blob> {
    return call<Blob>(`/approvals/${encodeURIComponent(approvalId)}/files/${encodeURIComponent(fileId)}`, { signal });
  },
};

// ── Việc chờ tôi (human task) ──────────────────────────────────────────────

/**
 * Một trường người dùng phải nhập (hoặc chỉ để xem) khi hoàn thành việc.
 *
 * Hai hình dạng THẬT đang có ở producer — mọi khoá đều optional vì vậy:
 *   • `{name, label, type, required}` — việc hỏi người dùng (OTP, mật khẩu).
 *   • `{name, type: "string", value}` — con trỏ ngữ cảnh do
 *     `services/runtime/issues/notify.py:75` ghi (issue_id / workflow_id / step_id),
 *     KHÔNG có `label`, có `value` sẵn.
 * ⇒ FE lùi về `name` khi thiếu `label`, và điền sẵn `value` nếu có (bản v2 bỏ
 *   `value` nên ba trường con trỏ hiện ra là ba ô trống không rõ nghĩa).
 */
export interface HumanTaskField {
  name: string;
  label?: string;
  type?: "text" | "password" | "number" | "string" | string;
  required?: boolean;
  /** Giá trị producer gửi kèm (con trỏ ngữ cảnh) — dùng làm giá trị ban đầu. */
  value?: string | number | null;
  /**
   * `type:"session_login"` (`runtime/session_resume._login_task_fields`): KHÔNG phải ô nhập
   * mà là đích của việc cần làm — vd `/my-connections` cho một lần chờ đăng ký PAT.
   */
  target_url?: string | null;
}

/**
 * Một việc đang chờ người làm — khớp `human_tasks` qua `routes_tasks.list_pending_tasks`.
 * ⚠ v3 dùng `skill_id` (ADR-0058: nhân viên v2 → worker/skill); bản v2 của màn này đọc
 * id nhân viên cũ — field đó không còn.
 */
export interface HumanTask {
  id: string;
  task_type: string;
  title: string;
  description?: string | null;
  input_fields?: HumanTaskField[] | null;
  status: string;
  skill_id?: string | null;
  recording_id?: string | null;
  step_seq?: number | null;
  created_at?: string | null;
  expires_at?: string | null;
  /**
   * Hệ thống nguồn của việc (`human_tasks.source_system`); lần chờ đăng ký PAT mang
   * `mcp-pat:<hệ thống>` (`runtime/tools/mcp_person_pat.WAIT_SOURCE_PREFIX`). Tuỳ chọn:
   * thiếu ⇒ nút vẫn dẫn tới đúng trang, chỉ không chọn sẵn hệ thống.
   */
  source_system?: string | null;
}

const TASK_TYPE_LABELS: Record<string, MessageDescriptor> = {
  otp: M.taskOtp,
  credential: M.taskCredential,
  captcha: M.taskCaptcha,
  confirm: M.taskConfirm,
  input: M.taskInput,
  // `runtime/session_resume.LOGIN_TASK_TYPE`: chờ đăng nhập cổng nguồn HOẶC đăng ký PAT.
  login_required: M.taskLogin,
  // `runtime/ai/chat_confirm.TASK_TYPE`: kế hoạch chờ người dùng bấm xác nhận trong trò chuyện.
  chat_confirm: M.taskChatConfirm,
};

/**
 * Các ô người dùng nhập của một việc: chỉ phần tử có `name` (khoá của `response_data`).
 * Phần tử không có `name` là DỮ LIỆU của producer, không phải ô nhập — vd `chat_confirm`
 * cất cả kế hoạch `{plan_hash, turn_id, kind, target, params}` trong `input_fields`
 * (`runtime/ai/chat_confirm._payload`); dựng ô cho nó là ô nhãn "undefined".
 */
export function taskInputFields(task: HumanTask): HumanTaskField[] {
  const raw: unknown = task.input_fields;
  if (!Array.isArray(raw)) return [];
  return raw.filter(
    (f): f is HumanTaskField => isPlainObject(f) && typeof f.name === "string" && f.name.trim() !== "",
  );
}

/** Tiền tố `source_system` của một lần chờ đăng ký PAT (`mcp_person_pat.WAIT_SOURCE_PREFIX`). */
export const PAT_WAIT_PREFIX = "mcp-pat:";

/** Việc chỉ cần MỘT hành động trong Portal (không có gì để gõ): đi tới `to`. */
export interface TaskAction {
  /** Đường dẫn trong app (đã kèm `?system=` khi là chờ đăng ký PAT). */
  to: string;
  /** Hệ thống cần đăng ký PAT (`jira`, `confluence` …), `null` khi không phải chờ PAT. */
  system: string | null;
}

/**
 * Việc có trường `session_login` trỏ tới một trang TRONG Portal (đường dẫn `/...`) là một
 * việc-hành-động, không phải form: người dùng làm ở trang đó (vd đăng ký PAT ở "Kết nối
 * của tôi") và ca làm tự chạy tiếp. Suy ra từ DỮ LIỆU của việc (trường + `source_system`),
 * không theo tên hệ thống — mọi `mcp-pat:<hệ thống>` đi cùng một đường.
 * `null` ⇒ giữ form như cũ (vd đích là cổng ngoài, hoặc việc OTP/nhập liệu).
 */
export function taskAction(task: HumanTask): TaskAction | null {
  const field = (task.input_fields ?? []).find((f) => f.type === "session_login");
  const target = (field?.target_url ?? "").trim();
  if (!target.startsWith("/") || target.startsWith("//")) return null;
  const source = task.source_system ?? "";
  const system = source.startsWith(PAT_WAIT_PREFIX) ? source.slice(PAT_WAIT_PREFIX.length).trim() || null : null;
  if (!system) return { to: target, system: null };
  const [path, query = ""] = target.split("?", 2);
  const params = new URLSearchParams(query);
  params.set("system", system);
  return { to: `${path}?${params.toString()}`, system };
}

/** Nhãn tiếng Việt của loại việc; loại lạ thì hiện nguyên key (không bịa nghĩa). */
export function taskTypeLabel(taskType: string | null | undefined): string {
  if (!taskType) return "—";
  const msg = TASK_TYPE_LABELS[taskType];
  return msg ? t(msg) : taskType;
}

/** Thông điệp tiếng Việt khi hoàn thành việc thất bại. */
export function taskErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return t(M.taskErrRetry);
  if (error.status === 400) return t(M.taskErrNotPending);
  if (error.status === 404) return t(M.taskErrNotFound);
  if (isPermissionDenied(error)) return noPermissionMessage();
  if (error.status === 403) return t(M.taskErrNoManage);
  return serverMessage(problemOf(error)) || t(M.taskErrRetry);
}

export const humanTasksApi = {
  /** `GET /tasks/pending` — việc `pending` của tenant, mới nhất trước. */
  listPending(): Promise<HumanTask[]> {
    return call(`/tasks/pending`);
  },

  /** `POST /tasks/{id}/complete` — `response_data` là map tên-trường → giá trị. */
  complete(taskId: string, responseData: Record<string, unknown>): Promise<{ ok: boolean; task_id: string }> {
    return call(`/tasks/${encodeURIComponent(taskId)}/complete`, {
      method: "POST",
      body: { response_data: responseData },
    });
  },
};
