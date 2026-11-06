import { describe, expect, it } from 'vitest';

import {
  BFF_SERVICE_NAME,
  BffConfigError,
  CONFIG_DEFAULTS,
  COOKIE_SECRET_MIN_LENGTH,
  loadConfig,
  type EnvSource,
} from '../src/config.js';

/**
 * `loadConfig` nhận nguồn env qua tham số nên test không chạm `process.env`
 * — không có state toàn cục để dọn, và luật "chỉ config.ts đọc process.env"
 * cũng đúng với cả test.
 */
function env(values: Record<string, string | undefined>): EnvSource {
  return values;
}

/** Bắt lỗi mà không dựa vào helper riêng của runner. */
function capture(run: () => unknown): unknown {
  try {
    run();
  } catch (error) {
    return error;
  }
  return undefined;
}

describe('loadConfig — default', () => {
  it('không có biến nào thì dùng default của development', () => {
    const config = loadConfig(env({}));

    expect(config).toMatchObject({
      environment: 'development',
      host: CONFIG_DEFAULTS.host,
      port: CONFIG_DEFAULTS.port,
      logLevel: CONFIG_DEFAULTS.logLevel,
      coreBaseUrl: CONFIG_DEFAULTS.coreBaseUrl,
      // T-36: phiên trong RAM + không OIDC là mặc định hợp lý ở dev.
      sessionStore: 'memory',
      cookieHostPrefix: true,
      cookieSecure: 'auto',
      allowedOrigins: [],
      publicBasePath: '/bff',
      oidc: undefined,
      trustProxy: true,
    });
  });

  it('dev không có AGENTOS_BFF_COOKIE_SECRET ⇒ sinh secret phù du, KHÔNG default cố định', () => {
    const first = loadConfig(env({})).cookieSecret;
    const second = loadConfig(env({})).cookieSecret;

    // Một secret cố định trong source là secret của mọi người.
    expect(first.length).toBeGreaterThanOrEqual(COOKIE_SECRET_MIN_LENGTH);
    expect(first).not.toBe(second);
  });

  it('port mặc định là 8081 và tên service là agentos-bff', () => {
    expect(CONFIG_DEFAULTS.port).toBe(8081);
    expect(BFF_SERVICE_NAME).toBe('agentos-bff');
  });

  it('đọc được mọi biến AGENTOS_BFF_* và bỏ dấu / cuối của core base URL', () => {
    const config = loadConfig(
      env({
        AGENTOS_BFF_ENV: 'production',
        AGENTOS_BFF_HOST: '127.0.0.1',
        AGENTOS_BFF_PORT: '9000',
        AGENTOS_BFF_LOG_LEVEL: 'warn',
        AGENTOS_BFF_CORE_BASE_URL: 'https://agentos.test/api/',
        // production ⇒ hai biến dưới là BẮT BUỘC (xem khối fail-loud).
        AGENTOS_BFF_COOKIE_SECRET: 'x'.repeat(COOKIE_SECRET_MIN_LENGTH),
        AGENTOS_BFF_REDIS_URL: 'redis://redis.agentos-infra.svc.cluster.local:6379/0',
      }),
    );

    expect(config).toMatchObject({
      environment: 'production',
      host: '127.0.0.1',
      port: 9000,
      logLevel: 'warn',
      coreBaseUrl: 'https://agentos.test/api',
      // production mặc định dùng Redis (phiên phải chia sẻ giữa replica).
      sessionStore: 'redis',
    });
  });

  it('chuỗi rỗng / chỉ khoảng trắng được coi như không đặt', () => {
    const config = loadConfig(env({ AGENTOS_BFF_HOST: '   ', AGENTOS_BFF_PORT: '' }));

    expect(config.host).toBe(CONFIG_DEFAULTS.host);
    expect(config.port).toBe(CONFIG_DEFAULTS.port);
  });
});

