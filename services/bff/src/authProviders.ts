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
 *     gửi sang Keycloak làm `kc_idp_hint`; `tenant_hints` của cùng lượt đọc quyết
 *     định cookie `tenantId` (R-9, `ssoTenantCookie.ts`).
 *
 * **Fail-loud:** core không trả lời / trả non-2xx / trả shape sai ⇒
 * `ProvidersUnavailableError` (route trả 503). Lỗi KHÔNG được cache, và KHÔNG
 * bao giờ suy ra "danh sách rỗng" — rỗng nghĩa là "không có IdP nào được bật",
 * một sự thật khác hẳn "core chết". Các lời gọi đồng thời dùng chung một lượt đọc
 * core đang bay; lỗi vẫn không được cache (lời gọi kế tiếp đọc lại core).
 */

import type { FastifyInstance } from 'fastify';

import type { CoreClient } from './coreClient.js';

/** Hạn cache. Admin tắt một IdP ⇒ nút biến mất sau tối đa chừng này. */
export const PROVIDERS_CACHE_TTL_MS = 30_000;

/** Cùng pattern với core (`config_infra.IDP_ALIAS_PATTERN`) — alias đi lên URL. */
const IDP_ALIAS = /^[a-z0-9][a-z0-9._-]{0,63}$/;

/**
 * Cùng pattern với core (`sso_provider_store.TENANT_HINT_PATTERN`). Mã đi thẳng vào
 * giá trị một `Set-Cookie`: ký tự ngoài tập này (`;`, `=`, khoảng trắng…) có thể tiêm
 * thuộc tính cookie, nên BFF kiểm lại dù core đã kiểm (phòng thủ ở biên).
 */
const TENANT_HINT = /^[A-Za-z0-9-]{1,64}$/;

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

/** Một lượt đọc `GET /auth/providers` của core, đã kiểm. */
export interface ProviderCatalog {
  /** IdP đang bật, đúng thứ tự hiển thị. */
  readonly providers: readonly AuthProvider[];
  /** `alias → mã đơn vị bên IdP` (R-9); chỉ alias có trong `providers`. */
  readonly tenantHints: ReadonlyMap<string, string>;
}

export interface ProvidersSource {
  list(): Promise<ProviderCatalog>;
}

/** `tenant_hints` của core → Map đã kiểm; `null` khi có BẤT KỲ mục sai (fail-loud cả payload). */
function tenantHintsFrom(raw: unknown, aliases: ReadonlySet<string>): Map<string, string> | null {
  // Core cũ (trước R-9) không gửi khoá này — rolling deploy: coi như không IdP nào có mã.
  if (raw === undefined) return new Map();
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return null;
  const out = new Map<string, string>();
  for (const [alias, code] of Object.entries(raw)) {
    if (!aliases.has(alias)) return null;
    if (typeof code !== 'string' || !TENANT_HINT.test(code)) return null;
    out.set(alias, code);
  }
  return out;
}

/** `unknown` của core → catalog đã kiểm; `null` khi shape sai. */
export function providersFrom(raw: unknown): ProviderCatalog | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const body = raw as Record<string, unknown>;
  if (!Array.isArray(body.providers)) return null;
  const providers: AuthProvider[] = [];
  for (const item of body.providers) {
    if (typeof item !== 'object' || item === null) return null;
    const { alias, label } = item as Record<string, unknown>;
    if (typeof alias !== 'string' || !IDP_ALIAS.test(alias)) return null;
    if (typeof label !== 'string' || label === '') return null;
    providers.push({ alias, label });
  }
  const tenantHints = tenantHintsFrom(body.tenant_hints, new Set(providers.map((p) => p.alias)));
  if (tenantHints === null) return null;
  return { providers, tenantHints };
}

export function createProvidersSource(
  core: CoreClient,
  now: () => number = Date.now,
): ProvidersSource {
  let cached: { readonly value: ProviderCatalog; readonly at: number } | undefined;
  let inflight: Promise<ProviderCatalog> | undefined;

  async function readCore(): Promise<ProviderCatalog> {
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
  }

  return {
    list(): Promise<ProviderCatalog> {
      if (cached !== undefined && now() - cached.at < PROVIDERS_CACHE_TTL_MS) {
        return Promise.resolve(cached.value);
      }
      if (inflight !== undefined) return inflight;

      const pending = readCore().finally(() => {
        inflight = undefined;
      });
      inflight = pending;
      return pending;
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
      const { providers: list } = await providers.list();
      // Chỉ `{alias,label}`: `tenant_hints` là việc của `/auth/oidc/start`, FE không cần.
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
