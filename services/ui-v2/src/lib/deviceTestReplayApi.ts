/**
 * "Chạy thử bước này" — typed client của `POST /devices/test-replays`,
 * `GET /devices/test-replays?teach_session_id=` (lần mới nhất của mỗi bước),
 * `GET /devices/test-replays/{id}` và `GET …/{id}/screenshot` (spec `teach-recorded-workflow-e2e` R-6 · D-6; hợp
 * đồng `agentos-core.yaml` `DeviceTestReplay*`; BE `services/api/routes_device_test_replays.py`).
 *
 * Một lần chạy thử là một job máy kind `replay_test` — KHÔNG phải một lượt chạy
 * production (không tạo `runs`). Server so kỳ vọng ↔ thực tế một cách tất định (`diff`)
 * và trả tối đa 5 dòng xem trước. `stale` do SERVER tính mỗi lần đọc (bản ghi hoặc
 * schema tham số đổi sau lần thử ⇒ bằng chứng hết hiệu lực) — FE không tự suy.
 *
 * Mọi request qua `lib/http.ts::call` (rules §3.7).
 */
import { ApiError, call, qs } from "@/lib/http";
import { formatApiError } from "@/lib/teachErrors";

/** `edge_test_replays.verdict` nguyên văn. */
export type DeviceTestReplayVerdict = "pending" | "pass" | "fail" | "error";

export interface DeviceTestReplayStep {
  seq: number;
  action: string;
  status: "ok" | "failed" | "skipped";
  error?: string | null;
  /** Ảnh chụp bước lỗi — chỉ tải qua API có kiểm chủ, không có URL công khai. */
  screenshot_object_key?: string | null;
}

/** So kỳ vọng ↔ thực tế (D-6). Thành viên `null` = không khai ⇒ không kiểm. */
export interface DeviceTestReplayDiff {
  ok: boolean;
  file_kind?: { expected?: string; actual?: string | null; ok?: boolean } | null;
  required_columns?: { missing?: string[]; ok?: boolean } | null;
  row_count?: { actual?: number; min?: number | null; max?: number | null; ok?: boolean } | null;
  account_check?: { mismatched_keys?: string[]; ok?: boolean } | null;
}

export interface DeviceTestReplay {
  test_replay_id: string;
  teach_session_id: string;
  step_key: string;
  recording_id: string;
  recording_version: number;
  param_schema_hash: string;
  verdict: DeviceTestReplayVerdict;
  /** Bản ghi / schema tham số đã đổi sau lần thử này ⇒ không còn là bằng chứng. */
  stale: boolean;
  created_at: string;
  finished_at?: string | null;
  fail_reason?: string | null;
  failed_step_seq?: number | null;
  /**
   * Mã lỗi trình duyệt đã lọc (TD-1157) — vd `step_2_element_not_found`, `busy`; luôn là MÃ,
   * không bao giờ chữ tự do. Hiển thị qua `failureCodeLabel`, không render thô.
   */
  reason_code?: string | null;
  step_results?: DeviceTestReplayStep[];
  diff?: DeviceTestReplayDiff | null;
  preview?: { columns: string[]; rows: (string | number | boolean | null)[][] } | null;
  file?: { object_key: string; filename?: string | null; bytes?: number | null } | null;
  params?: Record<string, unknown>;
}

export interface DeviceTestReplayCreate {
  teach_session_id: string;
  step_key: string;
  recording_id: string;
  /** Giá trị mẫu theo khoá tham số (ngày ISO 8601). Thiếu `runtime` ⇒ server dùng mặc định. */
  sample?: Record<string, string | number | boolean>;
  /** Thử với một dòng ĐÃ LƯU của danh sách tham số (`wpr_…`) — giá trị + hồ sơ của dòng đó. */
  param_set_row_key?: string | null;
}

/** Nhịp hỏi lại khi lần thử còn `pending` (máy chưa báo). */
export const TEST_REPLAY_POLL_MS = 2000;

