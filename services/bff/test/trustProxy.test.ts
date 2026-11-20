/**
 * prod-istio-routing T-3 — `trustProxy` theo số hop.
 *
 * Envoy NỐI THÊM vào `X-Forwarded-For` (ingress-nginx ghi đè), nên `trustProxy: true`
 * lấy entry trái nhất = giá trị client tự đặt. Mỗi test đỏ khi gỡ phần tương ứng:
 *   • `AGENTOS_BFF_TRUST_PROXY_HOPS` thắng boolean; sai dạng ⇒ fail-loud;
 *   • không đặt hops ⇒ ngữ nghĩa boolean cũ (không đổi gì tới khi values đặt);
 *   • hops = N ⇒ `request.ip` = entry thứ N từ phải; `X-Forwarded-Proto` vẫn được đọc
 *     (cookie `Secure` khi `cookieSecure:'auto'`) — Fastify 5 coi number là fail-closed,
 *     nên server phải đổi số thành hàm (`clientIp.ts`).
 */

import type { FastifyInstance } from 'fastify';
import { afterEach, describe, expect, it } from 'vitest';

import { BffConfigError, loadConfig } from '../src/config.js';
import { createServer } from '../src/server.js';
import { testConfig } from './helpers.js';

describe('loadConfig — trustProxy', () => {
  it('không đặt gì ⇒ true (default cũ)', () => {
    expect(loadConfig({}).trustProxy).toBe(true);
  });

  it('chỉ boolean ⇒ giữ ngữ nghĩa cũ', () => {
    expect(loadConfig({ AGENTOS_BFF_TRUST_PROXY: 'false' }).trustProxy).toBe(false);
  });

  it('HOPS đặt ⇒ là số, thắng boolean', () => {
    expect(
      loadConfig({ AGENTOS_BFF_TRUST_PROXY: 'true', AGENTOS_BFF_TRUST_PROXY_HOPS: '2' }).trustProxy,
    ).toBe(2);
    expect(loadConfig({ AGENTOS_BFF_TRUST_PROXY_HOPS: '0' }).trustProxy).toBe(0);
  });

  it.each(['-1', '1.5', 'true', '100'])('HOPS sai dạng (%s) ⇒ BffConfigError nêu tên biến', (raw) => {
    expect(() => loadConfig({ AGENTOS_BFF_TRUST_PROXY_HOPS: raw })).toThrow(BffConfigError);
    expect(() => loadConfig({ AGENTOS_BFF_TRUST_PROXY_HOPS: raw })).toThrow(
      /AGENTOS_BFF_TRUST_PROXY_HOPS/,
    );
  });
});

describe('createServer — request.ip / protocol theo trustProxy', () => {
  let app: FastifyInstance | undefined;
  afterEach(async () => {
    await app?.close();
    app = undefined;
  });

  async function probe(trustProxy: boolean | number, xff: string) {
    app = createServer(testConfig({ trustProxy }));
    app.get('/__probe', async (request) => ({ ip: request.ip, protocol: request.protocol }));
    const response = await app.inject({
      method: 'GET',
      url: '/__probe',
      headers: { 'x-forwarded-for': xff, 'x-forwarded-proto': 'https' },
    });
    return response.json() as { ip: string; protocol: string };
  }

  it('hops = 1 ⇒ IP phải nhất (do Envoy nối), XFP vẫn được tin', async () => {
    expect(await probe(1, '1.2.3.4, 203.0.113.7')).toEqual({ ip: '203.0.113.7', protocol: 'https' });
  });

  it('hops = 2 ⇒ entry thứ 2 từ phải', async () => {
    expect((await probe(2, '1.2.3.4, 203.0.113.7, 10.0.0.5')).ip).toBe('203.0.113.7');
  });

  it('hops = 0 ⇒ bỏ qua XFF/XFP, dùng socket', async () => {
    expect(await probe(0, '1.2.3.4')).toEqual({ ip: '127.0.0.1', protocol: 'http' });
  });

  it('true (chưa đặt hops) ⇒ hành vi cũ: entry trái nhất', async () => {
    expect((await probe(true, '1.2.3.4, 203.0.113.7')).ip).toBe('1.2.3.4');
  });
});
