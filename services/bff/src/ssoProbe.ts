/**
 * Lá chắn quanh SSO của BFF: **dò phiên trước** + **kiểm danh tính sau** (spec
 * `v3-identity-access-layer` R-4, D-4 sửa đổi 2026-10-22 — lỗi CI "SSO tái dùng
 * phiên tài khoản test").
 *
 * Gốc lỗi: BFF tin rằng Keycloak đã broker sang đúng IdP nó yêu cầu và không bao
 * giờ kiểm. Sổ phiên T-4b (`idpSessionLedger.ts`) chỉ biết các phiên Keycloak do
 * CHÍNH BFF tạo trong trình duyệt này. Một phiên tạo ở nơi khác (form Keycloak của
 * client khác như `rai-cowork`, account console, cookie sổ bị mất) dẫn tới:
 *   • không `prompt=login` (BFF cũ / flow tuỳ biến): `CookieAuthenticator` đăng nhập
 *     lặng lẽ người dùng local cũ — token không có `identity_provider`;
 *   • có `prompt=login`: kẹt ở `different_user_authenticated` sau IdP.
 *
 * Hai lớp, cả hai generic cho MỌI nguồn gốc phiên, không đổi cấu hình Keycloak:
 *
 *   A. **Dò (`phase: 'probe'`).** `/auth/oidc/start?idp=` trước hết đưa trình duyệt
 *      tới authorize endpoint với `prompt=none`, KHÔNG `kc_idp_hint`, cùng client +
 *      redirect URI, PKCE/state riêng. Callback của lượt dò: có `code` ⇒ đổi token rồi
 *      kết thúc NGAY phiên Keycloak đó (back-channel, refresh token vừa nhận) — không
 *      phát phiên BFF, không audit/login-check; `login_required`… ⇒ không có gì để dọn.
 *      Sau đó mới tới lượt SSO thật (`kc_idp_hint` + `prompt=login`, PKCE/state mới).
 *      Lỗi khi dò chỉ log + metric rồi đi tiếp SSO: KHÔNG BAO GIỜ chặn đăng nhập.
 *   B. **Kiểm (`phase: 'sso'`).** Danh tính trả về mang IdP khác IdP đã yêu cầu ⇒
 *      không phiên, kết thúc phiên Keycloak đó, rồi thử lại ĐÚNG MỘT lần từ bước dò
 *      (dấu `retried` trong cookie tx đã ký); lệch lần hai ⇒ fail-closed, về `/login?error=…`.
 *      Thiếu hẳn claim ⇒ cho qua + warn + metric `idp_unverified` (mapper thiếu trên
 *      client — IA-1; sau lượt dò, cookie cũ không còn đường tới đây).
 *
 * Nguồn danh tính: `/auth/me.identity_provider` của core (đã kiểm chữ ký access
 * token, claim từ mapper session-note `identity_provider` — chỉ có trong access
 * token, không trong ID token). BFF không tự giải mã JWT: một nguồn sự thật cho hồ sơ.
 *
 * Bất biến: không token nào ra response/log; tx chỉ đọc từ cookie đã KÝ ⇒ không ai
 * giả được `phase`.
 */

import type { FastifyBaseLogger, FastifyReply, FastifyRequest } from 'fastify';

import type { BffConfig } from './config.js';
import { endIdpSession } from './idpSessionLedger.js';
import type { BffMetrics, SsoGuardResult } from './metrics.js';
import { OIDC_TX_TTL_SECONDS, type OidcService, type OidcTransaction } from './oidc.js';
import type { SessionUser } from './session.js';

/** Cookie giữ giao dịch OIDC giữa redirect đi và callback về (HttpOnly + signed). */
const OIDC_TX_COOKIE = '__Host-agentos_oidc_tx';
const OIDC_TX_COOKIE_PLAIN = 'agentos_oidc_tx';

/**
 * Danh tính về từ SSO không đến từ IdP đã yêu cầu. Hợp đồng với ui-v2
 * (`pages/Login.tsx::ssoErrorMessage`) — phiên lạ đã bị kết thúc, bấm lại là được.
 */
export const SSO_IDENTITY_MISMATCH_REDIRECT = '/login?error=sso_identity_mismatch';

/**
 * Lỗi OIDC của `prompt=none` nghĩa là "không có phiên dùng được" — trạng thái bình
 * thường, không phải sự cố (OIDC Core §3.1.2.6).
 */
const SILENT_AUTH_ERRORS: ReadonlySet<string> = new Set([
  'login_required',
  'interaction_required',
  'consent_required',
  'account_selection_required',
]);

/** Hồ sơ từ core `/auth/me` — chung cho callback SSO và đăng nhập mật khẩu. */
export type ProfileResult =
  | {
    readonly kind: 'user';
    readonly user: SessionUser;
    /** `/auth/me.identity_provider`; `null` = claim vắng (mật khẩu, hoặc thiếu mapper). */
    readonly identityProvider: string | null;
  }
  | { readonly kind: 'no_tenant'; readonly identityProvider: string | null }
  | { readonly kind: 'unavailable' };

/** `identity_provider` trong body `/auth/me`; mọi thứ không phải chuỗi khác rỗng ⇒ `null`. */
export function identityProviderFrom(body: unknown): string | null {
  if (typeof body !== 'object' || body === null) return null;
  const value = (body as Record<string, unknown>).identity_provider;
  return typeof value === 'string' && value !== '' ? value : null;
}

export function oidcTxCookieName(config: BffConfig): string {
  return config.cookieHostPrefix ? OIDC_TX_COOKIE : OIDC_TX_COOKIE_PLAIN;
}