export const deviceTestReplayApi = {
  /** Xếp một lần chạy thử lên máy của chính mình (202). */
  create(body: DeviceTestReplayCreate): Promise<DeviceTestReplay> {
    return call(`/devices/test-replays`, { method: "POST", body });
  },

  get(testReplayId: string): Promise<DeviceTestReplay> {
    return call(`/devices/test-replays/${encodeURIComponent(testReplayId)}`);
  },

  /**
   * Lần chạy thử MỚI NHẤT của mỗi bước máy của một phiên dạy (`DeviceTestReplayList`) — mở
   * phiên đọc cái này thay vì phát lại luồng sự kiện từ seq 0 để dựng lại con trỏ.
   */
  async listForSession(teachSessionId: string): Promise<DeviceTestReplay[]> {
    const list = await call<{ items?: DeviceTestReplay[] }>(
      `/devices/test-replays${qs({ teach_session_id: teachSessionId })}`,
    );
    return Array.isArray(list?.items) ? list.items : [];
  },

  /**
   * Ảnh chụp màn hình ở bước lỗi (`image/jpeg`, đi QUA API có kiểm chủ — không URL công khai,
   * `Cache-Control: private, no-store`). `seq` vắng ⇒ bước lỗi (`failed_step_seq`).
   */
  screenshot(testReplayId: string, seq?: number | null): Promise<Blob> {
    return call<Blob>(
      `/devices/test-replays/${encodeURIComponent(testReplayId)}/screenshot${qs({ seq: seq ?? undefined })}`,
    );
  },
};

/** Nhãn tiếng Việt cho `fail_reason` đã biết; lạ ⇒ câu chung (không in mã thô). */
const FAIL_REASON_LABELS: Record<string, string> = {
  step_failed: "Một bước không chạy được trên trang.",
  login_required: "Trang đòi đăng nhập — đăng nhập trên máy rồi chạy thử lại.",
  account_mismatch: "Tài khoản đang đăng nhập không khớp dòng tham số — đã dừng, không tải.",
  expectation_failed: "File tải về không khớp kỳ vọng.",
  timeout: "Máy không trả kết quả kịp — thử lại.",
  device_offline: "Máy của bạn đang offline — mở Cowork rồi thử lại.",
  profile_missing: "Thiếu hồ sơ trình duyệt cho bước này.",
  profile_unavailable: "Hồ sơ trình duyệt cách ly chưa có tiện ích Cowork.",
  param_invalid: "Giá trị tham số mẫu không hợp lệ.",
};

export function failReasonLabel(reason: string | null | undefined): string {
  if (!reason) return "Chạy thử không đạt.";
  return FAIL_REASON_LABELS[reason] ?? "Chạy thử không đạt.";
}

const TAB_LOST = "Mất kết nối với tab trình duyệt — giữ tab mở rồi chạy thử lại.";

/**
 * Câu tiếng Việt cho các HỌ mã lỗi mà tiện ích Cowork thật sự phát ra (`apps/cowork-extension/src`
 * `replay.ts` · `input-fill.ts` · `replay-job.ts` · `account-check.ts` · `steps.ts` · `cdp.ts`; host lọc ở
 * `test_replay.rs::reason_code`). Khoá = mã đã bỏ tiền tố `step_<n>_` và phần sau `:`.
 */
