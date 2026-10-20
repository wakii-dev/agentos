/**
 * Dạy việc — typed client (spec `docs/specs/v3-teach-byot.html`, O-1 · O-2 · O-7).
 *
 * Nguyên tắc: **không mở đường thứ hai** (rules §13.1.3). Backend hội thoại dạy
 * việc đã có sẵn từ v2 (`services/api/routes_teams_chat.py`) và các cổng phiên /
 * bản nháp / upload mẫu / chạy thử đã có typed client ở `lib/api.ts`. File này vì
 * thế chỉ làm hai việc:
 *
 *   1. **Bọc lại** những cổng đã có (`api.fromRequirement`, `api.getDraft`,
 *      `api.uploadSample`, `api.sampleColumns`, `api.trial`) dưới tên nghiệp vụ của
 *      Dạy việc + kiểu dữ liệu chặt, để trang không phải tự bóc `{ok,data}`.
 *   2. **Thêm** đúng những thứ chưa có client: luồng SSE của một lượt hội thoại,
 *      hoàn tác một lượt, kích hoạt (bắt buộc có nhân viên số chủ), và thành viên
 *      của nhân viên số.
 *
 * Mọi đường dạy việc nằm dưới `/teach/*` (O-7, T-12): hội thoại, hoàn tác và kích
 * hoạt dùng CÙNG một tiền tố — chưa go-live nên đổi thẳng, không giữ alias
 * `/teams/*` (rules §13.1).
 *
 * Mọi request đi qua `lib/http.ts::call` / `lib/sse.ts::streamSse` (base
 * `/bff/api` → BFF gắn Bearer, ADR-0068) — §3.7 cấm raw `fetch` trong
 * page/component.
 *
 * Vì sao thành viên nhân viên số (`/workers/{id}/members`) nằm ở đây chứ ở
 * `workforceApi`: nó sinh ra cùng lát việc này (O-3 phần UI) và `workforceApi` là
 * file của lát khác — tách ra để hai lát không ghi chung một file. Khi lát O-3
 * hoàn tất, chuyển sang `workforceApi` là một việc dọn dẹp thuần (ghi nợ trong
 * handoff).
 */
import { api } from "@/lib/api";
import { ApiError, call } from "@/lib/http";
import { streamSse } from "@/lib/sse";
import type {
  DescribeColumn, DeriveResponse, OutputConfig, SampleColumnsData, WorkflowPresentation,
} from "@/lib/types";

// ── Kiểu dữ liệu của phiên dạy (đọc từ GET /v2/setup/teach/{id}) ─────────────

/**
 * Một file mẫu mà **phiên trên server** đang giữ — hợp đồng `uploaded_samples` của
 * `GET /v2/setup/teach/{id}` (BE: `services/api/teams_draft_read_helpers.py::
 * uploaded_samples_projection`, dựng từ `sample_source_binding.read_uploaded_samples`).
 *
 * Không có `rows` một cách CÓ Ý: bản nháp chỉ mang danh tính hiển thị (slot · tên ·
 * cột) để mở lại phiên là thấy lại khung "File mẫu"; vài dòng xem trước chỉ có khi vừa
 * nạp (cổng đọc cột trả về) — kéo chúng theo mỗi lần hydrate sẽ phình bản nháp mà
 * không thêm bằng chứng nào.
 */
export interface TeachUploadedSample {
  slot: string;
  filename: string;
  columns: string[];
}

/** Xem trước một file mẫu vừa nạp — tên cột + vài dòng đầu (dữ liệu thật). */
export interface TeachSamplePreview {
  slot: string;
  filename: string;
  columns: string[];
  rows: Record<string, unknown>[];
}

/** Một lượt trong bản ghi hội thoại (hợp đồng `chat_history_projection`). */
export interface TeachMessage {
  role: "user" | "assistant";
  content: string;
  ts?: string | null;
  phase?: string | null;
  turn_id?: string | null;
}

/** Phần "hiểu việc" của bản nháp — nguồn của khung xem trước dữ liệu. */
export interface TeachUnderstanding {
  summary?: string;
  domain_detected?: string;
  confidence?: number;
  grounded_confidence?: number;
  clarification_needed?: string[];
  data_sources?: { name?: string; description?: string; type?: string }[];
  business_rules?: { id?: string; condition?: string; action?: string }[];
  human_gates?: { role?: string; required_action?: string }[];
}

