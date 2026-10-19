/**
 * Test lớp CSRF/Origin ở mức hàm (T-36, ADR-0068 §4).
 *
 * Test qua HTTP đã có ở `authRoutes.test.ts` / `proxy.test.ts`; ở đây chốt
 * những nhánh khó dựng bằng `inject`: allowlist origin tường minh,
 * `Sec-Fetch-Site`, và so sánh timing-safe.
 */

import type { FastifyRequest } from 'fastify';
import { describe, expect, it } from 'vitest';

import {
  constantTimeEquals,
  isSafeMethod,
  normalizeOrigin,
  selfOrigin,
  verifyCsrf,
  verifyOriginIfPresent,
  verifyRequestOrigin,
  CSRF_HEADER,
} from '../src/csrf.js';
import { testConfig } from './helpers.js';

/** `FastifyRequest` tối giản — chỉ các trường mà lớp CSRF đọc. */
function request(options: {
  headers?: Record<string, string>;
  host?: string;
  protocol?: 'http' | 'https';
  method?: string;
}): FastifyRequest {
  return {
    headers: options.headers ?? {},
    host: options.host ?? 'agentos.test:8443',
    protocol: options.protocol ?? 'https',
    method: options.method ?? 'POST',
  } as unknown as FastifyRequest;
}

describe('isSafeMethod', () => {
  it('chỉ GET/HEAD/OPTIONS là an toàn (không phân biệt chữ hoa)', () => {
    expect(['GET', 'head', 'OPTIONS'].every(isSafeMethod)).toBe(true);
    expect(['POST', 'PUT', 'PATCH', 'DELETE'].some(isSafeMethod)).toBe(false);
  });
});

describe('normalizeOrigin', () => {
  it('bỏ port mặc định của scheme', () => {
    expect(normalizeOrigin('https://agentos.test:443')).toBe('https://agentos.test');
    expect(normalizeOrigin('http://localhost:80')).toBe('http://localhost');
    expect(normalizeOrigin('https://agentos.test:8443')).toBe('https://agentos.test:8443');
  });

  it('từ chối scheme không phải http/https và chuỗi không phải URL', () => {
    expect(normalizeOrigin('file:///etc/passwd')).toBeNull();
    expect(normalizeOrigin('javascript:alert(1)')).toBeNull();
    expect(normalizeOrigin('không-phải-url')).toBeNull();
  });
});

describe('selfOrigin', () => {
  it('dựng từ protocol + host của request', () => {
    expect(selfOrigin(request({ host: 'agentos.test:8443', protocol: 'https' }))).toBe(
      'https://agentos.test:8443',
    );
  });
});

describe('verifyRequestOrigin (fail-closed)', () => {
  const config = testConfig();

  it('Origin khớp chính host của request ⇒ ok', () => {
    const outcome = verifyRequestOrigin(
      request({ headers: { origin: 'https://agentos.test:8443' } }),
      config,
    );

    expect(outcome.ok).toBe(true);
  });

  it('Origin lệch ⇒ origin_mismatch', () => {
    const outcome = verifyRequestOrigin(request({ headers: { origin: 'https://evil.example' } }), config);

    expect(outcome).toEqual({ ok: false, reason: 'origin_mismatch' });
  });

  it('Sec-Fetch-Site cross-site ⇒ từ chối, kể cả khi Origin khớp', () => {
    const outcome = verifyRequestOrigin(
      request({ headers: { origin: 'https://agentos.test:8443', 'sec-fetch-site': 'cross-site' } }),
      config,
    );

    expect(outcome).toEqual({ ok: false, reason: 'fetch_site_cross_origin' });
  });

  it('không Origin nhưng Sec-Fetch-Site same-origin ⇒ ok', () => {
    const outcome = verifyRequestOrigin(request({ headers: { 'sec-fetch-site': 'same-origin' } }), config);

    expect(outcome.ok).toBe(true);
  });

  it('thiếu CẢ hai ⇒ origin_missing (fail-closed)', () => {
    expect(verifyRequestOrigin(request({}), config)).toEqual({ ok: false, reason: 'origin_missing' });
  });

  it('Origin: null (sandboxed iframe / redirect) ⇒ từ chối', () => {
    expect(verifyRequestOrigin(request({ headers: { origin: 'null' } }), config)).toEqual({
      ok: false,
      reason: 'origin_missing',
    });
  });

  it('allowlist tường minh thay cho so khớp host', () => {
    const withAllowlist = testConfig({ allowedOrigins: ['https://portal.example'] });

    expect(verifyRequestOrigin(request({ headers: { origin: 'https://portal.example' } }), withAllowlist).ok).toBe(
      true,
    );
    // Host của chính request KHÔNG còn được chấp nhận khi đã khai allowlist.
    expect(
      verifyRequestOrigin(request({ headers: { origin: 'https://agentos.test:8443' } }), withAllowlist),
    ).toEqual({ ok: false, reason: 'origin_mismatch' });
  });
});

