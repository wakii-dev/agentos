import type { FastifyInstance } from 'fastify';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { METRIC_PREFIX, UNMATCHED_ROUTE } from '../src/metrics.js';
import { LOG_CENSOR, createServer } from '../src/server.js';
import { logCollector, testConfig } from './helpers.js';

// `logLevel: 'info'` để các test logger bên dưới có dòng để soi.
const TEST_CONFIG = testConfig({ logLevel: 'info' });

/** Nhường một lượt event loop để pino ghi xong trước khi assert. */
async function flush(): Promise<void> {
  await new Promise<void>((resolve) => setImmediate(resolve));
}

function typeFamilies(metricsBody: string): string[] {
  // Dòng có dạng `# TYPE <name> <type>` ⇒ tên ở vị trí thứ 3.
  return metricsBody
    .split('\n')
    .filter((line) => line.startsWith('# TYPE '))
    .map((line) => line.split(' ')[2] ?? '');
}

describe('GET /healthz', () => {
  let app: FastifyInstance;

  beforeEach(() => {
    app = createServer(TEST_CONFIG, { logStream: logCollector().stream });
  });
  afterEach(async () => {
    await app.close();
  });

  it('trả 200 và payload { status, service }', async () => {
    const response = await app.inject({ method: 'GET', url: '/healthz' });

    expect(response.statusCode).toBe(200);
    expect(response.json()).toEqual({ status: 'ok', service: 'agentos-bff' });
  });

  it('không cần auth và không gọi phụ thuộc nào — liveness nói về chính process', async () => {
    // Không header nào, không cấu hình core sống: vẫn phải 200.
    const response = await app.inject({ method: 'GET', url: '/healthz' });
    expect(response.statusCode).toBe(200);
  });

  it('KHÔNG phát header CORS wildcard', async () => {
    const response = await app.inject({
      method: 'GET',
      url: '/healthz',
      headers: { origin: 'https://evil.example' },
    });

    // BFF cùng origin với FE (ADR-0068 §2) ⇒ không có plugin CORS nào.
    expect(response.headers['access-control-allow-origin']).toBeUndefined();
    expect(response.headers['access-control-allow-credentials']).toBeUndefined();
    expect(response.headers['access-control-allow-headers']).toBeUndefined();
    expect(response.headers['access-control-allow-methods']).toBeUndefined();
  });
});

describe('GET /metrics', () => {
  let app: FastifyInstance;

  beforeEach(() => {
    app = createServer(TEST_CONFIG, { logStream: logCollector().stream });
  });
  afterEach(async () => {
    await app.close();
  });

  it('trả 200 với content-type text của Prometheus', async () => {
    const response = await app.inject({ method: 'GET', url: '/metrics' });

    expect(response.statusCode).toBe(200);
    expect(response.headers['content-type']).toContain('text/plain');
    expect(response.headers['content-type']).toContain('version=0.0.4');
  });

  it('MỌI series đều mang tiền tố agentos_bff_ (ADR-0069)', async () => {
    const response = await app.inject({ method: 'GET', url: '/metrics' });
    const families = typeFamilies(response.body);

    // Có series thật (default metrics của Node + metric HTTP), không phải body rỗng.
    expect(families.length).toBeGreaterThan(5);
    expect(METRIC_PREFIX).toBe('agentos_bff_');
    const offenders = families.filter((name) => !name.startsWith(METRIC_PREFIX));
    expect(offenders).toEqual([]);
  });

  it('đếm request theo route đã khớp', async () => {
    await app.inject({ method: 'GET', url: '/healthz' });
    await app.inject({ method: 'GET', url: '/healthz' });

    const body = (await app.inject({ method: 'GET', url: '/metrics' })).body;

    expect(body).toContain('agentos_bff_http_requests_total');
    expect(body).toMatch(
      /agentos_bff_http_requests_total\{method="GET",route="\/healthz",status_code="200"\} 2/,
    );
    expect(body).toContain('agentos_bff_http_request_duration_seconds');
  });

  it('request không khớp route dùng nhãn __unmatched__, không dùng URL của client', async () => {
    await app.inject({ method: 'GET', url: '/khong-ton-tai/42?q=x' });

    const body = (await app.inject({ method: 'GET', url: '/metrics' })).body;

    expect(body).toContain(`route="${UNMATCHED_ROUTE}"`);
    // URL do client tự sinh không được trở thành label value (nổ cardinality).
    expect(body).not.toContain('/khong-ton-tai/42');
  });
});

