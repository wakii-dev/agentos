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
 * OIDC là **config-gated** (`AGENTOS_BFF_OIDC_*`): không khai thì không đăng ký
 * route SSO, và đường mật khẩu rơi về core `/auth/login` (dev-auth / cụm không
 * có Keycloak). Có khai thì **mật khẩu + refresh cũng đi client này**
 * (`passwordGrant`/`refresh`) — một client Keycloak cho mọi đường web
 * (fix/v3-login-single-client, quyết định B 2026-10-21).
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
  /**
   * `probe` = lượt dò `prompt=none` trước SSO (`ssoProbe.ts`): callback của nó KHÔNG
   * BAO GIỜ phát phiên. `sso` (hoặc thiếu — tx cũ trước bản này) = lượt đăng nhập thật.
   */
  readonly phase?: 'probe' | 'sso' | undefined;
  /** Alias IdP đã kiểm allow-list mà lượt này yêu cầu — callback so danh tính với nó. */
  readonly idp?: string | undefined;
  /**
   * Đã thử lại MỘT lần sau khi danh tính lệch IdP (`oidcRoutes.ts`). Chỉ sống trong
   * cookie tx đã ký — không bao giờ trên URL. Lệch lần hai ⇒ từ chối hẳn.
   */
  readonly retried?: boolean | undefined;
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

export interface OidcStartOptions {
  /**
   * Alias IdP **đã kiểm** trong allow-list (`authProviders.ts`) ⇒ gửi
   * `kc_idp_hint` để Keycloak chuyển thẳng sang SSO công ty, bỏ form của nó.
   */
  readonly idpHint?: string | undefined;
  /**
   * Lượt dò phiên Keycloak sẵn có (`ssoProbe.ts`): `prompt=none`, KHÔNG `kc_idp_hint`
   * — Keycloak trả code nếu trình duyệt còn phiên (của bất kỳ ai, bất kỳ client nào),
   * `login_required` nếu không. `idpHint` chỉ được nhớ trong tx cho lượt SSO kế tiếp.
   */
  readonly probe?: boolean | undefined;
}

/**
 * Vì sao một lượt grant (mật khẩu / refresh) thất bại — phân loại theo mã lỗi
 * OAuth của Keycloak, KHÔNG theo HTTP status (Keycloak trả 401 cho cả
 * `invalid_client` lẫn nhiều lỗi khác):
 *
 *   • `rejected`     — CHỈ `invalid_grant`: sai mật khẩu / refresh token chết.
 *   • `misconfigured` — mọi mã OAuth khác (`invalid_client`, `unauthorized_client`,
 *                      `unsupported_grant_type`…): lỗi cấu hình của TA (client sai,
 *                      chưa bật Direct access grants). Báo "sai mật khẩu" ở đây là
 *                      silent-wrong (sự cố CI `ain-dev` 2026-10-21).
 *   • `unavailable`  — không gọi được Keycloak (mạng, discovery), hoặc Keycloak hỏng
 *                      (HTTP 5xx, mã `server_error` / `temporarily_unavailable`).
 */
export type TokenGrantFailure = 'rejected' | 'misconfigured' | 'unavailable';

export class TokenGrantError extends Error {
  constructor(
    readonly failure: TokenGrantFailure,
    /** Mã lỗi OAuth (vd `invalid_client`) — để log, KHÔNG trả ra client. */
    readonly oauthError: string | undefined,
    override readonly cause: unknown,
  ) {
    super(`token grant thất bại: ${failure}${oauthError === undefined ? '' : ` (${oauthError})`}`);
    this.name = 'TokenGrantError';
  }
}

/** Mã lỗi OAuth trong một lỗi của openid-client (body JSON, hoặc `WWW-Authenticate`). */
function oauthErrorCode(error: unknown): string | undefined {
  if (error instanceof client.ResponseBodyError) return error.error;
  if (error instanceof client.WWWAuthenticateChallengeError) {
    const code = error.cause[0]?.parameters.error;
    return typeof code === 'string' ? code : undefined;
  }
  return undefined;
}

/**
 * Mã OAuth nói "máy chủ đang hỏng", không nói gì về cấu hình (RFC 6749 §5.2 /
 * §4.1.2.1). Cùng với mọi HTTP 5xx ⇒ `unavailable`, không phải `misconfigured`.
 */
const SERVER_SIDE_OAUTH_ERRORS: ReadonlySet<string> = new Set(['server_error', 'temporarily_unavailable']);

