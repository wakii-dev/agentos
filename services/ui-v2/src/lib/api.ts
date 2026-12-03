/**
 * Typed API layer cho UI-V2. Kho văn bản (/kb/*) ở `lib/kbApi.ts`.
 *
 * T-36 (ADR-0068): mọi lời gọi đi qua **BFF Fastify**.
 *   • phiên: `/auth/login`, `/auth/logout`, `/auth/session` là route của CHÍNH
 *     BFF — chúng phát/huỷ cookie và **không bao giờ** trả token.
 *   • dữ liệu: `/...` = proxy `/bff/api/*` → core, BFF gắn Bearer
 *     ở phía server.
 *
 * Tiền tố `/v2/` trong các path dưới là namespace của họ route portal
 * (`routes_v2_*.py`) ở core, KHÔNG phải version API lõi — giữ nguyên tới khi
 * họ route đó được thay.
 */
import { call, qs } from "@/lib/http";
import { defineMessages, t } from "@/lib/i18n";
import { clearSessionHint, csrfToken, CSRF_HEADER, hasSessionHint } from "@/lib/authToken";
import type {
  AnswersAcceptedResponse, AnswersRequest, ApplyFixBody, DeriveResponse, DescribeColumn, DescribeResponse, OutputConfig,
  DraftListItem, DryRunResponse,
  Paginated, PortalCatalogItem, ProbeOutcome, QuestionsResponse, ReconciliationResponse,
  RecordingColumnsResponse, RecordingDetail, RecordingDetectResult, RecordingParam,
  RecordingParamsResponse, RecordingStartResponse, RecordingStep, RecordingStreamTicket,
  FullValidateResult,
  RunBrief, RunDetail, SampleColumnsResponse, SchedulePreview, SessionItem, SessionRemediation,
  StartSessionResponse, TestRunStart, TestRunStatus, User, WorkflowDetail, WorkflowInputOptions, WorkflowListItem,
} from "@/lib/types";
import type { RunInputs } from "@/lib/runInputsTypes";

export interface ListParams { page?: number; page_size?: number; q?: string }

/**
 * Bộ lọc/sắp xếp của `GET /v2/workflows` (#1678 giai đoạn 2, BE #1679 chuyển tiếp nguyên tên cho engine):
 * `domains` = CSV chuỗi con của lĩnh vực (một phòng ban gom nhiều), `created_after` = mốc ISO,
 * `trigger` = chạy tay hay theo lịch, `sort` = `name_asc` | `name_desc` (vắng = gần nhất).
 */
export interface WorkflowListParams extends ListParams {
  domains?: string;
  created_after?: string;
  trigger?: "manual" | "scheduled";
  sort?: "name_asc" | "name_desc";
}

/**
 * Thân request của cửa kích hoạt (cùng khuôn với `teachApi.activate`).
 *
 * `worker_id` KHÔNG optional: backend bắt buộc nó (`routes_teach.TeachActivateBody`,
 * ADR-0058) và hai phía phải nói cùng một chuyện (rules §8.5) — thiếu thì phải đỏ lúc
 * biên dịch, không phải 422 khi người dùng đã bấm kích hoạt.
 */
export interface ActivateRequest {
  worker_id: string;
  workflow_name: string;
  schedule_mode: "manual" | "auto";
  schedule?: string;
}

function uploadFileForm(form: FormData): Promise<Record<string, unknown>> {
  return call(`/v2/setup/uploads`, { method: "POST", body: form });
}

/**
 * Hồ sơ người dùng đang đăng nhập, giữ **trong RAM** của tab.
 *
 * Trước T-36 nó nằm trong `localStorage` cùng token. Giờ nguồn sự thật là
 * `GET /auth/me` qua BFF; bản sao trong RAM chỉ để `currentUser()` trả lời
 * đồng bộ cho những chỗ đang gọi nó (`AppShell`, `Runs`). Mất khi F5 là đúng:
 * lần render sau, query `["auth","me"]` nạp lại và component re-render.
 */
let cachedUser: User | null = null;

/**
 * `end_session_url` từ body logout của BFF, chỉ khi là URL http(s) tuyệt đối —
 * không bao giờ `assign` một `javascript:`/chuỗi lạ chỉ vì nó nằm trong body.
 */
