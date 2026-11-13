/**
 * `coreClient` — cổng DUY NHẤT đi ra core.
 *
 * Trọng tâm ở đây là **phân loại thất bại**: "client bỏ đi" và "core chết"
 * trông giống nhau ở tầng `fetch` (cùng là một `AbortError`) nhưng là hai sự
 * kiện khác hẳn nhau về vận hành. Gộp chúng lại đã thực sự xảy ra trên cụm:
 * một lần bấm Đăng xuất giữa lúc còn request mở ghi ra dòng `level:50`
 * "proxy: core không gọi được" — báo động giả. Test này ghim lại ranh giới đó.
 */
import { describe, expect, it } from 'vitest';

import {
  ClientGoneError,
  CoreUnreachableError,
  coreUrl,
  createCoreClient,
  statusClass,
} from '../src/coreClient.js';
import { createMetrics } from '../src/metrics.js';

import { testConfig } from './helpers.js';

/** Giá trị của một counter theo nhãn, hoặc 0 nếu chưa có điểm nào. */
async function counterValue(
  metrics: ReturnType<typeof createMetrics>,
  labels: Record<string, string>,
): Promise<number> {
  const metric = await metrics.coreRequestsTotal.get();
  const match = metric.values.find((v) => {
    const actual = v.labels as Record<string, string | number | undefined>;
    return Object.entries(labels).every(([k, want]) => actual[k] === want);
  });
  return match?.value ?? 0;
}

describe('statusClass', () => {
  it('gom status thành nhóm có chặn trên (bounded cardinality)', () => {
    expect([200, 204].map(statusClass)).toEqual(['2xx', '2xx']);
    expect([301, 404, 500].map(statusClass)).toEqual(['3xx', '4xx', '5xx']);
    expect(statusClass(100)).toBe('other');
  });
});

describe('coreUrl', () => {
  it('giữ path của base (không để path tuyệt đối xoá nó)', () => {
    const config = testConfig({ coreBaseUrl: 'https://core.example/api' });

    expect(coreUrl(config, '/auth/me')).toBe('https://core.example/api/auth/me');
  });
});

describe('phân loại thất bại', () => {
  it('core chết ⇒ CoreUnreachableError + đếm status_class="error"', async () => {
    const metrics = createMetrics();
    const client = createCoreClient(testConfig(), metrics, async () => {
      throw new Error('ECONNREFUSED');
    });

    await expect(
      client.send({ method: 'GET', pathWithQuery: '/auth/me', headers: {} }),
    ).rejects.toBeInstanceOf(CoreUnreachableError);
    expect(await counterValue(metrics, { method: 'GET', status_class: 'error' })).toBe(1);
    expect(await counterValue(metrics, { method: 'GET', status_class: 'client_abort' })).toBe(0);
  });

  it('client đóng kết nối ⇒ ClientGoneError + đếm riêng, KHÔNG vào "error"', async () => {
    // Đỏ khi gỡ nhánh phân loại trong coreClient: một lần người dùng đổi trang
    // sẽ lại được tính là "core lỗi".
    const metrics = createMetrics();
    const aborter = new AbortController();
    const client = createCoreClient(testConfig(), metrics, async (_url, init) => {
      // Mô phỏng undici: client abort ⇒ ném đúng lúc signal đã bật.
      aborter.abort(new Error('client closed'));
      (init as RequestInit | undefined)?.signal?.throwIfAborted?.();
      throw new Error('client aborted');
    });

    await expect(
      client.send({
        method: 'GET',
        pathWithQuery: '/v2/runs',
        headers: {},
        signal: aborter.signal,
      }),
    ).rejects.toBeInstanceOf(ClientGoneError);
    expect(await counterValue(metrics, { method: 'GET', status_class: 'client_abort' })).toBe(1);
    expect(await counterValue(metrics, { method: 'GET', status_class: 'error' })).toBe(0);
  });

  it('timeout của BFF vẫn là CoreUnreachableError (không phải client bỏ đi)', async () => {
    // Signal của client KHÔNG bật ⇒ phải rơi vào nhánh sự cố. Đây là vế còn
    // lại của cùng một ranh giới: phân loại theo `request.signal`, không theo
    // "có phải AbortError hay không".
    const metrics = createMetrics();
    const idle = new AbortController();
    const client = createCoreClient(testConfig({ coreTimeoutMs: 5 }), metrics, async (_u, init) => {
      await new Promise((resolve) => setTimeout(resolve, 50));
      (init as RequestInit | undefined)?.signal?.throwIfAborted?.();
      return new Response('late');
    });

    await expect(
      client.send({ method: 'GET', pathWithQuery: '/v2/runs', headers: {}, signal: idle.signal }),
    ).rejects.toBeInstanceOf(CoreUnreachableError);
    expect(await counterValue(metrics, { method: 'GET', status_class: 'error' })).toBe(1);
  });

  it('thành công ⇒ đếm theo nhóm status + ghi latency', async () => {
    const metrics = createMetrics();
    const client = createCoreClient(testConfig(), metrics, async () => new Response('{}', { status: 200 }));

    const response = await client.send({ method: 'POST', pathWithQuery: '/v2/x', headers: {} });

    expect(response.status).toBe(200);
    expect(await counterValue(metrics, { method: 'POST', status_class: '2xx' })).toBe(1);
    const latency = await metrics.coreLatencySeconds.get();
    expect(latency.values.some((v) => v.labels['method'] === 'POST')).toBe(true);
  });
});
