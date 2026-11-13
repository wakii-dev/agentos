/**
 * Cổng DUY NHẤT đi ra core (rules §13.1 canonical path).
 *
 * Mọi request từ BFF tới core đi qua đây — không route nào tự gọi `fetch`.
 * Lý do: timeout, metric, và **bất biến "token gắn ở server"** phải đúng ở
 * mọi call-site; rải `fetch` khắp nơi là cách chắc chắn để một chỗ quên.
 *
 * Dùng `fetch` toàn cục của Node (undici, có sẵn từ Node 18 — `engines` của
 * service này là `>=20`), KHÔNG thêm HTTP client thứ hai. Body phản hồi được
 * trả về dưới dạng **stream chưa đọc** để `proxy.ts` relay SSE mà không đệm
 * cả stream vào RAM.
 *
 * Timeout: request thường dùng `config.coreTimeoutMs`; stream (SSE) **không**
 * timeout — một stream sống 10 phút là bình thường, cắt nó là bug.
 */

import type { BffConfig } from './config.js';
import type { BffMetrics } from './metrics.js';

/** Nhóm status để làm label metric (bounded cardinality). */
export function statusClass(status: number): string {
  if (status >= 500) return '5xx';
  if (status >= 400) return '4xx';
  if (status >= 300) return '3xx';
  if (status >= 200) return '2xx';
  return 'other';
}

export interface CoreRequest {
  readonly method: string;
  /** Path + query, bắt đầu bằng `/` — đã là path của core (không có `/api`). */
  readonly pathWithQuery: string;
  readonly headers: Readonly<Record<string, string>>;
  /** `RequestInit['body']` thay vì `BodyInit`: tsconfig không nạp lib DOM. */
  readonly body?: RequestInit['body'];
  /**
   * Bắt buộc là `'half'` khi `body` là stream (yêu cầu của undici/fetch).
   * Có mặt ở đây để `proxy.ts` chuyển tiếp body mà không đệm vào RAM.
   */
  readonly duplex?: 'half';
  /** `true` = không áp timeout (SSE). */
  readonly stream?: boolean;
  /** Hủy từ phía client (user đóng tab). */
  readonly signal?: AbortSignal | undefined;
}

export class CoreUnreachableError extends Error {
  constructor(override readonly cause: unknown) {
    super('không gọi được core API');
    this.name = 'CoreUnreachableError';
  }
}

/**
 * Client đã đóng kết nối trước khi core trả lời.
 *
 * Tách khỏi `CoreUnreachableError` vì hai thứ cần hai cách xử: core chết là sự
 * cố (log `error`, 502, đếm vào `status_class="error"`), còn client bỏ đi là
 * chuyện thường ngày (log `info`, không ai còn nghe phản hồi, đếm riêng vào
 * `status_class="client_abort"`).
 */
export class ClientGoneError extends Error {
  constructor(override readonly cause: unknown) {
    super('client đóng kết nối trước khi core trả lời');
    this.name = 'ClientGoneError';
  }
}

export interface CoreClient {
  send(request: CoreRequest): Promise<Response>;
}

/**
 * Nối base URL của core với path.
 *
 * `new URL(path, base)` KHÔNG dùng được: base của core có thể mang path
 * (`https://host/api`) và khi đó một path tuyệt đối `/auth/me` sẽ **xoá** phần
 * path của base. Nối chuỗi là đúng ở đây — và `coreBaseUrl` đã bỏ `/` cuối
 * trong `loadConfig`.
 */
export function coreUrl(config: BffConfig, pathWithQuery: string): string {
  const path = pathWithQuery.startsWith('/') ? pathWithQuery : `/${pathWithQuery}`;
  return `${config.coreBaseUrl}${path}`;
}

export function createCoreClient(
  config: BffConfig,
  metrics: BffMetrics,
  fetchImpl: typeof fetch = fetch,
): CoreClient {
  return {
    async send(request: CoreRequest): Promise<Response> {
      const url = coreUrl(config, request.pathWithQuery);
      const started = process.hrtime.bigint();

      // Một AbortController gộp: timeout của BFF + abort của client.
      const controller = new AbortController();
      const timer =
        request.stream === true
          ? undefined
          : setTimeout(() => controller.abort(new Error('core timeout')), config.coreTimeoutMs);
      const onClientAbort = (): void => controller.abort(new Error('client aborted'));
      request.signal?.addEventListener('abort', onClientAbort, { once: true });

      try {
        const response = await fetchImpl(url, {
          method: request.method,
          headers: { ...request.headers },
          body: request.body,
          signal: controller.signal,
          // `duplex: 'half'` chưa có trong RequestInit của lib.dom nhưng là
          // tham số thật của fetch/undici khi body là stream — cast hẹp đúng
          // chỗ này thay vì nới kiểu của cả hàm.
          ...(request.duplex === undefined ? {} : ({ duplex: request.duplex } as RequestInit)),
          // Chuyển hướng của core không được tự đi theo: một `Location` trỏ
          // ra ngoài sẽ biến BFF thành proxy mở (SSRF). Trả nguyên 3xx về
          // client và để trình duyệt quyết định.
          redirect: 'manual',
        });
        metrics.coreRequestsTotal.inc({
          method: request.method,
          status_class: statusClass(response.status),
        });
        metrics.coreLatencySeconds.observe(
          { method: request.method },
          Number(process.hrtime.bigint() - started) / 1e9,
        );
        return response;
      } catch (error) {
        // Client bỏ đi (đóng tab, điều hướng sang trang khác) **không** phải
        // core chết. Gộp hai thứ này lại là tự tạo báo động giả: mỗi lần người
        // dùng bấm Đăng xuất giữa lúc một request còn mở sẽ ghi một dòng
        // `level:50` + một điểm `status_class="error"` — rồi dashboard "core
        // lỗi" tăng vì... người dùng đổi trang. Phân biệt bằng `request.signal`
        // (chỉ client abort bật nó; timeout của BFF abort `controller` chứ
        // không abort signal của client).
        if (request.signal?.aborted === true) {
          metrics.coreRequestsTotal.inc({ method: request.method, status_class: 'client_abort' });
          throw new ClientGoneError(error);
        }
        metrics.coreRequestsTotal.inc({ method: request.method, status_class: 'error' });
        throw new CoreUnreachableError(error);
      } finally {
        if (timer !== undefined) clearTimeout(timer);
        request.signal?.removeEventListener('abort', onClientAbort);
      }
    },
  };
}

/** Header gửi kèm mọi lượt gọi core: token của user + trace + locale. */
export function coreAuthHeaders(accessToken: string): Record<string, string> {
  return { authorization: `Bearer ${accessToken}` };
}
