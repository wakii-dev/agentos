import { describe, expect, it } from 'vitest';

import {
  BFF_SERVICE_NAME,
  BffConfigError,
  CONFIG_DEFAULTS,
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

    expect(config).toEqual({
      environment: 'development',
      host: CONFIG_DEFAULTS.host,
      port: CONFIG_DEFAULTS.port,
      logLevel: CONFIG_DEFAULTS.logLevel,
      coreBaseUrl: CONFIG_DEFAULTS.coreBaseUrl,
    });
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
      }),
    );

    expect(config).toEqual({
      environment: 'production',
      host: '127.0.0.1',
      port: 9000,
      logLevel: 'warn',
      coreBaseUrl: 'https://agentos.test/api',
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
