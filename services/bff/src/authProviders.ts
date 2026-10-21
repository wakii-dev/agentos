/**
 * Allow-list IdP của nút "Đăng nhập SSO" (spec `v3-sso-login` R-3, OQ-3).
 *
 * **Một nguồn sự thật:** core (`GET /auth/providers`, public) là chủ dữ liệu —
 * admin sửa ở `/admin/settings`, lưu DB cấp nền tảng. BFF KHÔNG có env thứ hai
 * cho danh sách này; nó đọc từ core qua `coreClient` (canonical path) và cache
 * ngắn (`PROVIDERS_CACHE_TTL_MS`) để trang `/login` không gọi core mỗi lần tải.
 *
 * Hai người dùng của module:
 *   • `GET /auth/providers` (public) — FE vẽ nút. Chỉ trả `{alias,label}`.
 *   • `/auth/oidc/start?idp=` — `idp` phải nằm trong danh sách này mới được
 *     gửi sang Keycloak làm `kc_idp_hint`.
 *
 * **Fail-loud:** core không trả lời / trả non-2xx / trả shape sai ⇒
 * `ProvidersUnavailableError` (route trả 503). Lỗi KHÔNG được cache, và KHÔNG
 * bao giờ suy ra "danh sách rỗng" — rỗng nghĩa là "không có IdP nào được bật",
 * một sự thật khác hẳn "core chết".
 */

import type { FastifyInstance } from 'fastify';

import type { CoreClient } from './coreClient.js';

/** Hạn cache. Admin tắt một IdP ⇒ nút biến mất sau tối đa chừng này. */
export const PROVIDERS_CACHE_TTL_MS = 30_000;

/** Cùng pattern với core (`config_infra.IDP_ALIAS_PATTERN`) — alias đi lên URL. */
const IDP_ALIAS = /^[a-z0-9][a-z0-9._-]{0,63}$/;

/**
 * `{alias,label}` của core `AuthProvider`. Khai tại chỗ vì `src/contracts.ts` bị loại
 * khỏi build emit (`tsconfig.build.json`) — module runtime KHÔNG được import nó.
 * Khớp với OpenAPI được chốt ở tầng type trong `test/contracts.test.ts`.
 */
export interface AuthProvider {
  readonly alias: string;
  readonly label: string;
}

export class ProvidersUnavailableError extends Error {
  constructor(readonly reason: string, override readonly cause?: unknown) {
    super(`không lấy được danh sách IdP từ core: ${reason}`);
    this.name = 'ProvidersUnavailableError';
  }
}

export interface ProvidersSource {
  /** Danh sách IdP đang bật, đúng thứ tự hiển thị. */
  list(): Promise<readonly AuthProvider[]>;
}

/** `unknown` của core → danh sách đã kiểm; `null` khi shape sai. */
export function providersFrom(raw: unknown): AuthProvider[] | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const providers = (raw as Record<string, unknown>).providers;
  if (!Array.isArray(providers)) return null;
  const out: AuthProvider[] = [];
  for (const item of providers) {
    if (typeof item !== 'object' || item === null) return null;
    const { alias, label } = item as Record<string, unknown>;
    if (typeof alias !== 'string' || !IDP_ALIAS.test(alias)) return null;
    if (typeof label !== 'string' || label === '') return null;
    out.push({ alias, label });
  }
  return out;
}

export function createProvidersSource(
  core: CoreClient,
  now: () => number = Date.now,
): ProvidersSource {
  let cached: { readonly value: readonly AuthProvider[]; readonly at: number } | undefined;

  return {
    async list(): Promise<readonly AuthProvider[]> {
      if (cached !== undefined && now() - cached.at < PROVIDERS_CACHE_TTL_MS) return cached.value;

      let response: Response;
      try {
        response = await core.send({
          method: 'GET',
          pathWithQuery: '/auth/providers',
          headers: { accept: 'application/json' },
        });
      } catch (error) {
        throw new ProvidersUnavailableError('core_unreachable', error);
      }
      if (!response.ok) throw new ProvidersUnavailableError(`core_status_${response.status}`);
      const value = providersFrom(await response.json().catch(() => null));
      if (value === null) throw new ProvidersUnavailableError('core_shape_invalid');

      cached = { value, at: now() };
      return value;
    },
  };
}

/**
 * `GET /auth/providers` — public (trang `/login` chưa có phiên; proxy
 * `/api/*` thì đòi phiên). `providers === undefined` ⇒ BFF chưa cấu hình OIDC:
 * trả danh sách rỗng mà không gọi core, vì nút nào cũng sẽ dẫn tới một route
 * `/auth/oidc/start` không tồn tại.
 */
export function registerProvidersRoute(
  app: FastifyInstance,
  providers: ProvidersSource | undefined,
): void {
  app.get('/auth/providers', async (request, reply) => {
    if (providers === undefined) return reply.code(200).send({ providers: [] });
    try {
      const list = await providers.list();
      return reply
        .code(200)
        .header('cache-control', 'no-store')
        .send({ providers: list.map(({ alias, label }) => ({ alias, label })) });
    } catch (error) {
      if (error instanceof ProvidersUnavailableError) {
        request.log.error({ err: error.cause, reason: error.reason }, 'không lấy được danh sách IdP');
        return reply.code(503).send({ error: 'providers_unavailable' });
      }
      throw error;
    }
  });
}
