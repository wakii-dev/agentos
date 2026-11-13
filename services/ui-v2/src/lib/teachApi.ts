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
 * Mọi đường dạy việc nằm dưới `/teach/*` (O-7, T-12), không giữ alias `/teams/*`.
 * Mọi request qua `lib/http.ts::call` / `lib/sse.ts::streamSse` (base `/bff/api`,
 * ADR-0068) — §3.7 cấm raw `fetch` trong page/component.
 *
 * Thành viên nhân viên số (`/workers/{id}/members`) ở đây chứ không ở `workforceApi`
 * vì sinh cùng lát O-3 — chuyển sang là dọn dẹp thuần (nợ trong handoff).
 */
import { api } from "@/lib/api";
import { ApiError, call } from "@/lib/http";
import { streamSse } from "@/lib/sse";
import { chatFailedMessage } from "@/lib/teachApi.messages";
import type {
  DescribeColumn, DeriveResponse, OutputConfig, SampleColumnsData, TrialOutputWire, WorkflowPresentation,
} from "@/lib/types";

// ── Kiểu dữ liệu của phiên dạy (đọc từ GET /v2/setup/teach/{id}) ─────────────

/**
 * Một file mẫu mà **phiên trên server** đang giữ — `uploaded_samples` của
 * `GET /v2/setup/teach/{id}` (`teams_draft_read_helpers.uploaded_samples_projection`).
 * CỐ Ý không có `rows`: dòng xem trước chỉ có khi vừa nạp — kéo theo mỗi lần hydrate
 * chỉ phình bản nháp mà không thêm bằng chứng nào.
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
  /** Thẻ chat đi kèm lượt (vd `run_result`) — chỉ có trên sự kiện `chat_turn` sống. */
  card?: Record<string, unknown> | null;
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
  config_draft?: {
    step_key?: string; recording_id?: string; access_method?: string;
    /** Công cụ hệ thống của bước (mcp-enablement R-4): `mcp:<server>.<tool>` + đọc/ghi. */
    tool?: string; tool_effects?: "read" | "write";
    /** Đề xuất "Loại thao tác" của bước máy (S2-H, TD-0931) — chỉ là gợi ý, người dạy bấm mới lưu. */
    proposed_effect?: "read" | "write";
    /** Thân bước lặp: id node map bọc nó + danh sách tham số đề xuất (`WorkflowParamSetPut` + `map_step_id`). */
    map_step_id?: string;
    param_set_proposal?: { map_step_id?: string; login_policy?: string; rows?: unknown[] };
    /** Tham số có kiểu đề xuất cho bước máy (R-5) — `relative` mang mặc định "tháng trước"… */
    param_proposals?: { key: string; type?: string; format?: string | null; mode?: string; default?: unknown }[];
  };
  /** Đặc tả nhúng — chỉ ĐỌC (bước máy, câu quy tắc); sửa đi qua cổng có kiểm. */
  skill_spec?: { skill_id?: string; operations?: TeachSpecOperation[] };
}

/**
 * Đề xuất gộp các bước máy dùng CHUNG một bản ghi thành MỘT bước lặp (contract
 * `MapFoldProposal`, `team_proposal.fold_proposals`). Server tính lại mỗi lần đọc bản
 * nháp; không bao giờ tự gộp — người dạy bấm nhận mới gộp.
 */
export interface TeachMapFoldProposal {
  kind: "map_fold";
  reason: "shared_recording";
  recording_id: string;
  step_ids: string[];
  sources: string[];
  map_step_id: string;
  rows: { label: string; values: Record<string, unknown> }[];
  question: string;
}

/**
 * Câu hỏi / ghi chú của bộ dựng đội (`team_proposal.rule_questions`, R-9): bước chưa dựng
 * được vì quy tắc chưa rõ, file mẫu không phải nguồn, nơi chỉ ghi kết quả, danh sách lặp
 * còn thiếu… `blocking: false` = ghi chú (bước vẫn dựng), còn lại là câu người dạy cần trả lời.
 */
export interface TeachRuleQuestion {
  kind?: string;
  reason?: string;
  question: string;
  rule?: string;
  op_index?: number | null;
  blocking?: boolean;
  /** Câu hỏi danh sách của bước lặp: mã node map — danh sách nhập ở form kích hoạt. */
  map_step_id?: string;
  /** Phiên v2 (teach-compose-v2 R-9): câu hỏi gắn với phần tử IR = id node của bước đó. */
  element_id?: string;
}


/**
 * Node của `current_graph`. Phiên v2 (teach-compose-v2 D-6 · D-7 · D-20) thêm: node CHỜ
 * (`kind|status: "pending"` + `reason` ∈ `ProcessIrPendingReason`, câu hỏi, bằng chứng — không
 * mang thao tác) và kết quả chạy khô trên file mẫu (`rows_before/after`, `dry_run_status`;
 * `unverified_no_rows` = mẫu không có dòng — KHÔNG phải "đạt").
 */
export interface TeachGraphNode {
  id: string; type?: string; kind?: string; status?: string; reason?: string;
  question?: string | { id?: string; text?: string; reason?: string };
  /** Bằng chứng (`ProcessIrEvidence`): lời trong hội thoại hoặc ô của file mẫu. */
  evidence?: { turn?: number; quote?: string; file?: string; row?: number; column?: string }[];
  ir_element?: string; expected_kind?: string;
  rows_before?: number; rows_after?: number; dry_run_status?: string;
  data?: { body?: string; label?: string };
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
  /** Bước máy: bằng chứng = lần chạy thử PASS còn hiệu lực (`trial_device_evidence`, R-10). */
  device_evidence?: { status?: string; test_replay_id?: string } | null;
  /** Bước chạy trên đầu vào của một bước đang chờ (D-6) — kết quả chưa phản ánh bước đó. */
  upstream_pending?: boolean;
}