/** Một bước đã dựng (thẻ kỹ năng trong `team_proposal.skills`). */
export interface TeachSkillCard {
  id: string;
  name: string;
  skill_type: string;
  mission?: string;
  sources?: string[];
  /** `step_key` = khoá Cowork ghi theo (bước làm trên máy); `recording_id` đã gắn. */
  config_draft?: { step_key?: string; recording_id?: string; access_method?: string };
  /** Đặc tả nhúng — chỉ ĐỌC (bước máy, câu quy tắc); sửa đi qua cổng có kiểm. */
  skill_spec?: { skill_id?: string; operations?: TeachSpecOperation[] };
}

/** Một thao tác trong đặc tả (`operation_kinds.schema.json`) — dạng đọc. */
export interface TeachSpecOperation {
  id: string;
  kind: string;
  input_ref?: string | string[];
  description?: string;
  params?: Record<string, unknown>;
}

/** Một dòng kết quả chạy thử (`trial_runner` results[]). */
export interface TeachTrialRow {
  skill_id: string;
  skill_name: string;
  status: string;
  output_summary?: string;
  mode?: string;
  error?: string;
  duration_ms?: number;
}

/** Phán quyết chạy thử (`POST /teach/{id}/trial` → data). */
export interface TeachTrialVerdict {
  overall_status?: string;
  mode?: string;
  real_pass?: boolean;
  any_simulated?: boolean;
  not_ready?: boolean;
  results?: TeachTrialRow[];
  blocking?: { code?: string; message?: string; where?: string }[];
}

export interface TeachActivation {
  workflow_id?: string;
  worker_id?: string;
  schedule_mode?: string;
  cron?: string | null;
}

/**
 * Bản nháp của BIỂU MẪU dự phòng (`form_draft`) — khoá nào bền thì backend quyết
 * định: `routes_teams_drafts._FORM_DRAFT_KEYS` chỉ nhận
 * `{schedule, scheduleMode, departments, notifyOn, supervisor, workflow_name}`, còn
 * `scheduleFreq`/`scheduleTime` do **facade v2** tách ra lưu trong `v2_setup` rồi
 * gộp trả lại vào `form_draft` khi đọc (`routes_v2_setup.v2_get_draft`). Vì thế hai
 * khoá đó CÓ trong kiểu này dù engine v1 không biết tới chúng.
 *
 * `departments`/`notifyOn`/`supervisor` là khoá của wizard v1 — `ui-v2` không đọc
 * cũng không ghi, nên không khai ở đây (khai một field không ai dùng là mời người
 * sau tưởng nó là hợp đồng sống).
 */
export interface TeachFormDraft {
  workflow_name?: string;
  /** Chuỗi lịch bằng lời (engine parse → cron). Rỗng = chạy thủ công. */
  schedule?: string;
  scheduleMode?: string;
  scheduleFreq?: string;
  scheduleTime?: string;
}

/**
 * `v2_setup` — phần bền của bước 3 (dựng báo cáo). Chỉ **facade v2** projection nó
 * (`routes_v2_setup.v2_get_draft`), nên nó là thứ cho phép mở lại phiên và thấy lại
 * đúng cách tính / đội đã dựng thay vì bắt người dùng làm lại từ đầu.
 */
export interface TeachV2Setup {
  /** Bước xa nhất đã tới (2..5) — một trong các nguồn suy bước khi mở lại phiên. */
  step?: number;
  /** Cách tính từng cột người dùng đã chốt (có thể đã sửa tay). */
  columns?: DescribeColumn[];
  /** Lựa chọn file kết quả (định dạng + tên) — do NGƯỜI DÙNG sở hữu. */
  output_config?: OutputConfig;
  /** Đội đã dựng + kết quả đối chiếu trên dữ liệu mẫu. */
  built?: DeriveResponse;
}

