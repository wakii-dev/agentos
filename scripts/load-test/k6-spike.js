// k6-spike.js — Profile B (spike) for AgentOps API HPA validation
//
// Scope: ramp 0 → 300 RPS in 60 s, hold 5 min, ramp down. Expect HPA
// scale-up triggered within 2 min, replicas reach 3–5, steady-state
// p99 < 1 s, 5xx < 0.1 %.
//
// Reference runbook: docs/devops-deployment/load-test-runbook.md §Profile B
// k6 API version: v1.7.x ramping-arrival-rate executor (verified
// via Context7 2026-05-21).
//
// Usage:
//   k6 run \
//     --env BASE_URL=https://agentops.<env>.fpt.com.vn \
//     --env AUTH_TOKEN=$KEYCLOAK_BEARER \
//     scripts/load-test/k6-spike.js

import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'https://agentops.staging.fpt.com.vn';
const AUTH_TOKEN = __ENV.AUTH_TOKEN || '';

export const options = {
  scenarios: {
    spike_read: {
      executor: 'ramping-arrival-rate',
      startRate: 0,
      timeUnit: '1s',
      preAllocatedVUs: 80,
      maxVUs: 200,
      stages: [
        { target: 300, duration: '1m'  },  // ramp 0 → 300 RPS over 60 s
        { target: 300, duration: '5m'  },  // hold 300 RPS for 5 min
        { target: 0,   duration: '30s' },  // ramp down (HPA scale-down observation)
      ],
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.001'],            // < 0.1 % 5xx
    // Steady-state SLO; ramp window allowed to slip slightly so we tag the
    // steady-state portion explicitly via a custom tag (k6 v1.7 sub-metric).
    'http_req_duration{phase:steady}': ['p(99)<1000'],
  },
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(50)', 'p(95)', 'p(99)'],
};

const headers = AUTH_TOKEN
  ? { Authorization: `Bearer ${AUTH_TOKEN}` }
  : {};

// Mark requests as "steady" only after the initial ramp completes so SLO
// thresholds aren't poisoned by warm-up latency.
const RAMP_END_MS = 60_000;
function phaseTag() {
  // __ITER and __VU are k6 built-ins; we can't directly read elapsed test
  // time without an init-time constant, so we rely on Date.now() against
  // setup() baseline.
  return Date.now() - startTime >= RAMP_END_MS ? 'steady' : 'ramp';
}

let startTime;
export function setup() {
  return { startTime: Date.now() };
}

export default function (data) {
  // Capture setup time into module scope on first call. (k6 calls setup once,
  // then default() many times — the closure pattern is the documented way.)
  if (!startTime) startTime = data.startTime;
  const phase = phaseTag();

  const healthz = http.get(`${BASE_URL}/healthz`, {
    tags: { endpoint: 'healthz', phase },
  });
  check(healthz, { 'healthz 200': (r) => r.status === 200 });

  const runs = http.get(`${BASE_URL}/api/v1/runs?limit=10`, {
    headers,
    tags: { endpoint: 'runs', phase },
  });
  check(runs, { 'runs 200': (r) => r.status === 200 });

  sleep(0.1);
}
