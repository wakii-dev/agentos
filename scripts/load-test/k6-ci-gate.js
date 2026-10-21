import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 10 },
    { duration: '1m', target: 10 },
    { duration: '10s', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<500'],
    http_req_failed: ['rate<0.01'],
  },
};

const BASE_URL = __ENV.K6_BASE_URL || 'https://agentos.test:8443';

// This is an UNAUTHENTICATED availability+latency gate: it sends no bearer token,
// so authenticated endpoints (/api/workflows, /api/runs) correctly answer 401.
// Without this, k6's built-in `http_req_failed` counts every 401 as a failure
// (~66%) and the `rate<0.01` threshold could NEVER pass against a properly-secured
// API. Treat 2xx–4xx as expected so the gate measures what it intends — no 5xx +
// p95 latency — consistent with the `status < 500` check below.
http.setResponseCallback(http.expectedStatuses({ min: 200, max: 499 }));

export default function () {
  const endpoints = [
    '/api/healthz',
    '/api/workflows',
    '/api/runs',
  ];

  for (const ep of endpoints) {
    const res = http.get(`${BASE_URL}${ep}`, {
      insecureSkipTLSVerify: true,
    });
    check(res, {
      [`${ep} status < 500`]: (r) => r.status < 500,
    });
  }
  sleep(1);
}