/** Lỗi bất kỳ của một lượt grant → `TokenGrantError` (một bảng tra cho login + refresh). */
export function classifyGrantError(error: unknown): TokenGrantError {
  if (error instanceof TokenGrantError) return error;
  if (error instanceof OidcUnavailableError) return new TokenGrantError('unavailable', undefined, error);
  const code = oauthErrorCode(error);
  if (code === undefined) return new TokenGrantError('unavailable', undefined, error);
  if (code === 'invalid_grant') return new TokenGrantError('rejected', code, error);
  // AS tự báo đang hỏng ⇒ thử lại được, không phải lỗi cấu hình: báo "liên hệ quản
  // trị" ở đây là nói sai nguyên nhân. (HTTP 5xx không bao giờ tới đây: openid-client
  // chỉ đọc body lỗi OAuth của 4xx, 5xx thành lỗi không mã ⇒ `unavailable` ở trên.)
  if (SERVER_SIDE_OAUTH_ERRORS.has(code)) {
    return new TokenGrantError('unavailable', code, error);
  }
  return new TokenGrantError('misconfigured', code, error);
}

export interface OidcService {
  start(next: string, options?: OidcStartOptions): Promise<OidcStart>;
  complete(currentUrl: URL, transaction: OidcTransaction): Promise<OidcTokens>;
  /**
   * Resource Owner Password grant bằng CHÍNH client OIDC của BFF (một client cho
   * cả SSO lẫn mật khẩu — quyết định B 2026-10-21). Ném `TokenGrantError`.
   */
  passwordGrant(username: string, password: string): Promise<OidcTokens>;
  /** Refresh grant, cùng client đã phát token (Keycloak gắn refresh token với client). Ném `TokenGrantError`. */
  refresh(refreshToken: string): Promise<OidcTokens>;
  /** `null` khi AS không công bố `end_session_endpoint`. */
  buildLogoutUrl(idToken: string | undefined): Promise<string | null>;
  /**
   * Kết thúc user session Keycloak **phía server** (không cần trình duyệt) bằng
   * `refresh_token` + xác thực client (R-4/D-4) — cho phiên mật khẩu, vốn không
   * có vòng redirect nào để làm front-channel logout. KHÔNG BAO GIỜ ném: mọi
   * lỗi trả về `IdpLogoutOutcome` để caller ghi log + metric.
   */
  endSessionBackchannel(refreshToken: string): Promise<IdpLogoutOutcome>;
}

/**
 * Trần thời gian của lời gọi end-session back-channel. Logout phải trả lời
 * nhanh dù Keycloak treo — phiên local đã xoá trước lời gọi này (R-4). 5s đủ
 * cho một POST nội cụm; mặc định 30s của openid-client là quá lâu cho nút "Đăng xuất".
 */
export const IDP_LOGOUT_TIMEOUT_MS = 5_000;

/**
 * Kết cục của back-channel logout. `failed.reason`: `http_error` = Keycloak trả
 * non-2xx (vd refresh token đã hết hạn ⇒ 400 `invalid_grant`); `unavailable` =
 * không gọi được (mạng, timeout, discovery). Không mang token.
 */
export type IdpLogoutOutcome =
  | { readonly kind: 'ended' }
  | { readonly kind: 'unsupported' }
  | {
    readonly kind: 'failed';
    readonly reason: 'http_error' | 'unavailable';
    readonly status?: number | undefined;
    readonly oauthError?: string | undefined;
    readonly cause?: unknown;
  };

/** Origin giả để `URL` resolve `next` — mọi kết quả khác origin này là ra ngoài. */
const NEXT_BASE = 'http://next.invalid';
/** Ký tự điều khiển + backslash: trình duyệt bỏ tab/CR/LF và coi backslash như `/` (`/<TAB>/evil` = `//evil`). */
function hasUnsafeNextChar(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code <= 0x1f || code === 0x7f || code === 0x5c) return true;
  }
  return false;
}
const MAX_NEXT_LENGTH = 2048;

function unsafeNextForm(value: string): boolean {
  return hasUnsafeNextChar(value) || !value.startsWith('/') || value.startsWith('//');
}

/**
 * `next` chỉ được là path nội bộ, cùng origin. Nhận URL tuyệt đối ở đây là
 * open-redirect: kẻ tấn công gửi `?next=https://evil.example` và dùng trang
 * đăng nhập thật của ta làm bàn đạp.
 *
 * Chặn cả dạng đã mã hoá (`/%2F%2Fevil`, `/%5Cevil`, `%09`…): giá trị được
 * decode lặp tới khi ổn định, và **mọi** dạng trung gian phải qua cùng phép
 * kiểm — vì một hop phía sau (proxy, router FE) có thể decode thêm một lần.
 * Lớp cuối là `URL` resolve trên một origin giả: origin đổi ⇒ bỏ. Trả về dạng
 * đã chuẩn hoá (`pathname + search + hash`) nên kết quả luôn là path tương đối.
 */