/** Bản nháp durable của một phiên dạy — nguồn sự thật nằm ở server. */
export interface TeachDraft {
  session_id: string;
  name?: string;
  phase?: string;
  status?: string;
  analysis?: TeachUnderstanding | null;
  /**
   * Kho file mẫu của phiên (O-5). Có mặt ⇒ là nguồn sự thật về việc phiên đang giữ
   * những file nào, nên `teachReducer::HYDRATE` dựng lại khung "File mẫu" từ đây khi
   * mở lại phiên. Vắng mặt (backend cũ) ⇒ reducer giữ nguyên danh sách đang có, không
   * xoá trắng.
   */
  uploaded_samples?: TeachUploadedSample[];
  team_proposal?: { skills?: TeachSkillCard[] } | null;
  current_graph?: { nodes?: { id: string; type?: string }[] } | null;
  chat_history?: TeachMessage[];
  trial_results?: TeachTrialRow[];
  trial_status?: Record<string, unknown>;
  activation?: TeachActivation | null;
  publish_gate_enabled?: boolean;
  /**
   * Hai khoá dưới là state BỀN của biểu mẫu dự phòng (wizard bước 2→5). Chúng ở
   * đây — trên CHÍNH bản nháp của phiên — vì biểu mẫu và hội thoại là hai bề mặt
   * của cùng một phiên (O-2): một state container duy nhất (`teachReducer`) nạp cả
   * hai từ MỘT lần đọc `GET /v2/setup/teach/{id}`, thay vì biểu mẫu tự mở query +
   * `useState` riêng (INV-1 §3.4).
   */
  form_draft?: TeachFormDraft;
  v2_setup?: TeachV2Setup;
  /** Tóm tắt quy trình đã dựng (bước 4) — facade v2 sinh từ `v2_setup`. */
  presentation?: WorkflowPresentation | null;
}

// ── Hợp đồng SSE của một lượt hội thoại ─────────────────────────────────────

export interface TeachChatHandlers {
  /** Một mảnh chữ của câu trả lời (`event: delta`). */
  onDelta?: (text: string) => void;
  /** Hệ thống vừa dùng một công cụ để tra dữ liệu thật (`event: tool_call`). */
  onToolCall?: (name: string, summaryVi: string) => void;
  /** Bản nháp vừa đổi → khung bên phải phải nạp lại (`event: draft_updated`). */
  onDraftUpdated?: (fields: string[], version: number) => void;
  /** Hệ thống hỏi lại một câu và DỪNG lượt chờ trả lời (`event: ask_user`). */
  onAskUser?: (payload: { question: string; options: string[]; turn_id: string }) => void;
  /** Lượt kết thúc bình thường (`event: done`). */
  onDone?: (payload: {
    reply: string;
    analysis_changed: boolean;
    suggested_replies: string[];
    clarifying_questions: string[];
    turn_id: string;
  }) => void;
  /** Lượt kết thúc bằng lỗi — chữ tiếng Việt cho người dùng. */
  onError?: (messageVi: string) => void;
}

const CHAT_FAILED_VI = "Cuộc trò chuyện bị gián đoạn — vui lòng thử lại.";

function asRecord(data: unknown): Record<string, unknown> {
  return data && typeof data === "object" ? (data as Record<string, unknown>) : {};
}

