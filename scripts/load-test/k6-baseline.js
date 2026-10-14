// k6-baseline.js — Profile A (baseline) for AgentOps API HPA validation
//
// Scope: read-only GET endpoints at low constant rate. Expect ZERO HPA
// scaling events; latency p99 < 500 ms; error rate < 0.1 %.
//
// Reference runbook: docs/devops-deployment/load-test-runbook.md §Profile A
// Reference SDD: docs/design/overnight-2026-05-20-sdd.html §T7
// k6 API version: v1.7.x (verified via Context7 2026-05-21).
//
// Usage:
//   k6 run \
//     --env BASE_URL=https://agentops.<env>.fpt.com.vn \
//     --env AUTH_TOKEN=$KEYCLOAK_BEARER \
//     scripts/load-test/k6-baseline.js
//
// HARD RULE: never point BASE_URL at prod without a change-window ticket
// and the SRE on-call paged in. Default to staging.

import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'https://agentops.staging.fpt.com.vn';
const AUTH_TOKEN = __ENV.AUTH_TOKEN || '';

export const options = {
  // Single constant-arrival-rate scenario keeps the load deterministic so
  // HPA behaviour is the only variable under test.
  scenarios: {
    baseline_read: {
      executor: 'constant-arrival-rate',
      rate: 50,           // 50 iterations per timeUnit
      timeUnit: '1s',     // → 50 RPS sustained
      duration: '5m',
      preAllocatedVUs: 30,
      maxVUs: 60,
    },
  },
  thresholds: {
    // SLO pinned in capacity-and-sizing.md §9.5 (smoke tier upgraded for
    // baseline read mix).
    http_req_failed: ['rate<0.001'],          // < 0.1 % error
    http_req_duration: ['p(99)<500'],         // p99 < 500 ms
    'http_req_duration{endpoint:healthz}': ['p(99)<200'],
    'http_req_duration{endpoint:agents}':  ['p(99)<500'],
    'http_req_duration{endpoint:runs}':    ['p(99)<500'],
  },
  // Surface a clean end-of-test summary table; suppress per-iteration noise.
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(50)', 'p(95)', 'p(99)'],
};

const headers = AUTH_TOKEN
  ? { Authorization: `Bearer ${AUTH_TOKEN}` }
  : {};

export default function () {
  // 1. Liveness — unauthenticated, cheap.
  const healthz = http.get(`${BASE_URL}/healthz`, {
    tags: { endpoint: 'healthz' },
  });
  check(healthz, {
    'healthz 200': (r) => r.status === 200,
  });

  // 2. Agent registry list — read-only, hits DB.
  const agents = http.get(`${BASE_URL}/api/v1/agents`, {
    headers,
    tags: { endpoint: 'agents' },
  });
  check(agents, {
    'agents 200': (r) => r.status === 200,
  });

  // 3. Runs list — read-only, paginated query.
  const runs = http.get(`${BASE_URL}/api/v1/runs?limit=10`, {
    headers,
    tags: { endpoint: 'runs' },
  });
  check(runs, {
    'runs 200': (r) => r.status === 200,
  });

  // Light think-time so VUs don't all fire in lockstep.
  sleep(0.2);
}
