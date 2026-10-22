/**
 * Metric Prometheus của BFF.
 *
 * Khuôn theo đúng cách tầng Python làm (`services/infra/metrics.py`): khai báo
 * tường minh từng series ở MỘT module, không rải `new Counter(...)` khắp
 * route handler — để tên/label là thứ đọc được ở một chỗ.
 *
 * **Tiền tố `agentos_bff_` là bắt buộc** (ADR-0069): v2 và v3 chạy song song và
 * cùng bị scrape, nên một series trùng tên phát ra từ cả hai hệ sẽ làm
 * dashboard/alert không phân biệt được nguồn. Vì thế default metrics của
 * runtime Node (`process_*`, `nodejs_*`) cũng được đặt tiền tố — đánh đổi:
 * dashboard Node sẵn có cần biến prefix, bù lại 100% series của service này
 * mang `agentos_bff_` (test chốt bất biến này trong test/server.test.ts).
 *
 * Mỗi service instance có **Registry riêng** (không dùng global register):
 * tạo hai instance trong cùng một process (test, hoặc một ngày nào đó chạy
 * nhiều app) sẽ không còn ném "metric already registered".
 */

import { Counter, Histogram, Registry, collectDefaultMetrics } from '@platformatic/prom-client';

/** Tiền tố cho MỌI series của service này. */
export const METRIC_PREFIX = 'agentos_bff_';

/**
 * Nhãn `route` khi request không khớp route nào (404). Dùng hằng số thay vì
 * `request.url` để tránh nổ cardinality: path do client tự sinh thì không
 * được phép trở thành label value.
 */
export const UNMATCHED_ROUTE = '__unmatched__';

type HttpLabel = 'method' | 'route' | 'status_code';
type CoreLabel = 'method' | 'status_class';
type SessionLabel = 'event';
type RejectionLabel = 'reason';
type IdpLogoutLabel = 'result' | 'reason';

/**
 * Kết cục back-channel logout tới Keycloak (R-4) — nhãn cố định. `ended` là
 * đường đúng; mọi giá trị khác nghĩa là user session Keycloak CÓ THỂ còn sống
 * dù phiên BFF đã xoá (người kế tiếp trên cùng trình duyệt không bị ảnh hưởng —
 * phiên mật khẩu không đặt cookie SSO — nhưng session vẫn chiếm chỗ tới hết hạn).
 */
export type IdpLogoutResult = 'ended' | 'unsupported' | 'no_refresh_token' | 'http_error' | 'unavailable';

/**
 * Vì sao BFF kết thúc phiên Keycloak (nhãn `reason`): `logout` = người dùng đăng
 * xuất; `account_switch` = dọn phiên Keycloak cũ của trình duyệt trước một lượt
 * đăng nhập mới (T-4b, `idpSessionLedger.ts` — chống `DIFFERENT_USER_AUTHENTICATED`);
 * `login_refused` = Keycloak đã phát token nhưng BFF từ chối đăng nhập (chưa có đơn vị,
 * core lỗi) ⇒ phiên Keycloak vừa tạo được kết thúc ngay, không để lại cho người sau.
 */
export type IdpLogoutReason = 'logout' | 'account_switch' | 'login_refused';

/** Buckets (giây) cho latency HTTP nội bộ — đủ mịn ở dải 5ms..10s. */
const DURATION_BUCKETS = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10];

/**
 * Vòng đời phiên — nhãn cố định, không nhận giá trị từ request.
 *
 * `refreshed` / `refresh_failed` (TD-0436) là cặp để theo dõi tuổi phiên web:
 * `refreshed` tăng đều ~mỗi 4 phút cho mỗi phiên đang hoạt động là đúng;
 * `refresh_failed` tăng nghĩa là có người bị đẩy ra trang đăng nhập.
 */
export type SessionEvent =
  | 'login'
  | 'logout'
  | 'expired'
  | 'invalid'
  | 'store_error'
  | 'refreshed'
  | 'refresh_failed';

