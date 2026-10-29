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
import { ApiError, call, isPermissionDenied, NO_PERMISSION_MESSAGE, qs } from "@/lib/http";
import type { StatusLabel } from "@/lib/labels";

// ── Phiếu duyệt ────────────────────────────────────────────────────────────

export type ApprovalStatus = "pending" | "approved" | "rejected";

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
  [key: string]: unknown;
}

/** Ai đọc được nội dung sắp gửi (do gateway suy từ tool; vắng ở phiếu cũ). */
export type EgressAudience = "public" | "direct" | "none";

/**
 * Một lần ghi ra hãng ngoài mà phiếu duyệt gắn với — khớp
 * `services/runtime/tools/mcp_egress_guard.py::approval_binding`. Phiếu cũ chỉ có
 * `{step_id, server, tool, content_hash, external_content}`; phiếu mới có thêm
 * `audience`, `arguments` (đúng nội dung sẽ gửi) và `arguments_truncated`.
 */
export interface EgressBinding {
  step_id: string;
  server: string;
  tool: string;
  content_hash: string;
  external_content: boolean;
  audience?: EgressAudience;
  arguments?: Record<string, unknown>;
  arguments_truncated?: boolean;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * Đọc `payload.egress_bindings` một cách phòng thủ: payload là JSON tự do từ DB nên
 * phần tử sai hình dạng bị BỎ QUA thay vì làm vỡ thẻ duyệt. `external_content`
 * chỉ coi là "không" khi đúng giá trị `false` — mọi giá trị lạ đều hiện cờ cảnh báo
 * (fail-closed: thà cảnh báo thừa còn hơn giấu nguồn không tin cậy).
 */
export function egressBindingsOf(approval: Approval | null | undefined): EgressBinding[] {
  const raw = approval?.payload?.egress_bindings;
  if (!Array.isArray(raw)) return [];
  const out: EgressBinding[] = [];
  for (const item of raw) {
    if (!isPlainObject(item)) continue;
    const { step_id, server, tool, content_hash, audience, arguments: args } = item;
    if (typeof server !== "string" || typeof tool !== "string") continue;
    out.push({
      step_id: typeof step_id === "string" ? step_id : String(step_id ?? ""),
      server,
      tool,
      content_hash: typeof content_hash === "string" ? content_hash : "",
      external_content: item.external_content !== false,
      audience: audience === "public" || audience === "direct" || audience === "none" ? audience : undefined,
      arguments: isPlainObject(args) ? args : undefined,
      arguments_truncated: item.arguments_truncated === true,
    });
  }
  return out;
}

/** Nhãn người đọc của lần gửi; `none` ⇒ không hiện (không ai ngoài hệ thống đọc). */
export const EGRESS_AUDIENCE_LABELS: Record<Exclude<EgressAudience, "none">, string> = {
  public: "Công khai",
  direct: "Tin nhắn tới một người",
};

export const EXTERNAL_CONTENT_LABEL = "Nội dung từ bên ngoài";
export const EXTERNAL_CONTENT_HINT =
  "Bài/trả lời này dựa trên dữ liệu đọc từ hãng ngoài (comment, tin nhắn) — dữ liệu không tin cậy, đọc kỹ trước khi duyệt.";

/** 12 ký tự đầu của mã nội dung — đủ để đối chiếu với nhật ký mà không dài dòng. */
export function shortContentHash(hash: string): string {
  return hash.slice(0, 12);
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
}

/** Đuôi câu của tiêu đề dự phòng — phiếu không tự đặt tiêu đề. */
export const APPROVAL_NEEDS_YOU = "cần anh/chị duyệt";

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
  return name ? `${name} — ${APPROVAL_NEEDS_YOU}` : `Một ca làm ${APPROVAL_NEEDS_YOU}`;
}

/** Nhóm lý do bắt buộc khi quyết định (ADR-0002 — giữ snake_case cho đúng backend). */
export const REASON_CATEGORIES = [
  "compliance",
  "risk",
  "data_quality",
  "process_exception",
  "other",
] as const;

export type ReasonCategory = (typeof REASON_CATEGORIES)[number];

export const REASON_CATEGORY_LABELS: Record<ReasonCategory, string> = {
  compliance: "Tuân thủ quy định",
  risk: "Rủi ro",
  data_quality: "Chất lượng dữ liệu",
  process_exception: "Ngoại lệ quy trình",
  other: "Lý do khác",
};

/** Độ dài tối thiểu của ghi chú lý do (giữ nguyên luật v2 để người duyệt phải nói rõ). */
export const REASON_NOTE_MIN = 10;

