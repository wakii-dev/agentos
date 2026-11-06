/**
 * Cấu hình của BFF — module DUY NHẤT trong service này đọc `process.env`
 * (rules §6.3 "config tập trung"). Mọi file khác nhận `BffConfig` đã resolve;
 * `process.env` ở file khác là lỗi eslint (`no-restricted-syntax` trong
 * eslint.config.js), nên luật này được máy giữ, không phải trông vào review.
 *
 * Tiền tố biến: `AGENTOS_BFF_*` (ADR-0069 — env prefix `AGENTOS_*`).
 *
 * Fail-loud: ở `production`, biến bắt buộc thiếu hoặc sai dạng thì **ném lỗi
 * lúc boot** thay vì rơi về default của dev. Một BFF âm thầm trỏ về
 * `localhost` core nguy hiểm hơn một BFF từ chối khởi động.
 *
 * Thông điệp lỗi chỉ nêu **tên biến + dạng mong đợi**, KHÔNG in giá trị:
 * biến cấu hình của T-36 sẽ gồm cookie secret / client secret, và một lần
 * echo giá trị vào log là một lần rò (rules §9).
 */

import { randomBytes } from 'node:crypto';

import {
  BffConfigError,
  parseAbsoluteUrl,
  parseAllowedOrigins,
  parseBoolean,
  parseCookieDomain,
  parsePositiveInt,
  read,
  type EnvSource,
} from './configParse.js';

// Re-export để call-site cũ (`main.ts`, test) không phải biết việc tách file.
export { BffConfigError, type EnvSource };

/** Tên service — dùng cho log, metric label và payload /healthz. */
export const BFF_SERVICE_NAME = 'agentos-bff';
export type BffEnvironment = 'development' | 'test' | 'production';

const ENVIRONMENTS: readonly BffEnvironment[] = ['development', 'test', 'production'];

/** Mức log của pino (Fastify dùng pino) — `silent` để tắt hẳn trong test. */
export type BffLogLevel = 'fatal' | 'error' | 'warn' | 'info' | 'debug' | 'trace' | 'silent';

const LOG_LEVELS: readonly BffLogLevel[] = [
  'fatal',
  'error',
  'warn',
  'info',
  'debug',
  'trace',
  'silent',
];

/** Nơi giữ phiên. `memory` chỉ hợp lệ ngoài production (một pod, mất khi restart). */
export type SessionStoreKind = 'memory' | 'redis';

const SESSION_STORES: readonly SessionStoreKind[] = ['memory', 'redis'];

/** Default chỉ áp cho `development`/`test` (xem `loadConfig`). */
export const CONFIG_DEFAULTS = {
  environment: 'development',
  host: '0.0.0.0',
  port: 8081,
  logLevel: 'info',
  /** Core API lúc dev: `kubectl port-forward svc/agentos-api 8080:8000`. */
  coreBaseUrl: 'http://localhost:8080',
  sessionStore: 'memory',
  redisUrl: 'redis://127.0.0.1:6379/0',
  /**
   * 8 giờ — khớp TTL token dev của core (`make_dev_token`: `exp = now + 8h`).
   * Phiên không được sống lâu hơn thứ nó bọc.
   */
  sessionTtlSeconds: 8 * 3600,
  /** Idle timeout: phiên không hoạt động quá lâu thì bỏ, dù TTL tuyệt đối còn. */
  sessionIdleTtlSeconds: 60 * 60,
  /** = "SSO Session Max" mặc định của Keycloak (10 h): TTL sổ phiên Keycloak (T-4b). */
  idpSsoSessionMaxSeconds: 10 * 3600,
  cookieHostPrefix: true,
  cookieSecure: 'auto',
  publicBasePath: '/bff',
  oidcScope: 'openid profile email',
  oidcAllowInsecure: false,
  /**
   * BFF luôn đứng sau ingress TLS-terminating, nên `request.protocol` chỉ đúng
   * khi Fastify đọc `X-Forwarded-Proto`. Không bật thì `cookieSecure:'auto'`
   * thấy HTTP và **không** gắn `Secure` ⇒ cookie `__Host-` bị trình duyệt từ
   * chối im lặng. Đây là lý do default là `true`, không phải tiện tay.
   */
  trustProxy: true,
  /** Timeout gọi core cho request thường. SSE không áp (stream sống lâu). */
  coreTimeoutMs: 30_000,
} as const satisfies {
  environment: BffEnvironment;
  host: string;
  port: number;
  logLevel: BffLogLevel;
  coreBaseUrl: string;
  sessionStore: SessionStoreKind;
  redisUrl: string;
  sessionTtlSeconds: number;
  sessionIdleTtlSeconds: number;
  idpSsoSessionMaxSeconds: number;
  cookieHostPrefix: boolean;
  cookieSecure: 'auto';
  publicBasePath: string;
  oidcScope: string;
  oidcAllowInsecure: boolean;
  trustProxy: boolean;
  coreTimeoutMs: number;
};

