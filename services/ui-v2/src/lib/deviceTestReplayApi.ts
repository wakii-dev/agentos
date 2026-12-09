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
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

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

const MSG = defineMessages({
  stepFailed: { id: "work.devices-api.replay.fail-step-failed", defaultMessage: "Một bước không chạy được trên trang.", description: "Lý do chạy thử không đạt: step_failed" },
  loginRequired: { id: "work.devices-api.replay.fail-login-required", defaultMessage: "Trang đòi đăng nhập — đăng nhập trên máy rồi chạy thử lại.", description: "Lý do chạy thử không đạt: login_required" },
  accountMismatch: { id: "work.devices-api.replay.fail-account-mismatch", defaultMessage: "Tài khoản đang đăng nhập không khớp dòng tham số — đã dừng, không tải.", description: "Lý do chạy thử không đạt: account_mismatch" },
  expectationFailed: { id: "work.devices-api.replay.fail-expectation", defaultMessage: "File tải về không khớp kỳ vọng.", description: "Lý do chạy thử không đạt: expectation_failed" },
  timeout: { id: "work.devices-api.replay.fail-timeout", defaultMessage: "Máy không trả kết quả kịp — thử lại.", description: "Lý do chạy thử không đạt: timeout" },
  writeDenied: { id: "work.devices-api.replay.fail-write-denied", defaultMessage: "Máy chưa có quyền ghi tệp. Trong Thiết bị, hãy liên kết lại máy với quyền “Ghi tệp trong thư mục được cấp”, rồi chạy thử lại.", description: "Lý do chạy thử không đạt: write_denied" },
  deviceOffline: { id: "work.devices-api.replay.fail-device-offline", defaultMessage: "Máy của bạn đang offline — mở Cowork rồi thử lại.", description: "Lý do chạy thử không đạt: device_offline" },
  profileMissing: { id: "work.devices-api.replay.fail-profile-missing", defaultMessage: "Thiếu hồ sơ trình duyệt cho bước này.", description: "Lý do chạy thử không đạt: profile_missing" },
  profileUnavailable: { id: "work.devices-api.replay.fail-profile-unavailable", defaultMessage: "Hồ sơ trình duyệt cách ly chưa có tiện ích Cowork.", description: "Lý do chạy thử không đạt: profile_unavailable" },
  paramInvalid: { id: "work.devices-api.replay.fail-param-invalid", defaultMessage: "Giá trị tham số mẫu không hợp lệ.", description: "Lý do chạy thử không đạt: param_invalid" },
  failGeneric: { id: "work.devices-api.replay.fail-generic", defaultMessage: "Chạy thử không đạt.", description: "Câu chung khi chạy thử không đạt (lý do lạ/vắng)" },
  tabLost: { id: "work.devices-api.replay.code-tab-lost", defaultMessage: "Mất kết nối với tab trình duyệt — giữ tab mở rồi chạy thử lại.", description: "Mã lỗi họ mất tab trình duyệt (no_active_tab, tab_busy, attach_failed…)" },
  elementNotFound: { id: "work.devices-api.replay.code-element-not-found", defaultMessage: "Không tìm thấy nút/ô trên trang — trang có thể đã đổi giao diện hoặc chưa tải xong.", description: "Mã lỗi element_not_found" },
  elementNotActionable: { id: "work.devices-api.replay.code-element-not-actionable", defaultMessage: "Nút/ô trên trang chưa sẵn sàng để thao tác (trang còn đang tải, nút bị khoá hoặc đang bị che) — chờ trang tải xong rồi chạy thử lại.", description: "Mã lỗi element_not_actionable" },
  noSelector: { id: "work.devices-api.replay.code-no-selector", defaultMessage: "Bước này không còn cách nhận ra nút/ô trên trang — ghi lại bước này.", description: "Mã lỗi no_selector" },
  selectFailed: { id: "work.devices-api.replay.code-select-failed", defaultMessage: "Không chọn được giá trị trong ô chọn.", description: "Mã lỗi select_failed" },
  resultEmpty: { id: "work.devices-api.replay.code-result-empty", defaultMessage: "Ô cần đọc kết quả đang trống.", description: "Mã lỗi result_empty" },
  dateReadback: { id: "work.devices-api.replay.code-date-readback", defaultMessage: "Ô ngày không giữ đúng ngày cần nhập (có thể vẫn là ngày mặc định của trang) — đã dừng, không tìm/tải theo ngày sai.", description: "Mã lỗi date_readback_mismatch" },
  inputReadback: { id: "work.devices-api.replay.code-input-readback", defaultMessage: "Ô nhập không giữ đúng giá trị vừa gõ — đã dừng, kiểm tra lại ô này hoặc ghi lại bước.", description: "Mã lỗi input_readback_mismatch" },
  urlMissing: { id: "work.devices-api.replay.code-url-missing", defaultMessage: "Bước mở trang thiếu địa chỉ.", description: "Mã lỗi url_missing" },
  downloadTimeout: { id: "work.devices-api.replay.code-download-timeout", defaultMessage: "Chờ quá lâu mà không thấy file tải về.", description: "Mã lỗi download_timeout" },
  downloadWatcher: { id: "work.devices-api.replay.code-download-watcher", defaultMessage: "Không theo dõi được lượt tải file trên trình duyệt.", description: "Mã lỗi download_watcher_missing" },
  eventTimeout: { id: "work.devices-api.replay.code-event-timeout", defaultMessage: "Trang tải quá lâu (hết thời gian chờ).", description: "Mã lỗi event_timeout" },
  pageException: { id: "work.devices-api.replay.code-page-exception", defaultMessage: "Trang báo lỗi khi chạy bước này.", description: "Mã lỗi page_exception" },
  stopBefore: { id: "work.devices-api.replay.code-stop-before", defaultMessage: "Không tới được điểm dừng trước bước gửi.", description: "Mã lỗi stop_before_seq_not_reached" },
  dynamicParam: { id: "work.devices-api.replay.code-dynamic-param", defaultMessage: "Thiếu giá trị tham số cho bước này.", description: "Mã lỗi dynamic_param_missing" },
  accountParam: { id: "work.devices-api.replay.code-account-param", defaultMessage: "Thiếu giá trị để kiểm tài khoản.", description: "Mã lỗi account_check_param_missing" },
  accountUnbound: { id: "work.devices-api.replay.code-account-unbound", defaultMessage: "Bước kiểm tài khoản không gắn với bước nào của bản ghi.", description: "Mã lỗi account_check_unbound" },
  unsupportedAction: { id: "work.devices-api.replay.code-unsupported-action", defaultMessage: "Bản ghi có thao tác Cowork chưa hỗ trợ.", description: "Mã lỗi unsupported_action" },
  busy: { id: "work.devices-api.replay.code-busy", defaultMessage: "Trình duyệt đang chạy một việc khác — đợi xong rồi chạy thử lại.", description: "Mã lỗi busy" },
  cancelled: { id: "work.devices-api.replay.code-cancelled", defaultMessage: "Lượt chạy thử đã bị huỷ.", description: "Mã lỗi cancelled — lần chạy thử (không phải ca làm) bị huỷ" },
  unparseable: { id: "work.devices-api.replay.code-unparseable", defaultMessage: "Máy báo lỗi nhưng mã lỗi không đọc được.", description: "Mã lỗi reason_unparseable" },
  unknownCode: { id: "work.devices-api.replay.code-unknown", defaultMessage: "Lỗi trên máy khi chạy thử (mã: {code}).", description: "Mã lỗi lạ; {code} = mã thô để báo hỗ trợ" },
  deviceUnavailable: { id: "work.devices-api.replay.refuse-device-unavailable", defaultMessage: "Máy đã chọn bị thu hồi hoặc không được phép chạy lại thao tác web — kiểm tra máy trong trang Thiết bị rồi chạy lại.", description: "409 device_unavailable khi xếp lần chạy thử" },
  grantMissing: { id: "work.devices-api.replay.refuse-grant-missing", defaultMessage: "Bản ghi có bước tải file nhưng chưa máy nào của bạn có thư mục “Đọc và ghi” để nhận file — vào Thiết bị → “Cấp quyền thư mục” trên máy, chọn chế độ “Đọc và ghi”, rồi chạy lại.", description: "409 download_grant_missing khi xếp lần chạy thử; nhãn trong ngoặc kép là tên nút/chế độ trên trang Thiết bị" },
  writeCapMissing: { id: "work.devices-api.replay.refuse-write-cap-missing", defaultMessage: "Máy chưa được cấp quyền ghi tệp (file.write) nên không nhận được file tải về — máy cần quyền “Ghi tệp trong thư mục được cấp” (chọn khi “Liên kết máy mới” ở trang Thiết bị) và một thư mục “Đọc và ghi” (“Cấp quyền thư mục”), rồi chạy lại.", description: "409 download_write_capability_missing khi xếp lần chạy thử" },
});