export interface ApprovalDecisionBody {
  status: "approved" | "rejected";
  comment?: string;
  reason_category?: string;
  reason_note?: string;
  /** Ô người duyệt đã sửa (R-10) — chỉ khi Đồng ý; hợp đồng ở `lib/approvalAmendments.ts`. */
  amendments?: Record<string, string>;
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

const APPROVAL_STATUS: Record<string, StatusLabel> = {
  pending: { text: "Chờ duyệt", cls: "bg-status-warn-bg text-status-warn" },
  approved: { text: "Đã duyệt", cls: "bg-status-ok-bg text-status-ok" },
  rejected: { text: "Đã từ chối", cls: "bg-status-err-bg text-status-err" },
};

export function approvalStatusLabel(status: string | null | undefined): StatusLabel {
  if (!status) return { text: "—", cls: "bg-line-soft text-muted" };
  return APPROVAL_STATUS[status] ?? { text: status, cls: "bg-line-soft text-muted" };
}

export const RISK_LABELS: Record<string, StatusLabel> = {
  low: { text: "Rủi ro thấp", cls: "bg-status-ok-bg text-status-ok" },
  med: { text: "Rủi ro trung bình", cls: "bg-status-warn-bg text-status-warn" },
  high: { text: "Rủi ro cao", cls: "bg-status-err-bg text-status-err" },
};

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

/**
 * Thông điệp tiếng Việt cho lỗi khi quyết định phiếu. Ưu tiên lời backend đã viết
 * (backend là nơi DUY NHẤT biết vì sao bị chặn — FE chỉ hiện lại, không tự diễn
 * giải), fallback khi không bóc được hoặc khi lỗi là legacy.
 */
export function approvalErrorMessage(error: unknown): string {
  // Cổng quyền ⇒ câu chung (R-5/D-6), trước `fromServer` để không hiện `detail` của cổng.
  if (isPermissionDenied(error)) return NO_PERMISSION_MESSAGE;
  const fromServer = serverMessage(problemOf(error));
  if (isSelfApprovalError(error)) {
    return (
      fromServer ||
      "Bạn là người tạo yêu cầu này nên không thể tự duyệt. Nhờ người duyệt khác trong đơn vị xử lý phiếu này."
    );
  }
  if (!(error instanceof ApiError)) return "Không thực hiện được — vui lòng thử lại.";
  if (error.status === 403) {
    return fromServer || "Bạn không có quyền quyết định phiếu này (cần quyền approvals.decide).";
  }
  if (error.status === 404) return "Không tìm thấy phiếu duyệt này — có thể nó vừa bị xoá.";
  if (error.status === 503) {
    return (
      fromServer ||
      "Đã ghi quyết định nhưng chưa báo được cho quy trình. Hệ thống đã xếp hàng gửi lại — kiểm tra lại sau ít phút."
    );
  }
  return fromServer || "Không thực hiện được — vui lòng thử lại.";
}

export const approvalsApi = {
  /** `GET /approvals?status=` — mảng phẳng, mới nhất trước. */
  list(status?: ApprovalStatus | string): Promise<Approval[]> {
    return call(`/approvals${qs({ status })}`);
  },

  /** `POST /approvals/{id}/decide` — xem `ApprovalDecisionResult` về hai hình dạng trả về. */
  decide(approvalId: string, body: ApprovalDecisionBody): Promise<ApprovalDecisionResult> {
    return call(`/approvals/${encodeURIComponent(approvalId)}/decide`, { method: "POST", body });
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

const TASK_TYPE_LABELS: Record<string, string> = {
  otp: "Nhập mã OTP",
  credential: "Nhập thông tin đăng nhập",
  captcha: "Giải captcha",
  confirm: "Xác nhận",
  input: "Nhập dữ liệu",
  // `runtime/session_resume.LOGIN_TASK_TYPE`: chờ đăng nhập cổng nguồn HOẶC đăng ký PAT.
  login_required: "Cần đăng nhập / kết nối",
  // `runtime/ai/chat_confirm.TASK_TYPE`: kế hoạch chờ người dùng bấm xác nhận trong trò chuyện.
  chat_confirm: "Xác nhận trong trò chuyện",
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
  return TASK_TYPE_LABELS[taskType] ?? taskType;
}

/** Thông điệp tiếng Việt khi hoàn thành việc thất bại. */
export function taskErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "Không gửi được — vui lòng thử lại.";
  if (error.status === 400) return "Việc này không còn ở trạng thái chờ — có thể người khác đã xử lý.";
  if (error.status === 404) return "Không tìm thấy việc này — có thể nó đã hết hạn.";
  if (isPermissionDenied(error)) return NO_PERMISSION_MESSAGE;
  if (error.status === 403) return "Bạn không có quyền xử lý việc này (cần quyền tasks.manage).";
  return serverMessage(problemOf(error)) || "Không gửi được — vui lòng thử lại.";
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
