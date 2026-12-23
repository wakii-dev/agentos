/**
 * Trao refresh token của lượt đăng nhập SSO cho core (#2207, spec
 * `item-actor-sso-token-refresh` phương án A).
 *
 * Bước `item_actor_sso` gọi hệ thống công ty bằng phiên đăng nhập của CHÍNH người
 * đứng tên (vd Monitor của ticket). Access token chỉ sống 5 phút; refresh token của
 * phiên SSO thì sống theo phiên. Refresh token gắn với client đã phát nó — client OIDC
 * của BFF — nên BFF là bên duy nhất có nó. Sau mỗi lượt đăng nhập qua Keycloak, BFF gửi
 * access + refresh token cho core qua cổng nội bộ `/internal/bff/session/refresh-token`;
 * core tự kiểm access token (cùng đường kiểm bearer như mọi route), chỉ giữ khi đó là
 * đăng nhập SSO, và cất vào vault theo (tenant, người).
 *
 * **Best-effort:** không gọi được core / core từ chối / thiếu token nội bộ ⇒ log warn
 * (không giá trị token) + metric, đăng nhập vẫn thành công. Hệ quả duy nhất: bước
 * `item_actor_sso` dùng lại đường chờ đăng nhập cũ.
 *
 * Cùng mẫu với `loginGuard.ts`: `Authorization: Bearer AGENTOS_BFF_INTERNAL_TOKEN`,
 * timeout của `coreClient`, path nằm trong `DENIED_CORE_PATHS`.
 */

import type { FastifyBaseLogger } from 'fastify';

import type { BffConfig } from './config.js';
import type { CoreClient } from './coreClient.js';
import type { BffMetrics, RefreshTokenHandoffOutcome } from './metrics.js';

export const SESSION_REFRESH_TOKEN_PATH = '/internal/bff/session/refresh-token';

export interface SignInTokens {
  readonly accessToken: string;
  readonly refreshToken: string;
}

export class RefreshTokenHandoff {
  constructor(
    private readonly core: CoreClient,
    private readonly config: BffConfig,
    private readonly metrics: BffMetrics,
  ) {}

  /** Không bao giờ ném: kết cục chỉ đi vào metric + log. */
  async send(tokens: SignInTokens, log: FastifyBaseLogger): Promise<RefreshTokenHandoffOutcome> {
    const outcome = await this.deliver(tokens);
    this.metrics.refreshTokenHandoffTotal.inc({ outcome });
    if (outcome !== 'stored') {
      log.warn({ outcome }, 'không trao được refresh token SSO cho core (item_actor_sso dùng đường chờ đăng nhập)');
    }
    return outcome;
  }

  private async deliver(tokens: SignInTokens): Promise<RefreshTokenHandoffOutcome> {
    const token = this.config.coreInternalToken;
    if (token === undefined) return 'internal_token_missing';
    let response: Response;
    try {
      response = await this.core.send({
        method: 'POST',
        pathWithQuery: SESSION_REFRESH_TOKEN_PATH,
        headers: {
          authorization: `Bearer ${token}`,
          'content-type': 'application/json',
          accept: 'application/json',
        },
        body: JSON.stringify({ access_token: tokens.accessToken, refresh_token: tokens.refreshToken }),
      });
    } catch {
      return 'core_unreachable';
    }
    // Không đọc body: lỗi 422 của core có thể nhắc lại input (token).
    await response.body?.cancel().catch(() => undefined);
    return response.ok ? 'stored' : 'core_refused';
  }
}