/** Nhãn cho `fail_reason` đã biết; lạ ⇒ câu chung (không in mã thô). */
const FAIL_REASON_LABELS: Record<string, MessageDescriptor> = {
  step_failed: MSG.stepFailed,
  login_required: MSG.loginRequired,
  account_mismatch: MSG.accountMismatch,
  expectation_failed: MSG.expectationFailed,
  timeout: MSG.timeout,
  device_offline: MSG.deviceOffline,
  write_denied: MSG.writeDenied,
  profile_missing: MSG.profileMissing,
  profile_unavailable: MSG.profileUnavailable,
  param_invalid: MSG.paramInvalid,
};

export function failReasonLabel(reason: string | null | undefined): string {
  if (!reason) return t(MSG.failGeneric);
  return t(FAIL_REASON_LABELS[reason] ?? MSG.failGeneric);
}

/**
 * Câu cho các HỌ mã lỗi mà tiện ích Cowork thật sự phát ra (`apps/cowork-extension/src`
 * `replay.ts` · `input-fill.ts` · `replay-job.ts` · `account-check.ts` · `steps.ts` · `cdp.ts`; host lọc ở
 * `test_replay.rs::reason_code`). Khoá = mã đã bỏ tiền tố `step_<n>_` và phần sau `:`.
 */