export function setOidcTxCookie(reply: FastifyReply, config: BffConfig, transaction: OidcTransaction): void {
  reply.setCookie(oidcTxCookieName(config), JSON.stringify(transaction), {
    path: '/',
    httpOnly: true,
    secure: config.cookieSecure,
    sameSite: 'lax',
    signed: true,
    maxAge: OIDC_TX_TTL_SECONDS,
  });
}

export type TxRead =
  | { readonly kind: 'ok'; readonly transaction: OidcTransaction }
  | { readonly kind: 'invalid'; readonly reason: 'oidc_tx_missing' | 'oidc_tx_corrupt' | 'oidc_tx_expired' };

/** Đọc tx từ cookie ĐÃ KÝ. Thiếu/sai chữ ký/hỏng/quá hạn ⇒ `invalid` (route trả 400). */
export function readOidcTx(request: FastifyRequest, reply: FastifyReply, config: BffConfig): TxRead {
  const raw = request.cookies[oidcTxCookieName(config)];
  const unsigned = raw === undefined ? null : reply.unsignCookie(raw);
  if (unsigned === null || !unsigned.valid || unsigned.value === null) {
    return { kind: 'invalid', reason: 'oidc_tx_missing' };
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(unsigned.value);
  } catch {
    return { kind: 'invalid', reason: 'oidc_tx_corrupt' };
  }
  const tx = parsed as Partial<OidcTransaction> | null;
  if (
    tx === null || typeof tx !== 'object'
    || typeof tx.codeVerifier !== 'string' || typeof tx.next !== 'string' || typeof tx.createdAt !== 'number'
    || (tx.phase !== undefined && tx.phase !== 'probe' && tx.phase !== 'sso')
    || (tx.idp !== undefined && typeof tx.idp !== 'string')
    || (tx.retried !== undefined && typeof tx.retried !== 'boolean')
    // Lượt dò mà không nhớ IdP thì không có lượt SSO nào để đi tiếp.
    || (tx.phase === 'probe' && tx.idp === undefined)
  ) {
    return { kind: 'invalid', reason: 'oidc_tx_corrupt' };
  }
  if (Date.now() - tx.createdAt > OIDC_TX_TTL_SECONDS * 1000) return { kind: 'invalid', reason: 'oidc_tx_expired' };
  return { kind: 'ok', transaction: tx as OidcTransaction };
}

export interface SsoGuardDeps {
  readonly oidc: OidcService;
  readonly metrics: BffMetrics;
}

/**
 * Callback của lượt dò: dọn phiên Keycloak (nếu có) mà KHÔNG phát phiên. Không ném —
 * mọi lỗi ⇒ log + metric, caller đi tiếp sang SSO thật.
 */
export async function settleProbe(
  currentUrl: URL,
  transaction: OidcTransaction,
  deps: SsoGuardDeps,
  log: FastifyBaseLogger,
): Promise<SsoGuardResult> {
  const { oidc, metrics } = deps;
  const params = currentUrl.searchParams;
  const error = params.get('error');
  let result: SsoGuardResult;
  if (error !== null) {
    result = SILENT_AUTH_ERRORS.has(error) ? 'no_session' : 'idp_error';
    // Chỉ mã lỗi (đã cắt) — `error_description` có thể mang dữ liệu không đáng tin.
    if (result === 'idp_error') log.warn({ oauthError: error.slice(0, 64) }, 'lượt dò phiên Keycloak trả lỗi');
  } else if (!params.has('code')) {
    result = 'idp_error';
    log.warn('lượt dò phiên Keycloak quay về không có code lẫn error');
  } else {
    let refreshToken: string | undefined;
    let exchanged = false;
    try {
      refreshToken = (await oidc.complete(currentUrl, transaction)).refreshToken;
      exchanged = true;
    } catch (cause) {
      log.warn({ err: cause }, 'lượt dò: đổi code thất bại ⇒ phiên Keycloak cũ CÓ THỂ còn; đi tiếp SSO');
    }
    // Phiên này có thể của BẤT KỲ ai (form Keycloak của client khác, sổ đã mất):
    // kết thúc toàn bộ user session, không bao giờ biến nó thành phiên BFF. Chỉ đếm
    // `session_ended` khi Keycloak XÁC NHẬN — back-channel lỗi ⇒ phiên cũ còn sống.
    if (!exchanged) result = 'exchange_failed';
    else result = (await endIdpSession(oidc, refreshToken, 'sso_probe', metrics, log)) ? 'session_ended' : 'end_failed';
  }
  metrics.ssoGuardTotal.inc({ stage: 'probe', result });
  return result;
}

/**
 * So IdP của danh tính về từ SSO với IdP đã yêu cầu. `mismatch` ⇒ caller phải từ
 * chối (fail-closed); `idp_unverified` ⇒ cho qua, đã warn + đếm.
 */
export function verifyBrokeredIdentity(
  requested: string,
  reported: string | null,
  deps: Pick<SsoGuardDeps, 'metrics'>,
  log: FastifyBaseLogger,
): 'verified' | 'mismatch' | 'idp_unverified' {
  const result = reported === null ? 'idp_unverified' : reported === requested ? 'verified' : 'mismatch';
  deps.metrics.ssoGuardTotal.inc({ stage: 'verify', result });
  if (result === 'idp_unverified') {
    log.warn(
      { requested },
      'SSO: token không có claim identity_provider ⇒ không kiểm được IdP (thiếu mapper trên client — IA-1)',
    );
  } else if (result === 'mismatch') {
    log.warn({ requested, reported }, 'SSO: danh tính KHÔNG đến từ IdP đã yêu cầu ⇒ từ chối, kết thúc phiên Keycloak');
  }
  return result;
}
