/**
 * Authorization Code + PKCE với Keycloak, thực hiện **ở server** (ADR-0068 §2).
 *
 * Dùng `openid-client` 6.8.8 (verified Context7 + `npm view` 2026-10-16) —
 * KHÔNG tự viết OIDC client (ADR-0068 "Reuse strategy: AVOID tự viết").
 *
 * Discovery là **lazy + cache**: gọi lúc boot sẽ biến "Keycloak chậm" thành
 * "BFF không khởi động được", và probe `/healthz` phải nói về chính process
 * (xem `server.ts`). Lần đăng nhập đầu tiên trả giá discovery; lỗi thì route
 * trả 503 với lý do rõ, không phải crash pod.
 *
 * **Chỗ giữ `code_verifier`:** một cookie **HttpOnly + signed + Secure**,
 * sống 10 phút (`OIDC_TX_TTL_SECONDS`). JS của trang không đọc được, và bản
 * thân verifier vô dụng nếu không có authorization code tương ứng. Đánh đổi so
 * với "để trong session store": không cần store thứ hai cho một giá trị sống
 * 10 phút, và phiên thì chưa tồn tại ở thời điểm redirect đi.
 *
 * ⚠️ Đường này **chưa E2E được** trên cụm local: realm `agentos` chỉ có issuer
 * nội cụm (`http://keycloak.agentos-infra.svc.cluster.local/...`) và KHÔNG có
 * ingress ra ngoài, nên trình duyệt không tới được `authorization_endpoint`.
 * Vì vậy OIDC là **config-gated** (`AGENTOS_BFF_OIDC_*`): không khai thì không
 * đăng ký route, và đường mật khẩu qua core vẫn chạy.
 */

import * as client from 'openid-client';

import type { BffConfig, BffOidcConfig } from './config.js';

/** TTL của giao dịch đăng nhập (từ lúc redirect đi tới lúc callback về). */
export const OIDC_TX_TTL_SECONDS = 600;

/** Dữ liệu phải sống qua vòng redirect. Không chứa token. */
export interface OidcTransaction {
  readonly codeVerifier: string;
  readonly state: string | undefined;
  /** Path trong app để quay về sau khi đăng nhập xong (đã kiểm an toàn). */
  readonly next: string;
  /** Epoch ms — chống dùng lại một tx cũ. */
  readonly createdAt: number;
}

export interface OidcStart {
  readonly authorizationUrl: string;
  readonly transaction: OidcTransaction;
}

export interface OidcTokens {
  readonly accessToken: string;
  readonly refreshToken: string | undefined;
  readonly idToken: string | undefined;
  /** Epoch giây, hoặc `undefined` khi AS không trả `expires_in`. */
  readonly expiresAt: number | undefined;
}

export class OidcUnavailableError extends Error {
  constructor(override readonly cause: unknown) {
    super('không lấy được metadata OIDC của Keycloak');
    this.name = 'OidcUnavailableError';
  }
}

export interface OidcService {
  start(next: string): Promise<OidcStart>;
  complete(currentUrl: URL, transaction: OidcTransaction): Promise<OidcTokens>;
  /** `null` khi AS không công bố `end_session_endpoint`. */
  buildLogoutUrl(idToken: string | undefined): Promise<string | null>;
}

/**
 * `next` chỉ được là path nội bộ. Nhận URL tuyệt đối ở đây là open-redirect:
 * kẻ tấn công gửi `?next=https://evil.example` và dùng trang đăng nhập thật
 * của ta làm bàn đạp.
 */
export function safeNextPath(raw: string | undefined, fallback = '/'): string {
  if (raw === undefined || raw === '') return fallback;
  // `//evil.example` là protocol-relative URL — trình duyệt coi là tuyệt đối.
  if (!raw.startsWith('/') || raw.startsWith('//')) return fallback;
  if (raw.includes('\\') || raw.includes('\n') || raw.includes('\r')) return fallback;
  return raw;
}

function tokensFrom(response: client.TokenEndpointResponse): OidcTokens {
  const expiresIn = response.expires_in;
  return {
    accessToken: response.access_token,
    refreshToken: response.refresh_token,
    idToken: response.id_token,
    expiresAt: expiresIn === undefined ? undefined : Math.floor(Date.now() / 1000) + expiresIn,
  };
}

export function createOidcService(oidc: BffOidcConfig): OidcService {
  let configuration: client.Configuration | undefined;

  async function discover(): Promise<client.Configuration> {
    if (configuration !== undefined) return configuration;
    try {
      configuration = await client.discovery(
        new URL(oidc.issuer),
        oidc.clientId,
        oidc.clientSecret,
        undefined,
        // Keycloak trong cụm nói HTTP thuần; cờ này do config bật tường minh
        // (`loadConfig` fail-loud nếu issuer là http:// mà cờ chưa bật).
        oidc.allowInsecure ? { execute: [client.allowInsecureRequests] } : {},
      );
      return configuration;
    } catch (error) {
      throw new OidcUnavailableError(error);
    }
  }

  return {
    async start(next: string): Promise<OidcStart> {
      const configured = await discover();
      const codeVerifier = client.randomPKCECodeVerifier();
      const codeChallenge = await client.calculatePKCECodeChallenge(codeVerifier);

      const parameters: Record<string, string> = {
        redirect_uri: oidc.redirectUri,
        scope: oidc.scope,
        code_challenge: codeChallenge,
        code_challenge_method: 'S256',
      };
      // PKCE là bắt buộc ở đây; `state` thêm vào khi AS không khẳng định hỗ trợ
      // PKCE (đúng khuyến nghị của openid-client, verified Context7).
      let state: string | undefined;
      if (!configured.serverMetadata().supportsPKCE()) {
        state = client.randomState();
        parameters.state = state;
      }

      return {
        authorizationUrl: client.buildAuthorizationUrl(configured, parameters).href,
        transaction: {
          codeVerifier,
          state,
          next: safeNextPath(next),
          createdAt: Date.now(),
        },
      };
    },

    async complete(currentUrl: URL, transaction: OidcTransaction): Promise<OidcTokens> {
      const configured = await discover();
      const response = await client.authorizationCodeGrant(configured, currentUrl, {
        pkceCodeVerifier: transaction.codeVerifier,
        ...(transaction.state === undefined ? {} : { expectedState: transaction.state }),
      });
      return tokensFrom(response);
    },

    async buildLogoutUrl(idToken: string | undefined): Promise<string | null> {
      const configured = await discover();
      if (configured.serverMetadata().end_session_endpoint === undefined) return null;
      const parameters: Record<string, string> = {};
      if (oidc.postLogoutRedirectUri !== '') {
        parameters.post_logout_redirect_uri = oidc.postLogoutRedirectUri;
      }
      if (idToken !== undefined) parameters.id_token_hint = idToken;
      return client.buildEndSessionUrl(configured, parameters).href;
    },
  };
}

/** `undefined` khi chưa cấu hình OIDC — caller không đăng ký route OIDC. */
export function maybeCreateOidcService(config: BffConfig): OidcService | undefined {
  return config.oidc === undefined ? undefined : createOidcService(config.oidc);
}