/** Phán quyết chạy thử (`POST /teach/{id}/trial` → data; + so đầu ra R-4). */
export interface TeachTrialVerdict extends TrialOutputWire {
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
  /** Danh sách tham số cửa kích hoạt đã lưu: id node map → `param_set_id` (B-4). */
  param_sets?: Record<string, string>;
  /** Số người nhận thêm đã ghi (B-4). */
  notify_extras?: number;
}

/**
 * Bản nháp của BIỂU MẪU dự phòng (`form_draft`) — backend quyết khoá nào bền
 * (`routes_teams_drafts._FORM_DRAFT_KEYS`); `scheduleFreq`/`scheduleTime` do facade v2 lưu
 * trong `v2_setup` rồi gộp lại khi đọc (`routes_v2_setup.v2_get_draft`). Khoá wizard v1
 * (`departments`/`notifyOn`/`supervisor`) ui-v2 không dùng ⇒ không khai.
 */
export interface TeachFormDraft {
  workflow_name?: string;
  /** Chuỗi lịch bằng lời (engine parse → cron). Rỗng = chạy thủ công. */
  schedule?: string;
  scheduleMode?: string;
  scheduleFreq?: string;
  scheduleTime?: string;
  /** Múi giờ IANA của lịch (R-12) — cửa kích hoạt dùng khi body không gửi. */
  timezone?: string;
  /** Danh sách tham số theo id node map (= `WorkflowParamSetPut`) — cửa kích hoạt lưu (R-7). */
  paramSets?: Record<string, unknown>;
  /** Người nhận FPT Chat thêm — cửa kích hoạt ghi vào mọi bước notify (R-15). */
  notifyExtras?: string[];
}

/** `v2_setup` — phần bền của bước 3 (facade v2 `v2_get_draft`): mở lại phiên thấy lại cách tính / đội. */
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
  team_proposal?: {
    skills?: TeachSkillCard[];
    fold_proposals?: TeachMapFoldProposal[];
    rule_questions?: TeachRuleQuestion[];
  } | null;
  /** Bước lặp (map) là node `type: "map"` với `data.body` = id thẻ bước máy được lặp. */
  current_graph?: { nodes?: TeachGraphNode[] } | null;
  chat_history?: TeachMessage[];
  trial_results?: TeachTrialRow[];
  trial_status?: Record<string, unknown>;
  activation?: TeachActivation | null;
  publish_gate_enabled?: boolean;
  /** Quy tắc nói bằng lời mà hệ thống CHƯA biểu diễn được sau 3 lần hỏi lại (S2-H, `teach_rule_tool`). */
  rule_gaps?: { key?: string; skill_id?: string; sentence?: string; reason?: string; status?: string }[];
  /** Version lạc quan của bản nháp (D-13): ghi với version cũ ⇒ 409 `draft_version_stale`. */
  draft_version?: number;
  /** Seq sự kiện cuối mà bản nháp này đã phản ánh — điểm nối `GET /teach/{id}/events`. */
  last_event_seq?: number;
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

/** Chữ lỗi tiếng Việt — tách sang `teachErrors.ts` (ngân sách 500 LOC); giữ export cũ. */
import { teachErrorMessage } from "@/lib/teachErrors";

export { teachErrorMessage };

/** Lỗi 409 vì bản nháp đã bị cửa kia ghi trước (`draft_version_stale`). */
export function isDraftVersionStale(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409 && error.body.includes("draft_version_stale");
}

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
    if (!sessionId) throw new Error("create-session response has no session_id");
    return sessionId;
  },

  /**
   * Ghi bản nháp KÈM version đã đọc (D-13). Version cũ ⇒ server 409 `draft_version_stale`
   * và KHÔNG ghi gì — chỗ gọi nạp lại (`isDraftVersionStale`). Trả version mới.
   */
  async patchDraft(sessionId: string, body: Record<string, unknown>, draftVersion?: number): Promise<number | null> {
    const response = unwrap<Record<string, unknown>>(await api.patchDraft(sessionId, {
      ...body, ...(typeof draftVersion === "number" ? { draft_version: draftVersion } : {}),
    }));
    return typeof response.draft_version === "number" ? response.draft_version : null;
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
            handlers.onError?.(String(data.message_vi ?? data.error ?? chatFailedMessage()));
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
      handlers.onError?.(teachErrorMessage(error, chatFailedMessage()));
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

  /**
   * Nhận đề xuất gộp bước lặp: `POST …/propose` với `accept_map_folds` (contract
   * `TeachProposeBody`). Server ghi việc nhận vào phân tích rồi dựng lại đội — chỗ gọi
   * nạp lại bản nháp (HYDRATE) để thấy bước lặp mới.
   */
  async acceptMapFolds(sessionId: string, recordingIds: string[]): Promise<void> {
    await api.propose(sessionId, { accept_map_folds: recordingIds });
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
      /** Múi giờ IANA của lịch (B-2); vắng ⇒ server lấy `form_draft.timezone`. */
      timezone?: string;
      /** Version bản nháp người dùng đang thấy (UI-5); cũ ⇒ 409 `draft_version_stale`. */
      draft_version?: number;
    },
  ): Promise<TeachActivation> {
    const response = await call<Record<string, unknown>>(
      `/teach/${encodeURIComponent(sessionId)}/activate`,
      { method: "POST", body },
    );
    const data = unwrap<TeachActivation>(response);
    if (!data.workflow_id) throw new Error("activate response has no workflow_id");
    return data;
  },
};