function asStrings(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

/** Bóc envelope `{ok, data}` của route portal (một số route trả phẳng). */
function unwrap<T>(response: Record<string, unknown>): T {
  return (response.data ?? response) as T;
}

/**
 * Chữ tiếng Việt cho một lỗi HTTP. Ưu tiên `detail.detail` do backend soạn (một
 * nguồn chữ — FE không viết lại luật nghiệp vụ).
 */
export function teachErrorMessage(error: unknown, fallback = "Không thực hiện được — vui lòng thử lại."): string {
  if (!(error instanceof ApiError)) return fallback;
  if (error.status === 403) return "Bạn chưa được cấp quyền cho thao tác này — liên hệ quản trị nền tảng.";
  if (error.status === 429) return "Bạn vừa gửi quá nhiều yêu cầu — chờ một chút rồi thử lại.";
  try {
    const body = JSON.parse(error.body) as {
      detail?: { detail?: string } | string;
      errors?: { detail?: string }[];
    };
    // RFC 9457 `errors[]` (`error_handlers.build_problem_dict`) mang LÝ DO CỤ THỂ (vd
    // "Có một bước AI mới dựng khung…"); chỉ hiện `detail` chung chung thì người dùng
    // không biết sửa gì (degrade-to-resolvable, rules §0). Nối chúng vào, bỏ trùng.
    const reasons = (Array.isArray(body.errors) ? body.errors : [])
      .map((issue) => (typeof issue?.detail === "string" ? issue.detail.trim() : ""))
      .filter((text, index, all) => text !== "" && all.indexOf(text) === index);
    const withReasons = (head: string): string =>
      reasons.length > 0 ? `${head} ${reasons.join(" ")}` : head;
    if (typeof body.detail === "string" && body.detail) return withReasons(body.detail);
    if (body.detail && typeof body.detail === "object" && body.detail.detail) {
      return withReasons(body.detail.detail);
    }
    if (reasons.length > 0) return reasons.join(" ");
  } catch {
    // không phải body canonical — dùng mặc định bên dưới
  }
  if (error.status === 404) return "Không tìm thấy dữ liệu — có thể đã bị đổi hoặc bạn không có quyền xem.";
  return fallback;
}

// ── Thành viên của nhân viên số (O-3 — hồ sơ nhân viên số) ───────────────────

export type MemberKind = "user" | "org_unit";
export type MemberRole = "owner" | "user" | "approver";

/**
 * Một bản ghi giao việc. Hợp đồng: `services/api/routes_worker_members.py::_view`
 * (bảng `worker_members`). `member_label` là chuỗi để HIỂN THỊ — backend đã đổi
 * `ou_…` thành tên bộ phận tiếng Việt, nên đừng render `member_ref` cho người
 * dùng cuối. `id` là thứ dùng để thu hồi (soft-delete theo id, không theo body).
 */
export interface WorkerMember {
  id: string;
  worker_id?: string;
  member_kind: MemberKind;
  member_ref: string;
  member_label?: string;
  role: MemberRole;
  granted_by?: string | null;
  granted_at?: string | null;
  revoked_at?: string | null;
}

/** `GET /workers/{id}/members` → `{worker_id, members[], count, has_roster, can_manage}`. */
export interface WorkerMemberList {
  members: WorkerMember[];
  /** Người gọi có được sửa danh sách này hay không (backend quyết định). */
  canManage: boolean;
  /** Nhân viên số này có dòng giao việc nào đang hiệu lực. */
  hasRoster: boolean;
}

export interface WorkerMemberBody {
  member_kind: MemberKind;
  member_ref: string;
  role: MemberRole;
}

export const workerMembersApi = {
  /** `GET /workers/{id}/members` — ai được giao nhân viên số này. */
  async list(workerId: string): Promise<WorkerMemberList> {
    const r = await call<{
      members?: WorkerMember[]; can_manage?: boolean; has_roster?: boolean;
    }>(`/workers/${encodeURIComponent(workerId)}/members`);
    return {
      members: Array.isArray(r.members) ? r.members : [],
      canManage: Boolean(r.can_manage),
      hasRoster: Boolean(r.has_roster),
    };
  },
  /** `POST /workers/{id}/members` — giao cho một người hoặc cả bộ phận (201). */
  add(workerId: string, body: WorkerMemberBody): Promise<WorkerMember> {
    return call(`/workers/${encodeURIComponent(workerId)}/members`, { method: "POST", body });
  },
  /**
   * `DELETE /workers/{id}/members/{member_id}` — thu hồi (backend soft-delete).
   * Định danh theo `member_id` trên path, KHÔNG phải body: một người có thể giữ
   * nhiều vai trò, nên phải nói rõ thu hồi bản ghi nào.
   */
  revoke(workerId: string, memberId: string): Promise<{ revoked?: boolean }> {
    return call(
      `/workers/${encodeURIComponent(workerId)}/members/${encodeURIComponent(memberId)}`,
      { method: "DELETE" },
    );
  },
};

// ── Client của phiên dạy ────────────────────────────────────────────────────

export const teachApi = {
  /**
   * Tạo phiên dạy từ tên + mô tả việc. Dùng lại cổng `from-requirement` của
   * wizard (cùng một bảng `team_sessions`), nên "Xem chi tiết" mở được wizard
   * trên CHÍNH phiên này.
   */
  async createSession(input: { name: string; description: string }): Promise<string> {
    const form = new FormData();
    form.set("name", input.name.trim());
    form.set("description", input.description.trim() || input.name.trim());
    const envelope = unwrap<Record<string, unknown>>(await api.fromRequirement(form));
    const sessionId = (envelope.session_id as string) || (envelope.id as string);
    if (!sessionId) throw new Error("phản hồi tạo phiên thiếu session_id");
    return sessionId;
  },

  /** Bản nháp durable của phiên (hydrate khi mở lại / sau mỗi lượt đổi). */
  async getDraft(sessionId: string): Promise<TeachDraft> {
    const draft = unwrap<TeachDraft>(await api.getDraft(sessionId));
    return { ...draft, session_id: draft.session_id ?? sessionId };
  },

  /**
   * Nạp một file mẫu vào phiên: lưu theo slot rồi đọc cột. Hai bước là hợp đồng
   * có sẵn (`uploadSample` + `sampleColumns`) — bước đọc cột là thứ làm cho khung
   * xem trước có dữ liệu THẬT (tên cột + vài dòng đầu) thay vì chỉ có tên file.
   */
  async uploadSample(sessionId: string, file: File, slot: string): Promise<TeachSamplePreview> {
    const upload = new FormData();
    upload.set("file", file);
    upload.set("session_id", sessionId);
    upload.set("input_name", slot);
    upload.set("content_kind", "table");
    await api.uploadSample(upload);

    const detect = new FormData();
    detect.set("file", file);
    detect.set("input_name", slot);
    detect.set("slot_id", slot);
    const response = await api.sampleColumns(sessionId, detect);
    const data = response.data ?? ({} as SampleColumnsData);
    return {
      slot,
      filename: data.filename || file.name,
      columns: Array.isArray(data.columns) ? data.columns : [],
      rows: Array.isArray(data.row_sample) ? data.row_sample.slice(0, 3) : [],
    };
  },

  /**
   * Một lượt hội thoại → stream SSE. Trả hàm `abort()`.
   *
   * Lượt hội thoại là **single-flight, không tự thử lại**: mọi lỗi truyền tải
   * kết thúc lượt qua `onError` (không bao giờ nối lại một câu đã stream một
   * nửa). `ask_user` và `done` đều là frame KẾT THÚC lượt.
   */
  streamChat(sessionId: string, message: string, handlers: TeachChatHandlers): () => void {
    const controller = new AbortController();
    let settled = false;
    void streamSse(`/teach/${encodeURIComponent(sessionId)}/chat`, {
      method: "POST",
      body: { message },
      signal: controller.signal,
      onEvent: (event) => {
        const data = asRecord(event.data);
        switch (event.event) {
          case "delta":
            handlers.onDelta?.(String(data.text ?? ""));
            break;
          case "tool_call":
            handlers.onToolCall?.(String(data.name ?? ""), String(data.summary_vi ?? ""));
            break;
          case "draft_updated":
            handlers.onDraftUpdated?.(asStrings(data.fields), Number(data.version ?? 0));
            break;
          case "ask_user":
            settled = true;
            handlers.onAskUser?.({
              question: String(data.question ?? ""),
              options: asStrings(data.options),
              turn_id: String(data.turn_id ?? ""),
            });
            controller.abort();
            break;
          case "done":
            settled = true;
            handlers.onDone?.({
              reply: String(data.reply ?? ""),
              analysis_changed: Boolean(data.analysis_changed),
              suggested_replies: asStrings(data.suggested_replies),
              clarifying_questions: asStrings(data.clarifying_questions),
              turn_id: String(data.turn_id ?? ""),
            });
            controller.abort();
            break;
          case "error":
            settled = true;
            handlers.onError?.(String(data.message_vi ?? data.error ?? CHAT_FAILED_VI));
            controller.abort();
            break;
          default:
            break;
        }
      },
    }).catch((error: unknown) => {
      // Đã kết thúc bằng done/ask_user/error (hoặc chính ta abort) ⇒ không báo lại.
      if (settled) return;
      settled = true;
      handlers.onError?.(teachErrorMessage(error, CHAT_FAILED_VI));
    });
    return () => {
      settled = true;
      controller.abort();
    };
  },

  /** Hoàn tác một lượt đã làm đổi bản nháp → trả lại ảnh chụp trước lượt đó. */
  undoTurn(sessionId: string, turnId: string): Promise<{ ok: boolean; analysis: TeachUnderstanding }> {
    return call(`/teach/${encodeURIComponent(sessionId)}/chat/undo`, {
      method: "POST",
      body: { turn_id: turnId },
    });
  },

  /** Chạy thử: `sample` = kiểm logic trên dữ liệu mẫu, `real` = chạy thật. */
  async runTrial(sessionId: string, mode: "sample" | "real"): Promise<TeachTrialVerdict> {
    return unwrap<TeachTrialVerdict>(await api.trial(sessionId, { mode }));
  },

  /**
   * Kích hoạt — **bắt buộc** chọn nhân viên số chủ. `POST /teach/{id}/activate` là
   * **cửa kích hoạt DUY NHẤT** (O-7/T-12 bỏ `POST /teams/{id}/activate`): chỉ route
   * này ghi `workflows.worker_id`, là thứ mà quyền chạy và duyệt theo người được
   * giao đọc. Không có đường kích hoạt nào không có chủ.
   */
  async activate(
    sessionId: string,
    body: {
      worker_id: string;
      workflow_name: string;
      schedule_mode: "manual" | "auto";
      schedule?: string;
    },
  ): Promise<TeachActivation> {
    const response = await call<Record<string, unknown>>(
      `/teach/${encodeURIComponent(sessionId)}/activate`,
      { method: "POST", body },
    );
    const data = unwrap<TeachActivation>(response);
    if (!data.workflow_id) throw new Error("phản hồi kích hoạt thiếu mã quy trình");
    return data;
  },
};