describe('logger', () => {
  it('KHÔNG ghi token/cookie của request vào log', async () => {
    const { lines, stream } = logCollector();
    const app = createServer(TEST_CONFIG, { logStream: stream });

    await app.inject({
      method: 'GET',
      url: '/healthz',
      headers: {
        authorization: 'Bearer SUPER_SECRET_ACCESS_TOKEN',
        cookie: '__Host-agentos_session=SUPER_SECRET_SESSION',
      },
    });
    await flush();
    await app.close();

    const logged = lines.join('\n');
    expect(logged).not.toBe('');
    expect(logged).not.toContain('SUPER_SECRET_ACCESS_TOKEN');
    expect(logged).not.toContain('SUPER_SECRET_SESSION');
    expect(logged).not.toContain('__Host-agentos_session');
  });

  it('redact che authorization/cookie/token kể cả khi có người log thẳng object', async () => {
    const { lines, stream } = logCollector();
    const app = createServer(TEST_CONFIG, { logStream: stream });

    app.log.info(
      {
        headers: {
          authorization: 'Bearer SUPER_SECRET_ACCESS_TOKEN',
          cookie: '__Host-x=SUPER_SECRET_SESSION',
        },
        access_token: 'SUPER_SECRET_ACCESS_TOKEN',
        refresh_token: 'SUPER_SECRET_REFRESH',
        oidc: { code_verifier: 'SUPER_SECRET_VERIFIER', client_secret: 'SUPER_SECRET_CLIENT' },
      },
      'log tay',
    );
    await flush();
    await app.close();

    const logged = lines.join('\n');
    expect(logged).toContain(LOG_CENSOR);
    expect(logged).not.toContain('SUPER_SECRET_ACCESS_TOKEN');
    expect(logged).not.toContain('SUPER_SECRET_REFRESH');
    expect(logged).not.toContain('SUPER_SECRET_VERIFIER');
    expect(logged).not.toContain('SUPER_SECRET_CLIENT');
    expect(logged).not.toContain('SUPER_SECRET_SESSION');
  });

  it('redact che `err.command.args` của ioredis (khoá sid + giá trị chứa token)', async () => {
    const { lines, stream } = logCollector();
    const app = createServer(TEST_CONFIG, { logStream: stream });
    // Hình dạng lỗi ioredis thật (DataHandler.returnError / abortError): `command` gắn vào lỗi.
    const error = Object.assign(new Error('READONLY You can\'t write against a read only replica.'), {
      command: {
        name: 'set',
        args: ['agentos:bff:idp:SUPER_SECRET_LEDGER_ID', '{"refreshToken":"SUPER_SECRET_REFRESH"}', 'EX', 60],
      },
    });

    app.log.error({ err: error }, 'store lỗi');
    await flush();
    await app.close();

    const logged = lines.join('\n');
    expect(logged).toContain('READONLY');
    expect(logged).toContain(LOG_CENSOR);
    expect(logged).not.toContain('SUPER_SECRET_REFRESH');
    expect(logged).not.toContain('SUPER_SECRET_LEDGER_ID');
  });

  it('KHÔNG ghi query string (callback OIDC của T-36 mang ?code= trên URL)', async () => {
    const { lines, stream } = logCollector();
    const app = createServer(TEST_CONFIG, { logStream: stream });

    await app.inject({ method: 'GET', url: '/healthz?code=SUPER_SECRET_AUTH_CODE&state=abc' });
    await flush();
    await app.close();

    const logged = lines.join('\n');
    expect(logged).toContain('/healthz');
    expect(logged).not.toContain('SUPER_SECRET_AUTH_CODE');
    expect(logged).not.toContain('code=');
  });
});