describe('loadConfig — fail-loud', () => {
  it('production thiếu AGENTOS_BFF_CORE_BASE_URL ⇒ ném BffConfigError', () => {
    expect(() => loadConfig(env({ AGENTOS_BFF_ENV: 'production' }))).toThrow(BffConfigError);
    expect(() => loadConfig(env({ AGENTOS_BFF_ENV: 'production' }))).toThrow(
      /AGENTOS_BFF_CORE_BASE_URL là BẮT BUỘC/,
    );
  });

  it('development thiếu cùng biến đó thì KHÔNG ném (có default)', () => {
    expect(() => loadConfig(env({ AGENTOS_BFF_ENV: 'development' }))).not.toThrow();
  });

  it.each([
    ['AGENTOS_BFF_ENV', 'prod'],
    ['AGENTOS_BFF_PORT', '0'],
    ['AGENTOS_BFF_PORT', '70000'],
    ['AGENTOS_BFF_PORT', '80abc'],
    ['AGENTOS_BFF_LOG_LEVEL', 'verbose'],
    ['AGENTOS_BFF_CORE_BASE_URL', 'không-phải-url'],
    ['AGENTOS_BFF_CORE_BASE_URL', 'ftp://core'],
    ['AGENTOS_BFF_CORE_BASE_URL', 'http://core?x=1'],
  ])('%s=%s sai dạng ⇒ ném, không im lặng rơi về default', (name, value) => {
    expect(() => loadConfig(env({ [name]: value }))).toThrow(BffConfigError);
  });

  it('OIDC internal issuer http:// mà chưa bật ALLOW_INSECURE ⇒ ném; bật ⇒ đọc được', () => {
    const oidc = {
      AGENTOS_BFF_OIDC_ISSUER: 'https://agentos.test:8443/auth/realms/agentos',
      AGENTOS_BFF_OIDC_CLIENT_ID: 'agentos-web',
      AGENTOS_BFF_OIDC_REDIRECT_URI: 'https://agentos.test:8443/bff/auth/callback',
      AGENTOS_BFF_OIDC_INTERNAL_ISSUER: 'http://keycloak.agentos-infra.svc.cluster.local/realms/agentos/',
    };
    expect(() => loadConfig(env(oidc))).toThrow(/AGENTOS_BFF_OIDC_INTERNAL_ISSUER/);
    const config = loadConfig(env({ ...oidc, AGENTOS_BFF_OIDC_ALLOW_INSECURE: 'true' }));
    expect(config.oidc?.internalIssuer).toBe('http://keycloak.agentos-infra.svc.cluster.local/realms/agentos');
  });

  it('gom TẤT CẢ vấn đề, không dừng ở cái đầu tiên', () => {
    const thrown = capture(() => loadConfig(env({ AGENTOS_BFF_ENV: 'staging', AGENTOS_BFF_PORT: '-1' })));

    expect(thrown).toBeInstanceOf(BffConfigError);
    expect((thrown as BffConfigError).problems).toHaveLength(2);
  });

  it('thông điệp lỗi KHÔNG echo giá trị biến (chống rò secret)', () => {
    // Giá trị sai được dựng cho giống một bí mật thật: nếu nó xuất hiện trong
    // message thì CI/log/terminal đã có bản copy.
    const secret = 'sk-ant-notarealkey-0123456789abcdef';
    const thrown = capture(() => loadConfig(env({ AGENTOS_BFF_CORE_BASE_URL: secret })));

    expect(thrown).toBeInstanceOf(BffConfigError);
    const message = (thrown as Error).message;
    expect(message).toContain('AGENTOS_BFF_CORE_BASE_URL');
    expect(message).not.toContain(secret);
  });
});

describe('loadConfig — AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN (R-9)', () => {
  it('vắng ⇒ undefined (không cookie tenantId)', () => {
    expect(loadConfig(env({})).ssoTenantCookieDomain).toBeUndefined();
    expect(loadConfig(env({ AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN: '' })).ssoTenantCookieDomain).toBeUndefined();
  });

  it.each(['.frt.vn', '.dev-agentos.frt.vn', '.example.com'])('%s hợp lệ ⇒ đọc nguyên văn', (domain) => {
    expect(loadConfig(env({ AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN: domain })).ssoTenantCookieDomain).toBe(domain);
  });

  it.each(['frt.vn', '.FRT.vn', '.a', '.', '..frt.vn', '.frt.vn.', '.-frt.vn', '.frt.vn;Secure', '.frt .vn'])(
    '%j sai dạng ⇒ ném BffConfigError nêu tên biến',
    (domain) => {
      expect(() => loadConfig(env({ AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN: domain }))).toThrow(
        /AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN/,
      );
    },
  );
});