describe('verifyOriginIfPresent (endpoint trước khi có phiên)', () => {
  const config = testConfig();

  it('không header nào ⇒ cho qua (client không-trình-duyệt)', () => {
    expect(verifyOriginIfPresent(request({}), config).ok).toBe(true);
  });

  it('có Origin nhưng lệch ⇒ vẫn từ chối', () => {
    expect(verifyOriginIfPresent(request({ headers: { origin: 'https://evil.example' } }), config)).toEqual({
      ok: false,
      reason: 'origin_mismatch',
    });
  });

  it('có Sec-Fetch-Site cross-site (không Origin) ⇒ từ chối', () => {
    expect(
      verifyOriginIfPresent(request({ headers: { 'sec-fetch-site': 'cross-site' } }), config).ok,
    ).toBe(false);
  });
});

describe('verifyCsrf', () => {
  const config = testConfig();
  const token = 'csrf-token-cua-phien';

  it('header khớp token của phiên ⇒ ok', () => {
    const outcome = verifyCsrf(
      request({ headers: { origin: 'https://agentos.test:8443', [CSRF_HEADER]: token } }),
      config,
      token,
    );

    expect(outcome.ok).toBe(true);
  });

  it('thiếu header ⇒ csrf_token_missing', () => {
    const outcome = verifyCsrf(request({ headers: { origin: 'https://agentos.test:8443' } }), config, token);

    expect(outcome).toEqual({ ok: false, reason: 'csrf_token_missing' });
  });

  it('header sai ⇒ csrf_token_mismatch', () => {
    const outcome = verifyCsrf(
      request({ headers: { origin: 'https://agentos.test:8443', [CSRF_HEADER]: 'sai' } }),
      config,
      token,
    );

    expect(outcome).toEqual({ ok: false, reason: 'csrf_token_mismatch' });
  });

  it('kiểm nguồn TRƯỚC token: Origin lệch ⇒ báo origin, không báo token', () => {
    const outcome = verifyCsrf(
      request({ headers: { origin: 'https://evil.example', [CSRF_HEADER]: token } }),
      config,
      token,
    );

    expect(outcome).toEqual({ ok: false, reason: 'origin_mismatch' });
  });
});

describe('constantTimeEquals', () => {
  it('bằng nhau ⇒ true', () => {
    expect(constantTimeEquals('abc123', 'abc123')).toBe(true);
  });

  it('khác nhau ⇒ false', () => {
    expect(constantTimeEquals('abc123', 'abc124')).toBe(false);
  });

  it('độ dài lệch ⇒ false, KHÔNG ném (timingSafeEqual vốn ném khi lệch)', () => {
    expect(constantTimeEquals('abc', 'abcdef')).toBe(false);
    expect(constantTimeEquals('', 'x')).toBe(false);
  });
});
