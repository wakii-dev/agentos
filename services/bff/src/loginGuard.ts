/**
 * Cổng throttle + audit của CORE cho đăng nhập mật khẩu qua OIDC (TD-0801).
 *
 * Từ fix/v3-login-single-client, BFF tự làm password grant bằng client OIDC của
 * nó ⇒ core `/auth/login` không còn thấy lượt đăng nhập nào. Quyết định B
 * 2026-10-21: **core vẫn là nơi quyết**. BFF hỏi core TRƯỚC grant (throttle theo
 * username, cùng bucket với core `/auth/login`) và báo core SAU grant (một dòng
 * audit `login` / `login_failed`). Code throttle/audit chỉ có ở core
 * (`routes_auth_internal.py` → `routes_auth.throttle_login` / `record_login`).
 *
 * Fail-closed: không gọi được core, core trả lỗi, hoặc thiếu token nội bộ ⇒
 * `unavailable` ⇒ route trả 503 — KHÔNG BAO GIỜ cho đăng nhập đi tiếp mà
 * không throttle / không audit.
 *
 * Xác thực server-to-server: `Authorization: Bearer AGENTOS_BFF_INTERNAL_TOKEN`
 * (cùng mẫu shared-secret với các cổng `/internal/*` khác của core). Đường này
 * nằm trong `DENIED_CORE_PATHS` nên `/bff/api/*` không bao giờ chuyển tiếp tới.
 */

import type { BffConfig } from './config.js';
import type { CoreClient } from './coreClient.js';

export const LOGIN_CHECK_PATH = '/internal/bff/login/check';
export const LOGIN_AUDIT_PATH = '/internal/bff/login/audit';

/** Khớp enum đóng `LoginFailureReason` ở core — không có chữ tự do từ IdP. */
export type LoginFailureReason =
  | 'invalid_credentials'
  | 'no_tenant'
  | 'login_misconfigured'
  | 'idp_unavailable'
  | 'profile_unavailable';

export type LoginCheck =
  | { readonly kind: 'allowed' }
  | { readonly kind: 'throttled'; readonly retryAfter: string }
  | { readonly kind: 'unavailable'; readonly detail: string };

export interface LoginAttempt {
  readonly username: string;
  readonly clientIp: string;
  readonly userAgent: string;
}

/** `Retry-After` hợp lệ = số giây nguyên dương; khác thế ⇒ 60 (không đoán 0). */
function retryAfterOf(response: Response): string {
  const raw = response.headers.get('retry-after') ?? '';
  return /^[1-9]\d{0,5}$/.test(raw) ? raw : '60';
}

export class LoginGuard {
  constructor(
    private readonly core: CoreClient,
    private readonly config: BffConfig,
  ) {}

  private async post(path: string, body: unknown): Promise<Response | string> {
    const token = this.config.coreInternalToken;
    if (token === undefined) return 'internal_token_missing';
    try {
      return await this.core.send({
        method: 'POST',
        pathWithQuery: path,
        headers: {
          authorization: `Bearer ${token}`,
          'content-type': 'application/json',
          accept: 'application/json',
        },
        body: JSON.stringify(body),
      });
    } catch {
      return 'core_unreachable';
    }
  }

  /** TRƯỚC grant: core cho phép, hay 429 + `Retry-After`. */
  async check(username: string): Promise<LoginCheck> {
    const response = await this.post(LOGIN_CHECK_PATH, { username });
    if (typeof response === 'string') return { kind: 'unavailable', detail: response };
    await response.body?.cancel().catch(() => undefined);
    if (response.status === 200) return { kind: 'allowed' };
    if (response.status === 429) return { kind: 'throttled', retryAfter: retryAfterOf(response) };
    return { kind: 'unavailable', detail: `core_status_${response.status}` };
  }

  /**
   * SAU grant: một dòng audit ở core. `true` = đã ghi. Caller quyết định có
   * fail-closed hay không (thành công ⇒ không phát phiên khi chưa ghi được).
   */
  async audit(attempt: LoginAttempt, failure: LoginFailureReason | null): Promise<boolean> {
    const response = await this.post(LOGIN_AUDIT_PATH, {
      username: attempt.username.slice(0, 256),
      outcome: failure === null ? 'success' : 'failure',
      ...(failure === null ? {} : { reason: failure }),
      client_ip: attempt.clientIp.slice(0, 64),
      user_agent: attempt.userAgent.slice(0, 512),
    });
    if (typeof response === 'string') return false;
    await response.body?.cancel().catch(() => undefined);
    return response.ok;
  }
}
