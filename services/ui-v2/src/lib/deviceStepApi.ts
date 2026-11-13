/**
 * Bước "làm trên máy" của Dạy việc — typed client (spec `tax-reconciliation-onboarding`
 * R-3 · R-4, hợp đồng BE: `docs/_handoff/tax-reconciliation-onboarding-stage-1b-done.md`
 * §2.1–§2.4).
 *
 * Ba cổng đã có sẵn ở backend, file này chỉ bọc lại (rules §13.1.3 — không mở đường
 * thứ hai):
 *   • `GET  /devices/recordings/sessions/{teach_session_id}` — bản ghi đã gắn vào bước
 *     nào của phiên ("Đã ghi: N bước").
 *   • `POST /devices/recordings/{recording_id}/attach` — dùng lại một bản ghi cho bước
 *     khác (cùng cổng, khác tham số cố định).
 *   • `PATCH /teach/{id}/skills/{skill}/operations/{op}/fetch-source` — sửa tham số cố
 *     định (`dynamic_params`) của bước qua CÙNG đường sửa đặc tả có kiểm (fail-closed).
 *   • `PUT  /devices/recordings/{recording_id}/effect` — đổi loại thao tác của bản ghi
 *     (TD-0674, hợp đồng C-1): `read` chạy không hỏi, `write` hỏi xác nhận trước khi gửi.
 *
 * Yêu cầu ghi gửi sang Cowork là một **deep link** trên scheme đã đăng ký của app
 * (`rai-cowork://`, ADR-0066 — hiện chỉ có `pair`). `record` là hợp đồng MỚI cho app
 * Cowork (vùng D) — xem `docs/_handoff/tax-reconciliation-onboarding-stage-2c-done.md`.
 * Cùng một chuỗi vừa là link bấm được vừa là "mã" để dán vào Cowork khi trình duyệt
 * không mở được app (một định dạng, không hai).
 *
 * Mọi request qua `lib/http.ts::call` (rules §3.7).
 */
import { call } from "@/lib/http";

/**
 * Loại thao tác của một bản ghi (TD-0674): `read` = tải về / tra cứu, chạy không hỏi;
 * `write` = gửi / nộp dữ liệu, máy dừng hỏi xác nhận trước khi gửi. Server trả `null`
 * cho bản ghi chưa phân loại — mọi nơi coi là `write` (fail-closed).
 */
export type RecordingEffect = "read" | "write";

/** Một bước đã gắn bản ghi — `GET /devices/recordings/sessions/{id}` → `steps[]`. */
export interface TeachStepRecording {
  step_key: string;
  recording_id: string;
  /** `true` = ghi cho chính bước này; `false` = gắn lại một bản ghi có sẵn. */
  recorded_here: boolean;
  name?: string | null;
  version?: number | null;
  status?: string | null;
  target_url?: string | null;
  /** Số thao tác đã ghi (kể cả mốc kết thúc đăng nhập). */
  step_count: number;
  recorded_at?: string | null;
  bound_at?: string | null;
  /** Loại thao tác; `null`/thiếu = chưa phân loại ⇒ coi là `write`. */
  effect?: RecordingEffect | null;
}

/**
 * Yêu cầu ghi gửi sang Cowork — hợp đồng chốt với vùng D:
 * `rai-cowork://record?teach_session_id=<id>&step_key=<key>[&start_url=<url>][&label=<nhãn bước>]`.
 */
export interface CoworkRecordRequest {
  teach_session_id: string;
  step_key: string;
  /** Địa chỉ mở sẵn ở tab mới (tuỳ chọn; chỉ http/https). */
  start_url?: string | null;
  /** Nhãn bước để Cowork hiển thị (tuỳ chọn). */
  label?: string | null;
}

export const COWORK_SCHEME = "rai-cowork";