export function endSessionUrlOf(body: unknown): string | null {
  const raw = (body as { end_session_url?: unknown } | null)?.end_session_url;
  if (typeof raw !== "string") return null;
  try {
    const u = new URL(raw);
    return u.protocol === "https:" || u.protocol === "http:" ? u.toString() : null;
  } catch {
    return null;
  }
}

// Câu lỗi dự phòng khi engine trả ok:false mà không kèm thông điệp (dịch lúc ném lỗi).
const MSG = defineMessages({
  deriveError: { id: "misc.api.derive-error", defaultMessage: "Không dựng được cách tính từ dữ liệu.", description: "Lỗi chung khi dựng cách tính từ dữ liệu thất bại" },
  describeError: { id: "misc.api.describe-error", defaultMessage: "Không mô tả được cột từ dữ liệu.", description: "Lỗi chung khi mô tả cột từ dữ liệu thất bại" },
  buildError: { id: "misc.api.build-error", defaultMessage: "Không dựng được nhân viên số từ cách tính đã chốt.", description: "Lỗi chung khi dựng đội nhân viên số từ cách tính đã chốt thất bại" },
  applyFixError: { id: "misc.api.apply-fix-error", defaultMessage: "Không áp dụng được gợi ý sửa.", description: "Lỗi chung khi áp dụng gợi ý sửa thất bại" },
  fullValidateError: { id: "misc.api.full-validate-error", defaultMessage: "Không bắt đầu được kiểm chứng toàn bộ.", description: "Lỗi chung khi bắt đầu kiểm chứng toàn bộ dữ liệu thất bại" },
});