/**
 * Độ dài tối thiểu của cookie secret. 32 byte là ngưỡng dưới hợp lý cho HMAC
 * của `@fastify/cookie`; ngắn hơn thì ký cookie chỉ là trang trí.
 */
export const COOKIE_SECRET_MIN_LENGTH = 32;

/** Cấu hình OIDC (Authorization Code + PKCE, ADR-0068 §2). */
export interface BffOidcConfig {
  /** Issuer URL của realm — `openid-client` discovery đọc `/.well-known/...`. */
  readonly issuer: string;
  readonly clientId: string;
  /** `undefined` = public client (chỉ PKCE, không client auth). */
  readonly clientSecret: string | undefined;
  /** `redirect_uri` đã đăng ký ở Keycloak; phải trỏ về `/auth/callback` của BFF. */
  readonly redirectUri: string;
  /** Nơi trả người dùng về sau khi Keycloak kết thúc phiên. */
  readonly postLogoutRedirectUri: string;
  readonly scope: string;
  /**
   * Cho phép discovery/token qua `http://`. Keycloak trong cụm nói HTTP thuần
   * (`http://keycloak.agentos-infra.svc...`) nên local cần bật; trên internet
   * thì bật cờ này là tự tháo TLS, vì vậy production + issuer `http://` mà
   * không bật cờ ⇒ fail-loud ở `loadConfig`.
   */
  readonly allowInsecure: boolean;
  /**
   * Issuer **trong cụm** cho các lời gọi server→Keycloak (discovery, token,
   * …), khi issuer công khai mà trình duyệt thấy (`issuer`) không tới được từ
   * pod — cùng kiểu tách `AGENTOS_KEYCLOAK_ISSUER` / `_INTERNAL_URL` của core.
   * Chỉ đổi ĐÍCH của request; `iss` vẫn kiểm theo `issuer`. `undefined` = gọi
   * thẳng `issuer` (CI: Keycloak công khai tới được từ pod).
   */
  readonly internalIssuer: string | undefined;
}