export function safeNextPath(raw: string | undefined, fallback = '/'): string {
  if (raw === undefined || raw === '' || raw.length > MAX_NEXT_LENGTH) return fallback;
  if (!safeUnderEveryDecoding(raw)) return fallback;
  let parsed: URL;
  try {
    parsed = new URL(raw, NEXT_BASE);
  } catch {
    return fallback;
  }
  if (parsed.origin !== NEXT_BASE) return fallback;
  // Chuẩn hoá dot-segment có thể TẠO RA `//`: `/.//evil` ⇒ pathname `//evil`
  // (protocol-relative). Kết quả cuối phải qua đúng phép kiểm như đầu vào.
  const normalised = `${parsed.pathname}${parsed.search}${parsed.hash}`;
  return safeUnderEveryDecoding(normalised) ? normalised : fallback;
}

/**
 * `value` và mọi dạng decode lặp của nó đều là path nội bộ an toàn. Không ổn
 * định sau `MAX_DECODE_ROUNDS` lần ⇒ coi là không an toàn (fail-closed).
 */
function safeUnderEveryDecoding(value: string): boolean {
  if (unsafeNextForm(value)) return false;
  let current = value;
  for (let round = 0; round < MAX_DECODE_ROUNDS; round += 1) {
    let decoded: string;
    try {
      decoded = decodeURIComponent(current);
    } catch {
      return false; // `%E0%A4%A` — chuỗi mã hoá hỏng không phải path của ta.
    }
    if (decoded === current) return true;
    if (unsafeNextForm(decoded)) return false;
    current = decoded;
  }
  return false;
}
const MAX_DECODE_ROUNDS = 4;

function tokensFrom(response: client.TokenEndpointResponse): OidcTokens {
  const expiresIn = response.expires_in;
  return {
    accessToken: response.access_token,
    refreshToken: response.refresh_token,
    idToken: response.id_token,
    expiresAt: expiresIn === undefined ? undefined : Math.floor(Date.now() / 1000) + expiresIn,
  };
}

/**
 * `fetch` cho kênh server→Keycloak: URL nằm dưới `publicIssuer` ⇒ gửi tới
 * `internalIssuer` (cùng path phía sau). Mọi URL khác đi nguyên. Chỉ đổi đích,
 * không đổi kiểm tra: `openid-client` vẫn so `iss`/metadata với issuer công khai.
 * Cần ở kind: issuer là `https://agentos.test:8443/auth/...` (trình duyệt; hostPort
 * của máy dev), pod không gọi tới được host đó (handoff v3-sso-login-s3-done.md).
 */
export function backchannelFetch(publicIssuer: string, internalIssuer: string): client.CustomFetch {
  const base = publicIssuer.replace(/\/+$/, '');
  const target = internalIssuer.replace(/\/+$/, '');
  return (url, options) => {
    const under = url === base || url.startsWith(`${base}/`) || url.startsWith(`${base}?`);
    return fetch(under ? `${target}${url.slice(base.length)}` : url, options);
  };
}

/**
 * Cùng phương thức xác thực client mà `client.discovery` mặc định chọn: có
 * secret ⇒ `client_secret_post`, không ⇒ `none` (chỉ `client_id`).
 */