export const api = {
  // ── Phiên (route của chính BFF — KHÔNG đi qua proxy /api) ──────────────────
  /**
   * Đăng nhập. BFF đổi mật khẩu → token ở phía server và trả về **chỉ hồ sơ**
   * + cookie phiên (`HttpOnly`) và cookie CSRF. Không có token nào ở response
   * — đó là điểm của ADR-0068.
   */
  async login(username: string, password: string): Promise<User> {
    cachedUser = null;
    const r = await call<{ user: User }>("/auth/login", {
      method: "POST",
      body: { username, password },
      scope: "session",
      // 401 ở ĐÂY nghĩa là "sai mật khẩu", không phải "phiên hết hạn": để nó
      // rơi vào nhánh bounce-về-/login là lấy mất lỗi của form (và xoá cache
      // của một phiên vốn chưa tồn tại). Trang gọi tự hiện chữ.
      noAuthRedirect: true,
    });
    cachedUser = r.user;
    return r.user;
  },
  /**
   * Huỷ phiên ở server + xoá cookie. `void` vì caller chỉ cần điều hướng.
   *
   * Phiên SSO (R-4): BFF trả `200 {end_session_url}` ⇒ PHẢI theo URL đó để huỷ
   * luôn phiên Keycloak; bỏ qua thì lần vào sau Keycloak tự đăng nhập lại và
   * "đăng xuất" thành vô nghĩa. Phiên mật khẩu ⇒ 204, không có gì để theo.
   */
  async logout(): Promise<void> {
    cachedUser = null;
    // Thứ tự ở đây là cố ý: bắt token CSRF **trước**, hạ dấu hiệu **sau**, rồi
    // mới gửi kèm token đã bắt. Nếu hạ dấu hiệu trước khi `call` đọc cookie thì
    // request đi không có header ⇒ BFF trả 403 ⇒ phiên ở server **vẫn sống**
    // trong khi trình duyệt tưởng đã đăng xuất (hỏng âm thầm, đúng loại lỗi
    // rules §0 cấm).
    const csrf = csrfToken();
    clearSessionHint();
    let endSession: string | null = null;
    try {
      const r = await call<unknown>("/auth/logout", {
        method: "POST",
        noAuthRedirect: true,
        scope: "session",
        headers: csrf ? { [CSRF_HEADER]: csrf } : {},
      });
      endSession = endSessionUrlOf(r);
    } catch {
      // Đã hết phiên / BFF không trả lời: cookie vẫn được BFF xoá ở nhánh
      // idempotent, và người dùng vẫn phải về /login. Không chặn điều hướng.
    }
    // Rời app sang end-session của IdP (trang ngoài, cần reset toàn app state) —
    // rules §3.7 cho phép `assign` cho SSO redirect kèm comment.
    if (endSession !== null && typeof window !== "undefined") window.location.assign(endSession);
  },
  /**
   * Hồ sơ + `capabilities` do server tính. Dùng để bật/tắt surface theo
   * permission thay vì so khớp chuỗi role ở FE — RBAC matrix có thể remap
   * permission trong DB mà không redeploy.
   */
  async me(): Promise<User> {
    const user = await call<User>(`/auth/me`);
    cachedUser = user;
    return user;
  },
  /**
   * Có dấu hiệu phiên hay không (cookie CSRF do BFF phát). KHÔNG phải lớp bảo
   * vệ: quyết định truy cập ở BFF/core, đây chỉ để router không nháy.
   */
  isAuthed(): boolean {
    return hasSessionHint();
  },
  currentUser(): User | null {
    return cachedUser;
  },

  // ── Chạy quy trình (workflows) ──────────────────────────────────────────────
  listWorkflows(params: WorkflowListParams = {}): Promise<Paginated<WorkflowListItem>> {
    return call(`/v2/workflows${qs({ ...params })}`);
  },
  getWorkflow(id: string): Promise<WorkflowDetail> {
    return call(`/v2/workflows/${encodeURIComponent(id)}`);
  },
  /** Lựa chọn nạp từ hệ thống nguồn cho input có `x-agentos-options-from` (R-1). */
  workflowInputOptions(id: string): Promise<WorkflowInputOptions> {
    return call(`/v2/workflows/${encodeURIComponent(id)}/input-options`);
  },
  // v2_run_workflow forward raw start_run (không reshape) → đọc run_id||id phòng thủ.
  // `rerunOf` (spec run-rerun D-1): ca mới chạy lại từ ca cũ — server lấy mốc thời gian của ca cũ.
  runWorkflow(
    id: string, inputs: Record<string, unknown> = {}, opts: { rerunOf?: string } = {},
  ): Promise<{ run_id?: string; id?: string; dropped_inputs?: string[] } & Record<string, unknown>> {
    const body = opts.rerunOf ? { inputs, rerun_of: opts.rerunOf } : { inputs };
    return call(`/v2/workflows/${encodeURIComponent(id)}/run`, { method: "POST", body });
  },
  async uploadRunFile(file: File): Promise<{ key: string | null; filename: string }> {
    const form = new FormData();
    form.append("file", file);
    const result = await uploadFileForm(form);
    return { key: typeof result.key === "string" ? result.key : null, filename: String(result.filename ?? file.name) };
  },

  // ── Lịch sử / kết quả chạy (runs) ───────────────────────────────────────────
  listRuns(params: {
    page?: number; page_size?: number; since?: string; status?: string[];
    workflow_id?: string; q?: string; mine?: boolean;
  } = {}): Promise<Paginated<RunBrief>> {
    // `mine` chỉ gửi khi true (qs sẽ gửi cả "false"); `status` lặp khoá: status=a&status=b.
    return call(`/v2/runs${qs({ ...params, mine: params.mine ? true : undefined })}`);
  },
  getRun(id: string): Promise<RunDetail> {
    return call(`/v2/runs/${encodeURIComponent(id)}`);
  },
  /** Dữ liệu đầu vào của ca đã kết thúc để chạy lại (spec run-rerun D-2); 403/404/409 ⇒ ném. */
  getRunInputs(id: string): Promise<RunInputs> {
    return call(`/v2/runs/${encodeURIComponent(id)}/inputs`);
  },

  // ── Trust surface ───────────────────────────────────────────────────────────
  getReconciliation(
    id: string,
    params: { step_id?: string; cursor?: string; page_size?: number; status?: string[] } = {},
  ): Promise<ReconciliationResponse> {
    return call(`/v2/runs/${encodeURIComponent(id)}/reconciliation${qs({ ...params })}`);
  },
  getQuestions(
    id: string,
    params: { status?: string; kind?: string; cursor?: string; page_size?: number } = {},
  ): Promise<QuestionsResponse> {
    return call(`/v2/runs/${encodeURIComponent(id)}/questions${qs({ ...params })}`);
  },
  postAnswers(id: string, body: AnswersRequest): Promise<AnswersAcceptedResponse> {
    return call(`/v2/runs/${encodeURIComponent(id)}/answers`, { method: "POST", body });
  },

  // ── Phiên đăng nhập portal (sessions) ───────────────────────────────────────
  listSessions(includeRevoked = false): Promise<SessionItem[]> {
    return call(`/v2/sessions${qs({ include_revoked: includeRevoked })}`);
  },
  getSession(id: string): Promise<SessionItem> {
    return call(`/v2/sessions/${encodeURIComponent(id)}`);
  },
  startSession(body: { source_system: string; target_url?: string; entity?: string | null; name?: string }): Promise<StartSessionResponse> {
    return call(`/v2/sessions/start`, { method: "POST", body });
  },
  captureSession(id: string, cookies: unknown): Promise<Record<string, unknown>> {
    return call(`/v2/sessions/${encodeURIComponent(id)}/capture`, { method: "POST", body: { cookies } });
  },
  revokeSession(id: string): Promise<Record<string, unknown>> {
    return call(`/v2/sessions/${encodeURIComponent(id)}/revoke`, { method: "POST" });
  },
  // B1: vé WS chụp browser (bearer ở header; FE gắn ?ticket=).
  sessionBrowserTicket(id: string): Promise<{ ticket: string; expires_in: number }> {
    return call(`/v2/sessions/${encodeURIComponent(id)}/browser-ticket`, { method: "POST" });
  },
  // B3–B7 actions.
  probeSession(id: string): Promise<{ ok?: boolean; data?: ProbeOutcome }> {
    return call(`/v2/sessions/${encodeURIComponent(id)}/probe`, { method: "POST" });
  },
  bindSessionWorker(id: string, worker_id: string): Promise<Record<string, unknown>> {
    return call(`/v2/sessions/${encodeURIComponent(id)}/bind-worker`, { method: "POST", body: { worker_id } });
  },
  inheritSessionBindings(id: string, old_session_id: string): Promise<Record<string, unknown>> {
    return call(`/v2/sessions/${encodeURIComponent(id)}/inherit-from`, { method: "POST", body: { old_session_id } });
  },
  transferSessionOwner(id: string, new_owner: string): Promise<Record<string, unknown>> {
    return call(`/v2/sessions/${encodeURIComponent(id)}/transfer-ownership`, { method: "POST", body: { new_owner } });
  },
  renameSession(id: string, name: string): Promise<Record<string, unknown>> {
    return call(`/v2/sessions/${encodeURIComponent(id)}`, { method: "PATCH", body: { name } });
  },
  // B8: remediation lifecycle.
  getSessionRemediation(remediationId: string): Promise<{ ok?: boolean; data?: SessionRemediation }> {
    return call(`/v2/session-remediations/${encodeURIComponent(remediationId)}`);
  },
  applySessionRemediation(remediationId: string, destination_session_key: string): Promise<{ ok?: boolean; data?: unknown }> {
    return call(`/v2/session-remediations/${encodeURIComponent(remediationId)}/apply`, { method: "POST", body: { destination_session_key } });
  },
  // B9: danh sách cổng (systems) cho màn tạo phiên.
  portalCatalog(): Promise<PortalCatalogItem[]> {
    return call(`/v2/portal-catalog`);
  },

  // ── Tạo quy trình — wizard (setup) ──────────────────────────────────────────
  // list_drafts trả wrapper {ok, data:[...], page, page_size, total} (KHÔNG phải
  // {items}) — normalize về Paginated để FE dùng nhất quán.
  async listDrafts(params: { page?: number; page_size?: number } = {}): Promise<Paginated<DraftListItem>> {
    const r = await call<{
      data?: DraftListItem[]; items?: DraftListItem[];
      page?: number; page_size?: number; total?: number;
    }>(`/v2/setup/teach${qs({ ...params })}`);
    const items = r.items ?? r.data ?? [];
    return { items, page: r.page ?? 1, page_size: r.page_size ?? items.length, total: r.total ?? items.length };
  },
  getDraft(id: string): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}`);
  },
  patchDraft(id: string, body: Record<string, unknown>): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}`, { method: "PATCH", body });
  },
  patchV2Setup(id: string, body: { columns?: DescribeColumn[]; output_config?: OutputConfig; clear_built?: boolean }): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/setup-state`, { method: "PATCH", body });
  },
  deleteDraft(id: string): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}`, { method: "DELETE" });
  },
  uploadSample(form: FormData): Promise<Record<string, unknown>> {
    return uploadFileForm(form);
  },
  previewUploads(body: Record<string, unknown>): Promise<Record<string, unknown>> {
    return call(`/v2/setup/uploads/preview`, { method: "POST", body });
  },
  runIntake(id: string, body: Record<string, unknown>): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/intake`, { method: "POST", body });
  },
  getIntake(id: string): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/intake`);
  },
  // Bước 2: phát hiện cột từ 1 file mẫu (multipart: file, input_name?, slot_id?).
  // data.column_formulas có với .xlsx (công thức gốc theo cột).
  sampleColumns(id: string, form: FormData): Promise<SampleColumnsResponse> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/intake/sample-columns`, { method: "POST", body: form });
  },
  // Bước 3: gợi ý khóa ghép giữa 2 file (multipart: left, right).
  inferJoin(id: string, form: FormData): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/intake/infer-join`, { method: "POST", body: form });
  },
  // Bước 3: chạy thử + đối chiếu (multipart: files[], expected?, golden_keys, golden_tolerance,
  // include_clusters). Trả preview.golden.clusters[] + preview.column_formulas_out + formula_warnings.
  intakeDryRun(id: string, form: FormData): Promise<DryRunResponse> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/intake/dry-run`, { method: "POST", body: form });
  },
  propose(id: string, body: Record<string, unknown> = {}): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/propose`, { method: "POST", body });
  },
  // Bước 3.1 (show-me): suy cách tính từng cột TỪ DỮ LIỆU (input + expected) + verify-trên-
  // expected. Trả Contract-1 (spec portal-v2-setup-from-data §b). Body chỉ định slot đã upload
  // ở bước 1 (upload_*/portal src key + "expected"); để trống → BFF dùng toàn bộ sample_columns.
  // Bóc envelope {ok,data} nếu có (BFF compose forward).
  async deriveFromData(
    id: string,
    body: { input_slots?: string[]; expected_slot?: string; locale?: string; intake?: Record<string, unknown> } = {},
  ): Promise<DeriveResponse> {
    const r = await call<{ ok?: boolean; error?: string; message_vi?: string; message?: string; data?: DeriveResponse } & Record<string, unknown>>(
      `/v2/setup/teach/${encodeURIComponent(id)}/derive`, { method: "POST", body },
    );
    // Engine trả ok:false ở HTTP 200 (FEATURE_DISABLED / LLM_UNAVAILABLE) → không có `data`.
    // Ném lỗi để consumer hiện thông báo, tránh render bảng với columns undefined.
    if (r && r.ok === false) {
      throw new Error(r.message_vi || r.message || r.error || t(MSG.deriveError));
    }
    return (r.data ?? r) as unknown as DeriveResponse;
  },
  // 3.1 (§g.1): mô tả bằng LỜI per cột từ dữ liệu (LLM nhẹ) — KHÔNG formula/verify.
  async describeColumns(
    id: string,
    body: { input_slots?: string[]; expected_slot?: string; locale?: string } = {},
  ): Promise<DescribeResponse> {
    const r = await call<{ ok?: boolean; error?: string; message_vi?: string; message?: string; data?: DescribeResponse } & Record<string, unknown>>(
      `/v2/setup/teach/${encodeURIComponent(id)}/describe-columns`, { method: "POST", body },
    );
    if (r && r.ok === false) {
      throw new Error(r.message_vi || r.message || r.error || t(MSG.describeError));
    }
    return (r.data ?? r) as unknown as DescribeResponse;
  },
  // 3.3 (§g.2): sinh đội từ cột đã chốt (LLM nặng) → build + persist + verify.
  async buildFromColumns(
    id: string,
    body: { input_slots?: string[]; expected_slot?: string; locale?: string; columns: DescribeColumn[]; output_config?: OutputConfig },
  ): Promise<DeriveResponse> {
    const r = await call<{ ok?: boolean; error?: string; message_vi?: string; message?: string; data?: DeriveResponse } & Record<string, unknown>>(
      `/v2/setup/teach/${encodeURIComponent(id)}/build-from-columns`, { method: "POST", body },
    );
    if (r && r.ok === false) {
      throw new Error(r.message_vi || r.message || r.error || t(MSG.buildError));
    }
    return (r.data ?? r) as unknown as DeriveResponse;
  },
  // 3.4 (§h.2): áp dụng gợi ý sửa cho 1 nhóm lệch → engine sửa thẳng intake đã persist
  // (verify-only, KHÔNG re-infer LLM) → build + verify lại → trả Contract §g.2 (kèm clusters mới).
  async applyFix(id: string, body: ApplyFixBody): Promise<DeriveResponse> {
    const r = await call<{ ok?: boolean; error?: string; message_vi?: string; message?: string; data?: DeriveResponse } & Record<string, unknown>>(
      `/v2/setup/teach/${encodeURIComponent(id)}/apply-fix`, { method: "POST", body },
    );
    if (r && r.ok === false) {
      throw new Error(r.message_vi || r.message || r.error || t(MSG.applyFixError));
    }
    return (r.data ?? r) as unknown as DeriveResponse;
  },
  // §k.1: kiểm chứng TOÀN BỘ data (async). Start (idempotent) → poll.
  async fullValidateStart(id: string): Promise<FullValidateResult> {
    const r = await call<{ ok?: boolean; error?: string; message_vi?: string; data?: FullValidateResult } & Record<string, unknown>>(
      `/v2/setup/teach/${encodeURIComponent(id)}/full-validate`, { method: "POST" },
    );
    if (r && r.ok === false) {
      throw new Error(r.message_vi || r.error || t(MSG.fullValidateError));
    }
    return (r.data ?? r) as unknown as FullValidateResult;
  },
  async getFullValidate(id: string): Promise<FullValidateResult> {
    const r = await call<{ ok?: boolean; data?: FullValidateResult } & Record<string, unknown>>(
      `/v2/setup/teach/${encodeURIComponent(id)}/full-validate`,
    );
    return (r.data ?? r) as unknown as FullValidateResult;
  },
  confirmIntake(id: string, body: Record<string, unknown>): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/intake/confirm`, { method: "POST", body });
  },
  trial(id: string, body: Record<string, unknown> = {}): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/trial`, { method: "POST", body });
  },
  validateTeam(id: string): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/validate`, { method: "POST" });
  },
  // Cửa kích hoạt của **biểu mẫu dự phòng** (WizardFlow bước 4). Facade
  // `/v2/setup/teach/{id}/activate` nay gọi CHÍNH cửa Dạy việc
  // (`routes_teach.activate_taught_workflow`), nên `worker_id` là **bắt buộc** ở cả hai
  // đường (ADR-0058; spec `v3-stage3-unblock` O-7 — một cửa kích hoạt). Kiểu `body` dưới
  // giữ luật đó ở tầng biên dịch: quên `worker_id` là lỗi TS, không phải 422 lúc chạy.
  activate(id: string, body: ActivateRequest): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/activate`, { method: "POST", body });
  },
  createSchedule(wfId: string, body: Record<string, unknown>): Promise<Record<string, unknown>> {
    return call(`/v2/setup/workflows/${encodeURIComponent(wfId)}/schedule`, { method: "POST", body });
  },
  updateSchedule(wfId: string, body: Record<string, unknown>): Promise<Record<string, unknown>> {
    return call(`/v2/setup/workflows/${encodeURIComponent(wfId)}/schedule`, { method: "PUT", body });
  },
  previewScheduleDates(wfId: string, body: Record<string, unknown>): Promise<SchedulePreview> {
    return call(`/v2/setup/workflows/${encodeURIComponent(wfId)}/schedule/preview-dates`, { method: "POST", body });
  },
  /** Xem trước lịch KHI CHƯA có quy trình (bảng kích hoạt của Dạy việc) — cùng thân, cùng kết quả (B-2). */
  previewScheduleDatesDraft(body: Record<string, unknown>): Promise<SchedulePreview> {
    return call(`/v2/setup/schedule/preview-dates`, { method: "POST", body });
  },

  // ── Tạo mới (C — OQ-7): entry from-requirement + refine ─────────────────────
  fromRequirement(form: FormData): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/from-requirement`, { method: "POST", body: form });
  },
  refineTeam(id: string, body: Record<string, unknown>): Promise<Record<string, unknown>> {
    return call(`/v2/setup/teach/${encodeURIComponent(id)}/refine`, { method: "POST", body });
  },

  // ── Record (T-11 — dạy portal): lifecycle + live-view ticket + test-run ──────
  async recordingStart(skillId: string, body: { target_url: string; success_pattern?: string | null; session_ref?: string | null; team_session_id?: string | null; source_key?: string | null }): Promise<RecordingStartResponse> {
    // Luồng provisional trả envelope {ok,data:{recording_id,source_key,ws_url}}; luồng cũ
    // trả phẳng. Bóc data nếu có để consumer đọc recording_id/ws_url ở top-level nhất quán.
    const r = await call<Record<string, unknown>>(`/v2/setup/skills/${encodeURIComponent(skillId)}/recordings/start`, { method: "POST", body });
    return (r.data ?? r) as unknown as RecordingStartResponse;
  },
  recordingStop(skillId: string, recordingId: string): Promise<Record<string, unknown>> {
    return call(`/v2/setup/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/stop`, { method: "POST" });
  },
  recordingDiscard(skillId: string, recordingId: string): Promise<Record<string, unknown>> {
    return call(`/v2/setup/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/discard`, { method: "POST" });
  },
  // Các route recording (provisional) trả envelope {ok,data} — bóc data để consumer đọc
  // field ở top-level nhất quán ((r.data ?? r) an toàn cho cả shape phẳng cũ).
  async recordingStreamTicket(skillId: string, recordingId: string): Promise<RecordingStreamTicket> {
    const r = await call<Record<string, unknown>>(`/v2/setup/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/stream-ticket`, { method: "POST" });
    return (r.data ?? r) as unknown as RecordingStreamTicket;
  },
  async recordingGet(skillId: string, recordingId: string): Promise<RecordingDetail> {
    const r = await call<Record<string, unknown>>(`/v2/setup/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}`);
    return (r.data ?? r) as unknown as RecordingDetail;
  },
  async recordingTestRun(skillId: string, recordingId: string, body: { dynamic_params: Record<string, string>; session_id?: string | null }): Promise<TestRunStart> {
    const r = await call<Record<string, unknown>>(`/v2/setup/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/test-run`, { method: "POST", body });
    return (r.data ?? r) as unknown as TestRunStart;
  },
  async recordingTestRunStatus(skillId: string, recordingId: string, invocationId?: string): Promise<TestRunStatus> {
    const q = invocationId ? qs({ invocation_id: invocationId }) : "";
    const r = await call<Record<string, unknown>>(`/v2/setup/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/test-run/status${q}`);
    return (r.data ?? r) as unknown as TestRunStatus;
  },

  // ── Step 1–2 (nguồn portal): đọc cột từ file tải về (C6) + cấu hình param động (C7) ──
  // C3 (ghi provisional trước propose) dùng lại recordingStart(sourceKey, {…, team_session_id}).
  recordingColumns(sessionId: string, recordingId: string, sourceKey?: string): Promise<RecordingColumnsResponse> {
    // sourceKey → BFF materializes the fetched file as this portal slot's sample +
    // full-read binding (portal-as-sample), so describe/build/full-validate use it.
    return call(`/v2/setup/teach/${encodeURIComponent(sessionId)}/recordings/${encodeURIComponent(recordingId)}/columns${qs({ source_key: sourceKey })}`, { method: "POST" });
  },
  getRecordingParams(sessionId: string, recordingId: string): Promise<RecordingParamsResponse> {
    return call(`/v2/setup/teach/${encodeURIComponent(sessionId)}/recordings/${encodeURIComponent(recordingId)}/params`);
  },
  setRecordingParams(sessionId: string, recordingId: string, params: RecordingParam[]): Promise<RecordingParamsResponse> {
    return call(`/v2/setup/teach/${encodeURIComponent(sessionId)}/recordings/${encodeURIComponent(recordingId)}/params`, { method: "POST", body: { params } });
  },
  // Sau khi ghi: chạy smart-detection → gợi ý tham số ngày ({{runtime.X}}). Bóc envelope.
  async recordingDetect(skillId: string, recordingId: string): Promise<RecordingDetectResult> {
    const r = await call<Record<string, unknown>>(`/v2/setup/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/detect`, { method: "POST" });
    const d = (r.data ?? r) as Record<string, unknown>;
    return {
      steps: (d.steps as RecordingStep[]) ?? [],
      suggestions: (d.suggestions as RecordingDetectResult["suggestions"]) ?? [],
    };
  },
  // Áp dụng gợi ý: lưu recorded_steps đã templatize (literal → {{runtime.param}}).
  async recordingUpdateSteps(skillId: string, recordingId: string, recorded_steps: RecordingStep[]): Promise<void> {
    await call(`/v2/setup/skills/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}`, { method: "PUT", body: { recorded_steps } });
  },
};