export interface BffConfig {
  readonly environment: BffEnvironment;
  /** Địa chỉ bind. `0.0.0.0` để probe của k8s vào được từ ngoài pod. */
  readonly host: string;
  readonly port: number;
  readonly logLevel: BffLogLevel;
  /**
   * Base URL của core API (không có dấu `/` cuối). BFF chuyển tiếp request
   * của user sang đây kèm token của chính user — core vẫn là nơi DUY NHẤT
   * kiểm RBAC/tenant (ADR-0068 §5). T-36 là chỗ dùng biến này.
   */
  readonly coreBaseUrl: string;
  /**
   * Secret ký cookie (`@fastify/cookie` `signed: true`). BẮT BUỘC ở
   * production; dev/test sinh ngẫu nhiên mỗi lần boot (phiên cũ mất sau
   * restart — đúng ý ở dev, không chấp nhận được ở prod nhiều replica).
   */
  readonly cookieSecret: string;
  /** `__Host-` prefix cho tên cookie. Cần `Secure` + `Path=/` + không `Domain`. */
  readonly cookieHostPrefix: boolean;
  /**
   * `'auto'` = chỉ gắn `Secure` khi request là HTTPS (`@fastify/cookie`,
   * verified Context7). Sau ingress TLS-terminating, pod thấy HTTP — nên
   * server bật `trustProxy` để `request.protocol` đọc `X-Forwarded-Proto`.
   */
  readonly cookieSecure: boolean | 'auto';
  readonly sessionStore: SessionStoreKind;
  readonly redisUrl: string;
  readonly sessionTtlSeconds: number;
  readonly sessionIdleTtlSeconds: number;
  /**
   * SSO Session Max của realm Keycloak (giây) — TTL bản ghi + cookie của sổ phiên
   * Keycloak (`idpSessionLedger.ts`). Phải ≥ giá trị realm, nếu không sổ quên một
   * phiên Keycloak còn sống. Env `AGENTOS_BFF_IDP_SSO_SESSION_MAX_SECONDS`.
   */
  readonly idpSsoSessionMaxSeconds: number;
  /**
   * Origin được phép gửi request ghi (kiểm `Origin`/`Referer`). Rỗng =
   * same-origin thuần: chỉ chấp nhận `Origin` khớp host của chính request.
   */
  readonly allowedOrigins: readonly string[];
  /**
   * Prefix công khai mà ingress strip (`/bff`). BFF đăng ký route **bare**,
   * nhưng khi tự dựng URL tuyệt đối (redirect OIDC) thì phải cộng prefix lại.
   */
  readonly publicBasePath: string;
  /** `undefined` = chưa cấu hình OIDC ⇒ chỉ còn đường đăng nhập mật khẩu. */
  readonly oidc: BffOidcConfig | undefined;
  /** Đọc `X-Forwarded-*` (cần cho `cookieSecure:'auto'` sau ingress). */
  readonly trustProxy: boolean;
  /** Timeout (ms) cho một lượt gọi core không-stream. */
  readonly coreTimeoutMs: number;
  /**
   * Bearer server-to-server cho cổng nội bộ của core `/internal/bff/*` (TD-0801:
   * throttle + audit đăng nhập mật khẩu). Cùng biến `AGENTOS_BFF_INTERNAL_TOKEN` mà
   * core đọc (chart api lấy từ Secret `agentos-bff-secret`). `undefined` ⇒ core từ
   * chối ⇒ BFF từ chối đăng nhập mật khẩu (503), không bao giờ cho qua không throttle.
   */
  readonly coreInternalToken: string | undefined;
  /** `Domain` của cookie `tenantId` (R-9, `ssoTenantCookie.ts`); `undefined` = chưa cấu hình. */
  readonly ssoTenantCookieDomain: string | undefined;
}

function parseEnvironment(raw: string | undefined, problems: string[]): BffEnvironment {
  if (raw === undefined) return CONFIG_DEFAULTS.environment;
  if ((ENVIRONMENTS as readonly string[]).includes(raw)) return raw as BffEnvironment;
  problems.push(`AGENTOS_BFF_ENV phải là một trong: ${ENVIRONMENTS.join(' | ')}`);
  return CONFIG_DEFAULTS.environment;
}

function parseLogLevel(raw: string | undefined, problems: string[]): BffLogLevel {
  if (raw === undefined) return CONFIG_DEFAULTS.logLevel;
  if ((LOG_LEVELS as readonly string[]).includes(raw)) return raw as BffLogLevel;
  problems.push(`AGENTOS_BFF_LOG_LEVEL phải là một trong: ${LOG_LEVELS.join(' | ')}`);
  return CONFIG_DEFAULTS.logLevel;
}

function parsePort(raw: string | undefined, problems: string[]): number {
  if (raw === undefined) return CONFIG_DEFAULTS.port;
  // Kiểm chuỗi trước khi parse: `parseInt('80abc')` trả 80 — đúng kiểu
  // "sai mà vẫn chạy" mà fail-loud phải chặn.
  if (!/^[0-9]{1,5}$/.test(raw)) {
    problems.push('AGENTOS_BFF_PORT phải là số nguyên trong khoảng 1..65535');
    return CONFIG_DEFAULTS.port;
  }
  const port = Number.parseInt(raw, 10);
  if (port < 1 || port > 65535) {
    problems.push('AGENTOS_BFF_PORT phải là số nguyên trong khoảng 1..65535');
    return CONFIG_DEFAULTS.port;
  }
  return port;
}