export interface BffMetrics {
  readonly registry: Registry;
  /** Đếm request tới chính BFF, theo route đã khớp. */
  readonly httpRequestsTotal: Counter<HttpLabel>;
  /** Latency của chính BFF (không phải latency của core — xem coreLatencySeconds). */
  readonly httpRequestDurationSeconds: Histogram<HttpLabel>;
  /** Đếm lượt BFF gọi core, theo nhóm status (`error` = không gọi được). */
  readonly coreRequestsTotal: Counter<CoreLabel>;
  /** Latency của biên BFF↔core. */
  readonly coreLatencySeconds: Histogram<'method'>;
  /** Vòng đời phiên: đăng nhập / đăng xuất / hết hạn / không hợp lệ / làm mới. */
  readonly sessionTotal: Counter<SessionLabel>;
  /**
   * Request bị từ chối ở cổng auth/CSRF, theo lý do. Đây là series để cảnh
   * báo: `csrf_token_mismatch` tăng vọt nghĩa là đang bị thử CSRF (hoặc FE
   * vừa deploy sai) — cả hai đều cần biết ngay.
   */
  readonly authRejectionsTotal: Counter<RejectionLabel>;
  /** Back-channel logout tới Keycloak, theo kết cục + lý do (R-4, T-4b). */
  readonly idpLogoutTotal: Counter<IdpLogoutLabel>;
}

/**
 * Tạo registry + các series của một instance BFF.
 *
 * Nhãn của biên BFF↔core cố ý **không** mang path: path do client gửi, nên
 * dùng nó làm label value là mở đường cho nổ cardinality (SDD ch.11.6 ghi
 * `{endpoint}`; ở đây là `{method,status_class}` — cùng mục đích, có chặn
 * trên số series. Ghi trong handoff là một Autonomous Decision).
 */
export function createMetrics(): BffMetrics {
  const registry = new Registry();

  collectDefaultMetrics({ register: registry, prefix: METRIC_PREFIX });

  const httpRequestsTotal = new Counter<HttpLabel>({
    name: `${METRIC_PREFIX}http_requests_total`,
    help: 'Số request HTTP mà BFF đã trả lời, theo route đã khớp.',
    labelNames: ['method', 'route', 'status_code'],
    registers: [registry],
  });

  const httpRequestDurationSeconds = new Histogram<HttpLabel>({
    name: `${METRIC_PREFIX}http_request_duration_seconds`,
    help: 'Thời gian BFF xử lý một request HTTP, tính bằng giây.',
    labelNames: ['method', 'route', 'status_code'],
    buckets: DURATION_BUCKETS,
    registers: [registry],
  });

  const coreRequestsTotal = new Counter<CoreLabel>({
    name: `${METRIC_PREFIX}core_requests_total`,
    help: 'Số lượt BFF gọi core API, theo nhóm status (2xx/3xx/4xx/5xx/error).',
    labelNames: ['method', 'status_class'],
    registers: [registry],
  });

  const coreLatencySeconds = new Histogram<'method'>({
    name: `${METRIC_PREFIX}core_latency_seconds`,
    help: 'Thời gian một lượt gọi core API, tính bằng giây.',
    labelNames: ['method'],
    buckets: DURATION_BUCKETS,
    registers: [registry],
  });

  const sessionTotal = new Counter<SessionLabel>({
    name: `${METRIC_PREFIX}session_total`,
    help: 'Sự kiện vòng đời phiên web (login/logout/expired/invalid/store_error/refreshed/refresh_failed).',
    labelNames: ['event'],
    registers: [registry],
  });

  const authRejectionsTotal = new Counter<RejectionLabel>({
    name: `${METRIC_PREFIX}auth_rejections_total`,
    help: 'Request bị cổng auth/CSRF từ chối, theo lý do.',
    labelNames: ['reason'],
    registers: [registry],
  });

  const idpLogoutTotal = new Counter<IdpLogoutLabel>({
    name: `${METRIC_PREFIX}idp_logout_total`,
    help: 'Back-channel logout tới Keycloak, theo kết cục (ended/unsupported/no_refresh_token/http_error/unavailable) và lý do (logout/account_switch/login_refused).',
    labelNames: ['result', 'reason'],
    registers: [registry],
  });

  return {
    registry,
    httpRequestsTotal,
    httpRequestDurationSeconds,
    coreRequestsTotal,
    coreLatencySeconds,
    sessionTotal,
    authRejectionsTotal,
    idpLogoutTotal,
  };
}