const FAILURE_CODE_LABELS: Record<string, MessageDescriptor> = {
  element_not_found: MSG.elementNotFound,
  element_not_actionable: MSG.elementNotActionable,
  no_selector: MSG.noSelector,
  select_failed: MSG.selectFailed,
  result_empty: MSG.resultEmpty,
  date_readback_mismatch: MSG.dateReadback,
  input_readback_mismatch: MSG.inputReadback,
  url_missing: MSG.urlMissing,
  download_timeout: MSG.downloadTimeout,
  download_watcher_missing: MSG.downloadWatcher,
  event_timeout: MSG.eventTimeout,
  page_exception: MSG.pageException,
  stop_before_seq_not_reached: MSG.stopBefore,
  dynamic_param_missing: MSG.dynamicParam,
  account_check_param_missing: MSG.accountParam,
  account_check_unbound: MSG.accountUnbound,
  unsupported_action: MSG.unsupportedAction,
  busy: MSG.busy,
  cancelled: MSG.cancelled,
  no_active_tab: MSG.tabLost,
  tab_busy: MSG.tabLost,
  tab_create_failed: MSG.tabLost,
  attach_failed: MSG.tabLost,
  session_detached: MSG.tabLost,
  replay_detached: MSG.tabLost,
  reason_unparseable: MSG.unparseable,
};

/** Câu cho `reason_code`; mã lạ ⇒ câu chung kèm mã (để báo hỗ trợ), vắng ⇒ `null`. */
export function failureCodeLabel(code: string | null | undefined): string | null {
  if (!code) return null;
  const family = code.replace(/^step_\d+_/, "").split(":")[0];
  const known = FAILURE_CODE_LABELS[family];
  return known ? t(known) : t(MSG.unknownCode, { code });
}

/**
 * Mã 409 của `POST /devices/test-replays` (`agentos-core.yaml`): trạng thái của MÁY
 * (quyền, thư mục được cấp) chứ không phải của bản ghi — sửa ở trang Thiết bị. Server
 * trả `detail` là MÃ (`replay_test.create`), nên phải đổi sang câu đã dịch ở đây thay
 * vì in mã thô.
 */
const CREATE_REFUSAL_LABELS: Record<string, MessageDescriptor> = {
  device_unavailable: MSG.deviceUnavailable,
  download_grant_missing: MSG.grantMissing,
  download_write_capability_missing: MSG.writeCapMissing,
};

/** Chữ lỗi khi xếp lần chạy thử: mã 409 đã biết ⇒ câu riêng; còn lại ⇒ `formatApiError`. */
export function testReplayCreateErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.status === 409) {
    try {
      const code = (JSON.parse(error.body) as { detail?: unknown }).detail;
      if (typeof code === "string" && Object.hasOwn(CREATE_REFUSAL_LABELS, code)) {
        return t(CREATE_REFUSAL_LABELS[code]);
      }
    } catch {
      // không phải body canonical — để bộ định dạng chung xử lý
    }
  }
  return formatApiError(error, fallback);
}