function parseCoreBaseUrl(
  raw: string | undefined,
  environment: BffEnvironment,
  problems: string[],
): string {
  if (raw === undefined) {
    if (environment === 'production') {
      problems.push(
        'AGENTOS_BFF_CORE_BASE_URL là BẮT BUỘC khi AGENTOS_BFF_ENV=production ' +
          '(dạng: http(s)://host[:port][/path]) — không có default ở production',
      );
      return CONFIG_DEFAULTS.coreBaseUrl;
    }
    return CONFIG_DEFAULTS.coreBaseUrl;
  }

  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    problems.push('AGENTOS_BFF_CORE_BASE_URL phải là URL tuyệt đối (http:// hoặc https://)');
    return CONFIG_DEFAULTS.coreBaseUrl;
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    problems.push('AGENTOS_BFF_CORE_BASE_URL phải dùng scheme http hoặc https');
    return CONFIG_DEFAULTS.coreBaseUrl;
  }
  if (parsed.search !== '' || parsed.hash !== '') {
    problems.push('AGENTOS_BFF_CORE_BASE_URL không được chứa query hay fragment');
    return CONFIG_DEFAULTS.coreBaseUrl;
  }
  // Bỏ `/` cuối để nối đường dẫn ở T-36 không sinh ra `//runs`.
  return parsed.toString().replace(/\/+$/, '');
}

function parseSessionStore(
  raw: string | undefined,
  environment: BffEnvironment,
  problems: string[],
): SessionStoreKind {
  const resolved =
    raw === undefined ? (environment === 'production' ? 'redis' : CONFIG_DEFAULTS.sessionStore) : raw;
  if (!(SESSION_STORES as readonly string[]).includes(resolved)) {
    problems.push(`AGENTOS_BFF_SESSION_STORE phải là một trong: ${SESSION_STORES.join(' | ')}`);
    return CONFIG_DEFAULTS.sessionStore;
  }
  if (resolved === 'memory' && environment === 'production') {
    // Phiên trong RAM + nhiều replica = đăng nhập rồi request sau rơi sang pod
    // khác là mất phiên. Thà không khởi động.
    problems.push(
      'AGENTOS_BFF_SESSION_STORE=memory KHÔNG dùng được ở production (phiên phải chia sẻ ' +
        'được giữa các replica) — đặt redis + AGENTOS_BFF_REDIS_URL',
    );
    return 'redis';
  }
  return resolved as SessionStoreKind;
}

function parseCookieSecret(
  raw: string | undefined,
  environment: BffEnvironment,
  problems: string[],
): string {
  if (raw === undefined) {
    if (environment === 'production') {
      problems.push(
        `AGENTOS_BFF_COOKIE_SECRET là BẮT BUỘC khi AGENTOS_BFF_ENV=production ` +
          `(≥ ${COOKIE_SECRET_MIN_LENGTH} ký tự, sinh bằng \`openssl rand -hex 32\`)`,
      );
      return 'x'.repeat(COOKIE_SECRET_MIN_LENGTH);
    }
    // Dev/test: secret phù du. Không log, không default cố định (một secret
    // cố định trong source là secret của mọi người).
    return randomBytes(32).toString('hex');
  }
  if (raw.length < COOKIE_SECRET_MIN_LENGTH) {
    problems.push(`AGENTOS_BFF_COOKIE_SECRET phải dài ≥ ${COOKIE_SECRET_MIN_LENGTH} ký tự`);
  }
  return raw;
}

function parseCookieSecure(
  raw: string | undefined,
  problems: string[],
): boolean | 'auto' {
  if (raw === undefined) return CONFIG_DEFAULTS.cookieSecure;
  if (raw === 'auto') return 'auto';
  const lowered = raw.toLowerCase();
  if (['1', 'true', 'yes', 'on'].includes(lowered)) return true;
  if (['0', 'false', 'no', 'off'].includes(lowered)) return false;
  problems.push('AGENTOS_BFF_COOKIE_SECURE phải là auto|true|false');
  return CONFIG_DEFAULTS.cookieSecure;
}

/**
 * OIDC là **tuỳ chọn**: thiếu cả nhóm ⇒ `undefined` (chỉ còn đăng nhập mật
 * khẩu qua core). Nhưng **một nửa** cấu hình thì fail-loud — "có issuer mà
 * thiếu redirect_uri" là mis-deploy, không phải một chế độ chạy.
 */
