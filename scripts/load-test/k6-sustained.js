// k6-sustained.js — Profile C (sustained mixed) for AgentOps API HPA validation
//
// Scope: 200 RPS for 30 min, mixed read/write (80 % GET, 20 % POST). Expect
// HPA stable at 3 replicas; no PDB violation during a concurrent rolling
// restart (operator runs `kubectl rollout restart` at t=15 min).
//
// Reference runbook: docs/devops-deployment/load-test-runbook.md §Profile C
// k6 API version: v1.7.x (verified via Context7 2026-05-21).
//
// Usage:
//   k6 run \
//     --env BASE_URL=https://agentops.<env>.fpt.com.vn \
//     --env AUTH_TOKEN=$KEYCLOAK_BEARER \
//     --env DRY_RUN=1 \
//     scripts/load-test/k6-sustained.js
//
// DRY_RUN=1 (default) → POST hits a no-op preview/validate endpoint; never
// triggers a real Temporal workflow. Flip to 0 only inside a UAT window
// signed off by Finance UAT lead.

import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'https://agentops.staging.fpt.com.vn';
const AUTH_TOKEN = __ENV.AUTH_TOKEN || '';
const DRY_RUN = (__ENV.DRY_RUN ?? '1') !== '0';

export const options = {
  scenarios: {
    sustained_mixed: {
      executor: 'constant-arrival-rate',
      rate: 200,
      timeUnit: '1s',
      duration: '30m',
      preAllocatedVUs: 100,
      maxVUs: 250,
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.001'],
    'http_req_duration{op:read}':  ['p(99)<800'],
    'http_req_duration{op:write}': ['p(99)<2000'],
  },
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(50)', 'p(95)', 'p(99)'],
};

const headers = {
  'Content-Type': 'application/json',
  ...(AUTH_TOKEN ? { Authorization: `Bearer ${AUTH_TOKEN}` } : {}),
};

export default function () {
  // 80 % reads
  if (Math.random() < 0.8) {
    const runs = http.get(`${BASE_URL}/api/v1/runs?limit=20`, {
      headers,
      tags: { endpoint: 'runs', op: 'read' },
    });
    check(runs, { 'runs 200': (r) => r.status === 200 });
  } else {
    // 20 % writes — dry-run preview only (never starts a Temporal workflow).
    const path = DRY_RUN
      ? '/api/v1/workflows/dry-run'
      : '/api/v1/runs';
    const payload = JSON.stringify({
      agent_kind: 'load-test-noop',
      input: { source: 'k6-sustained', dry_run: DRY_RUN },
    });
    const res = http.post(`${BASE_URL}${path}`, payload, {
      headers,
      tags: { endpoint: path, op: 'write' },
    });
    check(res, {
      'write 2xx': (r) => r.status >= 200 && r.status < 300,
    });
  }
  sleep(0.05);
}