/** Deep link / mã ghi cho một bước. Thứ tự tham số cố định để chuỗi ổn định. */
export function coworkRecordLink(request: CoworkRecordRequest): string {
  const params = new URLSearchParams();
  params.set("teach_session_id", request.teach_session_id);
  params.set("step_key", request.step_key);
  const start = recordableStartUrl(request.start_url);
  if (start) params.set("start_url", start);
  // Cowork refuses the WHOLE link for a label with control characters or over 200
  // characters (`ipc_links.rs::read_label`), so the label is made acceptable here.
  // eslint-disable-next-line no-control-regex
  const label = Array.from((request.label ?? "").replace(/[\u0000-\u001f\u007f-\u009f]+/g, " ").trim())
    .slice(0, 200).join("").trim();
  if (label) params.set("label", label);
  // URLSearchParams mã hoá kiểu form (khoảng trắng → "+"); hợp đồng dùng
  // encodeURIComponent nên đổi "+" về "%20" (dấu "+" thật đã là "%2B").
  return `${COWORK_SCHEME}://record?${params.toString().replace(/\+/g, "%20")}`;
}

/**
 * Mở CÙNG phiên dạy trên Cowork (spec teach-recorded-workflow-e2e R-1, D-13):
 * `rai-cowork://teach?id=<session_id>` — Cowork chỉ nhận `id` khớp `[A-Za-z0-9_-]{1,128}`
 * (`ipc_links.rs::parse_teach_open`), nên mã khác mẫu ⇒ `null` (không đưa link hỏng ra).
 */
export function coworkTeachLink(sessionId: string): string | null {
  return /^[A-Za-z0-9_-]{1,128}$/.test(sessionId) ? `${COWORK_SCHEME}://teach?id=${sessionId}` : null;
}

/**
 * `start_url` as Cowork accepts it (`ipc_links.rs::read_start_url`): http(s) with a
 * host, ≤ 2048 characters, no `user:pass@`. Anything else is LEFT OUT (the person
 * types the address in Cowork) rather than sent and refusing the whole link.
 */
function recordableStartUrl(raw: string | null | undefined): string | null {
  const start = (raw ?? "").trim();
  if (!start || start.length > 2048 || !/^https?:\/\//i.test(start)) return null;
  try {
    const url = new URL(start);
    if (!url.hostname || url.username || url.password) return null;
  } catch {
    return null;
  }
  return start;
}

export const deviceStepApi = {
  async listSessionRecordings(teachSessionId: string): Promise<TeachStepRecording[]> {
    const response = await call<{ steps?: TeachStepRecording[] }>(
      `/devices/recordings/sessions/${encodeURIComponent(teachSessionId)}`,
    );
    return Array.isArray(response.steps) ? response.steps : [];
  },

  attachRecording(
    recordingId: string,
    body: { teach_session_id: string; step_key: string },
  ): Promise<{ recording_id: string; step_key: string }> {
    return call(`/devices/recordings/${encodeURIComponent(recordingId)}/attach`, {
      method: "POST",
      body,
    });
  },

  /** Đổi loại thao tác của bản ghi. 409 khi đặt `read` cho bản ghi đã đóng băng. */
  setRecordingEffect(
    recordingId: string,
    effect: RecordingEffect,
  ): Promise<{ recording_id: string; effect: RecordingEffect }> {
    return call(`/devices/recordings/${encodeURIComponent(recordingId)}/effect`, {
      method: "PUT",
      body: { effect },
    });
  },

  setFixedParams(
    sessionId: string,
    skillId: string,
    opId: string,
    fixedParams: Record<string, string>,
  ): Promise<Record<string, unknown>> {
    return call(
      `/teach/${encodeURIComponent(sessionId)}/skills/${encodeURIComponent(skillId)}`
        + `/operations/${encodeURIComponent(opId)}/fetch-source`,
      { method: "PATCH", body: { source: "recording", config: { dynamic_params: fixedParams } } },
    );
  },
};