function parseOidc(
  source: EnvSource,
  environment: BffEnvironment,
  problems: string[],
): BffOidcConfig | undefined {
  const issuer = parseAbsoluteUrl(read(source, 'AGENTOS_BFF_OIDC_ISSUER'), 'AGENTOS_BFF_OIDC_ISSUER', problems);
  const clientId = read(source, 'AGENTOS_BFF_OIDC_CLIENT_ID');
  const redirectUri = parseAbsoluteUrl(
    read(source, 'AGENTOS_BFF_OIDC_REDIRECT_URI'),
    'AGENTOS_BFF_OIDC_REDIRECT_URI',
    problems,
  );
  const postLogout = parseAbsoluteUrl(
    read(source, 'AGENTOS_BFF_OIDC_POST_LOGOUT_URI'),
    'AGENTOS_BFF_OIDC_POST_LOGOUT_URI',
    problems,
  );
  const internalIssuer = parseAbsoluteUrl(
    read(source, 'AGENTOS_BFF_OIDC_INTERNAL_ISSUER'),
    'AGENTOS_BFF_OIDC_INTERNAL_ISSUER',
    problems,
  );
  const allowInsecure = parseBoolean(
    read(source, 'AGENTOS_BFF_OIDC_ALLOW_INSECURE'),
    'AGENTOS_BFF_OIDC_ALLOW_INSECURE',
    CONFIG_DEFAULTS.oidcAllowInsecure,
    problems,
  );

  const anyPresent = [issuer, clientId, redirectUri].some((v) => v !== undefined);
  if (!anyPresent) return undefined;

  if (issuer === undefined) problems.push('AGENTOS_BFF_OIDC_ISSUER thiếu (nhóm OIDC đã khai một phần)');
  if (clientId === undefined) problems.push('AGENTOS_BFF_OIDC_CLIENT_ID thiếu (nhóm OIDC đã khai một phần)');
  if (redirectUri === undefined) {
    problems.push('AGENTOS_BFF_OIDC_REDIRECT_URI thiếu (nhóm OIDC đã khai một phần)');
  }
  if (issuer !== undefined && issuer.startsWith('http://') && !allowInsecure) {
    problems.push(
      'AGENTOS_BFF_OIDC_ISSUER dùng http:// nhưng AGENTOS_BFF_OIDC_ALLOW_INSECURE chưa bật — ' +
        'bật tường minh (chỉ cho Keycloak trong cụm) hoặc chuyển sang https',
    );
  }
  if (internalIssuer !== undefined && internalIssuer.startsWith('http://') && !allowInsecure) {
    problems.push(
      'AGENTOS_BFF_OIDC_INTERNAL_ISSUER dùng http:// nhưng AGENTOS_BFF_OIDC_ALLOW_INSECURE chưa bật — ' +
        'bật tường minh (chỉ cho Keycloak trong cụm) hoặc chuyển sang https',
    );
  }
  if (environment === 'production' && allowInsecure && issuer !== undefined && issuer.startsWith('http://')) {
    // Cho phép, nhưng phải là quyết định thấy được: in cảnh báo ở boot là việc
    // của caller; ở đây chỉ KHÔNG chặn (Keycloak in-cluster là HTTP thuần).
    void 0;
  }

  return {
    issuer: issuer ?? '',
    clientId: clientId ?? '',
    clientSecret: read(source, 'AGENTOS_BFF_OIDC_CLIENT_SECRET'),
    redirectUri: redirectUri ?? '',
    postLogoutRedirectUri: postLogout ?? '',
    scope: read(source, 'AGENTOS_BFF_OIDC_SCOPE') ?? CONFIG_DEFAULTS.oidcScope,
    allowInsecure,
    internalIssuer: internalIssuer?.replace(/\/+$/, ''),
  };
}

/**
 * Resolve cấu hình từ một nguồn env.
 *
 * Mặc định đọc `process.env` — đây là lần đọc duy nhất trong service. Test
 * truyền thẳng một object nên không cần (và không được) sửa `process.env`.
 *
 * @throws {BffConfigError} khi có bất kỳ biến sai dạng, hoặc thiếu biến bắt
 * buộc ở `production`.
 */