const FAILURE_CODE_LABELS: Record<string, string> = {
  element_not_found: "Không tìm thấy nút/ô trên trang — trang có thể đã đổi giao diện hoặc chưa tải xong.",
  element_not_actionable: "Nút/ô trên trang chưa sẵn sàng để thao tác (trang còn đang tải, nút bị khoá hoặc đang bị che) — chờ trang tải xong rồi chạy thử lại.",
  no_selector: "Bước này không còn cách nhận ra nút/ô trên trang — ghi lại bước này.",
  select_failed: "Không chọn được giá trị trong ô chọn.",
  result_empty: "Ô cần đọc kết quả đang trống.",
  date_readback_mismatch: "Ô ngày không giữ đúng ngày cần nhập (có thể vẫn là ngày mặc định của trang) — đã dừng, không tìm/tải theo ngày sai.",
  input_readback_mismatch: "Ô nhập không giữ đúng giá trị vừa gõ — đã dừng, kiểm tra lại ô này hoặc ghi lại bước.",
  url_missing: "Bước mở trang thiếu địa chỉ.",
  download_timeout: "Chờ quá lâu mà không thấy file tải về.",
  download_watcher_missing: "Không theo dõi được lượt tải file trên trình duyệt.",
  event_timeout: "Trang tải quá lâu (hết thời gian chờ).",
  page_exception: "Trang báo lỗi khi chạy bước này.",
  stop_before_seq_not_reached: "Không tới được điểm dừng trước bước gửi.",
  dynamic_param_missing: "Thiếu giá trị tham số cho bước này.",
  account_check_param_missing: "Thiếu giá trị để kiểm tài khoản.",
  account_check_unbound: "Bước kiểm tài khoản không gắn với bước nào của bản ghi.",
  unsupported_action: "Bản ghi có thao tác Cowork chưa hỗ trợ.",
  busy: "Trình duyệt đang chạy một việc khác — đợi xong rồi chạy thử lại.",
  cancelled: "Lượt chạy thử đã bị huỷ.",
  no_active_tab: TAB_LOST,
  tab_busy: TAB_LOST,
  tab_create_failed: TAB_LOST,
  attach_failed: TAB_LOST,
  session_detached: TAB_LOST,
  replay_detached: TAB_LOST,
  reason_unparseable: "Máy báo lỗi nhưng mã lỗi không đọc được.",
};

/** Câu cho `reason_code`; mã lạ ⇒ câu chung kèm mã (để báo hỗ trợ), vắng ⇒ `null`. */
export function failureCodeLabel(code: string | null | undefined): string | null {
  if (!code) return null;
  const family = code.replace(/^step_\d+_/, "").split(":")[0];
  return FAILURE_CODE_LABELS[family] ?? `Lỗi trên máy khi chạy thử (mã: ${code}).`;
}

/**
 * Mã 409 của `POST /devices/test-replays` (`agentos-core.yaml`): trạng thái của MÁY
 * (quyền, thư mục được cấp) chứ không phải của bản ghi — sửa ở trang Thiết bị. Server
 * trả `detail` là MÃ (`replay_test.create`), nên phải đổi sang câu tiếng Việt ở đây thay
 * vì in mã thô.
 */
const CREATE_REFUSAL_LABELS: Record<string, string> = {
  device_unavailable:
    "Máy đã chọn bị thu hồi hoặc không được phép chạy lại thao tác web — kiểm tra máy trong trang Thiết bị rồi chạy lại.",
  download_grant_missing:
    "Bản ghi có bước tải file nhưng chưa máy nào của bạn có thư mục “Đọc và ghi” để nhận file — vào Thiết bị → “Cấp quyền thư mục” trên máy, chọn chế độ “Đọc và ghi”, rồi chạy lại.",
  download_write_capability_missing:
    "Máy chưa được cấp quyền ghi tệp (file.write) nên không nhận được file tải về — máy cần quyền “Ghi tệp trong thư mục được cấp” (chọn khi “Liên kết máy mới” ở trang Thiết bị) và một thư mục “Đọc và ghi” (“Cấp quyền thư mục”), rồi chạy lại.",
};

/** Chữ lỗi khi xếp lần chạy thử: mã 409 đã biết ⇒ câu riêng; còn lại ⇒ `formatApiError`. */
export function testReplayCreateErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.status === 409) {
    try {
      const code = (JSON.parse(error.body) as { detail?: unknown }).detail;
      if (typeof code === "string" && Object.hasOwn(CREATE_REFUSAL_LABELS, code)) {
        return CREATE_REFUSAL_LABELS[code];
      }
    } catch {
      // không phải body canonical — để bộ định dạng chung xử lý
    }
  }
  return formatApiError(error, fallback);
}