function clientAuthFor(oidc: BffOidcConfig): client.ClientAuth {
  return oidc.clientSecret === undefined ? client.None() : client.ClientSecretPost(oidc.clientSecret);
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
        {
          ...(oidc.allowInsecure ? { execute: [client.allowInsecureRequests] } : {}),
          // Gán vào Configuration ⇒ token/end-session dùng cùng kênh (openid-client 6.8.8).
          ...(oidc.internalIssuer === undefined
            ? {}
            : { [client.customFetch]: backchannelFetch(oidc.issuer, oidc.internalIssuer) }),
        },
      );
      return configuration;
    } catch (error) {
      throw new OidcUnavailableError(error);
    }
  }

  return {
    async start(next: string, options: OidcStartOptions = {}): Promise<OidcStart> {
      const configured = await discover();
      const codeVerifier = client.randomPKCECodeVerifier();
      const codeChallenge = await client.calculatePKCECodeChallenge(codeVerifier);

      const parameters: Record<string, string> = {
        redirect_uri: oidc.redirectUri,
        scope: oidc.scope,
        code_challenge: codeChallenge,
        code_challenge_method: 'S256',
      };
      const probe = options.probe === true;
      if (probe) {
        // Không hint: dò phiên có sẵn, không được rời sang IdP. Không bao giờ có UI.
        parameters.prompt = 'none';
      } else {
        if (options.idpHint !== undefined) parameters.kc_idp_hint = options.idpHint;
        // R-4/D-4: LUÔN xác thực lại. Keycloak `OIDCLoginProtocol.requireReauthentication`
        // chỉ bỏ qua cookie SSO hiện có khi `prompt=login` (không phải `select_account`) —
        // nếu không, trình duyệt còn phiên của người A sẽ đăng nhập lại thành A, hoặc
        // dừng ở trang lỗi "already authenticated as different user" khi broker trả B.
        parameters.prompt = 'login';
      }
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
          phase: probe ? 'probe' : 'sso',
          idp: options.idpHint,
        },
      };
    },

    async complete(currentUrl: URL, transaction: OidcTransaction): Promise<OidcTokens> {
      const configured = await discover();
      // openid-client lấy `redirect_uri` của token request từ URL này (bỏ query). Sau
      // TLS-terminating edge (dev EKS: Cloudflare → ALB → Istio → ingress-nginx) URL suy từ
      // request là `http://…` ⇒ lệch giá trị gửi lúc authorize ⇒ Keycloak `invalid_code`
      // (RFC 6749 §4.1.3, #1634). Chỉ lấy query của callback; gốc + path luôn là cấu hình.
      const callbackUrl = new URL(oidc.redirectUri);
      callbackUrl.search = currentUrl.search;
      const response = await client.authorizationCodeGrant(configured, callbackUrl, {
        pkceCodeVerifier: transaction.codeVerifier,
        ...(transaction.state === undefined ? {} : { expectedState: transaction.state }),
      });
      return tokensFrom(response);
    },

    async passwordGrant(username: string, password: string): Promise<OidcTokens> {
      try {
        const configured = await discover();
        // KHÔNG log tham số: chúng chứa mật khẩu.
        const response = await client.genericGrantRequest(configured, 'password', {
          username,
          password,
          scope: oidc.scope,
        });
        return tokensFrom(response);
      } catch (error) {
        throw classifyGrantError(error);
      }
    },

    async refresh(refreshToken: string): Promise<OidcTokens> {
      try {
        const configured = await discover();
        return tokensFrom(await client.refreshTokenGrant(configured, refreshToken));
      } catch (error) {
        throw classifyGrantError(error);
      }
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

    async endSessionBackchannel(refreshToken: string): Promise<IdpLogoutOutcome> {
      let configured: client.Configuration;
      try {
        configured = await discover();
      } catch (error) {
        return { kind: 'failed', reason: 'unavailable', cause: error };
      }
      const endpoint = configured.serverMetadata().end_session_endpoint;
      if (endpoint === undefined) return { kind: 'unsupported' };
      // openid-client 6.8.8 không có helper cho lời gọi này (chỉ `buildEndSessionUrl`
      // front-channel, Context7 2026-10-22) ⇒ tự POST, nhưng dùng lại đúng hàm xác
      // thực client mà `discovery` chọn và đúng kênh `customFetch` (internal issuer).
      const body = new URLSearchParams({ refresh_token: refreshToken });
      const headers = new Headers({
        'content-type': 'application/x-www-form-urlencoded',
        accept: 'application/json',
      });
      clientAuthFor(oidc)(configured.serverMetadata(), configured.clientMetadata(), body, headers);
      const send: client.CustomFetch = configured[client.customFetch] ?? ((url, options) => fetch(url, options));
      try {
        const response = await send(endpoint, {
          method: 'POST',
          body: body.toString(),
          headers: Object.fromEntries(headers.entries()),
          redirect: 'manual',
          signal: AbortSignal.timeout(IDP_LOGOUT_TIMEOUT_MS),
        });
        if (response.ok) return { kind: 'ended' };
        // Chỉ lấy mã OAuth (vd `invalid_grant`) — body lỗi không bao giờ đi ra log nguyên văn.
        const payload: unknown = await response.json().catch(() => null);
        const code = typeof payload === 'object' && payload !== null
          ? (payload as Record<string, unknown>).error
          : undefined;
        return {
          kind: 'failed',
          reason: 'http_error',
          status: response.status,
          oauthError: typeof code === 'string' ? code : undefined,
        };
      } catch (error) {
        return { kind: 'failed', reason: 'unavailable', cause: error };
      }
    },
  };
}

/** `undefined` khi chưa cấu hình OIDC — caller không đăng ký route OIDC. */
export function maybeCreateOidcService(config: BffConfig): OidcService | undefined {
  return config.oidc === undefined ? undefined : createOidcService(config.oidc);
}