export function loadConfig(source: EnvSource = process.env): BffConfig {
  const problems: string[] = [];

  const environment = parseEnvironment(read(source, 'AGENTOS_BFF_ENV'), problems);
  const host = read(source, 'AGENTOS_BFF_HOST') ?? CONFIG_DEFAULTS.host;
  const port = parsePort(read(source, 'AGENTOS_BFF_PORT'), problems);
  const logLevel = parseLogLevel(read(source, 'AGENTOS_BFF_LOG_LEVEL'), problems);
  const coreBaseUrl = parseCoreBaseUrl(
    read(source, 'AGENTOS_BFF_CORE_BASE_URL'),
    environment,
    problems,
  );

  const sessionStore = parseSessionStore(read(source, 'AGENTOS_BFF_SESSION_STORE'), environment, problems);
  const redisUrlRaw = read(source, 'AGENTOS_BFF_REDIS_URL');
  if (sessionStore === 'redis' && redisUrlRaw === undefined && environment === 'production') {
    problems.push('AGENTOS_BFF_REDIS_URL là BẮT BUỘC khi SESSION_STORE=redis ở production');
  }

  const sessionTtlSeconds = parsePositiveInt(
    read(source, 'AGENTOS_BFF_SESSION_TTL_SECONDS'),
    'AGENTOS_BFF_SESSION_TTL_SECONDS',
    CONFIG_DEFAULTS.sessionTtlSeconds,
    problems,
  );
  const sessionIdleTtlSeconds = parsePositiveInt(
    read(source, 'AGENTOS_BFF_SESSION_IDLE_TTL_SECONDS'),
    'AGENTOS_BFF_SESSION_IDLE_TTL_SECONDS',
    CONFIG_DEFAULTS.sessionIdleTtlSeconds,
    problems,
  );
  if (sessionIdleTtlSeconds > sessionTtlSeconds) {
    problems.push(
      'AGENTOS_BFF_SESSION_IDLE_TTL_SECONDS không được lớn hơn AGENTOS_BFF_SESSION_TTL_SECONDS',
    );
  }

  const config: BffConfig = {
    environment,
    host,
    port,
    logLevel,
    coreBaseUrl,
    cookieSecret: parseCookieSecret(read(source, 'AGENTOS_BFF_COOKIE_SECRET'), environment, problems),
    cookieHostPrefix: parseBoolean(
      read(source, 'AGENTOS_BFF_COOKIE_HOST_PREFIX'),
      'AGENTOS_BFF_COOKIE_HOST_PREFIX',
      CONFIG_DEFAULTS.cookieHostPrefix,
      problems,
    ),
    cookieSecure: parseCookieSecure(read(source, 'AGENTOS_BFF_COOKIE_SECURE'), problems),
    sessionStore,
    redisUrl: redisUrlRaw ?? CONFIG_DEFAULTS.redisUrl,
    sessionTtlSeconds,
    sessionIdleTtlSeconds,
    idpSsoSessionMaxSeconds: parsePositiveInt(
      read(source, 'AGENTOS_BFF_IDP_SSO_SESSION_MAX_SECONDS'),
      'AGENTOS_BFF_IDP_SSO_SESSION_MAX_SECONDS',
      CONFIG_DEFAULTS.idpSsoSessionMaxSeconds,
      problems,
    ),
    allowedOrigins: parseAllowedOrigins(read(source, 'AGENTOS_BFF_ALLOWED_ORIGINS'), problems),
    publicBasePath: (read(source, 'AGENTOS_BFF_PUBLIC_BASE_PATH') ?? CONFIG_DEFAULTS.publicBasePath)
      .replace(/\/+$/, ''),
    oidc: parseOidc(source, environment, problems),
    trustProxy: parseBoolean(
      read(source, 'AGENTOS_BFF_TRUST_PROXY'),
      'AGENTOS_BFF_TRUST_PROXY',
      CONFIG_DEFAULTS.trustProxy,
      problems,
    ),
    coreTimeoutMs: parsePositiveInt(
      read(source, 'AGENTOS_BFF_CORE_TIMEOUT_MS'),
      'AGENTOS_BFF_CORE_TIMEOUT_MS',
      CONFIG_DEFAULTS.coreTimeoutMs,
      problems,
    ),
    coreInternalToken: read(source, 'AGENTOS_BFF_INTERNAL_TOKEN'),
    ssoTenantCookieDomain: parseCookieDomain(
      read(source, 'AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN'), 'AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN', problems),
  };

  if (problems.length > 0) throw new BffConfigError(problems);

  return config;
}
