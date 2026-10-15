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

/** Buckets (giây) cho latency HTTP nội bộ — đủ mịn ở dải 5ms..10s. */
const DURATION_BUCKETS = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10];

export interface BffMetrics {
  readonly registry: Registry;
  /** Đếm request tới chính BFF, theo route đã khớp. */
  readonly httpRequestsTotal: Counter<HttpLabel>;
  /** Latency của chính BFF (không phải latency của core — đó là T-36). */
  readonly httpRequestDurationSeconds: Histogram<HttpLabel>;
}

/**
 * Tạo registry + các series của một instance BFF.
 *
 * Series của biên BFF↔core (`agentos_bff_requests_total{screen,status}`,
 * `agentos_bff_core_latency_seconds{endpoint}`,
 * `agentos_bff_session_total{event}` — SDD ch.11.6) **chưa** khai ở đây:
 * chúng thuộc T-36, nơi có screen/session thật. Khai sớm sẽ chốt label trước
 * khi biết hình, và một series luôn bằng 0 thì tệ hơn là không có.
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

  return { registry, httpRequestsTotal, httpRequestDurationSeconds };
}
